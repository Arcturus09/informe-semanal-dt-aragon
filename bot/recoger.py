"""Recogida diaria: lee BOE, BOA y prensa (Heraldo, EFE) y guarda lo que encaja.

Uso:  python -m bot.recoger [--dias N]
      --dias  cuántos días hacia atrás revisar (por defecto 2, para cubrir
              fines de semana o un día en que GitHub no ejecutara el bot).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import date, datetime, timedelta
from urllib.parse import quote_plus

import feedparser
import requests

from bot.comun import (DIAGNOSTICO, MADRID, cargar_almacen, cargar_config,
                       contiene_alguna, fusionar, guardar_almacen, hoy,
                       normalizar)

UA = {"User-Agent": "Mozilla/5.0 (informe-semanal-dt-aragon; bot de lectura de boletines publicos)"}
TIMEOUT = 40
diag: dict = {"ejecucion": datetime.now(MADRID).isoformat(timespec="seconds"), "fuentes": {}}


def anotar(fuente: str, **datos) -> None:
    d = diag["fuentes"].setdefault(fuente, {"peticiones": 0, "errores": [], "coincidencias": 0})
    for k, v in datos.items():
        if k == "error":
            d["errores"].append(v)
        elif isinstance(v, int) and k in d:
            d[k] += v
        else:
            d[k] = v


def obtener(url: str, **kw) -> requests.Response:
    for intento in range(3):
        try:
            r = requests.get(url, headers={**UA, **kw.pop("headers", {})}, timeout=TIMEOUT, **kw)
            return r
        except requests.RequestException:
            if intento == 2:
                raise
            time.sleep(4)
    raise RuntimeError("inalcanzable")


def clasificar_boletin(titulo: str, fuente: str, cfg: dict) -> tuple[str, str] | None:
    for ap in cfg["apartados"]:
        if fuente not in ap["fuentes_boletin"] or not ap["boletines"]:
            continue
        termino = contiene_alguna(titulo, ap["boletines"])
        if not termino:
            continue
        if fuente == "BOE" and ap.get("requiere_en_boe"):
            if not contiene_alguna(titulo, ap["requiere_en_boe"]):
                continue
        return ap["nombre"], termino
    return None


# ------------------------------------------------------------------ BOE
def items_boe(nodo, departamento=""):
    """Recorre el sumario del BOE (listas y diccionarios anidados)."""
    if isinstance(nodo, list):
        for x in nodo:
            yield from items_boe(x, departamento)
    elif isinstance(nodo, dict):
        if "titulo" in nodo and "identificador" in nodo:
            yield nodo, departamento
            return
        dep = nodo.get("nombre", departamento) if "epigrafe" in nodo or "item" in nodo else departamento
        for v in nodo.values():
            if isinstance(v, (list, dict)):
                yield from items_boe(v, dep)


def recoger_boe(dia: date, cfg: dict) -> list[dict]:
    url = f"https://www.boe.es/datosabiertos/api/boe/sumario/{dia:%Y%m%d}"
    anotar("BOE", peticiones=1)
    r = obtener(url, headers={"Accept": "application/json"})
    if r.status_code == 404:
        return []  # domingos y festivos sin boletín
    r.raise_for_status()
    datos = r.json().get("data", {}).get("sumario", {})
    salida = []
    for item, dep in items_boe(datos):
        titulo = re.sub(r"\s+", " ", str(item.get("titulo", ""))).strip()
        encaje = clasificar_boletin(titulo, "BOE", cfg)
        if not encaje:
            continue
        enlace = item.get("url_html") or ""
        if isinstance(enlace, dict):
            enlace = enlace.get("texto", "")
        if not enlace:
            pdf = item.get("url_pdf")
            enlace = pdf.get("texto", "") if isinstance(pdf, dict) else (pdf or "")
        salida.append({
            "titulo": titulo, "url": enlace, "fecha": dia.isoformat(), "fuente": "BOE",
            "apartado": encaje[0], "motivo": encaje[1], "detalle": dep,
        })
    anotar("BOE", coincidencias=len(salida))
    return salida


# ------------------------------------------------------------------ BOA
BOA_URL = ("https://www.boa.aragon.es/cgi-bin/EBOA/BRSCGI?CMD=VERLST&OUTPUTMODE=JSON&BASE=BOLE"
           "&DOCS=1-1000&SEC=OPENDATABOAJSON&SORT=-PUBL&SEPARADOR=&@PUBL-GE={d}&@PUBL-LE={d}")


def campo(registro: dict, *pistas: str) -> str:
    for clave, valor in registro.items():
        if any(p in normalizar(clave) for p in pistas) and valor:
            return str(valor)
    return ""


def recoger_boa(dia: date, cfg: dict) -> list[dict]:
    anotar("BOA", peticiones=1)
    r = obtener(BOA_URL.format(d=f"{dia:%Y%m%d}"))
    r.raise_for_status()
    texto = r.content.decode("utf-8", errors="replace")
    if "�" in texto:
        texto = r.content.decode("latin-1")
    texto = texto.strip()
    if not texto or texto in ("[]", "{}"):
        return []
    datos = json.loads(texto, strict=False)
    registros = datos if isinstance(datos, list) else next(
        (v for v in datos.values() if isinstance(v, list)), [])
    if registros and "muestra_campos" not in diag["fuentes"].get("BOA", {}):
        anotar("BOA", muestra_campos=sorted(registros[0].keys()))
    salida = []
    for reg in registros:
        if not isinstance(reg, dict):
            continue
        titulo = re.sub(r"\s+", " ", campo(reg, "titu")).strip()
        if not titulo:
            continue
        encaje = clasificar_boletin(titulo, "BOA", cfg)
        if not encaje:
            continue
        enlace = ""
        mlkob = campo(reg, "mlkob")
        if mlkob:
            enlace = f"https://www.boa.aragon.es/cgi-bin/EBOA/BRSCGI?CMD=VEROBJ&MLKOB={mlkob}"
        if not enlace:
            for v in reg.values():
                if isinstance(v, str) and v.startswith("http"):
                    enlace = v
                    break
        salida.append({
            "titulo": titulo, "url": enlace or "https://www.boa.aragon.es/",
            "fecha": dia.isoformat(), "fuente": "BOA",
            "apartado": encaje[0], "motivo": encaje[1],
            "detalle": campo(reg, "emisor", "organo", "departamento"),
        })
    anotar("BOA", coincidencias=len(salida))
    return salida


# --------------------------------------------------------------- prensa
def recoger_prensa(dias: int, cfg: dict) -> list[dict]:
    salida = []
    for ap in cfg["apartados"]:
        for consulta in ap["prensa"]:
            for medio in cfg["medios"]:
                q = f"{consulta} site:{medio['dominio']} when:{max(dias, 1)}d"
                url = f"https://news.google.com/rss/search?q={quote_plus(q)}&hl=es&gl=ES&ceid=ES:es"
                fuente = medio["nombre"]
                anotar(fuente, peticiones=1)
                try:
                    r = obtener(url)
                    r.raise_for_status()
                    feed = feedparser.parse(r.content)
                except Exception as e:  # noqa: BLE001
                    anotar(fuente, error=f"{consulta}: {e}")
                    continue
                for e in feed.entries:
                    titulo = re.sub(r"\s+-\s+[^-]+$", "", e.get("title", "")).strip()
                    if not titulo or contiene_alguna(titulo, cfg["descartar_si_contiene"]):
                        continue
                    if e.get("published_parsed"):
                        fecha = date(*e.published_parsed[:3]).isoformat()
                    else:
                        fecha = hoy().isoformat()
                    salida.append({
                        "titulo": titulo, "url": e.get("link", ""), "fecha": fecha,
                        "fuente": fuente, "apartado": ap["nombre"], "motivo": consulta,
                        "detalle": "",
                    })
                    anotar(fuente, coincidencias=1)
                time.sleep(1.2)
    return salida


# ----------------------------------------------------------------- main
def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--dias", type=int, default=2)
    args = p.parse_args()
    cfg = cargar_config()
    nuevas: list[dict] = []
    for i in range(args.dias):
        dia = hoy() - timedelta(days=i)
        for nombre, funcion in (("BOE", recoger_boe), ("BOA", recoger_boa)):
            try:
                nuevas += funcion(dia, cfg)
            except Exception as e:  # noqa: BLE001
                anotar(nombre, error=f"{dia}: {type(e).__name__}: {e}"[:300])
    nuevas += recoger_prensa(args.dias, cfg)

    ahora = datetime.now(MADRID).isoformat(timespec="seconds")
    for n in nuevas:
        n["recogido"] = ahora
    almacen, añadidas = fusionar(cargar_almacen(), nuevas)
    guardar_almacen(almacen)
    diag["nuevas_guardadas"] = añadidas
    DIAGNOSTICO.write_text(json.dumps(diag, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(diag, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
