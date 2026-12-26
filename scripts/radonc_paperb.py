"""Paper B — Zusatzanalysen und Kennzahlen (Version 4).

Bündelt alles, was nur Paper B braucht und in den Modulen 4, 5, 7, 10 und 11
nicht steckt. Liest den bereinigten Analyse-Korpus (config.CORPUS_FILE).

  trends()            Fünfjahresblöcke 2000-2004 und 2021-2025 mit 95-%-Intervallen
                      und Trendtest; dazu DACH-geführte Paper getrennt
  coupling()          Technik- und Tumorbegriffe im selben Titel
  consensus_network() Konsens-Partition aus 100 Louvain-Läufen, Profil, Stabilität
  network_slices()    Netzwerk in zwei Zeitscheiben
  benchmark()         Vergleich mit der weltweiten Literatur desselben Topics
  dictionary_sample() Stichprobe zur Handprüfung des Titel-Wörterbuchs

Schreibt nach outputs/tables/: b_trends.csv, b_led.csv, b_coupling.csv,
b_network_consensus.csv, b_network_stability.csv, b_network_slices.csv,
b_benchmark.csv und paper_b_numbers.json (alle Zahlen des Manuskripts).

Aufruf:  python radonc_paperb.py [trends|coupling|network|slices|benchmark|sample|all]
"""
from __future__ import annotations

import csv
import json
import math
import random
import re
import sys
from collections import Counter, defaultdict
from itertools import combinations
from statistics import mean, median

import config
import radonc_common as rc
import radonc_geo as g
import radonc_organs as ro
import radonc_titles as rt

DACH = {"DE", "AT", "CH"}
EARLY, LATE = (2000, 2004), (2021, 2025)
Y0, Y1 = 2000, 2025
NUMBERS = config.TABLES / "paper_b_numbers.json"


