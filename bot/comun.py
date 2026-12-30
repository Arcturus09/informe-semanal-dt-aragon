"""Utilidades compartidas: rutas, configuración, almacén de noticias y filtros."""
from __future__ import annotations

import html
import json
import re
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

RAIZ = Path(__file__).resolve().parent.parent
CONFIG = RAIZ / "config" / "palabras_clave.yml"
DATOS = RAIZ / "data"
VISTAS = DATOS / "vistas.json"
ALMACEN = DATOS / "noticias.json"
DIAGNOSTICO = DATOS / "diagnostico.json"
WEB = RAIZ / "docs"

MADRID = ZoneInfo("Europe/Madrid")
DIAS_A_CONSERVAR = 70  # el almacén se limpia de noticias más antiguas


def hoy() -> date:
    return datetime.now(MADRID).date()


def cargar_config() -> dict:
    with open(CONFIG, encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    cfg.setdefault("apartados", [])
    cfg.setdefault("medios", [])
    cfg.setdefault("descartar_si_contiene", [])
    cfg["descartar_si_empieza_por"] = cfg.get("descartar_si_empieza_por") or []
    for ap in cfg["apartados"]:
        ap.setdefault("prensa", [])
        ap.setdefault("boletines", [])
        ap.setdefault("fuentes_boletin", [])
        ap["prensa"] = ap["prensa"] or []
        ap["titular_debe_contener"] = ap.get("titular_debe_contener") or []
        ap["boletines"] = ap["boletines"] or []
        ap["fuentes_boletin"] = [s.upper() for s in (ap["fuentes_boletin"] or [])]
    return cfg


# ---------------------------------------------------------------- texto
def normalizar(texto: str) -> str:
    """Minúsculas y sin tildes, para comparar sin que importen."""
    texto = unicodedata.normalize("NFKD", texto or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", texto).strip().lower()


def contiene_alguna(texto: str, terminos: list[str]) -> str | None:
    """Devuelve el primer término que aparece en el texto (inicio de palabra)."""
    t = normalizar(texto)
    for termino in terminos:
        patron = r"(?<![a-z0-9])" + re.escape(normalizar(termino))
        if re.search(patron, t):
            return termino
    return None


# ------------------------------------------------------------- almacén
def fecha_en_url(url: str) -> str:
    """Muchos medios ponen en la dirección el día en que se publicó la noticia."""
    m = re.search(r"/(20\d\d)/(\d\d)/(\d\d)/", url) or re.search(r"/(20\d\d)(\d\d)(\d\d)\d{6,}\.html", url)
    if not m:
        return ""
    try:
        return date(*map(int, m.groups())).isoformat()
    except ValueError:
        return ""


def con_fecha_original(n: dict) -> dict:
    """Si la noticia se publicó antes de lo que dice el buscador o el RSS, manda la fecha original."""
    if n.get("fuente") not in ("BOE", "BOA"):
        fechas = [f for f in (n.get("fecha"), n.get("publicada"), fecha_en_url(n.get("url", ""))) if f]
        n["fecha"] = min(fechas)
    return n


def cargar_almacen() -> list[dict]:
    if ALMACEN.exists():
        return [con_fecha_original(n) for n in json.loads(ALMACEN.read_text(encoding="utf-8"))]
    return []


def guardar_almacen(noticias: list[dict]) -> None:
    limite = (hoy() - timedelta(days=DIAS_A_CONSERVAR)).isoformat()
    noticias = [n for n in noticias if n.get("fecha", "") >= limite]
    noticias.sort(key=lambda n: (n.get("fecha", ""), n.get("titulo", "")), reverse=True)
    DATOS.mkdir(parents=True, exist_ok=True)
    ALMACEN.write_text(json.dumps(noticias, ensure_ascii=False, indent=1), encoding="utf-8")


def clave_titulo(titulo: str) -> str:
    return re.sub(r"[^a-z0-9]", "", normalizar(html.unescape(titulo)))[:160]


def sin_repetir(noticias: list[dict]) -> list[dict]:
    """La misma dirección con dos titulares (el medio lo cambió o Google lo da distinto) es una sola noticia."""
    salida: dict = {}
    for n in noticias:
        clave = n["url"] if n["fuente"] in ("BOE", "BOA") else n["url"].split("?")[0].rstrip("/")
        previa = salida.get(clave)
        if previa is None or n["fuente"] in ("BOE", "BOA"):
            salida[clave if previa is None else (clave, n["titulo"])] = n
            continue
        for k in ("entradilla", "pistas", "economia", "leida", "publicada"):
            if n.get(k) and not previa.get(k):
                previa[k] = n[k]
    return list(salida.values())


def fusionar(existentes: list[dict], nuevas: list[dict]) -> tuple[list[dict], int]:
    """Añade las nuevas sin repetir. La misma noticia en otro medio sí se guarda (se agrupa luego)."""
    indice = {(n["fuente"], clave_titulo(n["titulo"])): n for n in existentes}
    urls = {n["url"] for n in existentes}
    anadidas = 0
    for n in nuevas:
        clave = (n["fuente"], clave_titulo(n["titulo"]))
        previa = indice.get(clave)
        if previa is not None:
            if not previa.get("entradilla") and n.get("entradilla"):
                previa["entradilla"] = n["entradilla"]
            if n.get("economia"):
                previa["economia"] = True
            if "news.google" in previa["url"] and "news.google" not in n["url"]:
                previa["url"] = n["url"]
            if n["fuente"] in ("BOE", "BOA"):
                previa.update(titulo=n["titulo"], url=n["url"], apartado=n["apartado"])
            continue
        if n["url"] in urls and n["fuente"] not in ("BOE", "BOA"):
            continue
        existentes.append(n)
        indice[clave] = n
        urls.add(n["url"])
        anadidas += 1
    return existentes, anadidas
