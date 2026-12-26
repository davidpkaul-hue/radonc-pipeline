"""Modul 7b — Community-Profil, Robustheit und anonyme Abbildung (für Paper B).

Ergänzt Modul 7 (radonc_network.py), ohne dessen Outputs zu überschreiben:

  1. Profil je Community: Größe, führende Städte, Länder-Zusammensetzung und
     Technik-Begriffe, die in den Titeln der Community-Paper gegenüber dem
     Gesamtkorpus überrepräsentiert sind (Wörterbuch aus Modul 10).
  2. Robustheit gegen Profil-Splits (P3): Senior-Profile mit gleichem Nachnamen
     und kompatiblen Vornamen werden zu einer Person verschmolzen, Netzwerk und
     Louvain-Partition neu gerechnet und mit der Original-Partition verglichen
     (Adjusted Rand Index).
  3. Abbildung ohne Personennamen (Community-Label = führende Städte).

Schreibt:
  outputs/tables/network_community_profile.csv
  outputs/tables/network_robustness.csv
  outputs/tables/network_seed_stability.csv
  outputs/tables/network_community_stability.csv
  outputs/figures/network_communities_anon.png

Aufruf:  python radonc_network_profile.py
"""
from __future__ import annotations

import csv
import re
import unicodedata
from collections import Counter, defaultdict
from itertools import combinations
from math import comb
from statistics import median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import networkx as nx
import community as community_louvain

import config
import radonc_common as rc
import radonc_geo as g
import radonc_network as rn
import radonc_titles as rt

MIN_HITS = 15          # Begriff nur werten, wenn >= 15 Community-Titel treffen
MIN_RATIO = 1.5        # ... und mindestens 1,5-fach überrepräsentiert
MINORITY_PCT = 10.0    # Schwelle "substanziell grenzüberschreitend"

TERM_EN = {
    "IMRT": "IMRT", "IGRT": "IGRT", "VMAT": "VMAT", "SBRT/SABR": "SBRT/SABR",
    "Stereotaxie": "stereotactic radiotherapy/radiosurgery", "Protonen": "protons",
    "Schwerionen/Carbon": "carbon/heavy ions", "Brachytherapie": "brachytherapy",
    "MR-Linac/MRgRT": "MR-guided RT", "Hypofraktionierung": "hypofractionation",
    "Adaptiv": "adaptive RT", "Radiomics": "radiomics",
    "KI/Deep Learning": "AI/deep learning", "Immuntherapie": "immunotherapy",
    "Prostata": "prostate", "Oligometastasen": "oligometastases",
    "Re-Bestrahlung": "re-irradiation/salvage",
}
CITY_EN = {"München": "Munich", "Wien": "Vienna", "Zürich": "Zurich",
           "Köln": "Cologne", "Nürnberg": "Nuremberg"}


def _en(city: str) -> str:
    return CITY_EN.get(city, city)


# --------------------------------------------------------------------------
# Namens-Verschmelzung (konservativ)
# --------------------------------------------------------------------------
def _tokens(name: str) -> list[str]:
    s = name.lower().replace("‐", "-").replace(".", " ").replace("-", " ")
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return s.split()


def _compatible(n1: str, n2: str) -> bool:
    """Gleicher Nachname; Vornamen gleich, Präfix oder Initiale; zweite
    Vornamen/Initialen dürfen sich nicht widersprechen."""
    a, b = _tokens(n1), _tokens(n2)
    if len(a) < 2 or len(b) < 2 or a[-1] != b[-1]:
        return False
    fa, fb = a[:-1], b[:-1]
    x, y = fa[0], fb[0]
    if x[0] != y[0]:
        return False
    if len(x) > 1 and len(y) > 1 and not (x.startswith(y) or y.startswith(x)):
        return False
    if len(fa) > 1 and len(fb) > 1 and fa[1][0] != fb[1][0]:
        return False
    return True


def merge_map(names: dict) -> dict:
    """author-id -> kanonische id (kleinste id der Namensgruppe). Deterministisch."""
    ids = sorted(names)
    par = {i: i for i in ids}

    def find(i):
        while par[i] != i:
            par[i] = par[par[i]]
            i = par[i]
        return i

    by_sur = defaultdict(list)
    for i in ids:
        t = _tokens(names[i])
        if t:
            by_sur[t[-1]].append(i)
    for sur in sorted(by_sur):
        for u, v in combinations(by_sur[sur], 2):
            if _compatible(names[u], names[v]):
                ru, rv = find(u), find(v)
                if ru != rv:
                    par[max(ru, rv)] = min(ru, rv)
    return {i: find(i) for i in ids}


