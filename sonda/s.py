import re,json,html
from datetime import date,timedelta
from bot.recoger import *
def g(u):
    try: return obtener(u,esperas=(None,))
    except Exception as e: print('ERR',u,type(e).__name__)
for u in ["https://www.heraldo.es/rss/economia/","https://www.heraldo.es/rss/economia","https://www.heraldo.es/rss/noticias/economia/"]:
    r=g(u)
    if r is not None:
        f=feedparser.parse(r.content); print(u,r.status_code,len(f.entries),[ (e.published[:16],e.title[:60],e.link[-60:]) for e in f.entries[:3]], f.entries[-1].published if f.entries else '')
print('robots', [permitido(x) for x in ("https://www.heraldo.es/noticias/economia/","https://www.heraldo.es/noticias/economia/2/","https://www.heraldo.es/noticias/economia/?page=2")])
r=g("https://www.heraldo.es/robots.txt"); print(r.text[:1500])
vistos=set()
for u in ["https://www.heraldo.es/noticias/economia/","https://www.heraldo.es/noticias/economia/2/","https://www.heraldo.es/noticias/economia/?page=2","https://www.heraldo.es/noticias/economia/pagina/2/","https://www.heraldo.es/noticias/economia/2026/12/14/","https://www.heraldo.es/noticias/economia/2026/12/14"]:
    if not permitido(u): print('no permitido',u); continue
    r=g(u)
    if r is None: continue
    l=set(re.findall(r'href="(?:https://www.heraldo.es)?(/noticias/economia/\d{4}/\d\d/\d\d/[^"#?]+)"',r.text)); print(u,r.status_code,r.url,len(l),'nuevos',len(l-vistos),sorted({x[20:30] for x in l})); vistos|=l
    if u.endswith('economia/'): print(re.findall(r'<a[^>]+(?:page|pagina|siguiente|next)[^>]*>',r.text)[:6])
cfg=cargar_config(); her=cfg['medios'][0]
tot={}
for i in range(5):
    d=date(2026,12,14)+timedelta(days=i)
    for q in ("site:heraldo.es/noticias/economia",):
        rr=g(f"https://news.google.com/rss/search?q={quote_plus(q+f' after:{d-timedelta(days=1)} before:{d+timedelta(days=1)}')}&hl=es&gl=ES&ceid=ES:es")
        e=feedparser.parse(rr.content).entries; print('GN',d,q,len(e),{x.source.get('href') for x in e})
        for x in e:
            if fecha_de(x) and '2026-12-14'<=fecha_de(x)<='2026-12-18': tot[x.title]=fecha_de(x)
print(len(tot)); [print('  ',v,k) for k,v in sorted(tot.items(),key=lambda z:z[1])]
for q in ('"Hitachi Energy"','Eurocámara','"Arroz de Aragón"','Navantia','Logista Sesé'):
    for m in cfg['medios']:
        for e in leer_google(q,m,date(2026,12,14),date(2026,12,18)):
            if m['dominio'] in e.source.get('href',''): print(q,'|',m['nombre'],fecha_de(e),e.title[:140])
for u in ["https://www.heraldo.es/noticias/economia/2026/12/14/","https://www.heraldo.es/noticias/economia/2026/12/18/navantia-busca-nuevos-proveedores-entre-las"]: pass
al=json.load(open('data/noticias.json'))
for f in ('Heraldo de Aragón','Aragón Digital','Go Aragón','Aragón Hoy','Agencia EFE'):
    x=[n for n in al if n['fuente']==f and 'news.google' not in n['url'] and '2026-12-14'<=n['fecha']<='2026-12-20'][:2]
    for n in x:
        r=g(n['url']); 
        if r is None or not permitido(n['url']): print('no',n['url']); continue
        t=r.text; print('\nART',f,r.status_code,len(t),'isAccessibleForFree',re.findall(r'isAccessibleForFree"?\s*:\s*"?(\w+)',t)[:3],'articleBody',len((re.search(r'"articleBody"\s*:\s*"((?:[^"\\]|\\.)*)"',t) or [0,''])[1]),'p',len(re.findall(r'<p[ >]',t)),'clases',re.findall(r'<(?:div|section|article)[^>]*class="([^"]*(?:body|content|cuerpo|texto|article)[^"]*)"',t)[:8])
for i in range(5):
    d=date(2026,12,14)+timedelta(days=i)
    try:
        r=obtener(BOA_URL.format(d=f"{d:%Y%m%d}")); j=json.loads(r.content.decode('latin-1'),strict=False)
        for x in j:
            t=limpio(campo(x,'titu'))
            if re.search(r'(?i)arroz|denominaci[oó]n de origen|indicaci[oó]n geogr|calidad diferenciada',t+limpio(json.dumps(x,ensure_ascii=False))[:0]): print('BOA',d,t[:300])
        print('BOA',d,len(j),'arroz en registro:',sum('rroz' in json.dumps(x,ensure_ascii=False) for x in j))
    except Exception as e: print('BOA',d,type(e).__name__)
    try:
        r=obtener(f"https://www.boe.es/datosabiertos/api/boe/sumario/{d:%Y%m%d}",headers={"Accept":"application/json"})
        for it,dep in items_boe(r.json()['data']['sumario']):
            if 'ECONOM' in dep.upper() and 'COMERCIO' in dep.upper(): print('BOE',d,dep,'|',limpio(it['titulo'])[:260])
            elif re.search('(?i)arroz',it['titulo']): print('BOE',d,dep,it['titulo'][:200])
    except Exception as e: print('BOE',d,type(e).__name__)
