"""Paper v5, Abschnitt 3.9: Beständigkeit neuer Kooperationen und Wirkung eines Ortswechsels.

  cohorts()     Paare von Senioren (Personen) nach dem Zeitraum ihres ersten gemeinsamen
                Artikels (2005-2008, 2009-2012, 2013-2017), jedes genau FOLLOW Jahre
                nachverfolgt. Start ab 2005, damit ältere Kooperationen von vor 2000 nicht
                als neu zählen. -> b_tie_cohorts.csv
  relocation()  Ortswechsel bis TMAX: Was wird aus den bestehenden Bindungen der
                wechselnden Person (>= MINJ gemeinsame Artikel in den PRE Jahren davor)?
                Ergebnis: gemeinsamer Artikel im Jahr LAG bis LAG+POST-1 nach dem Wechsel,
                nur wenn beide dann weiter publizieren. Vergleich: Paare, von denen niemand
                je die Station wechselt, in denselben Kalenderjahren. Konfidenzintervalle:
                Bootstrap über die wechselnden Personen. -> b_tie_relocation.csv

Kennzahlen in paper_b_numbers.json ("tie_cohorts", "tie_relocation").
"""
from __future__ import annotations

import csv
import random
from collections import Counter, defaultdict
from itertools import combinations

import config
import radonc_common as rc
import radonc_dynamics as rd
import radonc_geo as g
import radonc_tiehalflife as th
from radonc_paperb import _save, wilson
from radonc_persons import person_map

COHORTS = ((2005, 2008), (2009, 2012), (2013, 2017))
FOLLOW = 8
PRE, LAG, POST, MINJ, TMAX = 5, 3, 5, 2, 2018
BOOT, SEED = 2000, 42


def _load():
    canon = person_map()
    sid, _ = g.load_senior_set()
    py, pair = defaultdict(list), defaultdict(list)
    for w in rc.read_jsonl("refs.jsonl"):
        y = w.get("publication_year")
        if y is None:
            continue
        na = len(w.get("authorships", []))
        pres = list(dict.fromkeys(canon[(a.get("author") or {}).get("id")]
                                  for a in w.get("authorships", [])
                                  if (a.get("author") or {}).get("id") in sid))
        for p in pres:
            py[p].append(y)
        if 2 <= len(pres) <= th.MAX_SENIORS:
            for u, v in combinations(sorted(pres), 2):
                pair[(u, v)].append((y, na))
    return canon, py, pair


def cohorts(data=None) -> dict:
    canon, py, pair = data or _load()
    res, rows = {}, []
    for lo, hi in COHORTS:
        S = []
        for (u, v), ys in pair.items():
            f = min(y for y, _ in ys)
            if not lo <= f <= hi:
                continue
            na = min(n for y, n in ys if y == f)
            win = [y for y, _ in ys if y <= f + FOLLOW]
            act = all(sum(1 for q in py[p] if f + 3 <= q <= f + FOLLOW) >= 3 for p in (u, v))
            S.append((len(win), any(y >= f + 3 for y in win), act, na))
        n = len(S)
        A = [s for s in S if s[2]]
        big = [s for s in A if s[3] > 15]
        small = [s for s in A if s[3] <= 8]

        def pc(k, m):
            l, h = wilson(k, m)
            return [k, m, round(100 * k / m, 1), round(l, 1), round(h, 1)] if m else [0, 0, None, None, None]
        r = {"pairs": n, "pairs_per_year": round(n / (hi - lo + 1)), "one_off": pc(sum(1 for s in S if s[0] == 1), n),
             "three_plus": pc(sum(1 for s in S if s[0] >= 3), n),
             "again": pc(sum(1 for s in A if s[1]), len(A)),
             "first_gt15": pc(sum(1 for s in S if s[3] > 15), n),
             "again_gt15": pc(sum(1 for s in big if s[1]), len(big)),
             "again_le8": pc(sum(1 for s in small if s[1]), len(small))}
        res[f"{lo}-{hi}"] = r
        rows.append([f"{lo}-{hi}", n] + r["one_off"][2:] + r["three_plus"][2:] + [r["again"][1]] + r["again"][2:]
                    + r["first_gt15"][2:] + r["again_gt15"][1:] + r["again_le8"][1:])
        print(f"  {lo}-{hi}: {r}")
    with open(config.TABLES / "b_tie_cohorts.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["cohort", "pairs", "one_off_pct", "lo", "hi", "three_plus_pct", "lo", "hi", "both_active",
                     "again_pct", "lo", "hi", "first_gt15_pct", "lo", "hi", "gt15_n", "again_gt15_pct", "lo", "hi",
                     "le8_n", "again_le8_pct", "lo", "hi"])
        wr.writerows(rows)
    _save("tie_cohorts", res)
    return res