# --------------------------------------------------------------------------
def collect():
    """Ein Durchlauf über den Korpus: Senior-Autoren je Paper, Namen, Städte."""
    sid, _ = g.load_senior_set()
    works, names, city_ct = [], {}, defaultdict(Counter)
    for w in rc.read_jsonl("refs.jsonl"):
        pres = []
        for a in w.get("authorships", []):
            au = a.get("author") or {}
            aid = au.get("id")
            if aid in sid:
                pres.append(aid)
                names[aid] = au.get("display_name", names.get(aid, aid))
                for c in g.author_cities(a):
                    city_ct[aid][c] += 1
        pres = list(dict.fromkeys(pres))
        if pres:
            works.append((w["id"], pres))
    return works, names, city_ct


def graph_from(works, canon=None) -> nx.Graph:
    edges = Counter()
    for _, pres in works:
        pp = sorted({canon[a] for a in pres}) if canon else sorted(pres)
        if 2 <= len(pp) <= rn.MAX_SENIORS_PER_PAPER:
            for u, v in combinations(pp, 2):
                edges[(u, v)] += 1
    G = nx.Graph()
    for (u, v), wgt in sorted(edges.items()):
        if wgt >= rn.MIN_EDGE:
            G.add_edge(u, v, weight=wgt)
    giant = max(nx.connected_components(G), key=len)
    return G.subgraph(giant).copy()


def ari(pairs) -> float:
    n = len(pairs)
    a = Counter(p[0] for p in pairs)
    b = Counter(p[1] for p in pairs)
    ab = Counter(pairs)
    s = sum(comb(v, 2) for v in ab.values())
    sa = sum(comb(v, 2) for v in a.values())
    sb = sum(comb(v, 2) for v in b.values())
    e = sa * sb / comb(n, 2)
    return (s - e) / ((sa + sb) / 2 - e)


# --------------------------------------------------------------------------
def profile(G, attrs, part, works):
    titles = {}
    for r in rc.read_jsonl("titles.jsonl"):
        y, t = r.get("year"), (r.get("title") or "").lower()
        if t and y and rt.Y_FROM <= y <= rt.Y_TO:
            titles[r["id"]] = t
    pats = {k: re.compile(v) for k, v in rt.BUZZ.items()}
    base = Counter()
    for t in titles.values():
        for k, p in pats.items():
            if p.search(t):
                base[k] += 1
    nb = len(titles)
    cw = defaultdict(set)
    for wid, pres in works:
        if wid in titles:
            for a in pres:
                if a in part:
                    cw[part[a]].add(wid)
    rows = []
    sizes = Counter(part.values())
    for rank, (c, n) in enumerate(sizes.most_common(), 1):
        nodes = [x for x in part if part[x] == c]
        cities = Counter(attrs["city"][x] for x in nodes)
        ctry = Counter(config.country_of(ci) for ci in cities.elements() if ci != "?")
        top_city, top_n = cities.most_common(1)[0]
        minority = 100 * (n - max(ctry.values())) / n
        hit = Counter()
        for wid in cw[c]:
            for k, p in pats.items():
                if p.search(titles[wid]):
                    hit[k] += 1
        m = len(cw[c])
        enr = []
        for k in pats:
            if hit[k] >= MIN_HITS and base[k]:
                ratio = (hit[k] / m) / (base[k] / nb)
                if ratio >= MIN_RATIO:
                    enr.append((ratio, k, 100 * hit[k] / m, 100 * base[k] / nb))
        enr.sort(reverse=True)
        rows.append({
            "rank": rank, "community": c, "members": n,
            "leading_cities": ", ".join(f"{_en(ci)} ({k})" for ci, k in cities.most_common(3)),
            "top_city_share_pct": round(100 * top_n / n, 1),
            "DE": ctry.get("DE", 0), "AT": ctry.get("AT", 0), "CH": ctry.get("CH", 0),
            "minority_country_share_pct": round(minority, 1),
            "papers_with_title": m,
            "enriched_terms": "; ".join(
                f"{TERM_EN.get(k, k)} {r:.1f}x ({pc:.1f}% vs {bc:.1f}%)"
                for r, k, pc, bc in enr[:3]),
        })
    out = config.TABLES / "network_community_profile.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        wr.writeheader()
        wr.writerows(rows)
    print(f"[Modul 7b] {nb} Titel als Basis; Profil -> {out.name}")
    for r in rows:
        print(f"  #{r['rank']:>2} n={r['members']:>3} {r['leading_cities']:<44} "
              f"DE/AT/CH {r['DE']}/{r['AT']}/{r['CH']} | {r['enriched_terms']}")
    multi = sum(1 for r in rows if sum(1 for k in ("DE", "AT", "CH") if r[k]) > 1)
    subst = sum(1 for r in rows if r["minority_country_share_pct"] >= MINORITY_PCT)
    print(f"  Communities mit >1 Land: {multi}; Minderheitsanteil >= "
          f"{MINORITY_PCT:.0f} %: {subst}")
    return rows


