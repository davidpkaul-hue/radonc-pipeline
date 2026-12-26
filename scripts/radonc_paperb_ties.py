"""Paper B — sagt ein intensiver Beginn eine längere Zusammenarbeit voraus?

Landmark-Analyse der Kooperationen zwischen Senioren (Personen, nicht Profile).

Das bisherige Bild (Modul 19: Überleben nach Zahl der gemeinsamen Artikel über die
GANZE Lebensdauer) ist zirkulär: Wer viele gemeinsame Artikel hat, hat dafür lange
gebraucht. Hier wird die Intensität deshalb nur im Startfenster gemessen (Jahr des
ersten gemeinsamen Artikels und die zwei Folgejahre), und das Überleben wird erst
ab dem Ende dieses Fensters verfolgt, nur für Paare, die dann noch zusammenarbeiten.

Kohorte: alle Paare von Senioren mit einem ersten gemeinsamen Artikel ab FIRST_FROM
(vorher ist der Beginn links abgeschnitten, weil der Korpus 2000 anfängt) und mit
vollständig beobachtetem Startfenster. Keine Mindestzahl gemeinsamer Artikel, denn
auch die wäre eine Bedingung an die Zukunft.

Zwei Fragen:
  1. Fortsetzung: Wie viele Paare schreiben NACH dem Startfenster noch einen
     gemeinsamen Artikel (nur Paare, bei denen beide danach weiter publizieren)?
  2. Dauer danach: Kaplan-Meier ab Ende des Startfensters, nach Intensität im
     Startfenster; Auflösung wie in Modul 13/19 definiert.

Schreibt outputs/tables/b_tie_landmark.csv, b_tie_landmark_km.csv und den
Schlüssel "tie_landmark" in paper_b_numbers.json.
"""
from __future__ import annotations

import csv
import math
import random
from collections import defaultdict
from itertools import combinations

import config
import radonc_common as rc
import radonc_geo as g
import radonc_tiehalflife as th
from radonc_paperb import _save, wilson
from radonc_persons import person_map

WINDOW = 3             # Startfenster: Jahr des ersten gemeinsamen Artikels + 2 Folgejahre
FIRST_FROM = 2003      # frühere Starts sind links abgeschnitten (Korpus ab 2000)
CONT_UNTIL = 2015      # für Frage 1: Start bis hierhin, damit >= 8 Jahre Nachlauf bleiben
BOOT, SEED = 1000, 42
STRATA = [("1 joint paper", lambda k: k == 1), ("2 joint papers", lambda k: k == 2),
          ("3-4 joint papers", lambda k: 3 <= k <= 4), (">=5 joint papers", lambda k: k >= 5)]


def pairs() -> list[dict]:
    canon = person_map()
    sid, _ = g.load_senior_set()
    paper_years, pair_years = defaultdict(list), defaultdict(list)
    for w in rc.read_jsonl("refs.jsonl"):
        y = w.get("publication_year")
        if y is None:
            continue
        present = []
        for a in w.get("authorships", []):
            aid = (a.get("author") or {}).get("id")
            if aid in sid:
                present.append(canon[aid])
        present = list(dict.fromkeys(present))
        for p in present:
            paper_years[p].append(y)
        if 2 <= len(present) <= th.MAX_SENIORS:
            for u, v in combinations(sorted(present), 2):
                pair_years[(u, v)].append(y)
    out = []
    for (u, v), ys in sorted(pair_years.items()):
        first, last = min(ys), max(ys)
        end = first + WINDOW - 1                      # letztes Jahr des Startfensters
        if first < FIRST_FROM or end > th.MAX_YEAR:
            continue
        both_active_after = lambda yr: (sum(1 for p in paper_years[u] if p > yr) >= th.MIN_AFTER
                                        and sum(1 for p in paper_years[v] if p > yr) >= th.MIN_AFTER)
        dissolved = (th.MAX_YEAR - last >= th.GAP_END) and both_active_after(last)
        out.append({"first": first, "last": last, "early": sum(1 for y in ys if y <= end),
                    "total": len(ys), "continued": last > end, "dissolved": dissolved,
                    "active_after_window": both_active_after(end)})
    return out


def logrank(groups: list[list[tuple]]) -> tuple[float, int]:
    """Mehrgruppen-Logrank. groups: je Gruppe Liste (zeit, ereignis). -> (chi2, df)"""
    times = sorted({t for grp in groups for t, e in grp if e})
    k = len(groups)
    O = [0.0] * k
    E = [0.0] * k
    V = [[0.0] * k for _ in range(k)]
    for t in times:
        n = [sum(1 for tt, _ in grp if tt >= t) for grp in groups]
        d = [sum(1 for tt, e in grp if tt == t and e) for grp in groups]
        N, D = sum(n), sum(d)
        if N < 2:
            continue
        for i in range(k):
            O[i] += d[i]
            E[i] += D * n[i] / N
            for j in range(k):
                V[i][j] += (D * (N - D) / (N - 1)) * (n[i] / N) * ((1 if i == j else 0) - n[j] / N)
    # letzte Gruppe weglassen, (O-E)' V^-1 (O-E)
    import numpy as np
    z = np.array([O[i] - E[i] for i in range(k - 1)])
    Vm = np.array([[V[i][j] for j in range(k - 1)] for i in range(k - 1)])
    return float(z @ np.linalg.solve(Vm, z)), k - 1


