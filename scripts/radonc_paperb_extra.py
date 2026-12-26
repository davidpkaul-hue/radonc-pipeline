"""Paper v5, Ergänzungen: Konzentration der Standorte, Münchner Fakultäten,
Erscheinungsmonat und Abstand zur zentralsten Person ("hub number").

  concentration()  Anteile der Städte am Letztautor-Output (gegatet), gepoolt
                   2000-2004 gegen 2021-2025, Zeitreihe, Konzentrationsmaße
                   -> b_concentration.csv, b_concentration_by_year.csv
  munich()         LMU gegen TUM aus den Affiliationszeilen des Letztautors
                   -> b_munich.csv
  seasonality()    Erscheinungsmonat je Jahr (bereinigter Korpus)
                   -> b_seasonality.csv, b_seasonality_matrix.csv
  hub()            Koautoren-Abstand aller Personen zur zentralsten Person des
                   Senior-Netzwerks. Die Person wird aus den Daten bestimmt und
                   in keiner Ausgabe genannt.
                   -> b_hub_number.csv

Alle Kennzahlen zusätzlich in outputs/tables/paper_b_numbers.json.
Aufruf:  python radonc_paperb_extra.py
"""
from __future__ import annotations

import csv
import re
from collections import Counter, defaultdict, deque
from itertools import combinations

import networkx as nx

import config
import radonc_common as rc
import radonc_geo as g
import radonc_network as rn
import radonc_paperb as pb
import radonc_persons as rp

EARLY, LATE = (2000, 2004), (2021, 2025)
CAP = 25
LMU = re.compile(r"ludwig.?maximilian|\blmu\b|gro(?:ß|ss)hadern|marchionini|"
                 r"(?<!technical )(?<!technische )university of munich|klinikum der universit[aä]t m", re.I)
TUM = re.compile(r"techni\w+ universit|\btum\b|\btu m[uü]e?nchen|rechts der isar|ismaninger|"
                 r"munich university of technology|university of technology,? munich", re.I)


def _write(name, header, rows):
    with open(config.TABLES / name, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f); wr.writerow(header); wr.writerows(rows)


def _munich_class(la) -> str:
    ss = la.get("raw_affiliation_strings") or []
    rad = [s for s in ss if rc.is_radonc_affiliation(s)] or ss
    l = any(LMU.search(s) for s in rad); t = any(TUM.search(s) for s in rad)
    return "both" if l and t else "LMU" if l else "TUM" if t else "unclear"


