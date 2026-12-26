"""Validierung mit faireren Vergleichsverfahren (Paper B, Tabelle 1, Version 4).

Die bisherige Baseline suchte Städtenamen im NAMEN der Institution und hatte
keinen Fachfilter. Damit mischte sie drei Dinge: fehlende Städtenamen
("German Cancer Research Center"), fachfremde Letztautoren und die eigentliche
Frage, ob Institutions-Tags den Ort schlechter treffen als die Rohzeilen.

Hier werden deshalb vier Verfahren gegen denselben Goldstandard gestellt:

  strict         Rohzeilen des Letztautors, nur Radioonkologie-Zeilen
  gated          strict plus Rückfall für bekannte Senioren
  tag_geo        Stadt aus dem OpenAlex-Institutionsdatensatz (geo.city) aller
                 Institutions-Tags des Letztautors, ohne Fachfilter
  tag_geo_field  wie tag_geo, aber nur, wenn eine Rohzeile des Letztautors den
                 Radioonkologie-Filter besteht (gleicher Fachfilter wie strict)
  tag_name       alte Baseline (Städtename im Institutionsnamen), zum Vergleich

Der Vergleich strict gegen tag_geo_field isoliert den Effekt Rohzeile gegen Tag.

Liest   outputs/validation/validation_sample.csv (Goldstandard, erste 100 Zeilen)
Schreibt outputs/validation/validation_sample_v4.csv, validation_results_v4.csv,
         validation_bootstrap_v4.csv, cache/institution_geo.json
"""
from __future__ import annotations

import csv
import json
import random

import config
import radonc_common as rc
import radonc_geo as g
import validation_eval as ve
from validation_sample import naive_institution_cities

N, B, SEED = 100, 10_000, 42
VALID = config.OUTPUTS / "validation"
METHODS = ["strict", "gated", "tag_geo_field", "tag_geo", "tag_name"]
# Korrekturen am Goldstandard (Zeilenindex -> (neu, Begründung)); dokumentiert.
GOLD_FIX = {
    56: ("Würzburg", "Julius-Maximilians-Universität ist Würzburg, nicht München"),
    61: ("Erlangen", "Nürnberg steht nur im Universitätsnamen Erlangen-Nürnberg"),
}


def _short(i: str) -> str:
    return i.rstrip("/").split("/")[-1]


