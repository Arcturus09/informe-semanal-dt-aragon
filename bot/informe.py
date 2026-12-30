"""Informe semanal: monta la página web de la semana y (opcionalmente) la envía por correo.

Uso:  python -m bot.informe [--borrador] [--enviar]
  --borrador  genera solo una vista previa (docs/borrador.html), sin archivar.
  --enviar    envía el informe por correo (respetando el SEGURO, ver abajo).
"""
from __future__ import annotations

import argparse
import html
import json
import os
import re
import smtplib
import sys
from datetime import date, timedelta
from email.message import EmailMessage
from email.utils import formataddr

from bot.analisis import INTEL, cargar_intel, montar
from bot.comun import DIAGNOSTICO, WEB, cargar_almacen, cargar_config, hoy

URL_WEB = "https://arcturus09.github.io/informe-semanal-dt-aragon/"
REMITENTE_NOMBRE = "Informe semanal · DT Comercio Aragón"
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
         "septiembre", "octubre", "noviembre", "diciembre"]

# =====================================================================
#  SEGURO DEL BUZÓN OFICIAL
#  Mientras la variable de GitHub ENVIO_OFICIAL no valga exactamente
#  "ACTIVADO", el bot SOLO envía a la dirección de pruebas
#  (secreto CORREO_PRUEBAS) y bloquea cualquier dirección oficial,
#  aunque alguien la haya puesto en DESTINATARIOS.
#
#  Paso intermedio: con el valor "DIRECCION" se añade UNA sola dirección
#  de la oficina (secreto CORREO_DIRECCION). El buzón general sigue bloqueado.
# =====================================================================
BUZON_OFICIAL = "zaragoza@comercio.mineco.es"
DOMINIOS_OFICIALES = ("mineco.es", "comercio.gob.es", ".gob.es", "icex.es")


def es_oficial(direccion: str) -> bool:
    d = direccion.strip().lower()
    return any(d.endswith(dom) or d.endswith("@" + dom.lstrip(".")) for dom in DOMINIOS_OFICIALES)


def destinatarios_permitidos() -> list[str]:
    fase = os.environ.get("ENVIO_OFICIAL", "").strip()
    activado = fase == "ACTIVADO"
    pruebas = [d.strip() for d in os.environ.get("CORREO_PRUEBAS", "").split(",") if d.strip()]
    if not activado:
        lista = [d for d in pruebas if not es_oficial(d)]
        if fase == "DIRECCION":
            d = os.environ.get("CORREO_DIRECCION", "").strip()
            oficiales = {x.strip().lower() for x in os.environ.get("DESTINATARIOS", "").split(",")} | {BUZON_OFICIAL}
            valida = re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+", d) and d.lower() not in oficiales
            if valida and d.lower() not in {x.lower() for x in lista}:
                lista.append(d)
            print("BUZÓN OFICIAL BLOQUEADO: se envía a pruebas y a la dirección personal de la oficina." if valida else
                  "AVISO: CORREO_DIRECCION falta, no es una única dirección válida o es el buzón oficial. Solo pruebas.")
            return lista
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


def avisos_fuentes() -> list[str]:
    """Fuentes que han fallado en la última recogida."""
    if not DIAGNOSTICO.exists():
        return []
    fuentes = json.loads(DIAGNOSTICO.read_text(encoding="utf-8")).get("fuentes", {})
    avisos = []
    for nombre, f in fuentes.items():
        if f.get("estado") == "caida":
            avisos.append(f"{nombre}: no ha respondido. Puede faltar información de esta fuente.")
        elif f.get("estado") == "parcial":
            avisos.append(f"{nombre}: han fallado {len(f['errores'])} de {f['peticiones']} consultas. "
                          "Puede faltar alguna noticia.")
    return avisos


def nombres_medios(cfg: dict) -> str:
    n = ["BOE", "BOA"] + [m["nombre"] for m in cfg["medios"]]
    return ", ".join(n[:-1]) + " y " + n[-1]