def concentration() -> dict:
    sid, skey = g.load_senior_set()
    per = defaultdict(Counter); tot = Counter(); n_all = Counter()
    mu = defaultdict(Counter)
    for w in rc.read_jsonl("refs.jsonl"):
        y = w.get("publication_year")
        if y is None or not (2000 <= y <= 2025):
            continue
        n_all[y] += 1
        cities, _ = g.last_author_cities_gated(w, sid, skey)
        if not cities:
            continue
        tot[y] += 1
        for c in cities:
            per[c][y] += 1
        if "München" in cities:
            mu[_munich_class(rc.last_authorship(w))][y] += 1

    def blk(ct, p):
        return sum(ct[y] for y in range(p[0], p[1] + 1))
    cities = sorted(per, key=lambda c: -sum(per[c].values()))
    N = {p: blk(tot, p) for p in (EARLY, LATE)}
    rows, res = [], {}
    for c in cities:
        k0, k1 = blk(per[c], EARLY), blk(per[c], LATE)
        l0, h0 = pb.wilson(k0, N[EARLY]); l1, h1 = pb.wilson(k1, N[LATE])
        ksum = sum(per[c].values())
        rows.append([c, config.country_of(c), ksum, round(100 * ksum / sum(tot.values()), 1),
                     k0, round(100 * k0 / N[EARLY], 1), round(l0, 1), round(h0, 1),
                     k1, round(100 * k1 / N[LATE], 1), round(l1, 1), round(h1, 1)])
    _write("b_concentration.csv",
           ["city", "country", "n_2000_2025", "share_pct", "n_early", "share_early", "lo_early", "hi_early",
            "n_late", "share_late", "lo_late", "hi_late"], rows)
    _write("b_concentration_by_year.csv", ["city"] + list(range(2000, 2026)) + ["total_assigned"],
           [[c] + [per[c][y] for y in range(2000, 2026)] + [""] for c in cities]
           + [["TOTAL"] + [tot[y] for y in range(2000, 2026)] + [sum(tot.values())]])

    def conc(p):
        sh = sorted((blk(per[c], p) / N[p] for c in cities), reverse=True)
        k5 = sum(sorted((blk(per[c], p) for c in cities), reverse=True)[:5])
        lo, hi = pb.wilson(min(k5, N[p]), N[p])
        return {"n": N[p], "top5_pct": round(100 * sum(sh[:5]), 1), "top5_lo": round(lo, 1),
                "top5_hi": round(hi, 1), "top10_pct": round(100 * sum(sh[:10]), 1),
                "hhi": round(sum(s * s for s in sh), 4), "eff_n": round(1 / sum(s * s for s in sh), 1),
                "cities_ge1pct": sum(1 for s in sh if s >= 0.01), "cities": sum(1 for s in sh if s > 0)}
    res = {"assigned": sum(tot.values()), "articles": sum(n_all.values()),
           "assigned_pct": round(100 * sum(tot.values()) / sum(n_all.values()), 1),
           "n_cities": len(cities), "early": conc(EARLY), "late": conc(LATE),
           "top": {r[0]: {"n": r[2], "share": r[3], "early": r[5], "early_ci": [r[6], r[7]],
                          "late": r[9], "late_ci": [r[10], r[11]]} for r in rows[:15]}}
    mrows = []
    mres = {}
    for k in ("LMU", "TUM", "both", "unclear"):
        a, e, l = sum(mu[k].values()), blk(mu[k], EARLY), blk(mu[k], LATE)
        mrows.append([k, a, e, round(100 * e / N[EARLY], 1), l, round(100 * l / N[LATE], 1)])
        mres[k] = {"n": a, "share": round(100 * a / sum(tot.values()), 1),
                   "early": round(100 * e / N[EARLY], 1), "late": round(100 * l / N[LATE], 1)}
    _write("b_munich.csv", ["faculty", "n_2000_2025", "n_early", "share_early", "n_late", "share_late"], mrows)
    res["munich"] = mres
    pb._save("concentration", res)
    print("[extra] Konzentration:", {k: res[k] for k in ("assigned", "articles", "assigned_pct", "n_cities", "early", "late")})
    for r in rows[:14]:
        print("  ", r)
    print("  München:", mres)
    return res


# Sensitivität: nur Zeilen mit klinischem RO-Begriff oder einer Therapieeinrichtung gelten
# als RO-Abteilung (ohne reine Physik- und Forschungszeilen wie Biophysik am GSI, PSI-
# Abteilungen ohne Therapie, Physikfakultäten mit "medical physics").
CLINICAL = ("radiation oncolog", "radiation therap", "radiotherap", "radiooncolog", "radio-oncolog",
            "radio oncolog", "strahlenther", "strahlenheilkunde", "strahlenklinik", "radioonkolog",
            "radio-onkolog", "radiation medicine", "proton therap", "particle therap", "ion therap",
            "ion beam therap", "ion-beam therap", "ionenstrahl", "hadron therap", "oncoray", "medaustron")


def concentration_clinical() -> dict:
    sid, skey = g.load_senior_set()
    per = defaultdict(Counter); tot = Counter()
    for w in rc.read_jsonl("refs.jsonl"):
        y = w.get("publication_year")
        if y is None or not (2000 <= y <= 2025):
            continue
        la = rc.last_authorship(w)
        if not la:
            continue
        cities = set()
        for s in la.get("raw_affiliation_strings") or []:
            low = s.lower()
            if not rc.is_excluded(s) and any(d in low for d in CLINICAL):
                cities |= g.cities_in_string(s)
        if not cities and not g.last_author_cities(w) and g.is_known_senior(la, sid, skey):
            cities = g.author_cities_fallback(la)
        if not cities:
            continue
        tot[y] += 1
        for c in cities:
            per[c][y] += 1

    def blk(ct, p):
        return sum(ct[y] for y in range(p[0], p[1] + 1))
    res = {}
    for lab, p in (("early", EARLY), ("late", LATE)):
        n = blk(tot, p)
        top = sorted(per, key=lambda c: (-blk(per[c], p), c))
        res[lab] = {"n": n, "top5_pct": round(100 * sum(blk(per[c], p) for c in top[:5]) / n, 1),
                    "top5": top[:5],
                    "shares": {c: round(100 * blk(per[c], p) / n, 1) for c in top[:12] + ["Darmstadt", "Wien"]}}
    pb._save("concentration_clinical", res)
    print("[extra] Konzentration, nur klinische Zeilen:", res)
    return res


