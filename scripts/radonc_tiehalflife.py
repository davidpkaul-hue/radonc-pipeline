"""Modul 13 — Halbwertszeit von Kooperationen (Kaplan-Meier).

Aggregierte, anonyme Survival-Analyse der Co-Autoren-Bindungen zwischen
Senior:innen. Eine Bindung entsteht beim ersten gemeinsamen Paper; ihre
„Lebensdauer" ist die Spanne bis zum letzten gemeinsamen Paper.

  Event (Auflösung): nach dem letzten gemeinsamen Paper bleiben BEIDE aktiv
      (je >= MIN_AFTER Paper) und es folgt >= GAP_END Jahre nichts Gemeinsames.
  Zensiert: letztes gemeinsames Paper zu nah am Korpus-Ende (Bindung evtl. noch
      aktiv) ODER eine Person wird inaktiv (Auflösung nicht durch tie decay).

Kaplan-Meier -> Survival-Kurve S(t) und Median (Halbwertszeit). Stratifiziert
nach Bindungsstärke (Zahl gemeinsamer Paper). Keine Personennennung.

Schreibt:
  outputs/tables/tie_survival.csv
  outputs/figures/tie_halflife.png

Aufruf:  python radonc_tiehalflife.py
"""
from __future__ import annotations

import csv
from collections import Counter, defaultdict
from itertools import combinations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import config
import radonc_common as rc
import radonc_geo as g

MAX_SENIORS = 20
MIN_JOINT = 3            # >= 3 gemeinsame Paper = "echte" Bindung
GAP_END = 5             # Jahre ohne gemeinsames Paper bis Korpus-Ende -> aufgelöst
MIN_AFTER = 3           # beide danach so viele eigene Paper (sonst zensiert)
MAX_YEAR = 2025


def build_ties():
    sid, _ = g.load_senior_set()
    paper_years = defaultdict(list)
    pair_years = defaultdict(list)
    for w in rc.read_jsonl("refs.jsonl"):
        y = w.get("publication_year")
        if y is None:
            continue
        present = [au.get("id") for a in w.get("authorships", [])
                   if (au := a.get("author") or {}).get("id") in sid]
        present = list(dict.fromkeys(present))
        for aid in present:
            paper_years[aid].append(y)
        if 2 <= len(present) <= MAX_SENIORS:
            for u, v in combinations(sorted(present), 2):
                pair_years[(u, v)].append(y)

    ties = []     # (duration, event, strength)
    for (u, v), ys in pair_years.items():
        if len(ys) < MIN_JOINT:
            continue
        first, last = min(ys), max(ys)
        dur = last - first
        after_u = sum(1 for p in paper_years[u] if p > last)
        after_v = sum(1 for p in paper_years[v] if p > last)
        dissolved = (MAX_YEAR - last >= GAP_END) and after_u >= MIN_AFTER \
            and after_v >= MIN_AFTER
        ties.append((dur, 1 if dissolved else 0, len(ys)))
    return ties


def kaplan_meier(ties):
    """ties: Liste (duration, event, strength). Rückgabe: [(t, S(t))]."""
    durations = [d for d, _, _ in ties]
    event_times = sorted({d for d, e, _ in ties if e == 1})
    surv, S = [(0, 1.0)], 1.0
    for t in event_times:
        n_risk = sum(1 for d in durations if d >= t)
        d_i = sum(1 for d, e, _ in ties if d == t and e == 1)
        if n_risk:
            S *= (1 - d_i / n_risk)
        surv.append((t, S))
    return surv


def median_surv(surv):
    for t, s in surv:
        if s <= 0.5:
            return t
    return None


def run():
    ties = build_ties()
    n_ev = sum(e for _, e, _ in ties)
    surv = kaplan_meier(ties)
    half = median_surv(surv)
    print(f"[Modul 13] {len(ties)} Bindungen (>= {MIN_JOINT} gem. Paper), "
          f"{n_ev} aufgelöst, {len(ties)-n_ev} zensiert")
    print(f"  Halbwertszeit (Median-Lebensdauer): {half} Jahre")

    # Stratifizierung nach Stärke
    strata = {"3-4 Paper": lambda s: 3 <= s <= 4,
              "5-9 Paper": lambda s: 5 <= s <= 9,
              ">=10 Paper": lambda s: s >= 10}
    strat_surv = {}
    for lab, f in strata.items():
        sub = [t for t in ties if f(t[2])]
        if sub:
            sv = kaplan_meier(sub)
            strat_surv[lab] = (sv, median_surv(sv), len(sub))
            print(f"  {lab}: n={len(sub)}, Halbwertszeit "
                  f"{median_surv(sv)} J")

    # CSV
    p = config.TABLES / "tie_survival.csv"
    with open(p, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["t_jahre", "S_gesamt"])
        for t, s in surv:
            wr.writerow([t, round(s, 4)])
    print(f"[Modul 13] Tabelle -> {p.name}")

    # Figur
    fig, ax = plt.subplots(figsize=(10, 6.5))
    xs = [t for t, _ in surv]; ys = [s for _, s in surv]
    ax.step(xs, ys, where="post", color="#1f4e79", lw=2.6, label=f"alle (n={len(ties)})")
    for lab, (sv, med, n) in strat_surv.items():
        ax.step([t for t, _ in sv], [s for _, s in sv], where="post", lw=1.8,
                alpha=0.8, label=f"{lab} (n={n})")
    if half is not None:
        ax.axhline(0.5, color="#999", ls=":", lw=1)
        ax.axvline(half, color="#c0392b", ls=":", lw=1)
        ax.text(half + 0.3, 0.52, f"Halbwertszeit ≈ {half} J", color="#c0392b")
    ax.set_xlabel("Jahre seit Beginn der Kooperation")
    ax.set_ylabel("Anteil noch aktiver Bindungen  S(t)")
    ax.set_ylim(0, 1)
    ax.set_title("DACH-Radioonkologie — Lebensdauer von Forschungs-Kooperationen\n"
                 "(Kaplan-Meier, Senior-Paare, anonymisiert)")
    ax.legend(); ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(config.FIGURES / "tie_halflife.png", dpi=150)
    plt.close(fig)
    print(f"[Modul 13] Abbildung -> tie_halflife.png")


if __name__ == "__main__":
    run()
