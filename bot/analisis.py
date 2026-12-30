"""Palabras, puntos de «Posibles Intel», reparto por apartados y agrupación de noticias."""
from __future__ import annotations

import math
import re
from collections import Counter
from datetime import date
from functools import lru_cache

import yaml

from bot.comun import RAIZ, normalizar, sin_repetir

CONFIG_INTEL = RAIZ / "config" / "posibles_intel.yml"
INTEL = "Posibles Intel"


def cargar_intel() -> dict:
    with open(CONFIG_INTEL, encoding="utf-8") as f:
        return yaml.safe_load(f)


# -------------------------------------------------------------- palabras
@lru_cache(maxsize=None)
def _patron(termino: str, mayusculas: bool) -> re.Pattern:
    if mayusculas:
        return re.compile(r"(?<!\w)" + re.escape(termino) + r"s?(?!\w)")
    partes = []
    for p in re.split(r"[\s-]+", normalizar(termino)):
        if p.endswith("*"):
            partes.append(re.escape(p[:-1]) + r"\w*")
        elif len(p) <= 3:
            partes.append(re.escape(p))
        elif p.endswith("z"):
            partes.append(re.escape(p[:-1]) + r"(?:z|ces)")
        elif p.endswith("s"):
            partes.append(re.escape(p) + r"(?:es)?")
        else:
            partes.append(re.escape(p) + r"(?:s|es)?")
    return re.compile(r"(?<!\w)" + r"[\s-]+".join(partes) + r"(?!\w)")


