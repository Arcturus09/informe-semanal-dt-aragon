"""Palabras, puntos de «Posibles Intel», reparto por apartados y agrupación de noticias."""
from __future__ import annotations

import math
import re
from collections import Counter
from functools import lru_cache

import yaml

from bot.comun import RAIZ, normalizar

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
        self.medios = {m["nombre"]: m for m in cfg["medios"]}

    def busca(self, texto: str, terminos: list[str]) -> list[str]:
        """Términos que aparecen como palabra completa (singular o plural)."""
        plano = normalizar(texto)
        salida = []
        for t in terminos or []:
            t = str(t)
            may = t.upper() in self.mayus
            if _patron(t, may).search(texto if may else plano):
                salida.append(t)
        return salida

    # ------------------------------------------------------- relación
    def de_aragon(self, n: dict) -> bool:
        if n["fuente"] in ("BOA", "BOE"):
            return True  # los boletines se filtran al recogerlos
        if self.medios.get(n["fuente"], {}).get("es_aragones"):
            return True
        return "/noticias/aragon/" in n["url"] or bool(
            self.busca(texto(n), self.i["referencias_aragon"]))

    def excluida(self, n: dict) -> bool:
        return bool(self.busca(n["titulo"], self.i["deportes_sucesos_ocio"]))

    # --------------------------------------------------------- puntos
    def puntuar(self, n: dict) -> tuple[int, list[str]]:
        # El nombre del departamento no es una pista de que se hable de minas
        t, p = re.sub(r"(?i)energ(?:[ií]a|[eé]tica) y minas", "", texto(n)), self.i["puntos"]
        hecho = self.busca(t, self.i["hechos_concretos"])
        cifra = bool(re.search(
            r"\d[\d.,]*\s*(?:millones|millon|euros|€|m€|empleos|puestos de trabajo|trabajadores)",
            normalizar(t)))
        apoyo = bool(hecho or cifra or self.busca(t, self.i["referencias_aragon"]) or n["fuente"] == "BOA")

        def grupos(clave: str) -> list[str]:
            hallados = []
            for nombre, lista in self.i[clave].items():
                ok = [x for x in self.busca(t, lista) if normalizar(x) not in self.ambiguas or apoyo]
                if ok:
                    hallados.append(nombre)
            return hallados

        temas, empresa, sector = (grupos(k) for k in (
            "temas_estrategicos", "empresa_y_exterior", "logistica_y_automocion"))
        total, motivos = 0, []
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
        if motivos:
            motivos[0] = motivos[0][0].upper() + motivos[0][1:]
        return total, motivos

    # ------------------------------------------------------ apartados
    def apartado(self, n: dict) -> str | None:
        if n["fuente"] in ("BOA", "BOE"):
            return n.get("apartado")
        if self.excluida(n):
            return None
        for ap in sorted(self.cfg["apartados"], key=lambda a: a.get("prioridad", 50)):
            filtro = ap["titular_debe_contener"]
            if not filtro or self.busca(n["titulo"], ap.get("titular_no_debe_contener")):
                continue
            if not self.busca(n["titulo"], filtro):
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
        """¿Merece guardarse (y buscar su entradilla)?"""
        return bool(self.apartado(n)) or self.puntuar(n)[0] >= 2