def marca(n: dict, cfg: dict) -> str:
    if "heraldo.es/branded/" in n["url"]:
        return " (contenido patrocinado)"
    return " (suscriptores)" if any(m["nombre"] == n["fuente"] and m.get("suscriptores") for m in cfg["medios"]) else ""


def vacio(nombre: str, grupos) -> str:
    if nombre == INTEL:
        return "Sin candidatos esta semana."
    intel = next((items for n, items in grupos if n == INTEL), [])
    return f"Ver «{INTEL}»." if any(c.get("apartado") == nombre for c in intel) else "Sin novedades esta semana."


def nota_intel(nombre: str, items, grupos, cfg: dict) -> str:
    """Aviso en apartados con noticias cuando alguna suya ha subido a Posibles Intel."""
    avisar = any(a["nombre"] == nombre and a.get("avisar_si_esta_en_intel") for a in cfg["apartados"])
    intel = next((i for n, i in grupos if n == INTEL), [])
    return f"Ver también «{INTEL}»." if avisar and items and any(c.get("apartado") == nombre for c in intel) else ""


def restantes(c: dict) -> str:
    n = c.get("restantes", 0)
    return f"y {n} más sobre este tema" if n else ""


def contar(grupos) -> int:
    return sum(1 + len(c["otras"]) + c["restantes"] for _, items in grupos for c in items)