class Analizador:
    def __init__(self, intel: dict, cfg: dict):
        self.i, self.cfg = intel, cfg
        self.mayus = {t.upper() for t in intel.get("solo_en_mayusculas") or []}
        self.ambiguas = {normalizar(t) for t in intel.get("ambiguas") or []}
        self.nombres = set(intel.get("distinguir_mayusculas") or [])
        self.medios = {m["nombre"]: m for m in cfg["medios"]}

    def busca(self, texto: str, terminos: list[str]) -> list[str]:
        """Términos que aparecen como palabra completa (singular o plural)."""
        plano = normalizar(texto)
        salida = []
        for t in terminos or []:
            t = str(t)
            if t in self.nombres:  # nombre propio que también es una palabra corriente
                if self.es_nombre(t, texto):
                    salida.append(t)
                continue
            may = t.upper() in self.mayus
            if _patron(t, may).search(texto if may else plano):
                salida.append(t)
        return salida

    def es_nombre(self, t: str, texto: str) -> bool:
        """¿Aparece como nombre de empresa y no como palabra corriente ni como apellido?"""
        for m in re.finditer(r"(?<!\w)" + re.escape(t) + r"(?!\w)", texto):
            antes, despues = texto[:m.start()], texto[m.end():]
            if re.search(r"(?:^|[.!?:¿¡|\"“«]\s?)$", antes):  # abre la frase
                sig = re.match(r"\s+(\w+)", despues)
                if (not despues.strip(" |") or sig and sig.group(1) in (self.i.get("verbos_de_empresa") or [])
                        or re.match(r"\s*\|", despues)):
                    return True
                continue
            previa = re.search(r"([A-ZÁÉÍÓÚÑ]\w{3,})\s$", antes)
            if not previa or previa.group(1) == "Grupo":
                return True
        return False

    # ------------------------------------------------------- relación
    def de_aragon(self, n: dict) -> bool:
        if n["fuente"] in ("BOA", "BOE"):
            return True  # los boletines se filtran al recogerlos
        if self.medios.get(n["fuente"], {}).get("es_aragones"):
            return True
        return "/noticias/aragon/" in n["url"] or bool(
            self.busca(completo(n), self.i["referencias_aragon"]))

    def excluida(self, n: dict) -> bool:
        return bool(re.search(r"/(?:deportes|ocio|gastronomia|motor)/", n["url"])
                    or self.busca(n["titulo"], self.i["deportes_sucesos_ocio"]))

    def patrocinada(self, n: dict) -> bool:
        return any(d in n["url"] for d in self.i.get("direcciones_patrocinadas") or [])

    def grandes(self) -> list[str]:
        """Empresas seguidas (salvo las de servicios), temas estratégicos y logística."""
        g = [x for x in self.i["empresas_aragonesas"] if x[0].isupper()] + self.i["otras_empresas"]
        for clave in ("temas_estrategicos", "logistica_y_automocion"):
            g += [x for lista in self.i[clave].values() for x in lista]
        g += self.i["empresa_y_exterior"]["Empresa extranjera"]
        return [x for x in g if x not in (self.i.get("empresas_de_servicios") or [])]

    def incidencia(self, n: dict) -> bool:
        """Averías y ciberataques que no tocan nada importante."""
        return bool(self.busca(n["titulo"], self.i.get("incidencias"))
                    and not self.busca(texto(n), (self.i.get("infraestructura_critica") or []) + self.grandes()))

    def descartada(self, n: dict) -> bool:
        return n["fuente"] not in ("BOA", "BOE") and (
            self.excluida(n) or self.incidencia(n)
            or self.patrocinada(n) and bool(self.busca(texto(n), self.i.get("empresas_de_servicios"))))

    def extranjeras(self, t: str) -> list[str]:
        """Empresas extranjeras citadas; las de servicios solo cuentan por contratos, inversiones o compraventas."""
        h = self.busca(t, self.i["empresa_y_exterior"]["Empresa extranjera"])
        if self.busca(t, self.i.get("motivos_de_servicios")):
            return h
        return [x for x in h if x not in (self.i.get("empresas_de_servicios") or [])]

    def es_guia(self, n: dict) -> bool:
        """Artículos permanentes o PDF que no son noticias."""
        m = self.medios.get(n["fuente"], {})
        if n["fuente"] in self.medios and n["url"].lower().endswith(".pdf"):
            return True
        return bool(m.get("guias") and m.get("direccion_de_noticia", "") not in n["url"]
                    and "news.google" not in n["url"] and self.busca(n["titulo"], m["guias"]))

    def seguidas(self) -> list[str]:
        """Empresas y términos que interesan aunque no den puntos."""
        return [t for k in ("empresas_aragonesas", "otras_empresas", "otros_terminos") for t in self.i.get(k) or []]

    def terminos_de_temas(self) -> list[str]:
        t = [x for k in ("temas_estrategicos", "logistica_y_automocion", "empresa_y_exterior")
             for lista in self.i[k].values() for x in lista] + self.seguidas()
        return list(dict.fromkeys(t))

    def pistas_del_texto(self, cuerpo: str) -> dict:
        """Del texto público solo se guardan las palabras clave que contiene (repetidas o al principio)."""
        terminos = self.terminos_de_temas() + self.i["referencias_aragon"]
        for ap in self.cfg["apartados"]:
            terminos += ap.get("tambien_en_texto") or []
        plano, pistas = normalizar(cuerpo), []
        for t in dict.fromkeys(str(x) for x in terminos):
            if normalizar(t) in self.ambiguas:
                continue  # las ambiguas solo cuentan en el titular o la entradilla
            if t in self.nombres:
                if self.busca(cuerpo, [t]):
                    pistas.append(t)
                continue
            may = t.upper() in self.mayus
            donde = cuerpo if may else plano
            if len(_patron(t, may).findall(donde)) >= 2 or _patron(t, may).search(donde[:500]):
                pistas.append(t)
        mw, meur = magnitudes(cuerpo)
        return {"pistas": pistas, "mw": round(mw, 2), "meur": round(meur, 2)}

    # --------------------------------------------------------- puntos
    def energia_suficiente(self, n: dict) -> bool:
        if self.busca(completo(n), self.i.get("energia_proyectos_grandes")):
            return True
        mw, meur = magnitudes(texto(n))
        return (max(mw, n.get("mw", 0)) >= self.i["energia_minimo_megavatios"]
                or max(meur, n.get("meur", 0)) >= self.i["energia_minimo_millones_de_euros"])

    def puntuar(self, n: dict) -> tuple[int, list[str]]:
        # El nombre del departamento no es una pista de que se hable de minas
        t, p = re.sub(r"(?i)energ(?:[ií]a|[eé]tica) y minas", "", texto(n)), self.i["puntos"]
        # Del texto completo no cuentan las empresas: AWS patrocina muchos actos que no son de centros de datos
        marcas = set(self.i["empresa_y_exterior"]["Empresa extranjera"])
        t = re.sub(r"(?i)gigafactor[ií]as? de (?:la )?(?:IA|inteligencia artificial)\b", "", t)
        t_todo = t + " | " + " | ".join(x for x in n.get("pistas") or [] if x not in marcas)
        hecho = self.busca(t, self.i["hechos_concretos"])
        cifra = bool(re.search(
            r"\d[\d.,]*\s*(?:millones|millon|euros|€|m€|empleos|puestos de trabajo|trabajadores|empleados)",
            normalizar(t)))
        # Un proyecto que solo sale a información pública todavía no está autorizado
        if n["fuente"] in ("BOA", "BOE") and re.search(r"a informacion (?:y participacion )?publica|tramitacion del procedimiento", normalizar(t)):
            hecho = []
        apoyo = bool(hecho or cifra or self.busca(t, self.i["referencias_aragon"]) or n["fuente"] == "BOA")

        def grupos(clave: str) -> list[str]:
            hallados = []
            for nombre, lista in self.i[clave].items():
                # El texto completo solo cuenta para los temas estratégicos: una marca citada
                # de pasada no convierte la noticia en "de empresa extranjera"
                ok = [x for x in self.busca(t_todo if clave == "temas_estrategicos" else t, lista) if normalizar(x) not in self.ambiguas or apoyo]
                if nombre == "Empresa extranjera" and not self.extranjeras(t):
                    ok = []
                if ok:
                    hallados.append(nombre)
            return hallados

        temas, empresa, sector = (grupos(k) for k in (
            "temas_estrategicos", "empresa_y_exterior", "logistica_y_automocion"))
        if "Baterías y gigafactoría" in temas and "Energía" in temas and not self.busca(t_todo, ["gigafactoría", "fábrica de baterías"]):
            temas.remove("Baterías y gigafactoría")  # es el almacenamiento de un parque, no una fábrica
        contrato = self.contrato(n)
        if contrato == "extranjera" and "Empresa extranjera" not in empresa:
            empresa.append("Empresa extranjera")
        if "Energía" in temas and not self.energia_suficiente(n):
            temas.remove("Energía")
        operacion = (self.busca(n["titulo"], self.i["operaciones_corporativas"])
                     and self.busca(t, self.i["empresas_aragonesas"]))
        # Un fondo que puja por una empresa no convierte la venta en noticia de centros de datos
        if operacion and "Centros de datos" in temas and self.busca(t_todo, self.i["temas_estrategicos"]["Centros de datos"]) == ["Blackstone"]:
            temas.remove("Centros de datos")
        total, motivos = 0, []
        if self.busca(t, self.i.get("inversion_extranjera")) and self.busca(t, self.i["referencias_aragon"]):
            total += p["inversion_extranjera_en_aragon"]
            motivos.append("inversión extranjera en Aragón")
        if n["fuente"] not in ("BOA", "BOE") and self.exito_exterior(n):
            total += p["exito_en_el_exterior"]
            motivos.append("empresa aragonesa en el exterior")
        if operacion:
            total += p["operacion_corporativa"]
            motivos.append("operación corporativa")
        if temas:
            total += p["tema_estrategico"]
            motivos += temas
        if empresa:
            total += p["empresa_o_exterior"]
            motivos += [x.lower() for x in empresa]
        if hecho:
            total += p["hecho_concreto"]
            motivos.append("hecho concreto")
        if sector:
            total += p["logistica_o_automocion"]
            motivos += [x.lower() for x in sector]
        if cifra:
            total += p["cifra"]
            motivos.append("cifra")
        if self.busca(n["titulo"], self.i["politica"]) and not hecho:
            total += p["politica_sin_hecho"]
        if self.excluida(n):
            total += p["deportes_sucesos_ocio"]
        judicial = self.busca(n["titulo"], self.i["policial_o_judicial"]) or any(
            a.get("judicial") and self.busca(t, a["palabras"]) and self.busca(t, a["y_ademas"])
            for a in (self.i.get("asuntos") or {}).values())
        if judicial:
            total += p["policial_o_judicial"]
        if self.busca(n["titulo"], self.i["actos_y_formacion"]):
            total += p["actos_y_formacion"]
        if self.descartada(n) and not self.excluida(n):
            total = min(total, 0)  # publicidad, averías y ciberataques
        if n["fuente"] == "BOE" and not self.busca(t, self.i["referencias_aragon"]):
            total = 0  # disposiciones nacionales: van a su apartado, no a Posibles Intel
        if n["fuente"] == "BOA" and "modificacion no sustancial" in normalizar(t):
            total = min(total, 0)  # trámite menor de una planta que ya funciona
        if motivos:
            motivos[0] = motivos[0][0].upper() + motivos[0][1:]
        return total, motivos

    # ------------------------------------------------ contratos y ruido
    def contrato(self, n: dict) -> str:
        """'' si no es un contrato público; si lo es, por qué interesa ('extranjera', 'exterior') o 'no'."""
        if n["fuente"] in ("BOA", "BOE") or not self.busca(n["titulo"], self.i.get("contratos_publicos")):
            return ""
        if self.busca(completo(n), self.i["empresa_y_exterior"]["Empresa extranjera"]):
            return "extranjera"
        return "exterior" if self.exito_exterior(n) else "no"

    def exito_exterior(self, n: dict) -> bool:
        """Una empresa aragonesa gana un contrato o abre una instalación fuera de España."""
        t, titulo = texto(n), n["titulo"]
        return bool(self.busca(t, self.i["empresas_aragonesas"] + (self.i.get("gentilicios_de_empresa") or []))
                    and self.busca(t, self.i.get("fuera_de_espana"))
                    and (self.busca(titulo, self.i.get("gana_contrato"))
                         or self.busca(titulo, self.i.get("abre_fuera")) and self.busca(titulo, self.i.get("abre_que"))))

    def es_ruido(self, n: dict) -> bool:
        """Judicial, huelgas, obras ordinarias y acciones solidarias, salvo que afecten a algo grande."""
        r = self.cfg.get("ruido") or {}
        if self.busca(n["titulo"], r.get("siempre")) or self.contrato(n) == "no":
            return True
        if not self.busca(n["titulo"], (r.get("salvo_gran_empresa") or []) + self.i["policial_o_judicial"]):
            return False
        return not self.busca(texto(n), self.grandes()) and not self.extranjeras(texto(n))

    # ------------------------------------------------------ apartados
    def apartado(self, n: dict) -> str | None:
        if n["fuente"] in ("BOA", "BOE"):
            return n.get("apartado")
        if self.descartada(n):
            return None
        titulo, aragon = n["titulo"], self.de_aragon(n)
        for ap in sorted(self.cfg["apartados"], key=lambda a: a.get("prioridad", 50)):
            if not aragon:  # noticia nacional: solo por los términos previstos para ello
                if (self.busca(texto(n), ap.get("terminos_nacionales"))
                        or self.busca(titulo, ap.get("terminos_nacionales_limitados"))):
                    return ap["nombre"]
                continue
            if ap.get("quitar_ruido") and self.es_ruido(n):
                continue
            if any(self.busca(titulo, c["palabras"]) and self.busca(titulo, c["con"]) for c in ap.get("combinadas") or []):
                return ap["nombre"]
            filtro = ap["titular_debe_contener"]
            # "Carreras" (la empresa) no debe chocar con un filtro como "carrera"
            sin_nombres = titulo
            for x in self.busca(titulo, list(self.nombres)):
                sin_nombres = sin_nombres.replace(x, "")
            if not filtro or self.busca(sin_nombres, ap.get("titular_no_debe_contener")):
                continue
            if self.busca(titulo, ap.get("solo_grandes_cadenas")) and not self.busca(titulo, ap.get("grandes_cadenas")):
                continue
            if self.busca(completo(n), ap.get("tambien_en_texto")):
                return ap["nombre"]
            if ap.get("exige_empresa") and (self.busca(titulo, self.seguidas()) or self.extranjeras(titulo) or self.exito_exterior(n)):
                return ap["nombre"]
            if not self.busca(titulo, filtro):
                continue
            # Segundo filtro opcional: que además se hable de empresas (titular o entradilla)
            if ap.get("exige_empresa") and not (
                    self.busca(texto(n), self.cfg.get("palabras_de_empresa"))
                    or any(self.busca(texto(n), v) for k in ("empresa_y_exterior", "logistica_y_automocion")
                           for v in self.i[k].values())):
                continue
            return ap["nombre"]
        return None

    def interesa(self, n: dict) -> bool:
        """¿Merece guardarse?"""
        if self.es_guia(n):
            return False
        return es_economia(n) or bool(self.apartado(n)) or self.puntuar(n)[0] >= 2


