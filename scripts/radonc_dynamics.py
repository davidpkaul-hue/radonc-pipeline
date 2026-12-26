"""Modul 19 — Mobilität und Beständigkeit auf Personenebene (für Paper C).

Rechnet Modul 6 (Transfermarkt) und Modul 13 (Kooperations-Halbwertszeit) neu,
aber auf verschmolzenen Personen statt auf OpenAlex-Autorenprofilen
(radonc_persons.person_map). Alle Ausgaben sind aggregiert, ohne Personennamen.
Die Profil-Variante wird zum Vergleich mitgerechnet; die Outputs der Module 6
und 13 werden nicht überschrieben.

Schreibt:
  outputs/tables/mobility_persons_net.csv       je Stadt: Export / Import / Saldo (intern)
  outputs/tables/mobility_persons_net_public.csv  nur Städte mit >= 5 beteiligten Personen
  outputs/tables/mobility_persons_summary.csv   Kennzahlen, Profile vs. Personen
  outputs/tables/tie_survival_persons.csv       Kaplan-Meier-Kurven (lang)
  outputs/figures/en/c_mobility_net.png
  outputs/figures/en/c_tie_survival.png

Aufruf:  python radonc_dynamics.py
"""
from __future__ import annotations

import csv
import random
from collections import Counter, defaultdict
from itertools import combinations
from statistics import median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker

import config
import radonc_common as rc
import radonc_geo as g
import radonc_tiehalflife as th
import radonc_transfers as tr
from radonc_network_profile import _en
from radonc_persons import person_map

FIG_EN = config.FIGURES / "en"
BOOT, SEED = 1000, 42
LAG_YEARS = 3           # Publikations-Nachlauf nach einem Ortswechsel (primär)
LAG_SENS = (1, 2, 3, 5)  # Sensitivität
LAST_FULL_YEAR = 2025   # letztes vollständiges Datenjahr (2026 nur bis Juni)
MIN_PERSONS = 5         # Veröffentlichungsschwelle: jede berichtete Zahl >= 5 Personen
STRATA = {"3-4 joint papers": lambda s: 3 <= s <= 4,
          "5-9 joint papers": lambda s: 5 <= s <= 9,
          ">=10 joint papers": lambda s: s >= 10}


# ---------------------------------------------------------------- Mobilität
def timelines(canon=None) -> dict:
    sid, _ = g.load_senior_set()
    tl = defaultdict(lambda: defaultdict(list))
    for w in rc.read_jsonl("refs.jsonl"):
        y = w.get("publication_year")
        if y is None:
            continue
        for a in w.get("authorships", []):
            aid = (a.get("author") or {}).get("id")
            if aid not in sid:
                continue
            for c in g.author_cities(a):
                tl[canon[aid] if canon else aid][c].append(y)
    return tl


def detect(tl: dict) -> list[dict]:
    """Logik identisch zu radonc_transfers.detect_moves, aber mit Personen-Schlüssel."""
    moves = []
    for key in sorted(tl):
        stations = {c: ys for c, ys in tl[key].items() if len(ys) >= tr.MIN_PAPERS}
        if len(stations) < 2:
            continue
        # deterministische Reihenfolge auch bei gleichem Median-Jahr (das Original
        # in Modul 6 hängt dort von der Hash-Reihenfolge ab)
        order = sorted(stations, key=lambda c: (median(stations[c]), min(stations[c]), c))
        for src, dst in zip(order, order[1:]):
            yr = min(stations[dst])
            if yr < config.DENSE_DATA_FROM:
                continue
            if median(stations[dst]) <= median(stations[src]):
                continue
            moves.append({"key": key, "von": src, "nach": dst, "jahr": yr,
                          "src_years": stations[src]})
    for m in moves:
        m["parallel"] = is_parallel(m, LAG_YEARS)
        m["relocation"] = is_relocation(m, LAG_YEARS)
    return moves