def texto(n: dict) -> str:
    return f'{n["titulo"]}. {n.get("entradilla", "")}'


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
    """Une las noticias del mismo asunto. Devuelve listas de noticias."""
    toks = [_tokens(n["titulo"]) for n in noticias]
    df = Counter(t for s in toks for t in s)
    total = max(len(noticias), 2)

    def peso(s):
        return sum(math.log(1 + total / df[t]) for t in s)

    def parecido(a: int, b: int) -> float:
        comunes = toks[a] & toks[b]
        if len(comunes) < 2:
            return 0.0
        return peso(comunes) / math.sqrt(max(peso(toks[a]) * peso(toks[b]), 1e-9))

    grupos: list[list[int]] = []
    fijos: dict[str, list[int]] = {}
    oficiales: dict[str, list[int]] = {}
    for k, n in enumerate(noticias):
        fijo = next((a for a, pal in (an.i.get("asuntos") or {}).items() if an.busca(texto(n), pal)), None)
        if fijo:
            if fijo not in fijos:
                fijos[fijo] = []
                grupos.append(fijos[fijo])
            fijos[fijo].append(k)
            continue
        if n["fuente"] in ("BOA", "BOE"):
            # Los títulos oficiales se parecen aunque traten de cosas distintas: solo se unen
            # las resoluciones calcadas (misma decisión sobre la misma promotora)
            m = re.search(r"por (?:la|el) que (se (?:desestima|deniega|inadmite).{36})",
                          normalizar(n["titulo"]))
            clave_of = f"oficial {m.group(1)}" if m else f"oficial {k}"
            if clave_of not in oficiales:
                oficiales[clave_of] = []
                grupos.append(oficiales[clave_of])
            oficiales[clave_of].append(k)
            continue
        mejor, valor = None, 0.0
        for g in grupos:
            if noticias[g[0]]["fuente"] in ("BOA", "BOE") and not any(g is f for f in fijos.values()):
                continue
            if any(g is f for f in fijos.values()):
                v = max(parecido(k, j) for j in g)
                v = v if v >= 0.55 else 0
            else:
                v = sum(parecido(k, j) for j in g) / len(g)
            if v > valor:
                mejor, valor = g, v
        if mejor is not None and valor >= 0.38:
            mejor.append(k)
        else:
            grupos.append([k])

    salida = []
    for g in grupos:
        def clave(k):
            n = noticias[k]
            politica = bool(an.busca(n["titulo"], an.i["politica"]))
            central = sum(parecido(k, j) for j in g if j != k)
            consumado = bool(an.busca(n["titulo"], an.i["hechos_concretos"])) and not an.busca(n["titulo"], SIN_CONSUMAR)
            puntos = an.puntuar(n)[0]
            noticia = not n["titulo"].startswith(("¿", "Así "))
            return (puntos >= an.i["minimo_para_entrar"], noticia, consumado, puntos, not politica, round(central, 2), bool(n.get("entradilla")), n["fecha"])
        orden = sorted(g, key=clave, reverse=True)
        cabeza = orden[0]
        lista = [noticias[k] for k in orden]
        for k, n in zip(orden, lista):
            n["_misma"] = k != cabeza and n["fuente"] != noticias[cabeza]["fuente"] and parecido(k, cabeza) >= 0.5
        salida.append(lista)
    return salida


def es_suscriptores(n: dict, an: Analizador) -> bool:
    return bool(an.medios.get(n["fuente"], {}).get("suscriptores"))


def montar(noticias: list[dict], cfg: dict, intel: dict) -> list[tuple[str, list[dict]]]:
    """Apartados del informe: cada entrada es la noticia principal con 'tambien' y 'mas'."""
    an = Analizador(intel, cfg)
    utiles = []
    for n in noticias:
        n = dict(n)
        if not an.de_aragon(n):
            continue
        n["puntos"], n["motivos"] = an.puntuar(n)
        n["apartado"] = an.apartado(n)
        if n["apartado"] or n["puntos"] >= 2:
            utiles.append(n)
    utiles.sort(key=lambda n: (n["fecha"], n["titulo"]))
    por_apartado: dict[str, list[dict]] = {INTEL: []}
    for ap in cfg["apartados"]:
        por_apartado[ap["nombre"]] = []
    minimo = intel["minimo_para_entrar"]
    entradas = []
    for g in agrupar_asuntos(utiles, an):
        cab = dict(g[0])
        cab["tambien"] = [n for n in g[1:] if n["_misma"]]
        cab["mas"] = [n for n in g[1:] if not n["_misma"]]
        # Primero el enlace abierto; el de suscriptores, después
        if es_suscriptores(cab, an):
            abierta = next((n for n in cab["tambien"] if not es_suscriptores(n, an)), None)
            if abierta:
                original = {k: v for k, v in cab.items() if k not in ("tambien", "mas")}
                nueva = dict(abierta)
                nueva.update(puntos=cab["puntos"], motivos=cab["motivos"], apartado=cab["apartado"] or abierta["apartado"],
                             entradilla=abierta.get("entradilla") or cab.get("entradilla", ""),
                             tambien=[original] + [n for n in cab["tambien"] if n is not abierta], mas=cab["mas"])
                cab = nueva
        cab["apartado"] = cab["apartado"] or next((n["apartado"] for n in g if n["apartado"]), None)
        entradas.append(cab)
    candidatas = sorted((c for c in entradas if c["puntos"] >= minimo),
                        # Con los mismos puntos: primero las que cuentan un hecho y las que reúnen más pistas
                        key=lambda c: (c["puntos"], "hecho concreto" in [m.lower() for m in c["motivos"]],
                                       c["fuente"] not in ("BOA", "BOE"), len(c["motivos"]), len(c["tambien"]) + len(c["mas"]), c["fecha"]), reverse=True)
    elegidas = candidatas[: intel["maximo_de_noticias"]]
    por_apartado[INTEL] = elegidas
    for c in entradas:
        if not any(c is x for x in elegidas) and c["apartado"] in por_apartado:
            por_apartado[c["apartado"]].append(c)
    for nombre, lista in por_apartado.items():
        if nombre != INTEL:
            lista.sort(key=lambda c: ({"BOE": 0, "BOA": 1}.get(c["fuente"], 2), c["fecha"]))
    return list(por_apartado.items())