def es_economia(n: dict) -> bool:
    """De la sección de Economía del Heraldo, que se lee entera."""
    return bool(n.get("economia")) or "heraldo.es/noticias/economia/" in n["url"]


def texto(n: dict) -> str:
    return f'{n["titulo"]}. {n.get("entradilla", "")}'


def completo(n: dict) -> str:
    """Titular, entradilla y palabras clave halladas en el texto público."""
    return texto(n) + " | " + " | ".join(n.get("pistas") or [])


def _numero(t: str) -> float:
    t = t.strip(".,")
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(?:\.\d{3})+", t):
        t = t.replace(".", "")
    try:
        return float(t)
    except ValueError:
        return 0.0


def magnitudes(t: str) -> tuple[float, float]:
    """Mayor potencia (MW) y mayor cantidad (millones de euros) que se citan."""
    t = normalizar(t)
    mw = [_numero(a) / (1000 if u.startswith("k") else 1) for a, u in
          re.findall(r"(\d[\d.,]*)\s*(mwp|mwn|mw|megavatios?|kwp|kwn|kw|kilovatios?)(?!h|\w)", t)]
    eur = [_numero(a) for a in re.findall(r"(\d[\d.,]*)\s*(?:millones de euros|millones|m€)", t)]
    eur += [_numero(a) / 1e6 for a in re.findall(r"(\d[\d.,]*)\s*(?:euros|€)", t)]
    return max(mw, default=0.0), max(eur, default=0.0)


