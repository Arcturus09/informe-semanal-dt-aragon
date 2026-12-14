"""Informe semanal: monta la página web de la semana y (opcionalmente) la envía por correo.

Uso:  python -m bot.informe [--borrador] [--enviar]
  --borrador  genera solo una vista previa (docs/borrador.html), sin archivar.
  --enviar    envía el informe por correo (respetando el SEGURO, ver abajo).
"""
from __future__ import annotations

import argparse
import html
import os
import re
import smtplib
import sys
from datetime import date, timedelta
from email.message import EmailMessage
from email.utils import formataddr

from bot.comun import WEB, cargar_almacen, cargar_config, hoy

URL_WEB = "https://arcturus09.github.io/informe-semanal-dt-aragon/"
REMITENTE_NOMBRE = "Informe semanal · DT Comercio Aragón"
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]
ORDEN_FUENTES = {"BOE": 0, "BOA": 1, "Heraldo de Aragón": 2, "Agencia EFE": 3}

# =====================================================================
#  SEGURO DEL BUZÓN OFICIAL
#  Mientras la variable de GitHub ENVIO_OFICIAL no valga exactamente
#  "ACTIVADO", el bot SOLO envía a la dirección de pruebas
#  (secreto CORREO_PRUEBAS) y bloquea cualquier dirección oficial,
#  aunque alguien la haya puesto en DESTINATARIOS.
# =====================================================================
DOMINIOS_OFICIALES = ("mineco.es", "comercio.gob.es", ".gob.es", "icex.es")


def es_oficial(direccion: str) -> bool:
    d = direccion.strip().lower()
    return any(d.endswith(dom) or d.endswith("@" + dom.lstrip(".")) for dom in DOMINIOS_OFICIALES)


def destinatarios_permitidos() -> list[str]:
    activado = os.environ.get("ENVIO_OFICIAL", "").strip() == "ACTIVADO"
    pruebas = [d.strip() for d in os.environ.get("CORREO_PRUEBAS", "").split(",") if d.strip()]
    if not activado:
        lista = [d for d in pruebas if not es_oficial(d)]
        print(f"SEGURO ACTIVO: solo se envía a la dirección de pruebas ({len(lista)} dirección/es).")
        return lista
    lista = [d.strip() for d in os.environ.get("DESTINATARIOS", "").split(",") if d.strip()]
    print(f"Envío oficial ACTIVADO: {len(lista)} destinatario/s.")
    return lista


# ------------------------------------------------------------- fechas
def fecha_larga(d: date) -> str:
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


def periodo(borrador: bool) -> tuple[date, date, date]:
    """(inicio, fin, fecha_del_informe). El informe del lunes cubre lunes-domingo anteriores."""
    h = hoy()
    if borrador:
        return h - timedelta(days=6), h, h
    lunes = h - timedelta(days=h.weekday())  # el lunes de esta semana (hoy si es lunes)
    return lunes - timedelta(days=7), lunes - timedelta(days=1), lunes


def seleccionar(inicio: date, fin: date) -> list[dict]:
    i, f = inicio.isoformat(), fin.isoformat()
    return [n for n in cargar_almacen() if i <= n.get("fecha", "") <= f]


def agrupar(noticias: list[dict], cfg: dict) -> list[tuple[str, list[dict]]]:
    grupos = []
    for ap in cfg["apartados"]:
        items = [n for n in noticias if n.get("apartado") == ap["nombre"]]
        items.sort(key=lambda n: (ORDEN_FUENTES.get(n["fuente"], 9), n["fecha"]), reverse=False)
        grupos.append((ap["nombre"], items))
    return grupos


