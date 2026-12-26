"""Paper B — Konsens-Partition des Senior-Netzwerks und Zeitscheiben.

Eine einzelne Louvain-Lösung hängt vom Zufalls-Seed ab. Hier wird deshalb die
Konsens-Partition berichtet (Lancichinetti und Fortunato 2012): 100 Louvain-Läufe,
Matrix der gemeinsamen Zuordnung, Schwelle 0,5, erneutes Clustern der Matrix bis
zur Konvergenz. Die Stabilität jeder Community ist der Anteil der Läufe, in denen
zwei ihrer Mitglieder gemeinsam eingeordnet wurden.

Schreibt nach outputs/tables/:
  network_nodes.csv, network_communities.csv   (Konsens-Partition, überschreibt Modul 7)
  network_community_profile.csv                 (Profil je Community, wie Modul 7b)
  b_network_consensus.csv                       (Kennzahlen, Vergleich mit Einzel-Seed)
  b_network_stability.csv                       (Stabilität je Community)
  b_network_slices.csv                          (zwei Zeitscheiben)
und cache/network_consensus.json (Partition, für die Abbildung).
"""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from itertools import combinations
from statistics import median

import networkx as nx
import numpy as np
import community as community_louvain

import config
import radonc_common as rc
import radonc_geo as g
import radonc_network as rn
import radonc_network_profile as rnp
from radonc_paperb import _save

N_RUNS = 100          # Louvain-Läufe für die Matrix der gemeinsamen Zuordnung
N_CONS = 30           # Läufe je Konsens-Runde
TAU = 0.5             # Schwelle der Konsens-Matrix
SLICES = ((2000, 2012), (2013, 2026))


def _labels(G, nodes, seed):
    p = community_louvain.best_partition(G, weight="weight", random_state=seed)
    return np.array([p[n] for n in nodes])


def coassignment(G, nodes, seeds):
    M = np.zeros((len(nodes), len(nodes)), dtype=np.float32)
    labs = []
    for s in seeds:
        lab = _labels(G, nodes, s)
        M += (lab[:, None] == lab[None, :])
        labs.append(lab)
    return M / len(seeds), labs


def consensus(G, n_runs=N_RUNS, n_cons=N_CONS, tau=TAU, max_rounds=10):
    """Rückgabe: (partition dict, D1 = Zuordnungsmatrix der ersten Runde, nodes,
    Einzel-Lösungen der ersten Runde, Zahl der Runden)."""
    nodes = sorted(G.nodes())
    D1, labs = coassignment(G, nodes, range(n_runs))
    D, rounds = D1.copy(), 1
    while True:
        D[D < tau] = 0
        np.fill_diagonal(D, 0)
        if np.all((D == 0) | (D >= 0.999)) or rounds >= max_rounds:
            break
        H = nx.Graph()
        H.add_nodes_from(nodes)
        ii, jj = np.nonzero(np.triu(D, 1))
        H.add_weighted_edges_from((nodes[i], nodes[j], float(D[i, j])) for i, j in zip(ii, jj))
        D, _ = coassignment(H, nodes, range(1000, 1000 + n_cons))
        rounds += 1
    H = nx.Graph()
    H.add_nodes_from(nodes)
    ii, jj = np.nonzero(np.triu(D, 1))
    H.add_edges_from((nodes[i], nodes[j]) for i, j in zip(ii, jj))
    comps = sorted(nx.connected_components(H), key=lambda c: (-len(c), min(c)))
    part = {n: k for k, comp in enumerate(comps) for n in comp}
    return part, D1, nodes, labs, rounds


def _ari(a, b):
    return rnp.ari(list(zip(a, b)))


