"""Abbildungen für Paper B, Version 4 (englisch, ohne Titelzeile, Schrift schwarz).

Alle Zeitreihen mit demselben zentrierten gleitenden Fünfjahresmittel (an den
Rändern verkürzt); Jahreswerte als Punkte, wo sie lesbar bleiben. In den
Begriffs-Abbildungen sind nur die im Text besprochenen Linien gezeigt und direkt
beschriftet; alle Begriffe stehen in outputs/tables/b_trends.csv.

Schreibt nach outputs/figures/paper_b_v4/:
  fig1_collaboration.png, fig2_partners.png, fig3_techniques.png,
  fig4_tumour_entities.png, fig5_network.png, figS1_partners_top.png
"""
from __future__ import annotations

import json
import re
from collections import Counter
from statistics import mean, median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import config
import radonc_organs as ro
import radonc_paperb as pb
import radonc_titles as rt

OUT = config.FIGURES / "paper_b_v4"
Y0, Y1, ROLL = 2000, 2025, 5
YEARS = list(range(Y0, Y1 + 1))
INK = "#111111"
plt.rcParams.update({"text.color": INK, "axes.labelcolor": INK, "xtick.color": INK,
                     "ytick.color": INK, "axes.edgecolor": INK, "font.size": 10,
                     "axes.spines.top": False, "axes.spines.right": False})
# Linienfarben (Okabe-Ito, farbfehlsichtig-tauglich); Text bleibt schwarz.
PAL = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000", "#999999"]

COUNTRY = {"US": "USA", "NL": "Netherlands", "IT": "Italy", "GB": "United Kingdom",
           "FR": "France", "BE": "Belgium", "ES": "Spain", "DK": "Denmark", "SE": "Sweden",
           "PL": "Poland", "CA": "Canada", "AU": "Australia", "JP": "Japan", "CN": "China",
           "NO": "Norway", "FI": "Finland", "GR": "Greece", "PT": "Portugal", "CZ": "Czechia"}
TECH = {"Protonen": "Protons", "IMRT": "IMRT", "Brachytherapie": "Brachytherapy",
        "KI/Deep Learning": "AI/deep learning", "SBRT/SABR": "SBRT/SABR",
        "Adaptiv": "Adaptive RT", "MR-Linac/MRgRT": "MR-guided RT"}
ENT = {"Prostata": "Prostate", "Metastasen": "Metastases", "Lunge": "Lung",
       "Hirn/ZNS": "Brain/CNS", "GI/Abdomen": "Gastrointestinal", "Brust/Mamma": "Breast",
       "Lymphom": "Lymphoma"}


