"""Sonda temporal: qué permite cada medio desde los servidores de GitHub."""
import json
import re
import time
from urllib.parse import quote_plus

import feedparser
import requests

UA = {"User-Agent": "Mozilla/5.0 (compatible; lector-rss)"}


def g(u):
    try:
        return requests.get(u, headers=UA, timeout=25)
    except Exception as e:  # noqa: BLE001
        print("  ERR", u, type(e).__name__)
        return None


SITIOS = {
    "Aragón Hoy": ["https://www.aragonhoy.es"],
    "Go Aragón": ["https://www.goaragon.es", "https://goaragon.com", "https://www.goaragon.eu"],
    "Aragón Digital": ["https://www.aragondigital.es"],
    "elEconomista": ["https://www.eleconomista.es"],
    "Heraldo": ["https://www.heraldo.es"],
    "EFE": ["https://efe.com"],
}
RUTAS = ["/feed/", "/rss", "/rss/", "/rss.xml", "/index.xml", "/rss/home.xml", "/aragon/feed/", "/rss/aragon"]
for n, bs in SITIOS.items():
    for b in bs:
        print("=====", n, b)
        r = g(b + "/robots.txt")
        if r is not None:
            print(r.status_code, r.url)
            print(r.text[:1500] if r.ok else "")
        h = g(b)
        if h is None:
            continue
        print("HOME", h.status_code, h.url, len(h.text))
        print(re.findall(r'<link[^>]+(?:rss|atom)\+xml[^>]*>', h.text)[:6])
        print(sorted(set(re.findall(r'href="([^"]*(?:rss|feed)[^"]*)"', h.text)))[:15])
        for p in RUTAS:
            x = g(b + p)
            if x is not None and x.ok:
                f = feedparser.parse(x.content)
                if f.entries:
                    e = f.entries[0]
                    print("FEED", x.url, len(f.entries), e.get("published"), "|", e.get("title"), "|",
                          e.get("link"), "|", re.sub("<[^>]+>", "", e.get("summary", ""))[:200])

RANGO = "after:2026-12-13 before:2026-12-21"
for q in ["site:heraldo.es BYD Aragón", "site:aragonhoy.es", "site:goaragon.es", "site:aragondigital.es",
          "site:eleconomista.es Aragón", "site:efe.com Aragón"]:
    r = g(f"https://news.google.com/rss/search?q={quote_plus(q + ' ' + RANGO)}&hl=es&gl=ES&ceid=ES:es")
    f = feedparser.parse(r.content)
    print("\nGN", q, r.status_code, len(f.entries))
    for e in f.entries[:6]:
        print("  ", e.published[:16], e.title, "|", e.source.get("href"))
    if f.entries and "heraldo" in q:
        r = g(f.entries[0].link)
        print("FINAL", r.status_code, r.url[:200], len(r.text), "data-n-a-sg" in r.text)
    time.sleep(2)

d = "20261217"
r = g("https://www.boa.aragon.es/cgi-bin/EBOA/BRSCGI?CMD=VERLST&OUTPUTMODE=JSON&BASE=BOLE&DOCS=1-1000"
      f"&SEC=OPENDATABOAJSON&SORT=-PUBL&SEPARADOR=&@PUBL-GE={d}&@PUBL-LE={d}")
if r is not None:
    j = json.loads(r.content.decode("latin-1"), strict=False)
    print("BOA", len(j))
    print(json.dumps(j[0], ensure_ascii=False)[:2500])
    for x in j:
        print("-", str(x.get("Titulo", ""))[:230])