# ------------------------------------------------------------ agrupación
VACIAS = set("""a al ante bajo con contra de del desde donde el ella en entre es esta este esto estos
estas fue ha han hasta la las le lo los mas muy no o para pero por que se segun ser si sin sobre son su sus
tras un una uno unos unas y ya como cuando gobierno aragon aragones aragonesa zaragoza huesca teruel
millones euros nuevo nueva ano anos 2026 2027 orden anuncio resolucion diciembre noviembre""".split())


# Titulares que piden, opinan o anuncian posibilidades: no encabezan un grupo si hay uno con el hecho consumado
SIN_CONSUMAR = ["pide*", "petición", "solicit*", "exig*", "reclam*", "descart*", "consider*", "podría", "critic*",
                "defiend*", "asegura*", "celebra*", "carga", "cargan", "reaccion*", "desconcierto", "lament*",
                "argument*"]


def _tokens(t: str) -> set[str]:
    return {w[:6] for w in re.findall(r"[a-z0-9]{3,}", normalizar(t)) if w not in VACIAS}


def agrupar_asuntos(noticias: list[dict], an: Analizador) -> list[list[dict]]:
    """Une las noticias que cuentan el mismo hecho (no las que solo comparten empresa o tema)."""
    tit = [_tokens(n["titulo"]) for n in noticias]
    todo = [_tokens(texto(n)) for n in noticias]
    nombres = [set(an.busca(n["titulo"], an.terminos_de_temas())) for n in noticias]
    total = max(len(noticias), 2)
    df = Counter(t for s in todo for t in s)

    def peso(s):
        return sum(math.log(1 + total / df[t]) for t in s)

    def coseno(x: set, y: set) -> float:
        comunes = x & y
        return peso(comunes) / math.sqrt(max(peso(x) * peso(y), 1e-9)) if len(comunes) >= 2 else 0.0

    def dias(a: int, b: int) -> int:
        return abs((date.fromisoformat(noticias[a]["fecha"]) - date.fromisoformat(noticias[b]["fecha"])).days)

    lugares = [set(an.busca(texto(n), an.i.get("fuera_de_espana"))) if an.exito_exterior(n) else set() for n in noticias]

    def parecido(a: int, b: int) -> float:
        """0 a 1; a partir de 0,4 se considera el mismo hecho."""
        if lugares[a] and lugares[b] and not lugares[a] & lugares[b]:
            return 0.0  # la misma empresa gana contratos en países distintos: son dos noticias
        if dias(a, b) > 4:
            return 0.0
        v = coseno(tit[a], tit[b])
        # Misma empresa en los dos titulares, fechas seguidas y además el mismo contenido
        if nombres[a] & nombres[b] and dias(a, b) <= 2 and len(todo[a] & todo[b]) >= 5:
            v = max(v, coseno(todo[a], todo[b]) + 0.15)
        return v

    grupos: list[list[int]] = []
    fijos: dict[str, list[int]] = {}
    oficiales: dict[str, list[int]] = {}
    for k, n in enumerate(noticias):
        fijo = next((a for a, c in (an.i.get("asuntos") or {}).items()
                     if an.busca(texto(n), c["palabras"]) and an.busca(texto(n), c["y_ademas"])), None)
        if fijo:
            if fijo not in fijos:
                fijos[fijo] = []
                grupos.append(fijos[fijo])
            fijos[fijo].append(k)
            continue
        if n["fuente"] in ("BOA", "BOE"):
            # Los títulos oficiales se parecen aunque traten de cosas distintas: solo se unen
            # las resoluciones calcadas (misma decisión sobre la misma promotora)
            m = re.search(r"por (?:la|el) que (se (?:desestima|deniega|inadmite).{36})", normalizar(n["titulo"]))
            # y los actos distintos del mismo plan de interés general
            plan = re.search(r'plan de interes general de aragon\s*["“«]([^"”»]+)', normalizar(n["titulo"]))
            clave_of = f"oficial {(m or plan).group(1)}" if m or plan else f"oficial {k}"
            if clave_of not in oficiales:
                oficiales[clave_of] = []
                grupos.append(oficiales[clave_of])
            oficiales[clave_of].append(k)
            continue
        mejor, valor = None, 0.0
        for g in grupos:
            if noticias[g[0]]["fuente"] in ("BOA", "BOE") or any(g is f for f in fijos.values()):
                continue
            v = sum(parecido(k, j) for j in g) / len(g)
            if v > valor:
                mejor, valor = g, v
        if mejor is not None and valor >= 0.4:
            mejor.append(k)
        else:
            grupos.append([k])

    # Un acto oficial y la noticia que lo cuenta: el BOA cita el nombre entre comillas y el titular lo repite
    for g in [g for g in grupos if noticias[g[0]]["fuente"] in ("BOA", "BOE")]:
        for nombre in re.findall(r'["“«]([^"”»]{8,60})["”»]', noticias[g[0]]["titulo"]):
            for h in grupos:
                if h is not g and h and noticias[h[0]]["fuente"] not in ("BOA", "BOE") and dias(g[0], h[0]) <= 4 \
                        and any(normalizar(nombre) in normalizar(noticias[j]["titulo"]) for j in h):
                    g.extend(h)
                    h.clear()

    salida = []
    for g in [g for g in grupos if g]:
        def clave(k):
            n = noticias[k]
            politica = bool(an.busca(n["titulo"], an.i["politica"]))
            central = sum(parecido(k, j) for j in g if j != k)
            consumado = bool(an.busca(n["titulo"], an.i["hechos_concretos"])) and not an.busca(n["titulo"], SIN_CONSUMAR)
            puntos = an.puntuar(n)[0]
            noticia = not n["titulo"].startswith(("¿", "Así "))
            return (puntos >= an.i["minimo_para_entrar"], noticia, consumado, puntos, not politica,
                    round(central, 2), bool(n.get("entradilla")), n["fecha"])
        orden = sorted(g, key=clave, reverse=True)
        for k in orden:  # cuánto se parece cada una a la principal
            noticias[k]["_cerca"] = 1.0 if k == orden[0] else round(max(parecido(k, orden[0]), coseno(todo[k], todo[orden[0]])), 2)
        salida.append([noticias[k] for k in [orden[0]] + sorted(orden[1:], key=lambda k: noticias[k]["_cerca"], reverse=True)])
    return salida