def is_parallel(m: dict, lag: int) -> bool:
    """Parallel-Affiliation statt Ortswechsel: Die Herkunftsstadt wird auch mehr
    als `lag` Jahre nach der Ankunft noch auf >= MIN_PAPERS Papern genannt.
    Der Puffer fängt Arbeiten ab, die nach einem Wechsel noch unter der alten
    Adresse erscheinen."""
    return sum(1 for y in m["src_years"] if y > m["jahr"] + lag) >= tr.MIN_PAPERS


def is_relocation(m: dict, lag: int) -> bool:
    """Ortswechsel nur, wenn das Verschwinden der Herkunftsstadt beobachtbar ist:
    Ankunft plus Puffer muss im letzten vollständigen Datenjahr liegen. Spätere
    Wechsel sind rechtszensiert und werden weder als Ortswechsel noch als
    Parallel-Affiliation gezählt."""
    return m["jahr"] + lag <= LAST_FULL_YEAR and not is_parallel(m, lag)


def is_censored(m: dict, lag: int) -> bool:
    return m["jahr"] + lag > LAST_FULL_YEAR and not is_parallel(m, lag)


def mob_stats(moves: list[dict], n_units: int) -> dict:
    """Kennzahlen für alle Stationswechsel und für echte Ortswechsel (ohne
    Parallel-Affiliationen)."""
    out = {"units": n_units,
           "parallel": sum(1 for m in moves if m["parallel"]),
           "censored": sum(1 for m in moves if is_censored(m, LAG_YEARS)),
           "last_arrival_year": LAST_FULL_YEAR - LAG_YEARS}
    for lab, mv in (("station_changes", moves),
                    ("relocations", [m for m in moves if m["relocation"]])):
        cross = sum(1 for m in mv
                    if config.country_of(m["von"]) != config.country_of(m["nach"]))
        movers = len({m["key"] for m in mv})
        out[lab] = len(mv)
        out[lab + "_persons"] = movers
        out[lab + "_persons_pct"] = round(100 * movers / n_units, 1)
        out[lab + "_cross_border"] = cross
        out[lab + "_cross_border_pct"] = round(100 * cross / len(mv), 1) if mv else 0
    return out


# ------------------------------------------------------------ Kooperationen
def ties(canon=None) -> list[tuple]:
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
                present.append(canon[aid] if canon else aid)
        present = list(dict.fromkeys(present))
        for p in present:
            paper_years[p].append(y)
        if 2 <= len(present) <= th.MAX_SENIORS:
            for u, v in combinations(sorted(present), 2):
                pair_years[(u, v)].append(y)
    out = []
    for (u, v), ys in sorted(pair_years.items()):
        if len(ys) < th.MIN_JOINT:
            continue
        last = max(ys)
        dissolved = (th.MAX_YEAR - last >= th.GAP_END) \
            and sum(1 for p in paper_years[u] if p > last) >= th.MIN_AFTER \
            and sum(1 for p in paper_years[v] if p > last) >= th.MIN_AFTER
        out.append((last - min(ys), 1 if dissolved else 0, len(ys)))
    return out


def surv_at(surv, t):
    s = 1.0
    for tt, ss in surv:
        if tt <= t:
            s = ss
    return s


def km_summary(tt: list[tuple]) -> dict:
    surv = th.kaplan_meier(tt)
    rng = random.Random(SEED)
    meds, s10 = [], []
    for _ in range(BOOT):
        sub = [tt[rng.randrange(len(tt))] for _ in tt]
        sv = th.kaplan_meier(sub)
        meds.append(th.median_surv(sv))
        s10.append(surv_at(sv, 10))
    reached = sorted(m for m in meds if m is not None)
    lo = reached[int(0.025 * BOOT)] if len(reached) >= 0.975 * BOOT else (reached[int(0.025 * len(reached))] if reached else None)
    hi = reached[int(0.975 * BOOT) - 1] if len(reached) >= 0.975 * BOOT else None
    s10.sort()
    return {"n": len(tt), "events": sum(e for _, e, _ in tt), "surv": surv,
            "median": th.median_surv(surv), "median_lo": lo, "median_hi": hi,
            "s10": surv_at(surv, 10), "s10_lo": s10[int(0.025 * BOOT)],
            "s10_hi": s10[int(0.975 * BOOT) - 1]}