def munich_network() -> dict:
    """Liegen LMU- und TUM-Senioren in verschiedenen Communities?"""
    import json
    part = json.load(open(config.CACHE / "network_consensus.json"))["part"]
    sid, _ = g.load_senior_set()
    cls = defaultdict(Counter)
    for w in rc.read_jsonl("refs.jsonl"):
        for a in w.get("authorships", []):
            aid = (a.get("author") or {}).get("id")
            if aid in part and "München" in g.author_cities(a):
                cls[aid][_munich_class(a)] += 1
    G, attrs = rn.build()
    tab = defaultdict(Counter)
    for aid, c in part.items():
        if attrs["city"].get(aid) == "München" and cls[aid]:
            k = max(("LMU", "TUM"), key=lambda x: cls[aid][x]) if (cls[aid]["LMU"] or cls[aid]["TUM"]) else "unclear"
            tab[k][c] += 1
    out = {k: dict(v.most_common()) for k, v in tab.items()}
    pb._save("munich_network", out)
    print("[extra] München im Netzwerk (Fakultät -> Community: Profile):", out)
    return out


def seasonality() -> dict:
    """Erscheinungsmonat. Der 1. Januar ist in OpenAlex häufig ein Platzhalter für
    "nur Jahr bekannt". Diese Einträge werden ausgeschlossen; der Januar wird aus den
    übrigen Januartagen hochgerechnet (geteilt durch den Anteil der Nicht-Monatsersten
    in den Monaten Februar bis Dezember). Index 100 = gleichmäßige Verteilung über die
    Tage des Jahres."""
    import json
    import random
    ids = rc._corpus_ids()
    reason = {}
    for r in rc.read_jsonl("doctype_excluded.jsonl", raw=True):
        reason[r["id"]] = r["reason"]
    days = [31, 28.25, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
    M = {"articles": defaultdict(Counter), "abstracts": defaultdict(Counter)}
    first = {"articles": Counter(), "abstracts": Counter()}
    for r in rc.read_jsonl("pubdates.jsonl", raw=True):
        d = r.get("date")
        if not d:
            continue
        y, m, day = (int(x) for x in d.split("-"))
        if not (2000 <= y <= 2025):
            continue
        if r["id"] in ids:
            k = "articles"
        elif reason.get(r["id"]) not in (None, "non_research", "duplicate"):
            k = "abstracts"
        else:
            continue
        if day == 1:
            first[k][m] += 1
        if m == 1 and day == 1:
            continue
        M[k][y][m] += 1

    def index(k, years, boot=0, seed=1):
        cnt = Counter()
        for y in years:
            cnt.update(M[k][y])
        other = sum(cnt[m] for m in range(2, 13))
        p01 = sum(first[k][m] for m in range(2, 13)) / other

        def idx(c):
            c = dict(c); c[1] = c.get(1, 0) / (1 - p01)
            n = sum(c.values())
            return [100 * c.get(m, 0) / n / (days[m - 1] / 365.25) for m in range(1, 13)]
        base = idx(cnt)
        if not boot:
            return base, cnt, p01
        rng = random.Random(seed)
        flat = [m for m in cnt for _ in range(cnt[m])]
        bs = [idx(Counter(rng.choices(flat, k=len(flat)))) for _ in range(boot)]
        lo = [sorted(b[i] for b in bs)[int(0.025 * boot)] for i in range(12)]
        hi = [sorted(b[i] for b in bs)[int(0.975 * boot) - 1] for i in range(12)]
        return base, cnt, p01, lo, hi

    Y = range(2000, 2026)
    a, ca, pa, lo, hi = index("articles", Y, boot=2000)
    b, cb, pb_, blo, bhi = index("abstracts", Y, boot=2000)
    _write("b_seasonality.csv",
           ["month", "articles_n", "articles_index", "lo", "hi", "abstracts_n", "abstracts_index", "abs_lo", "abs_hi"],
           [[m, ca[m], round(a[m - 1], 1), round(lo[m - 1], 1), round(hi[m - 1], 1), cb[m], round(b[m - 1], 1), round(blo[m - 1], 1), round(bhi[m - 1], 1)]
            for m in range(1, 13)])
    _write("b_seasonality_matrix.csv", ["kind", "year"] + list(range(1, 13)),
           [[k, y] + [M[k][y][m] for m in range(1, 13)] for k in M for y in Y])
    # Chi-Quadrat gegen Gleichverteilung über die Tage (Februar bis Dezember, ohne Hochrechnung)
    from scipy.stats import chisquare
    def chi(c):
        obs = [c[m] for m in range(2, 13)]; e = [sum(obs) * days[m - 1] / sum(days[1:]) for m in range(2, 13)]
        s = chisquare(obs, e); return [round(float(s.statistic), 1), float(s.pvalue)]
    res = {"articles_n": sum(ca.values()), "abstracts_n": sum(cb.values()),
           "jan01_articles": first["articles"][1], "jan01_abstracts": first["abstracts"][1],
           "p_first_of_month_articles": round(100 * pa, 1),
           "articles": {str(m): [round(a[m - 1], 1), round(lo[m - 1], 1), round(hi[m - 1], 1)] for m in range(1, 13)},
           "abstracts": {str(m): [round(b[m - 1], 1), round(blo[m - 1], 1), round(bhi[m - 1], 1)] for m in range(1, 13)},
           "articles_range": [round(min(a), 1), round(max(a), 1)], "abstracts_range": [round(min(b), 1), round(max(b), 1)],
           "chi_articles": chi(ca), "chi_abstracts": chi(cb)}
    pb._save("seasonality", res)
    print("[extra] Saisonalität:", json.dumps(res))
    return res


def hub() -> dict:
    pm = rp.person_map()
    G, attrs = rn.build()
    H = nx.Graph()
    for u, v in G.edges():
        a, b = pm.get(u, u), pm.get(v, v)
        if a != b:
            H.add_edge(a, b)
    clo = nx.closeness_centrality(H)
    top = max(clo, key=clo.get)
    hub_name = rc.name_key(attrs["name"].get(top, "")) if top in attrs["name"] else None
    hub_ids = {i for i, p in pm.items() if p == top} | {top}
    full = {attrs["name"][i].lower() for i in hub_ids if i in attrs["name"]}
    adj = defaultdict(set); name = {}
    for w in rc.read_jsonl("refs.jsonl"):
        ids = []
        for a in w.get("authorships", []):
            au = a.get("author") or {}
            if au.get("id"):
                ids.append(au["id"]); name[au["id"]] = au.get("display_name", "")
                if name[au["id"]].lower() in full:
                    hub_ids.add(au["id"])
        ids = list(dict.fromkeys(ids))
        if 2 <= len(ids) <= CAP:
            for u, v in combinations(ids, 2):
                adj[u].add(v); adj[v].add(u)
    dist = {s: 0 for s in hub_ids}; q = deque(hub_ids)
    while q:
        u = q.popleft()
        for v in adj[u]:
            if v not in dist:
                dist[v] = dist[u] + 1; q.append(v)
    others = [a for a in adj if a not in hub_ids]
    n = len(others)
    hist = Counter(dist[a] for a in others if a in dist)
    unreach = n - sum(hist.values())
    sen = {}
    for i, p in pm.items():
        if p != top and i in dist:
            sen[p] = min(sen.get(p, 99), dist[i])
    shist = Counter(sen.values())
    persons = set(pm.values()) - {top}
    rows, cum = [], 0
    for d in sorted(hist):
        cum += hist[d]
        rows.append([d, hist[d], round(100 * hist[d] / n, 1), round(100 * cum / n, 1), shist.get(d, 0),
                     round(100 * shist.get(d, 0) / len(persons), 1)])
    rows.append(["not connected", unreach, round(100 * unreach / n, 1), "", len(persons) - sum(shist.values()),
                 round(100 * (len(persons) - sum(shist.values())) / len(persons), 1)])
    _write("b_hub_number.csv", ["hub_number", "authors", "pct", "cum_pct", "senior_individuals", "senior_pct"], rows)
    reach = [dist[a] for a in others if a in dist]
    rank2 = sorted(clo.values(), reverse=True)
    res = {"authors": n, "hub_profiles": len(hub_ids), "hist": {str(k): v for k, v in sorted(hist.items())},
           "pct": {str(r[0]): r[2] for r in rows}, "cum": {str(r[0]): r[3] for r in rows[:-1]},
           "mean": round(sum(reach) / len(reach), 2), "max": max(reach), "unreachable": unreach,
           "senior": {str(k): v for k, v in sorted(shist.items())}, "senior_n": len(persons),
           "closeness_top": round(rank2[0], 3), "closeness_second": round(rank2[1], 3),
           "senior_avg_path": round(nx.average_shortest_path_length(H.subgraph(max(nx.connected_components(H), key=len))), 2),
           "senior_diameter": nx.diameter(H.subgraph(max(nx.connected_components(H), key=len)))}
    pb._save("hub_number", res)
    print("[extra] hub number:", res)
    return res


if __name__ == "__main__":
    concentration(); munich_network(); seasonality(); hub()
