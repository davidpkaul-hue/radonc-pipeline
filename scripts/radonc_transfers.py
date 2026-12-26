"""Modul 6 — Transfermarkt / Berufungen.

Akademische Mobilität der Radonc-Senioren: wer wechselt von wo nach wo?

Methode (Wissensbasis 4.10): Spell-basierte Wechsel-Erkennung. Pro Person die
Stadt-Historie aus ihren paper-spezifischen Radonc-Affiliationen (alle
Autorenpositionen). Eine Stadt zählt als „Station" nur mit >= MIN_PAPERS Papern
(filtert Gast-/Kooperationsaffiliationen). Stationen werden zeitlich geordnet;
jeder Übergang Station_i -> Station_{i+1} ist ein Wechsel.

Identität: nur Personen im Senior-Set (author-id), gegen Homonym-Probleme (P2).
Zeitfenster für die Wechsel-Erkennung ab DENSE_DATA_FROM (Datenlage dicht genug).

Schreibt:
  outputs/tables/transfers_net.csv     je Stadt: Export / Import / Saldo
  outputs/tables/transfer_edges.csv    Top-Flüsse Stadt -> Stadt
  outputs/tables/transfer_moves.csv    namentliche Wechsel (Person, von, nach, Jahr)
  outputs/figures/transfers_net.png     Netto-Saldo je Stadt (Exporteure/Importeure)

Aufruf:  python radonc_transfers.py
"""
from __future__ import annotations

import csv
from collections import Counter, defaultdict
from statistics import median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import config
import radonc_common as rc
import radonc_geo as g

MIN_PAPERS = 2          # >= 2 Paper pro Station, sonst Gast-Affiliation
TOP_NET = 18            # Städte im Saldo-Diagramm


def person_timelines() -> dict:
    """author-id -> {name, city -> [years]} aus Radonc-Strings (alle Positionen)."""
    sid, _ = g.load_senior_set()
    tl = defaultdict(lambda: {"name": "", "cities": defaultdict(list)})
    for w in rc.read_jsonl("refs.jsonl"):
        y = w.get("publication_year")
        if y is None:
            continue
        for a in w.get("authorships", []):
            au = a.get("author") or {}
            aid = au.get("id")
            if aid not in sid:
                continue
            cities = g.author_cities(a)        # strikte Radonc-Städte dieser Zeile
            if not cities:
                continue
            rec = tl[aid]
            rec["name"] = au.get("display_name", rec["name"])
            for c in cities:
                rec["cities"][c].append(y)
    return tl


def detect_moves(tl: dict) -> list[dict]:
    """Pro Person die zeitlich geordneten Stationen (>=MIN_PAPERS) -> Wechsel."""
    moves = []
    for aid, rec in tl.items():
        stations = {c: ys for c, ys in rec["cities"].items() if len(ys) >= MIN_PAPERS}
        if len(stations) < 2:
            continue
        # nach Median-Jahr ordnen (Spell-Reihenfolge)
        order = sorted(stations, key=lambda c: median(stations[c]))
        for src, dst in zip(order, order[1:]):
            yr = min(stations[dst])                 # ~ Ankunftsjahr
            if yr < config.DENSE_DATA_FROM:          # nur dichte Datenlage
                continue
            if median(stations[dst]) <= median(stations[src]):
                continue
            moves.append({"person": rec["name"], "von": src, "nach": dst,
                          "jahr": yr, "n_vor": len(stations[src]),
                          "n_nach": len(stations[dst])})
    return moves


def aggregate(moves: list[dict]):
    out = Counter()       # Stadt -> Exporte
    inn = Counter()       # Stadt -> Importe
    edges = Counter()     # (von, nach) -> Anzahl
    for m in moves:
        out[m["von"]] += 1
        inn[m["nach"]] += 1
        edges[(m["von"], m["nach"])] += 1
    cities = set(out) | set(inn)
    net = {c: inn[c] - out[c] for c in cities}      # + = Importeur, - = Exporteur
    return out, inn, net, edges


def write_tables(out, inn, net, edges, moves):
    p1 = config.TABLES / "transfers_net.csv"
    with open(p1, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["stadt", "land", "export", "import", "saldo"])
        for c in sorted(net, key=lambda c: net[c]):
            wr.writerow([c, config.country_of(c), out[c], inn[c], net[c]])
    p2 = config.TABLES / "transfer_edges.csv"
    with open(p2, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["von", "nach", "anzahl"])
        for (a, b), n in edges.most_common():
            wr.writerow([a, b, n])
    p3 = config.TABLES / "transfer_moves.csv"
    with open(p3, "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=["person", "von", "nach", "jahr",
                                           "n_vor", "n_nach"])
        wr.writeheader()
        wr.writerows(sorted(moves, key=lambda m: m["jahr"]))
    print(f"[Modul 6] Tabellen -> {p1.name}, {p2.name}, {p3.name}")


def plot_net(net, out: str = "transfers_net.png"):
    items = sorted(net.items(), key=lambda kv: kv[1])
    items = items[:TOP_NET // 2] + items[-TOP_NET // 2:]      # größte Ex- + Importeure
    items = sorted(set(items), key=lambda kv: kv[1])
    cities = [c for c, _ in items]
    vals = [v for _, v in items]
    colors = ["#c0392b" if v < 0 else "#2e7d32" for v in vals]
    fig, ax = plt.subplots(figsize=(9, 8))
    ax.barh(cities, vals, color=colors)
    ax.axvline(0, color="#333", lw=0.8)
    ax.set_xlabel("Netto-Saldo (Import − Export)   ·   rot = Exporteur, grün = Importeur")
    ax.set_title(f"DACH-Radioonkologie — Transfermarkt-Saldo je Standort "
                 f"(ab {config.DENSE_DATA_FROM})")
    fig.tight_layout()
    fig.savefig(config.FIGURES / out, dpi=150)
    plt.close(fig)
    print(f"[Modul 6] Abbildung -> {config.FIGURES / out}")


if __name__ == "__main__":
    tl = person_timelines()
    moves = detect_moves(tl)
    out, inn, net, edges = aggregate(moves)
    write_tables(out, inn, net, edges, moves)
    plot_net(net)
    print(f"\n{len(moves)} Wechsel / {len(set(m['person'] for m in moves))} Personen")
    print("\nGrößte Netto-Exporteure (Talent-Quellen):")
    for c, v in sorted(net.items(), key=lambda kv: kv[1])[:6]:
        print(f"  {c:<12} Saldo {v:+d}  (raus {out[c]}, rein {inn[c]})")
    print("\nGrößte Netto-Importeure:")
    for c, v in sorted(net.items(), key=lambda kv: -kv[1])[:6]:
        print(f"  {c:<12} Saldo {v:+d}  (raus {out[c]}, rein {inn[c]})")
    print("\nTop-Flüsse:")
    for (a, b), n in edges.most_common(8):
        print(f"  {a} -> {b}: {n}")