def es_suscriptores(n: dict, an: Analizador) -> bool:
    return bool(an.medios.get(n["fuente"], {}).get("suscriptores"))


def montar(noticias: list[dict], cfg: dict, intel: dict) -> list[tuple[str, list[dict]]]:
    """Apartados del informe: cada entrada es la noticia principal, con 'otras' y el número de 'restantes'."""
    an = Analizador(intel, cfg)
    resto = cfg.get("apartado_resto_economia") or ""
    utiles = []
    for n in sin_repetir([dict(n) for n in noticias]):
        aragon = an.de_aragon(n)
        if (not aragon and not es_economia(n)) or an.es_guia(n):
            continue
        n["puntos"], n["motivos"] = an.puntuar(n) if aragon else (0, [])
        n["apartado"] = an.apartado(n)
        n["_aragon"] = aragon
        if n["apartado"] or n["puntos"] >= 2 or (resto and es_economia(n) and not an.descartada(n)):
            utiles.append(n)
    utiles.sort(key=lambda n: (n["fecha"], n["titulo"]))
    por_apartado: dict[str, list[dict]] = {INTEL: []}
    for ap in cfg["apartados"]:
        por_apartado[ap["nombre"]] = []
    if resto:
        por_apartado[resto] = []
    minimo, maximo = intel["minimo_para_entrar"], intel.get("maximo_noticias_por_grupo", 3)
    entradas = []
    for g in agrupar_asuntos(utiles, an):
        cab = g[0]
        # Entre dos que cuentan lo mismo, primero la que está en abierto
        if es_suscriptores(cab, an):
            abierta = next((n for n in g[1:] if not es_suscriptores(n, an) and n["fuente"] not in ("BOA", "BOE")
                            and n["_cerca"] >= 0.3 and n["puntos"] >= min(cab["puntos"], minimo)), None)
            cab = abierta or cab
        demas = [n for n in g if n is not cab]
        vistos, variadas, repetidas = {cab["fuente"]}, [], []
        for n in demas:  # se prefieren enlaces de medios distintos
            (repetidas if n["fuente"] in vistos else variadas).append(n)
            vistos.add(n["fuente"])
        demas = variadas + repetidas
        c = dict(cab)
        c["otras"], c["restantes"] = demas[: maximo - 1], max(0, len(demas) - (maximo - 1))
        orden = [a["nombre"] for a in sorted(cfg["apartados"], key=lambda a: a.get("prioridad", 50))]
        posibles = [n["apartado"] for n in g if n["apartado"]]
        c["apartado"] = cab["apartado"] or min(posibles, key=orden.index, default=None)
        c["_eco"] = any(es_economia(n) for n in g)
        entradas.append(c)
    candidatas = sorted((c for c in entradas if c["puntos"] >= minimo),
                        # Con los mismos puntos: primero las que cuentan un hecho y las que reúnen más pistas
                        key=lambda c: (c["puntos"], "hecho concreto" in [m.lower() for m in c["motivos"]],
                                       c["fuente"] not in ("BOA", "BOE"), len(c["motivos"]),
                                       len(c["otras"]) + c["restantes"], c["fecha"]), reverse=True)
    elegidas = candidatas[: intel["maximo_de_noticias"]]
    por_apartado[INTEL] = elegidas
    for c in entradas:
        if any(c is x for x in elegidas):
            continue
        if c["apartado"] in por_apartado:
            por_apartado[c["apartado"]].append(c)
        elif c["puntos"] >= cfg.get("puntos_apartado_por_defecto", 99) and cfg.get("apartado_por_defecto") in por_apartado:
            defecto = next(a for a in cfg["apartados"] if a["nombre"] == cfg["apartado_por_defecto"])
            if an.busca(c["titulo"], defecto.get("titular_no_debe_contener")):
                continue
            por_apartado[cfg["apartado_por_defecto"]].append(c)
        elif resto and c["_eco"] and (c["_aragon"] or not cfg.get("resto_economia_solo_aragon")):
            c["breve"] = True
            c["restantes"] += len(c["otras"])  # aquí solo se enseña un titular
            c["otras"] = []
            por_apartado[resto].append(c)
    for ap in cfg["apartados"]:  # aranceles y treguas sin relación con Aragón: con un tope
        tope = ap.get("maximo_nacionales_limitados")
        if tope is None:
            continue
        lista = por_apartado[ap["nombre"]]
        limitadas = [c for c in lista if not c["_aragon"] and not an.busca(texto(c), ap.get("terminos_nacionales"))]
        limitadas.sort(key=lambda c: (len(an.busca(completo(c), ap["terminos_nacionales_limitados"])), c["fecha"]), reverse=True)
        por_apartado[ap["nombre"]] = [c for c in lista if not any(c is x for x in limitadas[tope:])]
    for nombre, lista in por_apartado.items():
        if nombre == resto:
            lista.sort(key=lambda c: (not c["_aragon"], c["fecha"]))  # primero las de Aragón
        elif nombre != INTEL:
            lista.sort(key=lambda c: ({"BOE": 0, "BOA": 1}.get(c["fuente"], 2), c["fecha"]))
    return list(por_apartado.items())