def relocation(data=None) -> dict:
    canon, py, pair = data or _load()
    partners = defaultdict(dict)
    for (u, v), ys in pair.items():
        yy = [y for y, _ in ys]
        partners[u][v] = yy
        partners[v][u] = yy
    tl = rd.timelines(canon)
    moves = rd.detect(tl)
    reloc = [m for m in moves if m["relocation"] and m["jahr"] <= TMAX]
    movers_any = {m["key"] for m in moves}

    def city(p, lo, hi):
        c = +Counter({c: sum(1 for y in ys if lo <= y <= hi) for c, ys in tl[p].items()})
        return max(sorted(c), key=lambda k: c[k]) if c else None

    def outcome(a, b, T):
        ys = partners[a][b]
        act = lambda q: sum(1 for y in py[q] if T + LAG <= y <= T + LAG + POST - 1) >= 3
        k = sum(1 for y in ys if T + LAG <= y <= T + LAG + POST - 1)
        return act(a) and act(b), k

    R = defaultdict(list)                       # Gruppe -> (mover, fortgesetzt, nachher, vorher)
    dropped = Counter()                         # Bindungen, die an der Aktivitätsbedingung scheitern
    for m in reloc:
        T, M = m["jahr"], m["key"]
        for p, ys in partners[M].items():
            pre = sum(1 for y in ys if T - PRE <= y <= T - 1)
            if pre < MINJ:
                continue
            cp, cpost = city(p, T - PRE, T - 1), city(p, T + LAG, T + LAG + POST - 1)
            along = any(x["key"] == p and x["nach"] == m["nach"] and abs(x["jahr"] - T) <= 2 for x in moves)
            grp = ("moved_along" if along or (cp == m["von"] and cpost == m["nach"])
                   else "old_site" if cp == m["von"] else "destination" if cp == m["nach"]
                   else "third_city" if cp else None)
            ok, k = outcome(M, p, T)
            if grp and not ok:
                dropped[grp] += 1
            if ok and grp:
                R[grp].append((M, k > 0, k, pre))
    Tdist = Counter(m["jahr"] for m in reloc)
    ctrl = {"same_city": defaultdict(list), "different_cities": defaultdict(list)}
    for (u, v), ys in pair.items():
        if u in movers_any or v in movers_any:
            continue
        yy = partners[u][v]
        for T in Tdist:
            pre = sum(1 for y in yy if T - PRE <= y <= T - 1)
            if pre < MINJ:
                continue
            cu, cv = city(u, T - PRE, T - 1), city(v, T - PRE, T - 1)
            if not cu or not cv:
                continue
            ok, k = outcome(u, v, T)
            if ok:
                ctrl["same_city" if cu == cv else "different_cities"][T].append((k > 0, k, pre))
    rng = random.Random(SEED)
    res = {"relocations": len(reloc), "movers_evaluable": len({x[0] for L in R.values() for x in L}),
           "groups": {}, "controls": {}}
    rows = []
    for grp in ("old_site", "third_city", "moved_along", "destination"):
        L = R[grp]
        by = defaultdict(list)
        for x in L:
            by[x[0]].append(x)
        keys = sorted(by)
        bs = []
        for _ in range(BOOT):
            s = [x for k in rng.choices(keys, k=len(keys)) for x in by[k]]
            bs.append(100 * sum(1 for x in s if x[1]) / len(s))
        bs.sort()
        k = sum(1 for x in L if x[1])
        r = {"ties": len(L), "movers": len(keys), "continued": k, "pct": round(100 * k / len(L), 1),
             "lo": round(bs[int(0.025 * BOOT)], 1), "hi": round(bs[int(0.975 * BOOT) - 1], 1),
             "per_year_before": round(sum(x[3] for x in L) / len(L) / PRE, 2),
             "per_year_after": round(sum(x[2] for x in L) / len(L) / POST, 2),
             "dropped_inactive": dropped[grp],
             "continued_per_year_before": round(sum(x[3] for x in L if x[1]) / max(k, 1) / PRE, 2),
             "continued_per_year_after": round(sum(x[2] for x in L if x[1]) / max(k, 1) / POST, 2)}
        res["groups"][grp] = r
        rows.append([grp] + list(r.values()))
        print(f"  {grp:12} {r}")
    for lab, c in ctrl.items():
        den = sum(Tdist[T] for T in Tdist if c[T])
        r = {"pair_years": sum(len(c[T]) for T in Tdist),
             "pct": round(100 * sum(Tdist[T] * sum(1 for x in c[T] if x[0]) / len(c[T]) for T in Tdist if c[T]) / den, 1),
             "per_year_before": round(sum(Tdist[T] * sum(x[2] for x in c[T]) / len(c[T]) for T in Tdist if c[T]) / den / PRE, 2),
             "per_year_after": round(sum(Tdist[T] * sum(x[1] for x in c[T]) / len(c[T]) for T in Tdist if c[T]) / den / POST, 2)}
        res["controls"][lab] = r
        rows.append(["control_" + lab, r["pair_years"], "", "", r["pct"], "", "", r["per_year_before"], r["per_year_after"]])
        print(f"  Kontrolle {lab}: {r}")
    with open(config.TABLES / "b_tie_relocation.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["group", "ties", "movers", "continued", "pct", "lo", "hi", "joint_per_year_before",
                     "joint_per_year_after", "dropped_inactive", "continued_per_year_before",
                     "continued_per_year_after"])
        wr.writerows(rows)
    _save("tie_relocation", res)
    return res


if __name__ == "__main__":
    d = _load()
    print("[Paper v5] Kohorten neuer Kooperationen"); cohorts(d)
    print("[Paper v5] Bindungen nach einem Ortswechsel"); relocation(d)