def robustness(G0, part0, works, names, city_ct):
    canon = merge_map(names)
    merged_members = defaultdict(list)
    for i, r in canon.items():
        merged_members[r].append(i)
    G1 = graph_from(works, canon)
    part1 = community_louvain.best_partition(G1, weight="weight", random_state=rn.SEED)
    mod0 = community_louvain.modularity(part0, G0, weight="weight")
    mod1 = community_louvain.modularity(part1, G1, weight="weight")
    pairs = [(part0[n], part1[canon[n]]) for n in G0.nodes() if canon[n] in part1]
    persons0 = len({canon[n] for n in G0.nodes()})
    groups = defaultdict(list)
    for n in G0.nodes():
        groups[canon[n]].append(n)
    same = diff = 0
    for mem in groups.values():
        for u, v in combinations(mem, 2):
            if part0[u] == part0[v]:
                same += 1
            else:
                diff += 1
    rows = [
        ["variant", "nodes", "edges", "communities", "communities_ge30", "modularity"],
        ["author profiles (primary)", G0.number_of_nodes(), G0.number_of_edges(),
         len(set(part0.values())),
         sum(1 for v in Counter(part0.values()).values() if v >= 30), f"{mod0:.3f}"],
        ["merged individuals", G1.number_of_nodes(), G1.number_of_edges(),
         len(set(part1.values())),
         sum(1 for v in Counter(part1.values()).values() if v >= 30), f"{mod1:.3f}"],
        [],
        ["senior_profiles_total", len(names)],
        ["senior_individuals_after_merge", len(set(canon.values()))],
        ["distinct_individuals_in_primary_network", persons0],
        ["surplus_profiles_in_primary_network", G0.number_of_nodes() - persons0],
        ["duplicate_profile_pairs_same_community", same],
        ["duplicate_profile_pairs_different_community", diff],
        ["adjusted_rand_index_primary_vs_merged", f"{ari(pairs):.3f}"],
        ["profiles_compared", len(pairs)],
    ]
    out = config.TABLES / "network_robustness.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)
    print(f"[Modul 7b] Robustheit -> {out.name}")
    for r in rows:
        if r:
            print("  ", *r)
    # Zusammensetzung nach Verschmelzung (nur Konsole)
    mcity = {}
    for n in G1.nodes():
        c = Counter()
        for m in merged_members[n]:
            c.update(city_ct[m])
        mcity[n] = rn.top_city(c)
    mem = defaultdict(list)
    for n, c in part1.items():
        mem[c].append(n)
    print("   Communities nach Verschmelzung:")
    for c, nodes in sorted(mem.items(), key=lambda kv: -len(kv[1])):
        ct = Counter(mcity[n] for n in nodes).most_common(4)
        print(f"     n={len(nodes):>3}  " + ", ".join(f"{_en(k)} ({v})" for k, v in ct))


