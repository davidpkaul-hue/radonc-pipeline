"""Grobe Schätzung: Ortswechsel, wenn Auslandsadressen im Korpus als Stationen zählen.

Ländercodes der OpenAlex-Zeilen, ohne Einzelprüfung; rein ausländische Artikel fehlen
weiterhin. Aufruf aus dem Projektordner: RADONC_RULES=v6 python scripts/radonc_ausland_schaetzung.py
"""
import sys; sys.path.insert(0,"scripts")
import regelstand, config
import radonc_common as rc, radonc_geo as g, radonc_dynamics as dy, radonc_transfers as tr
from radonc_persons import person_map
from collections import defaultdict,Counter
from statistics import median
D={'DE','AT','CH'}
sid,_=g.load_senior_set(); canon=person_map()
base=dy.timelines(canon); 
moves=dy.detect(base); rel=[m for m in moves if m['relocation']]
print('Basis: Personen',len(set(canon.values())),'Ortswechsel',len(rel),'Personen',len({m['key'] for m in rel}),
 'grenz',sum(config.country_of(m['von'])!=config.country_of(m['nach']) for m in rel))
F={'alle Auslandszeilen':defaultdict(lambda:defaultdict(list)),'nur RO-Auslandszeilen':defaultdict(lambda:defaultdict(list))}
dach=defaultdict(list); nD=nF=nN=0; W=0
for w in rc.read_jsonl('refs.jsonl'):
    W+=1; y=w.get('publication_year')
    if y is None: continue
    for a in w.get('authorships',[]):
        i=(a.get('author') or {}).get('id')
        if i not in sid: continue
        k=canon[i]
        c=set(a.get('countries') or [])
        if c&D: nD+=1; dach[k].append(y)
        elif c:
            nF+=1
            ro=any(rc.is_radonc_affiliation(s) for s in a.get('raw_affiliation_strings') or [])
            for x in c:
                F['alle Auslandszeilen'][k][x].append(y)
                if ro: F['nur RO-Auslandszeilen'][k][x].append(y)
        else: nN+=1
print('Artikel',W,'Autorenzeilen Seniors: DACH',nD,'nur Ausland',nF,'ohne Land',nN)
def country(c): return c[1:] if c[0]=='*' else config.country_of(c)
def abroad(c): return c[0]=='*'
for lab,fo in F.items():
    print('\n##',lab)
    st={k:{x:ys for x,ys in v.items() if len(ys)>=tr.MIN_PAPERS} for k,v in fo.items()}; st={k:v for k,v in st.items() if v}
    print('Personen mit >=2 Artikeln in einem Auslandsland:',len(st), Counter(x for v in st.values() for x in v).most_common(12))
    # Zeitlage der Auslandsphase gegen die DACH-Artikel
    pat=Counter()
    for k,v in st.items():
        ys=sorted(y for l in v.values() for y in l); d=sorted(dach[k])
        if not d: pat['nie DACH-Zeile']+=1; continue
        m=median(ys); pat['vorher' if m<d[0] else 'nachher' if m>d[-1] else 'dazwischen/überlappend']+=1
    print('Lage der Auslandsartikel:',dict(pat))
    tl=defaultdict(lambda:defaultdict(list))
    for k,v in base.items():
        for c,ys in v.items(): tl[k][c]+=ys
    for k,v in fo.items():
        for x,ys in v.items(): tl[k]['*'+x]+=ys
    # eigene Erkennung, gleiche Regeln
    mv=[]
    for k in sorted(tl):
        s={c:ys for c,ys in tl[k].items() if len(ys)>=tr.MIN_PAPERS}
        o=sorted(s,key=lambda c:(median(s[c]),min(s[c]),c))
        for a,b in zip(o,o[1:]):
            y=min(s[b])
            if y<config.DENSE_DATA_FROM or median(s[b])<=median(s[a]): continue
            m={'key':k,'von':a,'nach':b,'jahr':y,'src_years':s[a]}
            if dy.is_relocation(m,3): mv.append(m)
    x=[m for m in mv if country(m['von'])!=country(m['nach'])]
    aus=[m for m in mv if abroad(m['von']) or abroad(m['nach'])]
    typ=Counter(('DACH->Ausland' if not abroad(m['von']) else 'Ausland->DACH') if abroad(m['von'])!=abroad(m['nach']) else 'Ausland->Ausland' for m in aus)
    print('Ortswechsel',len(mv),'Personen',len({m['key'] for m in mv}),'grenzüberschreitend',len(x),round(100*len(x)/len(mv),1),'% | mit Drittland',len(aus),dict(typ))
    old={(m['key'],m['von'],m['nach']) for m in rel}; new={(m['key'],m['von'],m['nach']) for m in mv}
    print('bisherige Ortswechsel, die mit Auslandsstation anders aussehen:',len(old-new))