def roll(s, k=ROLL):
    return [mean(s[max(0, i - k // 2):i + k // 2 + 1]) for i in range(len(s))]


def series(W, hit, base=lambda w: True):
    k, n = Counter(), Counter()
    for w in W:
        if base(w):
            n[w["y"]] += 1
            k[w["y"]] += bool(hit(w))
    return [100 * k[y] / n[y] if n[y] else 0 for y in YEARS]


def panel(ax, vals, color, label=None, ls="-"):
    ax.plot(YEARS, vals, "o", ms=2.6, color=color, alpha=0.45)
    ax.plot(YEARS, roll(vals), ls, color=color, lw=2.2, label=label)


def fig1(W):
    fig, ax = plt.subplots(2, 3, figsize=(13.5, 7.6))
    n = [sum(1 for w in W if w["y"] == y) for y in YEARS]
    ax[0, 0].bar(YEARS, n, color="#8a8a8a", width=0.8)
    ax[0, 0].set_ylabel("Full articles per year")
    panel(ax[0, 1], [mean(w["na"] for w in W if w["y"] == y) for y in YEARS], PAL[0], "Mean")
    ax[0, 1].plot(YEARS, [median(w["na"] for w in W if w["y"] == y) for y in YEARS],
                  "--", color=PAL[0], lw=1.4, label="Median")
    ax[0, 1].set_ylabel("Authors per article"); ax[0, 1].legend(frameon=False)
    panel(ax[0, 2], series(W, lambda w: w["partners"]), PAL[1], "All articles")
    panel(ax[0, 2], series(W, lambda w: w["partners"], lambda w: w["led"]), PAL[2],
          "First or last author in DACH")
    ax[0, 2].set_ylabel("Internationally co-authored articles (%)")
    ax[0, 2].legend(frameon=False, loc="upper left")
    panel(ax[1, 0], series(W, lambda w: w["led"]), PAL[3])
    ax[1, 0].set_ylabel("Articles with first or last author in DACH (%)"); ax[1, 0].set_ylim(60, 100)
    L = [w for w in W if w["cities"]]
    panel(ax[1, 1], [mean(len(w["cities"]) for w in L if w["y"] == y) for y in YEARS], PAL[4])
    ax[1, 1].set_ylabel("DACH radiation-oncology centres per article (mean)")
    panel(ax[1, 2], series(L, lambda w: len(w["cities"]) >= 2), PAL[5])
    ax[1, 2].set_ylabel("Multicentre articles (%)")
    for a, lab in zip(ax.flat, "abcdef"):
        a.set_xlabel("Year"); a.grid(alpha=0.25)
        a.set_title(lab, loc="left", fontweight="bold", fontsize=13, color=INK)
    fig.tight_layout(); fig.savefig(OUT / "fig1_collaboration.png", dpi=220); plt.close(fig)


def endlabels(ax, lines):
    """Direkte Beschriftung am rechten Rand, Überlappung vertikal aufgelöst."""
    lines = sorted(lines, key=lambda t: t[1])
    lo, hi = ax.get_ylim()
    gap = (hi - lo) * 0.045
    ys = []
    for _, y, _ in lines:
        ys.append(max(y, ys[-1] + gap) if ys else y)
    for (lab, y, col), yy in zip(lines, ys):
        ax.plot([Y1 + 0.15, Y1 + 0.7], [y, yy], color=col, lw=0.8, clip_on=False)
        ax.text(Y1 + 0.9, yy, lab, va="center", ha="left", color=INK, fontsize=10)


def fig2_s1(W):
    tot = Counter()
    for w in W:
        tot.update(w["partners"])
    top = [c for c, _ in tot.most_common(8)]
    fig, ax = plt.subplots(figsize=(10.5, 6))
    lines = []
    for i, c in enumerate(top):
        r = roll(series(W, lambda w, c=c: c in w["partners"]))
        ax.plot(YEARS, r, color=PAL[i], lw=2.2)
        lines.append((COUNTRY.get(c, c), r[-1], PAL[i]))
    ax.set_xlim(Y0, Y1); ax.set_xlabel("Year"); ax.grid(alpha=0.25)
    ax.set_ylabel(f"Articles with a co-author from the country (%, {ROLL}-year rolling mean)")
    endlabels(ax, lines)
    fig.subplots_adjust(right=0.82, left=0.08, top=0.97, bottom=0.1)
    fig.savefig(OUT / "fig2_partners.png", dpi=220); plt.close(fig)

    t15 = tot.most_common(15)[::-1]
    fig, ax = plt.subplots(figsize=(8.5, 6.2))
    ax.barh([COUNTRY.get(c, c) for c, _ in t15], [v for _, v in t15], color="#6f6f6f")
    ax.set_xlabel("Articles with at least one co-author from the country, 2000–2025")
    ax.grid(axis="x", alpha=0.25)
    fig.tight_layout(); fig.savefig(OUT / "figS1_partners_top.png", dpi=220); plt.close(fig)


def term_fig(W, pats, names, ylabel, out):
    T = [w for w in W if w["title"]]
    fig, ax = plt.subplots(figsize=(10.5, 6))
    lines = []
    for i, (k, lab) in enumerate(names.items()):
        pc = re.compile(pats[k])
        r = roll(series(T, lambda w, pc=pc: pc.search(w["title"])))
        ax.plot(YEARS, r, color=PAL[i], lw=2.3)
        lines.append((lab, r[-1], PAL[i]))
    ax.set_xlim(Y0, Y1); ax.set_ylim(bottom=0); ax.set_xlabel("Year"); ax.set_ylabel(ylabel)
    ax.grid(alpha=0.25)
    endlabels(ax, lines)
    fig.subplots_adjust(right=0.82, left=0.08, top=0.97, bottom=0.1)
    fig.savefig(OUT / out, dpi=220); plt.close(fig)


def fig5():
    import networkx as nx
    import radonc_network as rn
    import radonc_network_profile as rnp
    G, attrs = rn.build()
    c = json.load(open(config.CACHE / "network_consensus.json"))
    part, order = c["part"], c["order"]
    cols = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#7F3C8D",
            "#A5AA99", "#B15928", "#F2B701", "#111111", "#11A579"]
    col = {cc: cols[i % len(cols)] for i, cc in enumerate(order)}
    deg = dict(G.degree(weight="weight"))
    pos = nx.spring_layout(G, weight="weight", seed=rn.SEED, k=0.6, iterations=120)
    fig, ax = plt.subplots(figsize=(13, 10))
    nx.draw_networkx_edges(G, pos, alpha=0.05, ax=ax)
    nx.draw_networkx_nodes(G, pos, node_color=[col[part[n]] for n in G.nodes()],
                           node_size=[20 + 3 * deg[n] ** 0.5 for n in G.nodes()],
                           linewidths=0, ax=ax)
    handles = []
    for i, cc in enumerate(order, 1):
        nodes = [n for n in G.nodes() if part[n] == cc]
        cx, cy = mean(pos[n][0] for n in nodes), mean(pos[n][1] for n in nodes)
        ax.text(cx, cy, str(i), fontsize=13, fontweight="bold", ha="center", va="center",
                color=INK, bbox=dict(boxstyle="circle,pad=0.25", fc="white", ec=col[cc],
                                     lw=2, alpha=0.92))
        cities = Counter(attrs["city"][n] for n in nodes)
        if len(nodes) < 10:               # kleine Gruppe: kein Ort (Datenschutz)
            lab = f"{i}  small medical-physics group  (n < 10)"
        else:
            top3 = [kv for kv in sorted(cities.items(), key=lambda kv: (-kv[1], kv[0]))
                    if kv[1] >= 5][:3]          # Städte mit < 5 Mitgliedern nicht nennen
            lab = f"{i}  " + ", ".join(rnp._en(ci) for ci, _ in top3) + f"  (n = {len(nodes)})"
        handles.append(plt.Line2D([0], [0], marker="o", ls="", ms=9, color=col[cc], label=lab))
    leg = ax.legend(handles=handles, loc="lower left", fontsize=9.5, frameon=True,
                    title="Community: leading cities (members)", title_fontsize=10,
                    labelcolor=INK)
    leg.get_title().set_color(INK)
    ax.axis("off"); fig.tight_layout()
    fig.savefig(OUT / "fig5_network.png", dpi=220); plt.close(fig)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    W = [w for w in pb.load() if w["y"] and Y0 <= w["y"] <= Y1]
    fig1(W); fig2_s1(W)
    term_fig(W, rt.BUZZ, TECH, f"Titles containing the term (%, {ROLL}-year rolling mean)",
             "fig3_techniques.png")
    term_fig(W, ro.ORGAN, ENT, f"Titles naming the entity (%, {ROLL}-year rolling mean)",
             "fig4_tumour_entities.png")
    fig5()
    print("[figures_paperb] ->", OUT)