# --------------------------------------------------------------------------
def _save(key: str, val) -> None:
    d = json.load(open(NUMBERS, encoding="utf-8")) if NUMBERS.exists() else {}
    d[key] = val
    json.dump(d, open(NUMBERS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def wilson(k: int, n: int, z: float = 1.959964) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    den = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (100 * (mid - half), 100 * (mid + half))


def cochran_armitage(k: dict, n: dict) -> tuple[float, float]:
    """Trendtest über die Jahre (Scores = Jahr). Rückgabe: (z, zweiseitiges p)."""
    ys = sorted(y for y in n if n[y])
    N, K = sum(n[y] for y in ys), sum(k.get(y, 0) for y in ys)
    if N == 0 or K in (0, N):
        return (0.0, 1.0)
    p = K / N
    tbar = sum(y * n[y] for y in ys) / N
    num = sum((y - tbar) * (k.get(y, 0) - n[y] * p) for y in ys)
    var = p * (1 - p) * sum(n[y] * (y - tbar) ** 2 for y in ys)
    z = num / math.sqrt(var)
    return (z, math.erfc(abs(z) / math.sqrt(2)))


def _is_dach_authorship(a: dict) -> bool:
    cc = set(a.get("countries") or [])
    cc |= {i.get("country_code") for i in a.get("institutions", []) if i.get("country_code")}
    return bool(cc & DACH)


def load(raw: bool = False) -> list[dict]:
    """Kompakte Datensätze je Werk (ein Durchlauf)."""
    src = config.CORPUS_ALL if raw else "refs.jsonl"
    tit = {r["id"]: (r.get("title") or "").lower()
           for r in rc.read_jsonl("titles.jsonl", raw=raw)}
    out = []
    for w in rc.read_jsonl(src, raw=raw):
        A = w.get("authorships", [])
        ends = [A[0], A[-1]] if A else []
        out.append({
            "id": w["id"], "y": w.get("publication_year"), "na": len(A),
            "partners": rc.work_countries(w) - DACH,
            "cities": g.presence_cities(w),
            "led": any(_is_dach_authorship(a) for a in ends),
            "title": tit.get(w["id"], ""),
        })
    return out


# --------------------------------------------------------------------------
def trends(W=None, tag: str = "") -> dict:
    W = W or load()
    W = [w for w in W if w["y"] and Y0 <= w["y"] <= Y1]
    res, rows = {}, []

    def block(ws, lo, hi):
        return [w for w in ws if lo <= w["y"] <= hi]

    def prop(name, ws_all, hit, base=lambda w: True):
        k, n = Counter(), Counter()
        for w in ws_all:
            if base(w):
                n[w["y"]] += 1
                k[w["y"]] += bool(hit(w))
        z, p = cochran_armitage(k, n)
        r = {"z": round(z, 2), "p": p}
        for lab, (lo, hi) in (("early", EARLY), ("late", LATE)):
            kk = sum(k[y] for y in range(lo, hi + 1))
            nn = sum(n[y] for y in range(lo, hi + 1))
            ci = wilson(kk, nn)
            r[lab] = {"k": kk, "n": nn, "pct": round(100 * kk / nn, 1),
                      "lo": round(ci[0], 1), "hi": round(ci[1], 1)}
        r["all"] = round(100 * sum(k.values()) / sum(n.values()), 1)
        res[name] = r
        rows.append([name, r["early"]["k"], r["early"]["n"], r["early"]["pct"],
                     r["early"]["lo"], r["early"]["hi"], r["late"]["k"], r["late"]["n"],
                     r["late"]["pct"], r["late"]["lo"], r["late"]["hi"], r["z"], f"{p:.2g}"])

    def meanci(name, val, base=lambda w: True, B=2000):
        rng = random.Random(42)
        r = {}
        for lab, (lo, hi) in (("early", EARLY), ("late", LATE)):
            v = [val(w) for w in block(W, lo, hi) if base(w)]
            bs = sorted(mean(rng.choices(v, k=len(v))) for _ in range(B))
            r[lab] = {"n": len(v), "mean": round(mean(v), 2), "median": median(v),
                      "lo": round(bs[int(0.025 * B)], 2), "hi": round(bs[int(0.975 * B) - 1], 2)}
        res[name] = r
        rows.append([name + " (mean)", "", r["early"]["n"], r["early"]["mean"], r["early"]["lo"],
                     r["early"]["hi"], "", r["late"]["n"], r["late"]["mean"], r["late"]["lo"],
                     r["late"]["hi"], "", ""])

    meanci("authors", lambda w: w["na"])
    meanci("centres", lambda w: len(w["cities"]), base=lambda w: w["cities"])
    prop("international", W, lambda w: w["partners"])
    prop("multicentre", W, lambda w: len(w["cities"]) >= 2, base=lambda w: w["cities"])
    prop("dach_led", W, lambda w: w["led"])
    prop("international_led", W, lambda w: w["partners"], base=lambda w: w["led"])
    prop("international_not_led", W, lambda w: w["partners"], base=lambda w: not w["led"])
    for c in ("US", "NL", "IT", "GB", "FR", "BE", "CA", "ES", "DK", "AU", "SE", "PL", "JP", "CN"):
        prop("partner_" + c, W, lambda w, c=c: c in w["partners"])
    T = [w for w in W if w["title"]]
    for k, pat in rt.BUZZ.items():
        pc = re.compile(pat)
        prop("tech_" + k, T, lambda w, pc=pc: pc.search(w["title"]))
    for k, pat in ro.ORGAN.items():
        pc = re.compile(pat)
        prop("entity_" + k, T, lambda w, pc=pc: pc.search(w["title"]))
    # Überlappung: Hirn/ZNS enthält Hirnmetastasen; getrennt ausgewiesen.
    pb_, pm_ = re.compile(ro.ORGAN["Hirn/ZNS"]), re.compile(ro.ORGAN["Metastasen"])
    prop("entity_Hirn/ZNS ohne Metastasen", T, lambda w: pb_.search(w["title"]) and not pm_.search(w["title"]))
    prop("multicentre_all_articles", W, lambda w: len(w["cities"]) >= 2)
    res["n_papers"] = len(W)
    res["n_titles"] = len(T)
    res["n_localised"] = sum(1 for w in W if w["cities"])
    res["by_year"] = {y: sum(1 for w in W if w["y"] == y) for y in range(Y0, Y1 + 1)}
    res["authors_single_year"] = {y: round(mean(w["na"] for w in W if w["y"] == y), 2) for y in (Y0, Y1)}
    res["authors_median_single_year"] = {y: median(w["na"] for w in W if w["y"] == y) for y in (Y0, Y1)}
    res["capped_100_authors"] = sum(1 for w in W if w["na"] >= 100)
    if not tag:
        with open(config.TABLES / "b_trends.csv", "w", newline="", encoding="utf-8") as f:
            wr = csv.writer(f)
            wr.writerow(["measure", "k_2000_2004", "n_2000_2004", "value_2000_2004", "ci_lo", "ci_hi",
                         "k_2021_2025", "n_2021_2025", "value_2021_2025", "ci_lo", "ci_hi",
                         "trend_z", "trend_p"])
            wr.writerows(rows)
    _save("trends" + tag, res)
    for name in ("authors", "centres"):
        r = res[name]
        print(f"  {name:<24} {r['early']['mean']} ({r['early']['lo']}-{r['early']['hi']}) -> "
              f"{r['late']['mean']} ({r['late']['lo']}-{r['late']['hi']})")
    for name in ("international", "multicentre", "dach_led", "international_led",
                 "international_not_led"):
        r = res[name]
        print(f"  {name:<24} {r['early']['pct']}% ({r['early']['lo']}-{r['early']['hi']}; n={r['early']['n']}) -> "
              f"{r['late']['pct']}% ({r['late']['lo']}-{r['late']['hi']}; n={r['late']['n']})  p={r['p']:.1g}")
    return res


# --------------------------------------------------------------------------
ABLATIVE = ("SBRT/SABR", "Stereotaxie", "MR-Linac/MRgRT", "Adaptiv")


def coupling(W=None) -> dict:
    """Stehen ablative/bildgeführte Technikbegriffe im selben Titel wie Prostata
    oder Metastasen, und trägt das den Anstieg dieser Entitäten?"""
    W = W or load()
    T = [w for w in W if w["title"] and w["y"] and Y0 <= w["y"] <= Y1]
    pa = re.compile("|".join(rt.BUZZ[k] for k in ABLATIVE))
    res, rows = {}, []
    for ent in ("Prostata", "Metastasen", "Lunge", "Hirn/ZNS", "Brust/Mamma", "Lymphom"):
        pe = re.compile(ro.ORGAN[ent])
        r = {}
        for lab, (lo, hi) in (("early", EARLY), ("late", LATE)):
            S = [w for w in T if lo <= w["y"] <= hi]
            E = [w for w in S if pe.search(w["title"])]
            EA = [w for w in E if pa.search(w["title"])]
            notE = [w for w in S if not pe.search(w["title"])]
            nA = sum(1 for w in notE if pa.search(w["title"]))
            r[lab] = {"n": len(S), "entity": len(E), "entity_and_tech": len(EA),
                      "entity_pct": round(100 * len(E) / len(S), 1),
                      "with_tech_pct_of_titles": round(100 * len(EA) / len(S), 2),
                      "without_tech_pct_of_titles": round(100 * (len(E) - len(EA)) / len(S), 2),
                      "tech_within_entity_pct": round(100 * len(EA) / max(1, len(E)), 1),
                      "tech_outside_entity_pct": round(100 * nA / max(1, len(notE)), 1)}
        rise = r["late"]["entity_pct"] - r["early"]["entity_pct"]
        via = r["late"]["with_tech_pct_of_titles"] - r["early"]["with_tech_pct_of_titles"]
        r["rise_pp"] = round(rise, 1)
        r["rise_via_tech_pp"] = round(via, 1)
        res[ent] = r
        rows.append([ent, r["early"]["entity_pct"], r["late"]["entity_pct"],
                     r["early"]["tech_within_entity_pct"], r["late"]["tech_within_entity_pct"],
                     r["early"]["tech_outside_entity_pct"], r["late"]["tech_outside_entity_pct"],
                     r["rise_pp"], r["rise_via_tech_pp"]])
        print(f"  {ent:<12} share {r['early']['entity_pct']}->{r['late']['entity_pct']}% | technique named in "
              f"{r['early']['tech_within_entity_pct']}->{r['late']['tech_within_entity_pct']}% of its titles "
              f"(other titles {r['early']['tech_outside_entity_pct']}->{r['late']['tech_outside_entity_pct']}%) | "
              f"rise {r['rise_pp']} pp, of which with technique {r['rise_via_tech_pp']} pp")
    with open(config.TABLES / "b_coupling.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["entity", "share_2000_2004", "share_2021_2025",
                     "technique_in_entity_titles_early", "technique_in_entity_titles_late",
                     "technique_in_other_titles_early", "technique_in_other_titles_late",
                     "rise_pp", "rise_with_technique_pp"])
        wr.writerows(rows)
    _save("coupling", res)
    return res


# --------------------------------------------------------------------------
def benchmark() -> dict:
    """Weltweite Literatur desselben Topics gegen den DACH-Teil (OpenAlex group_by,
    type article, ohne Dokumenttyp-Bereinigung, also Gleiches mit Gleichem)."""
    cache = config.CACHE / "benchmark_groupby.json"
    data = json.load(open(cache)) if cache.exists() else {}
    base = f"topics.id:{config.TOPIC_RADIOTHERAPY},type:article"
    sets = {"world": base, "dach": base + f",authorships.countries:{config.COUNTRIES}"}
    for name, flt in sets.items():
        for y in range(Y0, Y1 + 1):
            for key in ("authors_count", "countries_distinct_count"):
                k = f"{name}|{y}|{key}"
                if k not in data:
                    gb = rc.group_by("works", f"{flt},publication_year:{y}", key)
                    data[k] = {x["key"]: x["count"] for x in gb}
                    json.dump(data, open(cache, "w"))
    rows, res = [], {}
    for name in sets:
        res[name] = {}
        for lab, (lo, hi) in (("early", EARLY), ("late", LATE)):
            au, co = Counter(), Counter()
            for y in range(lo, hi + 1):
                for k, v in data[f"{name}|{y}|authors_count"].items():
                    au[int(k)] += v
                for k, v in data[f"{name}|{y}|countries_distinct_count"].items():
                    co[int(k)] += v
            n_au = sum(v for k, v in au.items() if k > 0)
            n_co = sum(v for k, v in co.items() if k > 0)
            res[name][lab] = {
                "n": sum(au.values()),
                "authors_mean": round(sum(k * v for k, v in au.items() if k > 0) / n_au, 2),
                "international_pct": round(100 * sum(v for k, v in co.items() if k >= 2) / n_co, 1),
                "no_country_pct": round(100 * co[0] / sum(co.values()), 1)}
            r = res[name][lab]
            rows.append([name, f"{lo}-{hi}", r["n"], r["authors_mean"], r["international_pct"],
                         r["no_country_pct"]])
            print(f"  {name:<6}{lo}-{hi}  n={r['n']:>6}  authors {r['authors_mean']}  "
                  f">=2 countries {r['international_pct']}%  (no country: {r['no_country_pct']}%)")
    with open(config.TABLES / "b_benchmark.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["set", "period", "records", "authors_mean", "two_or_more_countries_pct",
                     "records_without_country_pct"])
        wr.writerows(rows)
    _save("benchmark", res)
    return res


