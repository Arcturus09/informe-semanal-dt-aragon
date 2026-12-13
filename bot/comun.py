"""Utilidades compartidas: rutas, configuración, almacén de noticias y filtros."""
from __future__ import annotations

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
def cargar_almacen() -> list[dict]:
    if ALMACEN.exists():
        return json.loads(ALMACEN.read_text(encoding="utf-8"))
    return []


def guardar_almacen(noticias: list[dict]) -> None:
    limite = (hoy() - timedelta(days=DIAS_A_CONSERVAR)).isoformat()
    noticias = [n for n in noticias if n.get("fecha", "") >= limite]
    noticias.sort(key=lambda n: (n.get("fecha", ""), n.get("titulo", "")), reverse=True)
    DATOS.mkdir(parents=True, exist_ok=True)
    ALMACEN.write_text(json.dumps(noticias, ensure_ascii=False, indent=1), encoding="utf-8")


def clave_titulo(titulo: str) -> str:
    return re.sub(r"[^a-z0-9]", "", normalizar(titulo))[:90]


def fusionar(existentes: list[dict], nuevas: list[dict]) -> tuple[list[dict], int]:
    vistos_url = {n["url"] for n in existentes}
    vistos_tit = {clave_titulo(n["titulo"]) for n in existentes}
    añadidas = 0
    for n in nuevas:
        kt = clave_titulo(n["titulo"])
        if n["url"] in vistos_url or kt in vistos_tit:
            continue
        existentes.append(n)
        vistos_url.add(n["url"])
        vistos_tit.add(kt)
        añadidas += 1
    return existentes, añadidas