def ancla(nombre: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", nombre.lower()).strip("-")


# ----------------------------------------------------------- web
CSS = """
:root{--bg:#f6f5f2;--card:#fff;--txt:#1d1d1f;--sub:#6b6b70;--line:#e4e2dc;--acc:#a3122a;
--boe:#1f5aa6;--boa:#b8860b;--her:#2e7d4f;--efe:#c2410c}
@media (prefers-color-scheme:dark){:root{--bg:#141416;--card:#1f1f23;--txt:#ececef;--sub:#a0a0a8;
--line:#2f2f35;--acc:#ff6b81;--boe:#7fb0ff;--boa:#f0c75e;--her:#6fd39a;--efe:#ff9a5c}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--txt);
font:16px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
.wrap{max-width:860px;margin:0 auto;padding:28px 18px 60px}
header{border-bottom:3px solid var(--acc);padding-bottom:14px;margin-bottom:22px}
.kicker{color:var(--acc);font-weight:700;letter-spacing:.06em;text-transform:uppercase;font-size:12px}
h1{margin:4px 0 6px;font-size:28px;line-height:1.2}.sub{color:var(--sub);margin:0}
nav{display:flex;flex-wrap:wrap;gap:8px;margin:18px 0 6px}
nav a{font-size:13px;padding:5px 10px;border:1px solid var(--line);border-radius:999px;
color:var(--txt);text-decoration:none;background:var(--card)}
nav a span{color:var(--sub);margin-left:4px}
section{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:18px 20px;margin:16px 0}
h2{font-size:19px;margin:0 0 10px}ul{list-style:none;margin:0;padding:0}
li{padding:10px 0;border-top:1px solid var(--line)}li:first-child{border-top:0}
li a{color:var(--txt);text-decoration:none;font-weight:600}li a:hover{text-decoration:underline}
.meta{font-size:13px;color:var(--sub);margin-top:3px}
.tag{display:inline-block;font-size:11px;font-weight:700;padding:1px 7px;border-radius:5px;
margin-right:6px;border:1px solid currentColor}
.t-BOE{color:var(--boe)}.t-BOA{color:var(--boa)}.t-Heraldo{color:var(--her)}.t-EFE{color:var(--efe)}
.vacio{color:var(--sub);font-style:italic;margin:0}
.aviso{background:color-mix(in srgb,var(--acc) 10%,var(--card));border:1px solid var(--acc);
border-radius:12px;padding:10px 14px;font-size:14px}
footer{color:var(--sub);font-size:13px;margin-top:30px}footer a{color:var(--sub)}
table{width:100%;border-collapse:collapse}td{padding:10px 4px;border-top:1px solid var(--line)}
td a{color:var(--txt);font-weight:600}
"""


def clase_fuente(f: str) -> str:
    return {"Heraldo de Aragón": "Heraldo", "Agencia EFE": "EFE"}.get(f, f)


def pagina(titulo: str, cuerpo: str) -> str:
    return (f'<!DOCTYPE html>\n<html lang="es">\n<head>\n<meta charset="UTF-8">\n'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">\n'
            f'<meta name="robots" content="noindex">\n<title>{html.escape(titulo)}</title>\n'
            f'<style>{CSS}</style>\n</head>\n<body><div class="wrap">\n{cuerpo}\n</div></body>\n</html>\n')


def html_informe(grupos, inicio, fin, fecha_inf, borrador: bool) -> str:
    total = sum(len(g[1]) for g in grupos)
    e = html.escape
    partes = ['<header><div class="kicker">Dirección Territorial de Comercio e ICEX · Aragón</div>',
              f'<h1>Informe semanal de noticias{" (vista previa)" if borrador else ""}</h1>',
              f'<p class="sub">Del {fecha_larga(inicio)} al {fecha_larga(fin)} · {total} referencias '
              '· BOE, BOA, Heraldo de Aragón y Agencia EFE</p></header>']
    if borrador:
        partes.append('<p class="aviso">Vista previa generada automáticamente para revisar los filtros. '
                      'No es el informe oficial de la semana.</p>')
    partes.append("<nav>" + "".join(
        f'<a href="#{ancla(n)}">{e(n)}<span>{len(items)}</span></a>' for n, items in grupos) + "</nav>")
    for nombre, items in grupos:
        partes.append(f'<section id="{ancla(nombre)}"><h2>{e(nombre)}</h2>')
        if not items:
            partes.append('<p class="vacio">Sin novedades esta semana.</p></section>')
            continue
        partes.append("<ul>")
        for n in items:
            d = date.fromisoformat(n["fecha"])
            det = f' · {e(n["detalle"])}' if n.get("detalle") else ""
            partes.append(
                f'<li><a href="{e(n["url"])}" target="_blank" rel="noopener">{e(n["titulo"])}</a>'
                f'<div class="meta"><span class="tag t-{clase_fuente(n["fuente"])}">{e(n["fuente"])}</span>'
                f'{d.day}/{d.month}/{d.year}{det}</div></li>')
        partes.append("</ul></section>")
    partes.append(f'<footer>Generado automáticamente el {fecha_larga(fecha_inf)}. '
                  f'<a href="index.html">Archivo de informes</a>. Las noticias de prensa se localizan '
                  'mediante búsquedas por palabras clave; conviene revisarlas antes de difundir.</footer>')
    return pagina(f"Informe semanal {fecha_inf:%d-%m-%Y}", "\n".join(partes))


def html_indice() -> str:
    archivos = sorted((WEB / "informes").glob("*.html"), reverse=True)
    filas = []
    for a in archivos:
        try:
            d = date.fromisoformat(a.stem)
        except ValueError:
            continue
        filas.append(f'<tr><td><a href="informes/{a.name}">Informe del lunes {fecha_larga(d)}</a></td></tr>')
    cuerpo = ('<header><div class="kicker">Dirección Territorial de Comercio e ICEX · Aragón</div>'
              '<h1>Informes semanales de noticias</h1><p class="sub">Un informe cada lunes con lo publicado '
              'la semana anterior en BOE, BOA, Heraldo de Aragón y Agencia EFE.</p></header>')
    if (WEB / "borrador.html").exists():
        cuerpo += '<p><a href="borrador.html">Ver la última vista previa (últimos 7 días)</a></p>'
    cuerpo += "<section><h2>Archivo</h2>" + (
        "<table>" + "".join(filas) + "</table>" if filas else
        '<p class="vacio">Todavía no hay informes. El primero se publicará el próximo lunes.</p>') + "</section>"
    return pagina("Informes semanales · DT Comercio Aragón", cuerpo)


# ----------------------------------------------------------- correo
def html_correo(grupos, inicio, fin, url_informe: str) -> str:
    e = html.escape
    total = sum(len(g[1]) for g in grupos)
    p = ['<div style="font-family:Segoe UI,Arial,sans-serif;font-size:14px;color:#1d1d1f;max-width:760px">',
         '<p style="color:#a3122a;font-weight:bold;font-size:12px;letter-spacing:1px;margin:0">'
         'DIRECCIÓN TERRITORIAL DE COMERCIO E ICEX · ARAGÓN</p>',
         '<h1 style="font-size:22px;margin:4px 0">Informe semanal de noticias</h1>',
         f'<p style="color:#555;margin:0 0 14px">Del {fecha_larga(inicio)} al {fecha_larga(fin)} · '
         f'{total} referencias · <a href="{e(url_informe)}">Ver en la web</a></p>']
    for nombre, items in grupos:
        p.append(f'<h2 style="font-size:16px;border-bottom:2px solid #a3122a;padding-bottom:3px;'
                 f'margin:20px 0 6px">{e(nombre)} ({len(items)})</h2>')
        if not items:
            p.append('<p style="color:#777;font-style:italic;margin:4px 0">Sin novedades esta semana.</p>')
            continue
        p.append('<ul style="margin:0;padding-left:18px">')
        for n in items:
            d = date.fromisoformat(n["fecha"])
            p.append(f'<li style="margin:5px 0"><a href="{e(n["url"])}" style="color:#1d1d1f">'
                     f'{e(n["titulo"])}</a> <span style="color:#777;font-size:12px">'
                     f'[{e(n["fuente"])}, {d.day}/{d.month}]</span></li>')
        p.append("</ul>")
    p.append('<p style="color:#888;font-size:12px;margin-top:24px">Informe generado automáticamente. '
             'Las noticias de prensa se localizan por palabras clave; conviene revisarlas antes de difundir.</p></div>')
    return "".join(p)


def enviar(asunto: str, cuerpo_html: str) -> None:
    usuario = os.environ.get("GMAIL_USUARIO", "").strip()
    clave = os.environ.get("GMAIL_CONTRASENA_APP", "").replace(" ", "").strip()
    if not usuario or not clave:
        print("Correo no configurado todavía (faltan GMAIL_USUARIO / GMAIL_CONTRASENA_APP). No se envía.")
        return
    para = destinatarios_permitidos()
    if not para:
        print("No hay destinatarios permitidos. No se envía nada.")
        return
    msg = EmailMessage()
    msg["Subject"] = asunto
    msg["From"] = formataddr((REMITENTE_NOMBRE, usuario))
    msg["To"] = ", ".join(para)
    msg.set_content("Este correo necesita un lector compatible con HTML. Versión web: " + URL_WEB)
    msg.add_alternative(cuerpo_html, subtype="html")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as s:
        s.login(usuario, clave)
        s.send_message(msg)
    print(f"Correo enviado a {len(para)} destinatario/s.")


# ------------------------------------------------------------- main
def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--borrador", action="store_true")
    a.add_argument("--enviar", action="store_true")
    a.add_argument("--forzar", action="store_true", help="rehacer y reenviar aunque ya exista")
    args = a.parse_args()
    cfg = cargar_config()
    inicio, fin, fecha_inf = periodo(args.borrador)
    grupos = agrupar(seleccionar(inicio, fin), cfg)
    (WEB / "informes").mkdir(parents=True, exist_ok=True)
    (WEB / ".nojekyll").write_text("")
    if args.borrador:
        destino, url = WEB / "borrador.html", URL_WEB + "borrador.html"
    else:
        destino = WEB / "informes" / f"{fecha_inf.isoformat()}.html"
        url = URL_WEB + f"informes/{fecha_inf.isoformat()}.html"
        if destino.exists() and not args.forzar:
            # Ejecución de respaldo: el informe de esta semana ya se hizo y se envió.
            print(f"El informe {destino.name} ya existe; no se repite ni se reenvía.")
            return 0
    destino.write_text(html_informe(grupos, inicio, fin, fecha_inf, args.borrador), encoding="utf-8")
    (WEB / "index.html").write_text(html_indice(), encoding="utf-8")
    print(f"Informe escrito en {destino.relative_to(WEB.parent)} "
          f"({sum(len(g[1]) for g in grupos)} referencias).")
    if args.enviar:
        asunto = f"Informe semanal de noticias · {fecha_larga(inicio)} – {fecha_larga(fin)}"
        if args.borrador:
            asunto = "[PRUEBA] " + asunto
        enviar(asunto, html_correo(grupos, inicio, fin, url))
    return 0


if __name__ == "__main__":
    sys.exit(main())