# --------------------------------------------------------------------------
def disciplines() -> dict:
    """Partnerfächer (Modul 18) mit denselben Vergleichsperioden wie der Rest des
    Papers (2000-2004 gegen 2021-2025). Die Tabellen von Modul 18 mit seinen eigenen
    Perioden bleiben unberührt; hier entsteht b_disciplines.csv."""
    import shutil
    import tempfile
    from pathlib import Path
    import radonc_disciplines as rd
    tmp = Path(tempfile.mkdtemp())
    (tmp / "fig").mkdir()
    old = (config.TABLES, config.FIGURES, rd.PERIODS)
    rd.PERIODS = [("2000-2004", 2000, 2004), ("2005-2020", 2005, 2020), ("2021-2025", 2021, 2025)]
    config.TABLES, config.FIGURES = tmp, tmp / "fig"
    try:
        rd.run()
    finally:
        config.TABLES, config.FIGURES, rd.PERIODS = old
    shutil.copy(tmp / "disciplines_by_period.csv", config.TABLES / "b_disciplines.csv")
    shutil.copy(tmp / "disciplines_coverage.csv", config.TABLES / "b_disciplines_coverage.csv")
    rows = list(csv.DictReader(open(config.TABLES / "b_disciplines.csv", encoding="utf-8")))
    cov = list(csv.DictReader(open(config.TABLES / "b_disciplines_coverage.csv", encoding="utf-8")))
    res = {"rows": rows, "coverage": cov}
    _save("disciplines", res)
    return res