def chi2_p(x: float, df: int) -> float:
    from scipy.stats import chi2
    return float(chi2.sf(x, df))


def run() -> dict:
    P = pairs()
    rng = random.Random(SEED)
    res = {"window_years": WINDOW, "first_from": FIRST_FROM, "pairs": len(P), "strata": {}}
    rows, km_rows, groups = [], [], []
    for name, cond in STRATA:
        S = [p for p in P if cond(p["early"])]
        # Frage 1: Fortsetzung nach dem Startfenster
        C = [p for p in S if p["first"] <= CONT_UNTIL and p["active_after_window"]]
        k = sum(1 for p in C if p["continued"])
        lo, hi = wilson(k, len(C))
        # Frage 2: Dauer ab Ende des Startfensters, nur fortgesetzte Paare
        L = [(p["last"] - (p["first"] + WINDOW - 1), 1 if p["dissolved"] else 0, p["early"])
             for p in S if p["continued"]]
        surv = th.kaplan_meier(L)
        from radonc_dynamics import surv_at
        s10, meds = [], []
        for _ in range(BOOT):
            sub = [L[rng.randrange(len(L))] for _ in L]
            sv = th.kaplan_meier(sub)
            s10.append(surv_at(sv, 10)); meds.append(th.median_surv(sv))
        s10.sort()
        reached = sorted(m for m in meds if m is not None)
        r = {"pairs": len(S), "cont_n": len(C), "cont_k": k,
             "cont_pct": round(100 * k / len(C), 1), "cont_lo": round(lo, 1), "cont_hi": round(hi, 1),
             "landmark_n": len(L), "events": sum(e for _, e, _ in L),
             "median_after": th.median_surv(surv),
             "median_lo": reached[int(0.025 * len(reached))] if len(reached) >= 0.975 * BOOT else None,
             "median_hi": reached[int(0.975 * BOOT) - 1] if len(reached) >= 0.975 * BOOT else None,
             "s10": round(100 * surv_at(surv, 10), 1), "s10_lo": round(100 * s10[int(0.025 * BOOT)], 1),
             "s10_hi": round(100 * s10[int(0.975 * BOOT) - 1], 1)}
        res["strata"][name] = r
        groups.append([(t, e) for t, e, _ in L])
        rows.append([name] + list(r.values()))
        km_rows += [[name, t, round(s, 4)] for t, s in surv]
        print(f"  {name:<18} Paare {len(S):>5} | Fortsetzung {k}/{len(C)} = {r['cont_pct']}% "
              f"({r['cont_lo']}-{r['cont_hi']}) | ab Fenster: n={len(L)}, Ereignisse {r['events']}, "
              f"Median {r['median_after']} [{r['median_lo']}, {r['median_hi']}], "
              f"nach 10 J. aktiv {r['s10']}% ({r['s10_lo']}-{r['s10_hi']})")
    x, df = logrank(groups)
    res["logrank_chi2"], res["logrank_df"], res["logrank_p"] = round(x, 1), df, chi2_p(x, df)
    # Trend der Fortsetzung über die Strata (Cochran-Armitage, Scores 1..4)
    ks = [res["strata"][n]["cont_k"] for n, _ in STRATA]
    ns = [res["strata"][n]["cont_n"] for n, _ in STRATA]
    N, K = sum(ns), sum(ks)
    pbar = K / N
    sc = list(range(1, len(ns) + 1))
    tbar = sum(s * n for s, n in zip(sc, ns)) / N
    z = sum((s - tbar) * (k - n * pbar) for s, k, n in zip(sc, ks, ns)) / math.sqrt(
        pbar * (1 - pbar) * sum(n * (s - tbar) ** 2 for s, n in zip(sc, ns)))
    res["cont_trend_z"], res["cont_trend_p"] = round(z, 1), math.erfc(abs(z) / math.sqrt(2))
    print(f"  Logrank über die vier Gruppen: chi2 = {x:.1f}, df = {df}, p = {res['logrank_p']:.2g}; "
          f"Trend der Fortsetzung: z = {z:.1f}, p = {res['cont_trend_p']:.2g}")
    with open(config.TABLES / "b_tie_landmark.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["early_intensity"] + list(next(iter(res["strata"].values())).keys()))
        wr.writerows(rows)
    with open(config.TABLES / "b_tie_landmark_km.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["stratum", "years_after_window", "S"])
        wr.writerows(km_rows)
    _save("tie_landmark", res)
    return res


if __name__ == "__main__":
    print(f"[Paper B] Landmark-Analyse der Bindungen (Startfenster {WINDOW} Jahre, Start ab {FIRST_FROM})")
    run()
