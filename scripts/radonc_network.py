"""Modul 7 — Co-Autoren-Netzwerk + Communities („Lager"/Schulen).

Baut den Co-Autoren-Graphen der Radonc-Senioren (Knoten = Senior:in im
Senior-Set, Kante = Zahl gemeinsamer Paper), findet Communities mit Louvain
(deterministisch, seed=42) und labelt jede Community nach ihren dominanten
Städten und Personen.

Nur Senioren als Knoten -> saubere Identität (gegen Homonyme). Paper mit sehr
vielen Senioren (Konsortien/Leitlinien) werden gedeckelt, sonst dominieren
Mega-Cliquen. Schwache Kanten (< MIN_EDGE gemeinsame Paper) werden entfernt,
dann die größte Zusammenhangskomponente betrachtet.

Schreibt:
  outputs/tables/network_nodes.csv        Knoten: Person, Stadt, Community, Grad
  outputs/tables/network_communities.csv  je Community: Größe, Top-Städte/Personen
  outputs/figures/network_communities.png  Graph, nach Community gefärbt

Aufruf:  python radonc_network.py
"""
from __future__ import annotations

import csv
from collections import Counter, defaultdict
from itertools import combinations

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import networkx as nx
import community as community_louvain

import config
import radonc_common as rc
import radonc_geo as g

MAX_SENIORS_PER_PAPER = 25     # größere Autorenlisten (Konsortien) ignorieren
MIN_EDGE = 2                   # Kante nur bei >= 2 gemeinsamen Papern
SEED = 42
TOP_COMMUNITIES = 8            # so viele Communities farbig (Rest grau)


def build() -> tuple[nx.Graph, dict]:
    sid, _ = g.load_senior_set()
    name = {}                              # id -> display_name
    city_ct = defaultdict(Counter)         # id -> Counter(city)
    papers = Counter()                     # id -> #Paper
    edges = Counter()                      # (id,id) -> gemeinsame Paper

    for w in rc.read_jsonl("refs.jsonl"):
        present = []
        for a in w.get("authorships", []):
            au = a.get("author") or {}
            aid = au.get("id")
            if aid in sid:
                present.append(aid)
                name[aid] = au.get("display_name", name.get(aid, aid))
                for c in g.author_cities(a):
                    city_ct[aid][c] += 1
        present = list(dict.fromkeys(present))      # dedup, Reihenfolge egal
        for aid in present:
            papers[aid] += 1
        if 2 <= len(present) <= MAX_SENIORS_PER_PAPER:
            for u, v in combinations(sorted(present), 2):
                edges[(u, v)] += 1

    G = nx.Graph()
    for (u, v), wgt in edges.items():
        if wgt >= MIN_EDGE:
            G.add_edge(u, v, weight=wgt)
    # größte Komponente
    if G.number_of_nodes():
        giant = max(nx.connected_components(G), key=len)
        G = G.subgraph(giant).copy()
    attrs = {"name": name, "city": {i: top_city(city_ct[i]) for i in G.nodes()},
             "papers": papers}
    return G, attrs


def top_city(ct: Counter) -> str:
    """Häufigste Stadt eines Profils; bei Gleichstand alphabetisch (damit das
    Ergebnis nicht von der Hash-Reihenfolge des Python-Prozesses abhängt)."""
    if not ct:
        return "?"
    return min(ct.items(), key=lambda kv: (-kv[1], kv[0]))[0]


def detect(G: nx.Graph) -> dict:
    part = community_louvain.best_partition(G, weight="weight", random_state=SEED)
    mod = community_louvain.modularity(part, G, weight="weight")
    print(f"[Modul 7] {G.number_of_nodes()} Knoten, {G.number_of_edges()} Kanten, "
          f"{len(set(part.values()))} Communities, Modularität {mod:.2f}")
    return part


def summarize(G, attrs, part) -> list[dict]:
    members = defaultdict(list)
    for node, com in part.items():
        members[com].append(node)
    deg = dict(G.degree(weight="weight"))
    rows = []
    for com, nodes in sorted(members.items(), key=lambda kv: -len(kv[1])):
        cities = Counter(attrs["city"][n] for n in nodes)
        hubs = sorted(nodes, key=lambda n: -deg[n])[:5]
        rows.append({
            "community": com,
            "groesse": len(nodes),
            "top_staedte": ", ".join(f"{c}({n})" for c, n in cities.most_common(3)),
            "top_personen": ", ".join(attrs["name"][n] for n in hubs),
        })
    return rows


def write_tables(G, attrs, part, comm_rows):
    deg = dict(G.degree(weight="weight"))
    p1 = config.TABLES / "network_nodes.csv"
    with open(p1, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["person", "stadt", "community", "grad_gewichtet", "paper"])
        for n in sorted(G.nodes(), key=lambda n: (part[n], -deg[n])):
            wr.writerow([attrs["name"][n], attrs["city"][n], part[n],
                         deg[n], attrs["papers"][n]])
    p2 = config.TABLES / "network_communities.csv"
    with open(p2, "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(comm_rows[0].keys()))
        wr.writeheader()
        wr.writerows(comm_rows)
    print(f"[Modul 7] Tabellen -> {p1.name}, {p2.name}")


def plot(G, attrs, part, out: str = "network_communities.png"):
    big = [c for c, _ in Counter(part.values()).most_common(TOP_COMMUNITIES)]
    cmap = plt.get_cmap("tab10")
    col = {c: cmap(i) for i, c in enumerate(big)}
    node_col = [col.get(part[n], "#cccccc") for n in G.nodes()]
    deg = dict(G.degree(weight="weight"))
    sizes = [20 + 3 * deg[n] ** 0.5 for n in G.nodes()]

    pos = nx.spring_layout(G, weight="weight", seed=SEED, k=0.6, iterations=120)
    fig, ax = plt.subplots(figsize=(14, 12))
    nx.draw_networkx_edges(G, pos, alpha=0.05, ax=ax)
    nx.draw_networkx_nodes(G, pos, node_color=node_col, node_size=sizes,
                           linewidths=0, ax=ax)
    # je Top-Community den größten Hub labeln (mit Stadt, hinterlegt)
    for c in big:
        nodes = [n for n in G.nodes() if part[n] == c]
        if nodes:
            hub = max(nodes, key=lambda n: deg[n])
            ax.text(*pos[hub], f"{attrs['name'][hub]}\n({attrs['city'][hub]})",
                    fontsize=8.5, fontweight="bold", ha="center", va="center",
                    bbox=dict(boxstyle="round,pad=0.2", fc="white", ec="none",
                              alpha=0.8))
    ax.set_title("DACH-Radioonkologie — Co-Autoren-Netzwerk der Senioren "
                 "(Louvain-Communities)")
    ax.axis("off")
    fig.tight_layout()
    fig.savefig(config.FIGURES / out, dpi=150)
    plt.close(fig)
    print(f"[Modul 7] Abbildung -> {config.FIGURES / out}")


if __name__ == "__main__":
    G, attrs = build()
    part = detect(G)
    rows = summarize(G, attrs, part)
    write_tables(G, attrs, part, rows)
    plot(G, attrs, part)
    print("\nGrößte Communities (Lager):")
    for r in rows[:8]:
        print(f"  C{r['community']:>2} (n={r['groesse']:>3}): {r['top_staedte']:<32} "
              f"| {r['top_personen']}")