# -------------------------------------------------------------------- main
def run():
    canon = person_map()
    FIG_EN.mkdir(exist_ok=True)

    # Mobilität
    res = {}
    for lab, cm in (("author profiles", None), ("merged individuals", canon)):
        tl = timelines(cm)
        mv = detect(tl)
        res[lab] = (mob_stats(mv, len(tl)), mv)
        print(f"[Modul 19] Mobilität, {lab}: {res[lab][0]}")
    mv_all = res["merged individuals"][1]
    mv = [m for m in mv_all if m["relocation"]]            # primär: echte, beobachtbare Ortswechsel
    out, inn = Counter(m["von"] for m in mv), Counter(m["nach"] for m in mv)
    net = {c: inn[c] - out[c] for c in set(out) | set(inn)}
    o2, i2 = Counter(m["von"] for m in mv_all), Counter(m["nach"] for m in mv_all)
    with open(config.TABLES / "mobility_persons_net.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["city", "country", "departures", "arrivals", "net",
                     "net_incl_parallel_affiliations"])
        for c in sorted(set(net) | set(o2) | set(i2), key=lambda c: (net.get(c, 0), c)):
            wr.writerow([_en(c), config.country_of(c), out[c], inn[c], net.get(c, 0),
                         i2[c] - o2[c]])
    # Veröffentlichungsfassung: nur Städte, an deren Ortswechseln >= MIN_PERSONS Personen
    # beteiligt sind; alle übrigen werden zusammengefasst.
    pers = defaultdict(set)
    for m in mv:
        pers[m["von"]].add(m["key"]); pers[m["nach"]].add(m["key"])
    pub = {c: net.get(c, 0) for c in pers if len(pers[c]) >= MIN_PERSONS}
    rest = [c for c in pers if len(pers[c]) < MIN_PERSONS]
    with open(config.TABLES / "mobility_persons_net_public.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        # ohne Aufteilung in Zu- und Abgänge: einzelne Zellen lägen sonst unter der Schwelle
        wr.writerow(["city", "country", "persons_involved", "net"])
        for c in sorted(pub, key=lambda c: (pub[c], c)):
            wr.writerow([_en(c), config.country_of(c), len(pers[c]), pub[c]])
        wr.writerow([f"other cities (n = {len(rest)})", "", len({k for c in rest for k in pers[c]}),
                     sum(net.get(c, 0) for c in rest)])
    print(f"   Veröffentlichungsfassung: {len(pub)} Städte mit >= {MIN_PERSONS} Personen, {len(rest)} zusammengefasst")
    print("   ", sorted(((_en(c), len(pers[c]), out[c], inn[c], pub[c]) for c in pub), key=lambda x: x[4]))
    with open(config.TABLES / "mobility_sensitivity.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["definition", "moves", "persons", "cross_border", "cross_border_pct",
                     "largest_net_source", "net", "largest_net_destination", "net_dest"])
        defs = [(f"relocation, lag {L} y", [m for m in mv_all if is_relocation(m, L)])
                for L in LAG_SENS] + [("all station changes", mv_all)]
        for lab, sub in defs:
            o, i = Counter(m["von"] for m in sub), Counter(m["nach"] for m in sub)
            nn = {c: i[c] - o[c] for c in set(o) | set(i)}
            lo = min(nn.items(), key=lambda kv: (kv[1], kv[0]))
            hi = max(nn.items(), key=lambda kv: (kv[1], kv[0]))
            cr = sum(1 for m in sub if config.country_of(m["von"]) != config.country_of(m["nach"]))
            row = [lab, len(sub), len({m["key"] for m in sub}), cr, round(100 * cr / len(sub), 1),
                   _en(lo[0]), lo[1], _en(hi[0]), hi[1]]
            wr.writerow(row); print("   ", row)
    per = Counter("2010-2014" if m["jahr"] <= 2014 else "2015-2019" if m["jahr"] <= 2019 else "2020-2026" for m in mv)
    pairs = Counter((config.country_of(m["von"]), config.country_of(m["nach"])) for m in mv)
    print("   Wechsel nach Ankunftsperiode:", dict(sorted(per.items())))
    print("   Länderpaare:", dict(pairs.most_common()))
    print("   größte Netto-Abgeber:", sorted(net.items(), key=lambda kv: kv[1])[:6])
    print("   größte Netto-Empfänger:", sorted(net.items(), key=lambda kv: -kv[1])[:6])

    # Kooperationsdauer
    km = {}
    for lab, cm in (("author profiles", None), ("merged individuals", canon)):
        tt = ties(cm)
        km[lab] = {"all": km_summary(tt)}
        for s, f in STRATA.items():
            sub = [t for t in tt if f(t[2])]
            km[lab][s] = km_summary(sub)
        for k, v in km[lab].items():
            print(f"[Modul 19] Bindungen, {lab}, {k}: n={v['n']}, Ereignisse={v['events']}, "
                  f"Median={v['median']} [{v['median_lo']}, {v['median_hi']}], "
                  f"S(10)={v['s10']:.2f} [{v['s10_lo']:.2f}, {v['s10_hi']:.2f}]")

    with open(config.TABLES / "mobility_persons_summary.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["measure", "author profiles", "merged individuals"])
        a, b = res["author profiles"][0], res["merged individuals"][0]
        for k in a:
            wr.writerow([k, a[k], b[k]])
        for k in km["author profiles"]:
            for fld in ("n", "events", "median", "median_lo", "median_hi", "s10", "s10_lo", "s10_hi"):
                va, vb = km["author profiles"][k][fld], km["merged individuals"][k][fld]
                fmt = (lambda x: f"{x:.3f}" if isinstance(x, float) else x)
                wr.writerow([f"ties {k}: {fld}", fmt(va), fmt(vb)])
    with open(config.TABLES / "tie_survival_persons.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["stratum", "t_years", "S"])
        for k, v in km["merged individuals"].items():
            for t, s in v["surv"]:
                wr.writerow([k, t, round(s, 4)])

    # Abbildungen (englisch, ohne Namen)
    items = sorted(pub.items(), key=lambda kv: (kv[1], kv[0]))
    items = [kv for kv in items if kv[1] != 0]
    fig, ax = plt.subplots(figsize=(8, 7))
    ax.barh([_en(c) for c, _ in items], [v for _, v in items],
            color=["#c0392b" if v < 0 else "#2e7d32" for _, v in items])
    ax.axvline(0, color="#333", lw=0.8)
    ax.set_xlabel(f"Net balance of relocating senior investigators (arrivals minus departures), 2010–{LAST_FULL_YEAR - LAG_YEARS}")
    ax.grid(axis="x", alpha=0.3)
    ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    fig.tight_layout(); fig.savefig(FIG_EN / "c_mobility_net.png", dpi=200); plt.close(fig)

    fig, ax = plt.subplots(figsize=(9, 6))
    k = km["merged individuals"]
    ax.step([t for t, _ in k["all"]["surv"]], [s for _, s in k["all"]["surv"]], where="post",
            color="#1f4e79", lw=2.8, label=f"all ties (n = {k['all']['n']:,})")
    for s in STRATA:
        ax.step([t for t, _ in k[s]["surv"]], [x for _, x in k[s]["surv"]], where="post",
                lw=1.8, alpha=0.85, label=f"{s.replace('>=', '≥')} (n = {k[s]['n']:,})")
    ax.axhline(0.5, color="#999", ls=":", lw=1)
    ax.set_xlabel("Years since first joint paper")
    ax.set_ylabel("Proportion of collaborations still active")
    ax.set_ylim(0, 1.02); ax.set_xlim(0, 25); ax.legend(frameon=False); ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(FIG_EN / "c_tie_survival.png", dpi=200); plt.close(fig)
    print("[Modul 19] Tabellen und Abbildungen geschrieben")


if __name__ == "__main__":
    run()