def dictionary_sample(n: int = 40) -> None:
    """Zufallsstichprobe je Hauptbegriff zur Handprüfung (Spalte correct leer)."""
    terms = {**{k: rt.BUZZ[k] for k in ("Protonen", "IMRT", "SBRT/SABR", "Adaptiv", "MR-Linac/MRgRT",
                                         "KI/Deep Learning", "Brachytherapie", "Stereotaxie")},
             **{k: ro.ORGAN[k] for k in ("Prostata", "Metastasen", "Lunge", "Hirn/ZNS",
                                         "Brust/Mamma", "Gynäkologie")}}
    T = [r for r in rc.read_jsonl("titles.jsonl") if r.get("title") and r.get("year")
         and Y0 <= r["year"] <= Y1]
    rng = random.Random(42)
    out = config.OUTPUTS / "validation" / "dictionary_sample.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["term", "work_id", "year", "title", "correct (1/0)", "notes"])
        for k, pat in terms.items():
            pc = re.compile(pat)
            hits = [r for r in T if pc.search(r["title"].lower())]
            for r in rng.sample(hits, min(n, len(hits))):
                wr.writerow([k, r["id"], r["year"], r["title"], "", ""])
    print(f"  Stichprobe -> {out}")


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what in ("trends", "coupling", "all"):
        W = load()
        if what in ("trends", "all"):
            print("[Paper B] Trends (bereinigter Korpus)")
            trends(W)
            print("[Paper B] Trends (alle Datensätze, Sensitivität)")
            trends(load(raw=True), tag="_all_records")
        if what in ("coupling", "all"):
            print("[Paper B] Kopplung Technik und Entität")
            coupling(W)
    if what in ("network", "all"):
        import radonc_paperb_network as pn
        pn.consensus_network()
    if what in ("slices", "all"):
        import radonc_paperb_network as pn
        pn.network_slices()
    if what in ("disciplines", "all"):
        print("[Paper B] Partnerfächer")
        disciplines()
    if what in ("benchmark", "all"):
        print("[Paper B] Benchmark")
        benchmark()
    if what in ("sample", "all"):
        dictionary_sample()