def seed_stability(G0, part0, attrs, seeds=range(20)):
    """Wie stabil ist die Louvain-Partition des Primärgraphen über Zufalls-Seeds?"""
    res = []
    for s in seeds:
        p = community_louvain.best_partition(G0, weight="weight", random_state=s)
        res.append((s, len(set(p.values())),
                    sum(1 for v in Counter(p.values()).values() if v >= 30),
                    community_louvain.modularity(p, G0, weight="weight"),
                    ari([(part0[n], p[n]) for n in G0.nodes()])))
    out = config.TABLES / "network_seed_stability.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["seed", "communities", "communities_ge30", "modularity",
                     "ari_vs_seed42"])
        for r in res:
            wr.writerow([r[0], r[1], r[2], f"{r[3]:.3f}", f"{r[4]:.3f}"])
    # Stabilität je Community: bestes Jaccard-Gegenstück in jeder Seed-Lösung
    base = defaultdict(set)
    for n, c in part0.items():
        base[c].add(n)
    jac = defaultdict(list)
    for s in seeds:
        if s == rn.SEED:
            continue
        p = community_louvain.best_partition(G0, weight="weight", random_state=s)
        other = defaultdict(set)
        for n, c in p.items():
            other[c].add(n)
        for c, mem in base.items():
            jac[c].append(max(len(mem & o) / len(mem | o) for o in other.values()))
    out2 = config.TABLES / "network_community_stability.csv"
    with open(out2, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["rank", "members", "leading_cities", "jaccard_mean", "jaccard_min"])
        for rank, (c, mem) in enumerate(sorted(base.items(), key=lambda kv: -len(kv[1])), 1):
            cities = Counter(attrs["city"][n] for n in sorted(mem)).most_common(3)
            lab = ", ".join(_en(k) for k, _ in cities)
            m, lo = sum(jac[c]) / len(jac[c]), min(jac[c])
            wr.writerow([rank, len(mem), lab, f"{m:.2f}", f"{lo:.2f}"])
            print(f"   #{rank:>2} n={len(mem):>3} {lab:<32} Jaccard Mittel {m:.2f}, min {lo:.2f}")
    aris = sorted(r[4] for r in res if r[0] != rn.SEED)
    print(f"[Modul 7b] Seed-Stabilität ({len(res)} Seeds) -> {out.name}")
    print("   Communities:", sorted(Counter(r[1] for r in res).items()),
          "| >=30:", sorted(Counter(r[2] for r in res).items()))
    print(f"   Modularität {min(r[3] for r in res):.3f}-{max(r[3] for r in res):.3f}"
          f" | ARI vs. Seed 42: min {aris[0]:.2f}, Median "
          f"{median(aris):.2f}, max {aris[-1]:.2f}")


def plot_anon(G, attrs, part, out: str = "network_communities_anon.png"):
    sizes = Counter(part.values())
    order = [c for c, _ in sizes.most_common()]
    cmap = plt.get_cmap("tab10")
    col = {c: (cmap(i) if i < 10 else "#111111") for i, c in enumerate(order)}
    deg = dict(G.degree(weight="weight"))
    pos = nx.spring_layout(G, weight="weight", seed=rn.SEED, k=0.6, iterations=120)
    fig, ax = plt.subplots(figsize=(13, 10))
    nx.draw_networkx_edges(G, pos, alpha=0.05, ax=ax)
    nx.draw_networkx_nodes(G, pos, node_color=[col[part[n]] for n in G.nodes()],
                           node_size=[20 + 3 * deg[n] ** 0.5 for n in G.nodes()],
                           linewidths=0, ax=ax)
    handles = []
    for i, c in enumerate(order, 1):
        nodes = [n for n in G.nodes() if part[n] == c]
        cx = sum(pos[n][0] for n in nodes) / len(nodes)
        cy = sum(pos[n][1] for n in nodes) / len(nodes)
        ax.text(cx, cy, str(i), fontsize=13, fontweight="bold", ha="center",
                va="center", bbox=dict(boxstyle="circle,pad=0.25", fc="white",
                                       ec=col[c], lw=2, alpha=0.92))
        cities = Counter(attrs["city"][n] for n in nodes).most_common(3)
        lab = f"{i}  " + ", ".join(_en(ci) for ci, _ in cities) + f"  (n = {len(nodes)})"
        handles.append(plt.Line2D([0], [0], marker="o", ls="", ms=9, color=col[c],
                                  label=lab))
    ax.legend(handles=handles, loc="lower left", fontsize=9.5, frameon=True,
              title="Community: leading cities (members)", title_fontsize=10)
    ax.axis("off")
    fig.tight_layout()
    fig.savefig(config.FIGURES / out, dpi=200)
    plt.close(fig)
    print(f"[Modul 7b] Abbildung -> {out}")


if __name__ == "__main__":
    G0, attrs = rn.build()
    part0 = rn.detect(G0)
    works, names, city_ct = collect()
    profile(G0, attrs, part0, works)
    robustness(G0, part0, works, names, city_ct)
    seed_stability(G0, part0, attrs)
    plot_anon(G0, attrs, part0)
