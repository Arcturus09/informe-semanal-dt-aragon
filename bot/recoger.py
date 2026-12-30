"""Recogida: lee BOE, BOA y prensa, y guarda lo que puede interesar.

Uso:  python -m bot.recoger [--dias N]
      python -m bot.recoger --desde 2026-12-14 --hasta 2026-12-20   (semanas pasadas)
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import re
import sys
import time
import urllib.robotparser
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote, quote_plus, urlsplit, urlunsplit

import feedparser
import requests

from bot.analisis import CONFIG_INTEL, Analizador, cargar_intel, es_economia
from bot.comun import (CONFIG, DATOS, DIAGNOSTICO, VISTAS, MADRID, cargar_almacen, cargar_config, clave_titulo,
                       con_fecha_original, contiene_alguna, fusionar, guardar_almacen, hoy, normalizar)

UA = {"User-Agent": "Mozilla/5.0 (compatible; lector-rss)"}
TIMEOUT = (12, 40)  # segundos para conectar y para recibir
MAX_FALLOS = 3      # fallos seguidos tras los que se deja de insistir en una fuente
MINUTOS_FICHAS = 15  # tiempo máximo para completar enlaces y entradillas
MAX_FICHAS = 260  # noticias por ejecución de las que se busca enlace original y entradilla
diag: dict = {"ejecucion": datetime.now(MADRID).isoformat(timespec="seconds"), "fuentes": {}}


def anotar(fuente: str, **datos) -> None:
    d = diag["fuentes"].setdefault(fuente, {"peticiones": 0, "errores": [], "coincidencias": 0})
    for k, v in datos.items():
        if k == "error":
            d["errores"].append(str(v)[:300])
        elif isinstance(v, int):
            d[k] = d.get(k, 0) + v
        else:
            d[k] = v


def obtener(url: str, esperas=(10, 30, None), **kw) -> requests.Response:
    """GET con reintentos si no hay conexión, el servidor falla o pide ir más despacio."""
    cabeceras = {**UA, **kw.pop("headers", {})}
    for espera in esperas:
        try:
            r = requests.get(url, headers=cabeceras, timeout=TIMEOUT, **kw)
            if r.status_code not in (429, 502, 503, 504) or espera is None:
                return r
        except requests.RequestException:
            if espera is None:
                raise
        time.sleep(espera)
    raise RuntimeError("inalcanzable")


def limpio(t) -> str:
    """Quita etiquetas, códigos HTML (&quot;) y espacios sobrantes."""
    t = html.unescape(html.unescape(str(t or "")))
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", t)).strip()


def recortar(t: str, maximo: int = 280) -> str:
    t = t.strip()
    if len(t) <= maximo:
        return t
    return t[:maximo].rsplit(" ", 1)[0].rstrip(" ,;:.") + "…"


# -------------------------------------------------------------- boletines
def clasificar_boletin(titulo: str, fuente: str, cfg: dict, emisor: str = "") -> tuple[str, str] | None:
    if fuente == "BOE":
        for ap in cfg["apartados"]:
            termino = contiene_alguna(titulo, ap.get("boletines_siempre") or [])
            if termino:
                return ap["nombre"], termino
    if contiene_alguna(titulo, cfg.get("boletines_descartar") or []):
        return None
    if fuente == "BOE" and ("economia, comercio y empresa" in normalizar(emisor) or titulo.startswith("Orden ECM/")):
        for ap in cfg["apartados"]:
            termino = contiene_alguna(titulo, ap.get("boletines_ministerio_economia") or [])
            if termino:
                return ap["nombre"], termino
    for ap in cfg["apartados"]:
        if fuente not in ap["fuentes_boletin"] or not ap["boletines"]:
            continue
        termino = contiene_alguna(titulo, ap["boletines"])
        if not termino or contiene_alguna(titulo, ap.get("titular_no_debe_contener") or []):
            continue
        if fuente == "BOE" and ap.get("requiere_en_boe") and not contiene_alguna(titulo, ap["requiere_en_boe"]):
            continue
        return ap["nombre"], termino
    return None


def items_boe(nodo, departamento="", clave=""):
    """Recorre el sumario del BOE (listas y diccionarios anidados) y da cada anuncio con su ministerio."""
    if isinstance(nodo, list):
        for x in nodo:
            yield from items_boe(x, departamento, clave)
    elif isinstance(nodo, dict):
        if "titulo" in nodo and "identificador" in nodo:
            yield nodo, departamento
            return
        if clave == "departamento":
            departamento = nodo.get("nombre", departamento)
        for k, v in nodo.items():
            if isinstance(v, (list, dict)):
                yield from items_boe(v, departamento, k)


def recoger_boe(dia: date, cfg: dict) -> list[dict]:
    anotar("BOE", peticiones=1)
    r = obtener(f"https://www.boe.es/datosabiertos/api/boe/sumario/{dia:%Y%m%d}",
                headers={"Accept": "application/json"})
    if r.status_code == 404:
        return []  # domingos y festivos sin boletín
    r.raise_for_status()
    salida = []
    for item, dep in items_boe(r.json().get("data", {}).get("sumario", {})):
        titulo = limpio(item.get("titulo"))
        encaje = clasificar_boletin(titulo, "BOE", cfg, dep)
        if not encaje:
            continue
        enlace = item.get("url_html") or item.get("url_pdf") or ""
        if isinstance(enlace, dict):
            enlace = enlace.get("texto", "")
        salida.append({"titulo": titulo, "url": enlace, "fecha": dia.isoformat(), "fuente": "BOE",
                       "apartado": encaje[0], "motivo": encaje[1], "detalle": dep})
    anotar("BOE", coincidencias=len(salida))
    return salida


BOA_URL = ("https://www.boa.aragon.es/cgi-bin/EBOA/BRSCGI?CMD=VERLST&OUTPUTMODE=JSON&BASE=BOLE"
           "&DOCS=1-1000&SEC=OPENDATABOAJSON&SORT=-PUBL&SEPARADOR=&@PUBL-GE={d}&@PUBL-LE={d}")


def campo(registro: dict, *pistas: str) -> str:
    for clave, valor in registro.items():
        if any(p in normalizar(clave) for p in pistas) and valor:
            return str(valor)
    return ""


def primera_url(t: str) -> str:
    """El BOA entrega varias direcciones pegadas: se toma la primera."""
    m = re.search(r"https?://[^\s`´'\"<>]+", t or "")
    return m.group(0) if m else ""


def recoger_boa(dia: date, cfg: dict) -> list[dict]:
    anotar("BOA", peticiones=1)
    r = obtener(BOA_URL.format(d=f"{dia:%Y%m%d}"))
    r.raise_for_status()
    try:
        t = r.content.decode("utf-8")
    except UnicodeDecodeError:
        t = r.content.decode("latin-1")
    t = t.strip()
    if not t or t in ("[]", "{}") or t[0] not in "[{":
        anotar("BOA", dias_sin_boletin=1)
        return []
    datos = json.loads(t, strict=False)
    registros = datos if isinstance(datos, list) else next((v for v in datos.values() if isinstance(v, list)), [])
    salida = []
    for reg in registros:
        titulo = limpio(campo(reg, "titu"))
        encaje = clasificar_boletin(titulo, "BOA", cfg) if titulo else None
        if not encaje:
            continue
        enlace = primera_url(campo(reg, "urlpdf")) or next(
            (primera_url(v) for v in reg.values() if isinstance(v, str) and "http" in v), "")
        salida.append({"titulo": titulo, "url": enlace or "https://www.boa.aragon.es/",
                       "fecha": dia.isoformat(), "fuente": "BOA", "apartado": encaje[0], "motivo": encaje[1],
                       "detalle": limpio(campo(reg, "emisor", "organo", "departamento"))})
    anotar("BOA", coincidencias=len(salida), registros_leidos=len(registros))
    return salida


# ----------------------------------------------------------------- prensa
def fecha_de(e) -> str | None:
    if not e.get("published_parsed"):
        return None
    return datetime(*e.published_parsed[:6], tzinfo=timezone.utc).astimezone(MADRID).date().isoformat()


def sin_rastreo(url: str) -> str:
    p = urlsplit(url)
    return urlunsplit((p.scheme, p.netloc, p.path, "" if "utm_" in p.query else p.query, ""))


def leer_rss(url: str, medio: dict) -> list:
    anotar(medio["nombre"], peticiones=1)
    try:
        r = obtener(url)
        r.raise_for_status()
        return feedparser.parse(r.content).entries
    except Exception as e:  # noqa: BLE001
        anotar(medio["nombre"], error=f"RSS {url}: {type(e).__name__}: {e}")
        return []


_fallos_google = 0


def leer_google(consulta: str, medio: dict, desde: date, hasta: date) -> list:
    global _fallos_google
    q = (f"{consulta} site:{medio['dominio']} after:{desde - timedelta(days=1)} "
         f"before:{hasta + timedelta(days=1)}").strip()
    anotar(medio["nombre"], peticiones=1)
    if _fallos_google >= MAX_FALLOS:
        anotar(medio["nombre"], error="Google Noticias no responde")
        return []
    try:
        r = obtener(f"https://news.google.com/rss/search?q={quote_plus(q)}&hl=es&gl=ES&ceid=ES:es")
        r.raise_for_status()
        _fallos_google = 0
        return feedparser.parse(r.content).entries
    except Exception as e:  # noqa: BLE001
        _fallos_google += 1
        anotar(medio["nombre"], error=f"Google «{consulta[:60]}»: {type(e).__name__}")
        return []
    finally:
        time.sleep(2)


def consultas_de_temas(an: Analizador) -> list[str]:
    """Convierte las palabras de «Posibles Intel» en búsquedas: lo que se añada allí se busca solo."""
    # Los nombres que también son palabras corrientes darían miles de resultados
    terminos = [t for t in an.terminos_de_temas() if t not in an.nombres]
    trozos = [terminos[i:i + 9] for i in range(0, len(terminos), 9)]
    return ["(" + " OR ".join(f'"{t}"' for t in tr) + ") Aragón" for tr in trozos]


def recoger_prensa(desde: date, hasta: date, cfg: dict, an: Analizador, vistas: dict) -> list[dict]:
    salida: dict = {}
    ini, fin = desde.isoformat(), hasta.isoformat()
    reciente = hasta >= hoy() - timedelta(days=1)
    dias = [desde + timedelta(days=i) for i in range((hasta - desde).days + 1)]

    def guardar(e, medio, google: bool, economia: bool = False):
        # Google cuela a veces noticias de otros medios: se comprueba la procedencia
        if google and not (e.get("source") or {}).get("href", "").rstrip("/").endswith(medio["dominio"]):
            anotar(medio["nombre"], de_otros_medios=1)
            return
        titulo = limpio(e.get("title"))
        if google:
            titulo = re.sub(r"\s+-\s+(?:EFE\s+-\s+)?[^-]+$", "", titulo).strip()
        fecha = fecha_de(e)
        if not titulo or not fecha or not ini <= fecha <= fin:
            return
        if any(normalizar(titulo).startswith(normalizar(x)) for x in cfg["descartar_si_empieza_por"]):
            return
        if contiene_alguna(titulo, cfg["descartar_si_contiene"]):
            return
        entradilla = "" if google else re.sub(r"\s*(?:The post|La entrada) .*$", "", limpio(e.get("summary")))
        clave = (medio["nombre"], clave_titulo(titulo))
        if clave in salida and (google or "news.google" not in salida[clave]["url"]):
            if economia:
                salida[clave]["economia"] = True
            return
        economia = economia or bool(salida.get(clave, {}).get("economia"))
        salida[clave] = {"titulo": titulo, "url": sin_rastreo(e.get("link", "")), "fecha": fecha,
                         "fuente": medio["nombre"], "entradilla": recortar(entradilla)}
        if economia:
            salida[clave]["economia"] = True

    for medio in cfg["medios"]:
        rss = medio.get("rss") or []
        rss_responde = False
        if reciente:
            for url in rss:
                for e in leer_rss(url, medio):
                    rss_responde = True
                    guardar(e, medio, False)
        # Sección que se lee entera (Economía del Heraldo)
        if medio.get("seccion_completa"):
            for d in dias:
                for e in leer_google("", {**medio, "dominio": medio["seccion_completa"]}, d, d):
                    guardar(e, medio, True, economia=True)
        # El RSS solo guarda lo último: para días anteriores se completa con Google Noticias
        # o si el medio no deja leer su RSS
        if not rss_responde or len(dias) > 3 or medio.get("suscriptores"):
            for d in dias:
                for e in leer_google(medio.get("consulta_google", ""), medio, d, d):
                    guardar(e, medio, True)
        if medio.get("buscar_temas"):
            for consulta in consultas_de_temas(an):
                for e in leer_google(consulta, medio, desde, hasta):
                    guardar(e, medio, True)
        if medio.get("buscar_apartados"):
            for ap in cfg["apartados"]:
                for consulta in ap["prensa"]:
                    for e in leer_google(consulta, medio, desde, hasta):
                        guardar(e, medio, True)
    utiles = []
    for (medio, clave), n in salida.items():
        anotar(medio, titulares_leidos=1)
        directa = "news.google" not in n["url"]
        # De un medio nacional interesa lo que cita Aragón o, si aún no hay entradilla, lo que trae varias pistas
        if an.interesa(n) and (es_economia(n) or an.de_aragon(n) or (not directa and an.puntuar(n)[0] >= 4)):
            anotar(medio, coincidencias=1)
            utiles.append(n)
        # El titular no dice nada, pero puede decirlo el texto: se abre una vez y se decide
        elif f"{medio}|{clave}" not in vistas and not an.descartada(n) and (directa or an.busca(n["titulo"], an.i["referencias_aragon"])):
            n["por_ver"] = True
            utiles.append(n)
    return utiles


# ---------------------------------- enlace original y entradilla de cada noticia
def enlace_original(url: str) -> str:
    """Google Noticias da un enlace propio; aquí se obtiene la dirección del medio."""
    m = re.search(r"/articles/([^/?]+)", url)
    if "news.google." not in url or not m:
        return url
    try:
        r = obtener(f"https://news.google.com/rss/articles/{m.group(1)}", esperas=(5, None))
        firma = re.search(r'data-n-a-sg="([^"]+)"', r.text)
        sello = re.search(r'data-n-a-ts="([^"]+)"', r.text)
        if not firma or not sello:
            return url
        interior = json.dumps(["garturlreq", [["X", "X", ["X", "X"], None, None, 1, 1, "US:en", None, 1, None, None,
                                               None, None, None, 0, 1], "X", "X", 1, [1, 1, 1], 1, 1, None, 0, 0,
                                              None, 0], m.group(1), int(sello.group(1)), firma.group(1)])
        cuerpo = "f.req=" + quote(json.dumps([[["Fbv4je", interior]]]))
        r = requests.post("https://news.google.com/_/DotsSplashUi/data/batchexecute", data=cuerpo, timeout=TIMEOUT,
                          headers={**UA, "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8"})
        bloque = json.loads(r.text.split("\n\n", 1)[1])
        hallado = json.loads(bloque[0][2])[1]
        return sin_rastreo(hallado) if str(hallado).startswith("http") else url
    except Exception:  # noqa: BLE001
        return url


_robots: dict = {}


def permitido(url: str) -> bool:
    """Respeta el robots.txt de cada medio."""
    p = urlsplit(url)
    if p.netloc not in _robots:
        rp = urllib.robotparser.RobotFileParser()
        try:
            r = obtener(f"{p.scheme}://{p.netloc}/robots.txt")
            rp.parse(r.text.splitlines() if r.ok else [])
        except Exception:  # noqa: BLE001
            rp.parse(["User-agent: *", "Disallow: /"])
        _robots[p.netloc] = rp
    return _robots[p.netloc].can_fetch("lector-rss", url)


def fecha_en_pagina(t: str) -> str:
    """Fecha original de publicación que declara la propia página."""
    m = (re.search(r'"datePublished"\s*:\s*"([^"]+)"', t)
         or re.search(r'article:published_time["\'][^>]*content=["\']([^"\']+)', t))
    if not m:
        return ""
    try:
        d = datetime.fromisoformat(m.group(1).strip().replace("Z", "+00:00"))
        return (d.astimezone(MADRID) if d.tzinfo else d).date().isoformat()
    except ValueError:
        return ""


def pagina_publica(url: str) -> tuple[str, str, str]:
    """(entradilla, texto, fecha original) que el medio publica en abierto."""
    try:
        if not permitido(url):
            return "", "", ""
        r = obtener(url, esperas=(None,))
        if not r.ok:
            return "", "", ""
        if "charset" not in r.headers.get("Content-Type", ""):
            r.encoding = "utf-8"
    except Exception:  # noqa: BLE001
        return "", "", ""
    t, entradilla = r.text, ""
    fecha = fecha_en_pagina(t)
    for etiqueta in re.findall(r"<meta[^>]+>", t[:200000]):
        if re.search(r'(?:property|name)=["\'](?:og:description|description)["\']', etiqueta):
            m = re.search(r'content="([^"]*)"', etiqueta) or re.search(r"content='([^']*)'", etiqueta)
            if m and len(m.group(1)) > 40:
                entradilla = recortar(limpio(m.group(1)))
                break
    m = re.search(r'"articleBody"\s*:\s*"((?:[^"\\]|\\.)*)"', t)
    if m:
        try:
            return entradilla, limpio(json.loads(f'"{m.group(1)}"', strict=False)), fecha
        except ValueError:
            return entradilla, limpio(m.group(1)), fecha
    if re.search(r'isAccessibleForFree"?\s*:\s*"?false', t, re.I):
        return entradilla, "", fecha  # solo para suscriptores: no se toca
    parrafos = [limpio(x) for x in re.findall(r"<p[ >].*?</p>", t, re.S)]
    return entradilla, " ".join(x for x in parrafos if len(x) > 60), fecha


def completar(noticias: list[dict], cfg: dict, an: Analizador, maximo: int, minutos: int) -> None:
    medios = {m["nombre"]: m for m in cfg["medios"]}
    pendientes = [n for n in noticias if n["fuente"] in medios and not n.get("leida")
                  and not ("news.google" not in n["url"] and medios[n["fuente"]].get("solo_titulares"))]
    pendientes.sort(key=lambda n: (not n.get("por_ver"), an.puntuar(n)[0], n["fecha"]), reverse=True)
    hechas = fallos = 0
    limite = time.monotonic() + minutos * 60
    for n in pendientes[:maximo]:
        if time.monotonic() > limite:
            break
        if "news.google" in n["url"]:
            if fallos >= 6:  # Google pide parar: se deja para la próxima ejecución
                continue
            n["url"] = enlace_original(n["url"])
            time.sleep(1.5)
        if "news.google" in n["url"]:
            fallos += 1
            continue
        fallos = 0
        if not medios[n["fuente"]].get("solo_titulares"):
            entradilla, cuerpo, publicada = pagina_publica(n["url"])
            if publicada:
                n["publicada"] = publicada
            n["entradilla"] = n.get("entradilla") or entradilla
            n.update(an.pistas_del_texto(cuerpo))
            time.sleep(0.4)
        con_fecha_original(n)
        n["leida"] = True
        hechas += 1
    diag["fichas"] = {"pendientes": len(pendientes), "completadas": hechas, "google_ha_frenado": fallos >= 6}


def cargar_vistas() -> tuple[dict, str]:
    """Noticias ya abiertas y descartadas. Si cambian las palabras clave, se vuelven a mirar."""
    huella = hashlib.sha1(CONFIG.read_bytes() + CONFIG_INTEL.read_bytes()).hexdigest()[:12]
    if VISTAS.exists():
        d = json.loads(VISTAS.read_text(encoding="utf-8"))
        if d.get("huella") == huella:
            limite = (hoy() - timedelta(days=30)).isoformat()
            return {k: v for k, v in d["vistas"].items() if v >= limite}, huella
    return {}, huella


# ------------------------------------------------------------------- main
def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--dias", type=int, default=2)
    p.add_argument("--desde", type=date.fromisoformat)
    p.add_argument("--hasta", type=date.fromisoformat)
    p.add_argument("--max-fichas", type=int, default=MAX_FICHAS)
    p.add_argument("--minutos-fichas", type=int, default=MINUTOS_FICHAS)
    a = p.parse_args()
    hasta = a.hasta or hoy()
    desde = a.desde or hasta - timedelta(days=a.dias - 1)
    cfg, intel = cargar_config(), cargar_intel()
    an = Analizador(intel, cfg)
    vistas, huella = cargar_vistas()
    nuevas: list[dict] = []
    seguidos = {"BOE": 0, "BOA": 0}
    for i in range((hasta - desde).days + 1):
        dia = hasta - timedelta(days=i)
        for nombre, funcion in (("BOE", recoger_boe), ("BOA", recoger_boa)):
            if seguidos[nombre] >= MAX_FALLOS:
                anotar(nombre, peticiones=1, error=f"{dia}: no se intenta, la fuente no responde")
                continue
            try:
                nuevas += funcion(dia, cfg)
                seguidos[nombre] = 0
            except Exception as e:  # noqa: BLE001
                seguidos[nombre] += 1
                anotar(nombre, error=f"{dia}: {type(e).__name__}: {e}")
    nuevas += recoger_prensa(desde, hasta, cfg, an, vistas)

    ahora = datetime.now(MADRID).isoformat(timespec="seconds")
    for n in nuevas:
        n["recogido"] = ahora
    almacen, anadidas = fusionar(cargar_almacen(), nuevas)
    completar(almacen, cfg, an, a.max_fichas, a.minutos_fichas)
    # Con la entradilla y el texto ya se sabe si interesa: lo demás no se guarda
    conservar = []
    for n in almacen:
        if n.get("leida") and not (an.interesa(n) and (es_economia(n) or an.de_aragon(n))):
            vistas[f'{n["fuente"]}|{clave_titulo(n["titulo"])}'] = n["fecha"]
            continue
        if n.get("leida"):
            n.pop("por_ver", None)
        conservar.append(n)
    almacen = conservar
    DATOS.mkdir(exist_ok=True)
    VISTAS.write_text(json.dumps({"huella": huella, "vistas": vistas}, ensure_ascii=False, indent=0), encoding="utf-8")
    guardar_almacen(almacen)
    diag["nuevas_guardadas"] = anadidas
    for f in diag["fuentes"].values():
        f["estado"] = ("caida" if f["peticiones"] and len(f["errores"]) >= f["peticiones"]
                       else "parcial" if f["errores"] else "bien")
    DIAGNOSTICO.write_text(json.dumps(diag, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(diag, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