def ancla(nombre: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", nombre.lower()).strip("-")


# ----------------------------------------------------------- web
CSS = """
:root{--bg:#f6f5f2;--card:#fff;--txt:#1d1d1f;--sub:#6b6b70;--line:#e4e2dc;--acc:#a3122a;
--boe:#1f5aa6;--boa:#8a6508;--her:#2e7d4f;--efe:#b53c0b}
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
.tag{color:var(--sub)}.t-BOE{color:var(--boe)}.t-BOA{color:var(--boa)}.t-Heraldo{color:var(--her)}.t-EFE{color:var(--efe)}
.intro{margin:4px 0 0}.url{font-size:12.5px;color:var(--sub);word-break:break-all;margin-top:3px}
li a.dir,.url a{font-weight:400;color:var(--sub)}.motivo{color:var(--acc);font-weight:600;font-size:13px;margin-top:3px}
.otras{font-size:14px;margin:6px 0 0;padding-left:12px;border-left:2px solid var(--line)}.otras p{margin:4px 0}
.otras a{font-weight:500}section.intel{border:2px solid var(--acc)}
li.breve{padding:7px 0}li.breve>a{font-weight:500}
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


def html_noticia(c: dict, cfg: dict, intel: bool) -> str:
    e = html.escape
    d = date.fromisoformat(c["fecha"])
    det = f' · {e(c["detalle"])}' if c.get("detalle") else ""
    p = [f'<li><a href="{e(c["url"])}" target="_blank" rel="noopener">{e(c["titulo"])}</a>']
    if intel:
        p.append(f'<div class="motivo">{e(" · ".join(c["motivos"]))} ({c["puntos"]} puntos)</div>')
    if c.get("entradilla"):
        p.append(f'<p class="intro">{e(c["entradilla"])}</p>')
    p.append(f'<div class="meta"><span class="tag t-{clase_fuente(c["fuente"])}">{e(c["fuente"])}</span>'
             f'{marca(c, cfg).strip()} {d.day}/{d.month}/{d.year}{det}</div>')
    p.append(f'<div class="url"><a href="{e(c["url"])}">{e(c["url"])}</a></div>')

    def enlaces(lista):
        return "".join(f'<p><a href="{e(n["url"])}">{e(n["titulo"])}</a> · {e(n["fuente"])}{marca(n, cfg)}'
                       f'<br><span class="url">{e(n["url"])}</span></p>' for n in lista)
    if c["otras"] or c["restantes"]:
        fin = f'<p class="meta">{restantes(c)}</p>' if c["restantes"] else ""
        p.append(f'<div class="otras"><p class="meta">También sobre este tema:</p>{enlaces(c["otras"])}{fin}</div>')
    return "".join(p) + "</li>"


def html_breve(c: dict, cfg: dict) -> str:
    e = html.escape
    return (f'<li class="breve"><a href="{e(c["url"])}" target="_blank" rel="noopener">{e(c["titulo"])}</a>'
            f'<span class="meta">{marca(c, cfg)} {restantes(c)}</span>'
            f'<div class="url"><a href="{e(c["url"])}">{e(c["url"])}</a></div></li>')


def html_informe(grupos, inicio, fin, fecha_inf, borrador: bool, cfg: dict) -> str:
    e = html.escape
    partes = ['<header><div class="kicker">Dirección Territorial de Comercio e ICEX · Aragón</div>',
              f'<h1>Informe semanal de noticias{" (vista previa)" if borrador else ""}</h1>',
              f'<p class="sub">Del {fecha_larga(inicio)} al {fecha_larga(fin)} · {contar(grupos)} noticias '
              f'· {e(nombres_medios(cfg))}</p></header>']
    if borrador:
        partes.append('<p class="aviso">Vista previa generada automáticamente para revisar los filtros. '
                      'No es el informe oficial de la semana.</p>')
    partes.append("<nav>" + "".join(
        f'<a href="#{ancla(n)}">{e(n)}<span>{len(items)}</span></a>' for n, items in grupos) + "</nav>")
    for nombre, items in grupos:
        partes.append(f'<section id="{ancla(nombre)}"{" class=intel" if nombre == INTEL else ""}><h2>{e(nombre)}</h2>')
        nota = nota_intel(nombre, items, grupos, cfg)
        if nota:
            partes.append(f'<p class="vacio">{nota}</p>')
        if items:
            partes.append("<ul>" + "".join(html_breve(c, cfg) if c.get("breve") else html_noticia(c, cfg, nombre == INTEL) for c in items) + "</ul></section>")
        else:
            partes.append(f'<p class="vacio">{vacio(nombre, grupos)}</p></section>')
    avisos = avisos_fuentes()
    if avisos:
        partes.append('<section id="avisos"><h2>Avisos sobre las fuentes</h2><ul>'
                      + "".join(f"<li>{e(a)}</li>" for a in avisos) + "</ul></section>")
    partes.append(f'<footer>Generado automáticamente el {fecha_larga(fecha_inf)}. '
                  f'<a href="{URL_WEB}">Archivo de informes</a>. Las noticias se seleccionan por palabras clave; '
                  'conviene revisarlas antes de difundir.</footer>')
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
              'la semana anterior en los boletines oficiales y la prensa.</p></header>')
    if (WEB / "borrador.html").exists():
        cuerpo += '<p><a href="borrador.html">Ver la última vista previa (últimos 7 días)</a></p>'
    cuerpo += "<section><h2>Archivo</h2>" + (
        "<table>" + "".join(filas) + "</table>" if filas else
        '<p class="vacio">Todavía no hay informes. El primero se publicará el próximo lunes.</p>') + "</section>"
    return pagina("Informes semanales · DT Comercio Aragón", cuerpo)


# ----------------------------------------------------------- correo
def html_correo(grupos, inicio, fin, url_informe: str, cfg: dict) -> str:
    e = html.escape
    gris = "color:#666;font-size:12px"

    def direccion(u):
        # Texto simple: el titular ya lleva el enlace, y así el correo no pasa del tamaño que recorta Gmail
        return f'<br><span style="{gris}">{e(u)}</span>'
    p = ['<div style="font-family:Segoe UI,Arial,sans-serif;font-size:14px;color:#1d1d1f;max-width:760px">',
         '<p style="color:#a3122a;font-weight:bold;font-size:12px;letter-spacing:1px;margin:0">'
         'DIRECCIÓN TERRITORIAL DE COMERCIO E ICEX · ARAGÓN</p>',
         '<h1 style="font-size:22px;margin:4px 0">Informe semanal de noticias</h1>',
         f'<p style="color:#555;margin:0 0 14px">Del {fecha_larga(inicio)} al {fecha_larga(fin)} · '
         f'{contar(grupos)} noticias<br>Versión web: <a href="{e(url_informe)}">{e(url_informe)}</a></p>']
    for nombre, items in grupos:
        p.append(f'<h2 style="font-size:16px;border-bottom:2px solid #a3122a;padding-bottom:3px;'
                 f'margin:22px 0 6px">{e(nombre)} ({len(items)})</h2>')
        if not items:
            p.append(f'<p style="color:#666;font-style:italic;margin:4px 0">{vacio(nombre, grupos)}</p>')
        nota = nota_intel(nombre, items, grupos, cfg)
        if nota:
            p.append(f'<p style="color:#666;font-style:italic;margin:4px 0">{nota}</p>')
        for c in items:
            if c.get("breve"):
                p.append(f'<p><a href="{e(c["url"])}">{e(c["titulo"])}</a>{marca(c, cfg)} {restantes(c)}<br>{e(c["url"])}</p>')
                continue
            d = date.fromisoformat(c["fecha"])
            p.append(f'<div style="margin:12px 0"><a href="{e(c["url"])}" style="color:#1d1d1f;font-weight:bold">'
                     f'{e(c["titulo"])}</a> <span style="{gris}">[{e(c["fuente"])}{marca(c, cfg)}, {d.day}/{d.month}]</span>')
            if nombre == INTEL:
                p.append(f'<br><span style="color:#a3122a;font-size:13px">{e(" · ".join(c["motivos"]))}</span>')
            if c.get("entradilla"):
                p.append(f'<br>{e(c["entradilla"])}')
            p.append(direccion(c["url"]))
            if c["otras"] or c["restantes"]:
                p.append(f'<div style="margin:6px 0 0 14px"><span style="{gris}">También sobre este tema:</span>')
                p += [f'<div style="margin:4px 0;font-size:13px"><a href="{e(n["url"])}" style="color:#1d1d1f">'
                      f'{e(n["titulo"])}</a> <span style="{gris}">[{e(n["fuente"])}{marca(n, cfg)}]</span>'
                      f'{direccion(n["url"])}</div>' for n in c["otras"]]
                p.append(f'<span style="{gris}">{restantes(c)}</span></div>')
            p.append("</div>")
    avisos = avisos_fuentes()
    if avisos:
        p.append('<h2 style="font-size:16px;margin:22px 0 6px">Avisos sobre las fuentes</h2><ul>'
                 + "".join(f"<li>{e(a)}</li>" for a in avisos) + "</ul>")
    p.append(f'<p style="{gris};margin-top:24px">Informe generado automáticamente por palabras clave; '
             'conviene revisarlo antes de difundir.</p></div>')
    return "".join(p)


def texto_correo(grupos, inicio, fin, url_informe: str, cfg: dict) -> str:
    """El mismo informe en texto simple, para programas que no muestran HTML."""
    t = [f"INFORME SEMANAL DE NOTICIAS\nDel {fecha_larga(inicio)} al {fecha_larga(fin)}\nVersión web: {url_informe}"]
    for nombre, items in grupos:
        t.append(f"\n== {nombre.upper()} ==")
        if not items:
            t.append(vacio(nombre, grupos))
        nota = nota_intel(nombre, items, grupos, cfg)
        if nota:
            t.append(nota)
        for c in items:
            t.append(f'\n* {c["titulo"]} [{c["fuente"]}{marca(c, cfg)}]')
            if nombre == INTEL:
                t.append("  Motivo: " + " · ".join(c["motivos"]))
            if c.get("entradilla") and not c.get("breve"):
                t.append("  " + c["entradilla"])
            t.append("  " + c["url"])
            for n in c["otras"]:
                t.append(f'  - {n["titulo"]} [{n["fuente"]}{marca(n, cfg)}]\n    {n["url"]}')
            if c["restantes"]:
                t.append("  " + restantes(c))
    avisos = avisos_fuentes()
    if avisos:
        t.append("\n== AVISOS SOBRE LAS FUENTES ==\n" + "\n".join(avisos))
    return "\n".join(t)


def enviar(asunto: str, cuerpo_html: str, cuerpo_texto: str) -> None:
    usuario = os.environ.get("GMAIL_USUARIO", "").strip()
    clave = os.environ.get("GMAIL_CONTRASENA_APP", "").replace(" ", "").strip()
    if not usuario or not clave:
        print("Correo no configurado todavía (faltan GMAIL_USUARIO / GMAIL_CONTRASENA_APP). No se envía.")
        return
    para = destinatarios_permitidos()
    if not para:
        print("No hay destinatarios permitidos. No se envía nada.")
        return
    enviados = 0
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=60) as s:
        s.login(usuario, clave)
        for destino in para:  # un correo por persona: nadie ve las demás direcciones
            msg = EmailMessage()
            msg["Subject"] = asunto
            msg["From"] = formataddr((REMITENTE_NOMBRE, usuario))
            msg["To"] = destino
            msg.set_content(cuerpo_texto)
            msg.add_alternative(cuerpo_html, subtype="html")
            try:
                s.send_message(msg)
                enviados += 1
            except smtplib.SMTPException as e:  # sin la dirección: el registro es público
                print(f"AVISO: un destinatario ha fallado ({type(e).__name__}).")
    if not enviados:
        raise RuntimeError("No se ha podido enviar a ningún destinatario.")
    print(f"Correo enviado a {enviados} destinatario/s.")


# ------------------------------------------------------------- main
def main() -> int:
    a = argparse.ArgumentParser()
    a.add_argument("--borrador", action="store_true")
    a.add_argument("--enviar", action="store_true")
    a.add_argument("--forzar", action="store_true", help="rehacer y reenviar aunque ya exista")
    a.add_argument("--semana", type=date.fromisoformat, help="lunes de publicación, para repetir una semana")
    args = a.parse_args()
    cfg = cargar_config()
    inicio, fin, fecha_inf = periodo(args.borrador)
    if args.semana:  # repetir una semana pasada: se indica el lunes en que se publicó
        fecha_inf = args.semana
        inicio, fin = fecha_inf - timedelta(days=7), fecha_inf - timedelta(days=1)
    grupos = montar(seleccionar(inicio, fin), cfg, cargar_intel())
    (WEB / "informes").mkdir(parents=True, exist_ok=True)
    (WEB / ".nojekyll").write_text("")
    if args.borrador:
        destino, url = WEB / "borrador.html", URL_WEB + "borrador.html"
    else:
        destino = WEB / "informes" / f"{fecha_inf.isoformat()}.html"
        url = URL_WEB + f"informes/{fecha_inf.isoformat()}.html"
        if destino.exists() and not args.forzar and not args.semana:
            # Ejecución de respaldo: el informe de esta semana ya se hizo y se envió.
            print(f"El informe {destino.name} ya existe; no se repite ni se reenvía.")
            return 0
    destino.write_text(html_informe(grupos, inicio, fin, fecha_inf, args.borrador, cfg), encoding="utf-8")
    (WEB / "index.html").write_text(html_indice(), encoding="utf-8")
    print(f"Informe escrito en {destino.relative_to(WEB.parent)} "
          f"({contar(grupos)} noticias).")
    if args.enviar:
        asunto = f"Informe semanal de noticias · {fecha_larga(inicio)} – {fecha_larga(fin)}"
        if args.borrador:
            asunto = "[PRUEBA] " + asunto
        enviar(asunto, html_correo(grupos, inicio, fin, url, cfg), texto_correo(grupos, inicio, fin, url, cfg))
    return 0


if __name__ == "__main__":
    sys.exit(main())
