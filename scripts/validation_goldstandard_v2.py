"""Alte und neue Regeln gegen den alten und den neu kodierten Goldstandard.

Der neue Goldstandard (outputs/validation/goldstandard_v2/goldstandard_v2.csv) wurde
verblindet kodiert: alle 100 Fälle, zwei unabhängige Durchgänge, Abweichungen verblindet
entschieden. Der alte Goldstandard bleibt unverändert.

Liest   outputs/validation/validation_sample_v4.csv (alte Regeln, alter Goldstandard)
        outputs/regeln_v6/validation/validation_sample_v4.csv (neue Regeln)
Schreibt outputs/validation/goldstandard_v2/ergebnisse_f1.csv, ergebnisse_differenz.csv
"""
from __future__ import annotations

import csv
import random

import validation_eval as ve
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "outputs"
OUT = ROOT / "validation" / "goldstandard_v2"
METHODS = ["strict", "gated", "tag_geo_field", "tag_geo"]
B, SEED = 10_000, 42


def read(p):
    return list(csv.DictReader(open(p, encoding="utf-8")))


def cnt(pairs):
    tp = sum(len(p & g) for p, g in pairs)
    return tp, sum(len(p - g) for p, g in pairs), sum(len(g - p) for p, g in pairs)


def f1(pairs):
    return ve.prf(*cnt(pairs))[2]


def ci(v):
    v = sorted(v)
    return v[int(.025 * len(v))], v[int(.975 * len(v)) - 1]


def main():
    alt, neu = read(ROOT / "validation/validation_sample_v4.csv"), read(ROOT / "regeln_v6/validation/validation_sample_v4.csv")
    g2 = {int(r["row"]): r for r in read(OUT / "goldstandard_v2.csv")}
    assert [r["work_id"] for r in alt] == [r["work_id"] for r in neu] == [g2[k]["work_id"] for k in range(100)]
    gold = {"alt": [ve.parse(r["gold_cities"]) for r in alt], "neu": [ve.parse(g2[k]["gold_neu"]) for k in range(100)]}
    pred = {(s, m): [ve.parse(r[m]) for r in rows] for s, rows in (("alt", alt), ("neu", neu)) for m in METHODS}
    rng = random.Random(SEED)
    idx = [[rng.randrange(100) for _ in range(100)] for _ in range(B)]
    boot, rows = {}, []
    for g, G in gold.items():
        for (s, m), P in pred.items():
            pairs = list(zip(P, G))
            b3 = [ve.prf(*cnt([pairs[i] for i in ix])) for ix in idx]
            boot[g, s, m] = [x[2] for x in b3]
            tp, fp, fn = cnt(pairs)
            p, r, f = ve.prf(tp, fp, fn)
            rows.append([g, s, m, tp, fp, fn] + [f"{x:.4f}" for j, e in enumerate((p, r, f))
                                                  for x in (e, *ci([y[j] for y in b3]))])
    with open(OUT / "ergebnisse_f1.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh); w.writerow("goldstandard regeln verfahren TP FP FN P P_low P_high R R_low R_high F1 F1_low F1_high".split()); w.writerows(rows)
    diff = []
    for g, G in gold.items():
        pt = {k: f1(list(zip(P, G))) for k, P in pred.items()}
        comp = [((s, a), (s, b)) for s in ("alt", "neu") for a in ("strict", "gated") for b in ("tag_geo_field", "tag_geo")]
        comp += [(("neu", m), ("alt", m)) for m in ("strict", "gated")]
        for a, b in comp:
            lo, hi = ci([x - y for x, y in zip(boot[(g, *a)], boot[(g, *b)])])
            diff.append([g, " ".join(a), " ".join(b)] + [f"{x:.4f}" for x in (pt[a] - pt[b], lo, hi)])
    with open(OUT / "ergebnisse_differenz.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh); w.writerow("goldstandard a b F1_a_minus_b ci95_low ci95_high".split()); w.writerows(diff)
    for r in rows + diff:
        print(*r)


if __name__ == "__main__":
    main()