def institution_geo(ids: set[str]) -> dict:
    cache = config.CACHE / "institution_geo.json"
    data = json.load(open(cache, encoding="utf-8")) if cache.exists() else {}
    todo = sorted(i for i in ids if i not in data)
    for k in range(0, len(todo), 50):
        chunk = todo[k:k + 50]
        res = rc._get("institutions", {"filter": "ids.openalex:" + "|".join(_short(i) for i in chunk),
                                        "select": "id,display_name,geo", "per-page": 50})
        got = {r["id"]: {"name": r.get("display_name"), "city": (r.get("geo") or {}).get("city"),
                         "country": (r.get("geo") or {}).get("country_code")}
               for r in res.get("results", [])}
        for i in chunk:
            data[i] = got.get(i, {"name": None, "city": None, "country": None})
        json.dump(data, open(cache, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    return data


def canon_city(city: str | None, country: str | None) -> set[str]:
    """OpenAlex-Stadtname -> kanonische Gazetteer-Stadt (nur DACH)."""
    if not city or country not in ("DE", "AT", "CH"):
        return set()
    low = city.lower()
    return {c for c, regs in g._CITY_RE.items() if any(r.search(low) for r in regs)}


def main() -> None:
    rows = list(csv.DictReader(open(VALID / "validation_sample.csv", encoding="utf-8-sig")))[:N]
    want = {r["work_id"] for r in rows}
    works = {w["id"]: w for w in rc.read_jsonl(config.CORPUS_ALL, raw=True) if w["id"] in want}
    excl = {r["id"] for r in rc.read_jsonl("doctype_excluded.jsonl", raw=True)}
    sid, keys = g.load_senior_set()
    inst_ids = set()
    for w in works.values():
        la = rc.last_authorship(w) or {}
        inst_ids |= {i["id"] for i in la.get("institutions") or [] if i.get("id")}
    geo = institution_geo(inst_ids)

    out = []
    for k, r in enumerate(rows):
        w = works.get(r["work_id"])
        la = (rc.last_authorship(w) if w else None) or {}
        tags = [i["id"] for i in la.get("institutions") or [] if i.get("id")]
        tg = set()
        for i in tags:
            tg |= canon_city(geo[i]["city"], geo[i]["country"])
        in_field = any(rc.is_radonc_affiliation(s) for s in la.get("raw_affiliation_strings") or [])
        gold, note = r["gold_cities"], r.get("notes", "")
        if k in GOLD_FIX:
            note = f"gold korrigiert von '{gold}': {GOLD_FIX[k][1]}"
            gold = GOLD_FIX[k][0]
        out.append({
            "row": k, "work_id": r["work_id"], "year": r["year"],
            "full_article": int(r["work_id"] not in excl),
            "last_author_raw_affils": r["last_author_raw_affils"],
            "institution_tags": " || ".join(f"{geo[i]['name']} [{geo[i]['city']}, {geo[i]['country']}]"
                                            for i in tags),
            "strict": ";".join(sorted(g.last_author_cities(w))) if w else "",
            "gated": ";".join(sorted(g.last_author_cities_gated(w, sid, keys)[0])) if w else "",
            "tag_geo_field": ";".join(sorted(tg)) if in_field else "",
            "tag_geo": ";".join(sorted(tg)),
            "tag_name": ";".join(sorted(naive_institution_cities(la))),
            "gold_cities": gold or "none", "notes": note,
        })
    with open(VALID / "validation_sample_v4.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(out[0].keys()))
        wr.writeheader()
        wr.writerows(out)

    def counts(rs, m):
        tp = fp = fn = 0
        for r in rs:
            gold, pred = ve.parse(r["gold_cities"]), ve.parse(r[m])
            tp += len(pred & gold); fp += len(pred - gold); fn += len(gold - pred)
        return tp, fp, fn

    def ci(v):
        v = sorted(v)
        return v[int(0.025 * len(v))], v[int(0.975 * len(v)) - 1]

    rng = random.Random(SEED)
    point = {m: (counts(out, m), ve.prf(*counts(out, m))) for m in METHODS}
    boot = {m: [] for m in METHODS}
    for _ in range(B):
        s = [out[rng.randrange(len(out))] for _ in out]
        for m in METHODS:
            boot[m].append(ve.prf(*counts(s, m)))
    none_gold = sum(1 for r in out if not ve.parse(r["gold_cities"]))
    print(f"[validation v4] {len(out)} Paper, {none_gold} ohne Gold-Stadt, "
          f"{sum(r['full_article'] for r in out)} davon Vollartikel")
    res = {"n": len(out), "none_gold": none_gold, "full_articles": sum(r["full_article"] for r in out)}
    with open(VALID / "validation_results_v4.csv", "w", newline="", encoding="utf-8") as f1, \
         open(VALID / "validation_bootstrap_v4.csv", "w", newline="", encoding="utf-8") as f2:
        w1, w2 = csv.writer(f1), csv.writer(f2)
        w1.writerow(["method", "TP", "FP", "FN", "precision", "recall", "F1"])
        w2.writerow(["method", "metric", "estimate", "ci95_low", "ci95_high"])
        for m in METHODS:
            (tp, fp, fn), (p, r, f) = point[m]
            w1.writerow([m, tp, fp, fn, f"{p:.3f}", f"{r:.3f}", f"{f:.3f}"])
            res[m] = {"tp": tp, "fp": fp, "fn": fn}
            line = f"  {m:<14} TP/FP/FN {tp}/{fp}/{fn} "
            for j, name in enumerate(["precision", "recall", "F1"]):
                lo, hi = ci([b[j] for b in boot[m]])
                w2.writerow([m, name, f"{point[m][1][j]:.3f}", f"{lo:.3f}", f"{hi:.3f}"])
                res[m][name] = [round(point[m][1][j], 2), round(lo, 2), round(hi, 2)]
                line += f" {name[0].upper()} {point[m][1][j]:.2f} ({lo:.2f}-{hi:.2f})"
            print(line)
        for a in ("strict", "gated"):
            for b in ("tag_geo_field", "tag_geo", "tag_name"):
                d = [x[2] - y[2] for x, y in zip(boot[a], boot[b])]
                lo, hi = ci(d)
                est = point[a][1][2] - point[b][1][2]
                w2.writerow([f"{a} minus {b}", "F1 difference", f"{est:.3f}", f"{lo:.3f}", f"{hi:.3f}"])
                res[f"{a}_minus_{b}"] = [round(est, 2), round(lo, 2), round(hi, 2)]
                print(f"  {a} - {b:<14} F1 diff {est:.2f} ({lo:.2f}-{hi:.2f})")
    from radonc_paperb import _save
    _save("validation", res)


if __name__ == "__main__":
    main()