def consensus_network():
    G, attrs = rn.build()
    part, D1, nodes, labs, rounds = consensus(G)
    idx = {n: i for i, n in enumerate(nodes)}
    lab_c = np.array([part[n] for n in nodes])
    mods = [community_louvain.modularity(dict(zip(nodes, map(int, l))), G, weight="weight")
            for l in labs]
    ncom = [len(set(l)) for l in labs]
    nbig = [sum(1 for v in Counter(l).values() if v >= 30) for l in labs]
    ari_c = [_ari(lab_c, l) for l in labs]
    rng_pairs = list(combinations(range(len(labs)), 2))[::25]
    ari_pair = [_ari(labs[i], labs[j]) for i, j in rng_pairs]
    mod_c = community_louvain.modularity(part, G, weight="weight")
    sizes = Counter(part.values())
    order = [c for c, _ in sorted(sizes.items(), key=lambda kv: (-kv[1], kv[0]))]
    print(f"[Paper B] Konsens: {G.number_of_nodes()} Knoten, {G.number_of_edges()} Kanten, "
          f"{len(sizes)} Communities ({sum(1 for v in sizes.values() if v >= 30)} mit >=30), "
          f"Modularität {mod_c:.3f}, {rounds} Runden")
    print(f"   {N_RUNS} Einzel-Läufe: Communities {min(ncom)}-{max(ncom)} "
          f"(häufigste {Counter(ncom).most_common(1)[0]}), Modularität {min(mods):.3f}-{max(mods):.3f}, "
          f"ARI gegen Konsens Median {median(ari_c):.2f} ({min(ari_c):.2f}-{max(ari_c):.2f}), "
          f"ARI untereinander Median {median(ari_pair):.2f}")

    # Stabilität je Community = mittlere gemeinsame Zuordnung ihrer Mitgliederpaare
    stab = {}
    for c in order:
        ix = [idx[n] for n in nodes if part[n] == c]
        sub = D1[np.ix_(ix, ix)]
        stab[c] = float((sub.sum() - len(ix)) / (len(ix) * (len(ix) - 1))) if len(ix) > 1 else 1.0
    # Kern: Mitglieder, die im Mittel in >= 80 % der Läufe mit ihrer Community gehen
    core = {}
    for c in order:
        ix = [idx[n] for n in nodes if part[n] == c]
        sub = D1[np.ix_(ix, ix)]
        per = (sub.sum(axis=1) - 1) / max(1, len(ix) - 1)
        core[c] = int((per >= 0.8).sum())

    # Tabellen von Modul 7 und 7b mit der Konsens-Partition neu schreiben
    rows = rn.summarize(G, attrs, part)
    rn.write_tables(G, attrs, part, rows)
    works, names, city_ct = rnp.collect()
    prof = rnp.profile(G, attrs, part, works)

    with open(config.TABLES / "b_network_stability.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["rank", "members", "leading_cities", "coassignment_mean", "core_members_ge80pct"])
        for rank, c in enumerate(order, 1):
            cities = Counter(attrs["city"][n] for n in nodes if part[n] == c)
            lab = ", ".join(f"{rnp._en(k)} ({v})" for k, v in
                            sorted(cities.items(), key=lambda kv: (-kv[1], kv[0]))[:3])
            wr.writerow([rank, sizes[c], lab, f"{stab[c]:.2f}", core[c]])
            print(f"   #{rank:>2} n={sizes[c]:>3} {lab:<46} Stabilität {stab[c]:.2f}, Kern {core[c]}")

    # Robustheit gegen Profil-Splits: verschmolzenes Netz, ebenfalls Konsens
    canon = rnp.merge_map(names)
    G1 = rnp.graph_from(works, canon)
    part1, _, _, _, _ = consensus(G1, n_runs=50)
    pairs = [(part[n], part1[canon[n]]) for n in G.nodes() if canon[n] in part1]
    ari_m = rnp.ari(pairs)
    groups = defaultdict(list)
    for n in G.nodes():
        groups[canon[n]].append(n)
    same = sum(1 for m in groups.values() for u, v in combinations(m, 2) if part[u] == part[v])
    diff = sum(1 for m in groups.values() for u, v in combinations(m, 2) if part[u] != part[v])
    s1 = Counter(part1.values())
    mod1 = community_louvain.modularity(part1, G1, weight="weight")
    print(f"   verschmolzen: {G1.number_of_nodes()} Personen, {G1.number_of_edges()} Kanten, "
          f"{len(s1)} Communities, Modularität {mod1:.3f}, ARI gegen Konsens {ari_m:.2f}; "
          f"Dubletten-Paare gleich/verschieden {same}/{diff}")
    mcity = {}
    mm = defaultdict(list)
    for i, r in canon.items():
        mm[r].append(i)
    for n in G1.nodes():
        c = Counter()
        for m in mm[n]:
            c.update(city_ct[m])
        mcity[n] = rn.top_city(c)
    merged_desc = []
    for c, k in sorted(s1.items(), key=lambda kv: (-kv[1], kv[0])):
        ct = Counter(mcity[n] for n in G1.nodes() if part1[n] == c)
        d = ", ".join(f"{rnp._en(a)} ({b})" for a, b in sorted(ct.items(), key=lambda kv: (-kv[1], kv[0]))[:4])
        merged_desc.append([k, d])
        print(f"     n={k:>3}  {d}")

    res = {
        "nodes": G.number_of_nodes(), "edges": G.number_of_edges(),
        "communities": len(sizes), "communities_ge30": sum(1 for v in sizes.values() if v >= 30),
        "sizes": [sizes[c] for c in order], "modularity": round(mod_c, 3), "rounds": rounds,
        "runs": N_RUNS, "runs_communities": [min(ncom), max(ncom)],
        "runs_communities_dist": sorted(Counter(ncom).items()),
        "runs_ge30": [min(nbig), max(nbig)],
        "runs_modularity": [round(min(mods), 3), round(max(mods), 3)],
        "ari_runs_vs_consensus": [round(median(ari_c), 2), round(min(ari_c), 2), round(max(ari_c), 2)],
        "ari_between_runs_median": round(median(ari_pair), 2),
        "stability": [round(stab[c], 2) for c in order], "core": [core[c] for c in order],
        "seniors_profiles": len(names), "seniors_persons": len(set(canon.values())),
        "persons_in_network": len({canon[n] for n in G.nodes()}),
        "surplus_profiles": G.number_of_nodes() - len({canon[n] for n in G.nodes()}),
        "dup_pairs_same": same, "dup_pairs_diff": diff,
        "merged": {"nodes": G1.number_of_nodes(), "edges": G1.number_of_edges(),
                   "communities": len(s1), "communities_ge30": sum(1 for v in s1.values() if v >= 30),
                   "modularity": round(mod1, 3), "ari_vs_consensus": round(ari_m, 2),
                   "composition": merged_desc},
        "profile": prof,
        "cross_country_communities": sum(1 for r in prof if sum(1 for k in ("DE", "AT", "CH") if r[k]) > 1),
        "minority_ge10": sum(1 for r in prof if r["minority_country_share_pct"] >= rnp.MINORITY_PCT),
    }
    _save("network", res)
    with open(config.TABLES / "b_network_consensus.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["analysis", "nodes", "edges", "communities", "communities_ge30", "modularity", "ari"])
        wr.writerow(["consensus partition (reported)", res["nodes"], res["edges"], res["communities"],
                     res["communities_ge30"], res["modularity"], "reference"])
        wr.writerow([f"{N_RUNS} single Louvain runs", res["nodes"], res["edges"],
                     f"{min(ncom)} to {max(ncom)}", f"{min(nbig)} to {max(nbig)}",
                     f"{min(mods):.3f} to {max(mods):.3f}",
                     f"median {median(ari_c):.2f} ({min(ari_c):.2f} to {max(ari_c):.2f})"])
        wr.writerow(["split profiles merged (consensus)", G1.number_of_nodes(), G1.number_of_edges(),
                     len(s1), res["merged"]["communities_ge30"], f"{mod1:.3f}", f"{ari_m:.2f}"])
    json.dump({"part": part, "order": order, "stability": {str(c): stab[c] for c in order}},
              open(config.CACHE / "network_consensus.json", "w"))
    return res


def network_slices():
    """Dasselbe Netz in zwei Zeitscheiben: Größe, Dichte, grenzüberschreitende
    Kanten und Übereinstimmung mit der gepoolten Konsens-Partition."""
    sid, _ = g.load_senior_set()
    cons = json.load(open(config.CACHE / "network_consensus.json"))["part"]
    city_ct = defaultdict(Counter)
    per = {s: Counter() for s in SLICES}
    for w in rc.read_jsonl("refs.jsonl"):
        y = w.get("publication_year")
        pres = []
        for a in w.get("authorships", []):
            aid = (a.get("author") or {}).get("id")
            if aid in sid:
                pres.append(aid)
                for c in g.author_cities(a):
                    city_ct[aid][c] += 1
        pres = sorted(set(pres))
        for s in SLICES:
            if y and s[0] <= y <= s[1] and 2 <= len(pres) <= rn.MAX_SENIORS_PER_PAPER:
                for u, v in combinations(pres, 2):
                    per[s][(u, v)] += 1
    city = {i: rn.top_city(c) for i, c in city_ct.items()}
    rows, res = [], {}
    for s in SLICES:
        G = nx.Graph()
        for (u, v), k in sorted(per[s].items()):
            if k >= rn.MIN_EDGE:
                G.add_edge(u, v, weight=k)
        giant = max(nx.connected_components(G), key=len)
        G = G.subgraph(giant).copy()
        nodes = sorted(G.nodes())
        tw = sum(d["weight"] for _, _, d in G.edges(data=True))
        xc = sum(d["weight"] for u, v, d in G.edges(data=True) if city.get(u) != city.get(v))
        xn = sum(d["weight"] for u, v, d in G.edges(data=True)
                 if config.country_of(city.get(u, "?")) != config.country_of(city.get(v, "?")))
        ne_c = sum(1 for u, v in G.edges() if city.get(u) != city.get(v))
        part, D1, nd, labs, _ = consensus(G, n_runs=50)
        common = [n for n in nodes if n in cons]
        ari = rnp.ari([(cons[n], part[n]) for n in common])
        mod = community_louvain.modularity(part, G, weight="weight")
        sz = Counter(part.values())
        r = {"nodes": G.number_of_nodes(), "edges": G.number_of_edges(),
             "mean_degree": round(2 * G.number_of_edges() / G.number_of_nodes(), 1),
             "cross_city_edge_pct": round(100 * ne_c / G.number_of_edges(), 1),
             "cross_city_weight_pct": round(100 * xc / tw, 1),
             "cross_country_weight_pct": round(100 * xn / tw, 1),
             "communities": len(sz), "communities_ge30": sum(1 for v in sz.values() if v >= 30),
             "modularity": round(mod, 3), "ari_vs_pooled": round(ari, 2), "common_nodes": len(common)}
        res[f"{s[0]}-{s[1]}"] = r
        rows.append([f"{s[0]}-{s[1]}"] + list(r.values()))
        print(f"   {s[0]}-{s[1]}: {r}")
    with open(config.TABLES / "b_network_slices.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["period"] + list(next(iter(res.values())).keys()))
        wr.writerows(rows)
    _save("network_slices", res)
    return res


if __name__ == "__main__":
    consensus_network()
    network_slices()
