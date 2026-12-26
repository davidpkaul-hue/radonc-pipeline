"""Abbildungen für das zusammengeführte Paper (B + C + D), Version 5.

Sieben Abbildungen, englisch, ohne Titelzeile, alle Schrift schwarz:
  fig1_collaboration.png   sechs Felder (wie Paper B v4)
  fig2_partners.png        (a) Partnerländer über die Zeit, (b) Partnerfächer
  fig3_title_terms.png     (a) Technikbegriffe, (b) Tumorentitäten
  fig4_concentration.png   (a) Anteil der Städte am Letztautor-Output über die Zeit,
                           (b) 2000–2004 gegen 2021–2025, München nach Fakultät
  fig5_network.png         Konsens-Communities der Senioren (aus figures_paperb.fig5)
  fig6_dynamics.png        (a) Wechselsaldo je Stadt, (b) Überleben etablierter Bindungen,
                           (c) Landmark nach Intensität in den ersten drei Jahren
  fig7_seasonality.png     Erscheinungsmonat: Artikel gegen ausgeschlossene Abstracts
  figS1_partners_top.png

Liest outputs/tables/b_disciplines.csv, mobility_persons_net_public.csv,
tie_survival_persons.csv (Module 18 und 19) und den bereinigten Korpus.
Schreibt nach outputs/figures/paper_v5/.
"""
from __future__ import annotations

import csv
import re
import shutil
from collections import Counter, defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import config
import figures_paperb as fb
import radonc_organs as ro
import radonc_paperb as pb
import radonc_titles as rt

OUT = config.FIGURES / "paper_v5"
INK, PAL, YEARS, Y0, Y1, ROLL = fb.INK, fb.PAL, fb.YEARS, fb.Y0, fb.Y1, fb.ROLL
UP, DOWN, FLAT = "#009E73", "#D55E00", "#8a8a8a"


def _tag(ax, lab):
    ax.set_title(lab, loc="left", fontweight="bold", fontsize=13, color=INK)


def fig2(W):
    fig, (a, b) = plt.subplots(1, 2, figsize=(15, 6.6), gridspec_kw={"width_ratios": [1, 1.05]})
    tot = Counter()
    for w in W:
        tot.update(w["partners"])
    lines = []
    for i, c in enumerate([c for c, _ in tot.most_common(8)]):
        r = fb.roll(fb.series(W, lambda w, c=c: c in w["partners"]))
        a.plot(YEARS, r, color=PAL[i], lw=2.2)
        lines.append((fb.COUNTRY.get(c, c), r[-1], PAL[i]))
    a.set_xlim(Y0, Y1); a.set_xlabel("Year"); a.grid(alpha=0.25)
    a.set_ylabel(f"Articles with a co-author from the country (%, {ROLL}-year rolling mean)")
    fb.endlabels(a, lines); _tag(a, "a")

    rows = list(csv.DictReader(open(config.TABLES / "b_disciplines.csv", encoding="utf-8")))
    rows = sorted(rows, key=lambda r: float(r["prev_ident_2021-2025"]))
    labels = []
    for k, r in enumerate(rows):
        e, l = float(r["prev_ident_2000-2004"]), float(r["prev_ident_2021-2025"])
        sig = float(r["change_ci95_low"]) > 0 or float(r["change_ci95_high"]) < 0
        # Stern am Namen: bei kleinen Änderungen verdecken die Punkte die Linienfarbe
        labels.append(r["discipline"] + (" *" if sig else ""))
        col = (UP if l > e else DOWN) if sig else FLAT
        b.plot([e, l], [k, k], color=col, lw=2.2, zorder=1)
        b.plot(e, k, "o", mfc="white", mec=INK, ms=6.5, zorder=2)
        b.plot(l, k, "o", color=INK, ms=6.5, zorder=3)
    b.set_yticks(range(len(rows))); b.set_yticklabels(labels, fontsize=9)
    b.set_xlabel("Articles with a co-author from the discipline\n(% of articles with an identifiable partner discipline)")
    b.grid(axis="x", alpha=0.25)
    h = [plt.Line2D([0], [0], marker="o", ls="", mfc="white", mec=INK, ms=6.5, label="2000–2004"),
         plt.Line2D([0], [0], marker="o", ls="", color=INK, ms=6.5, label="2021–2025"),
         plt.Line2D([0], [0], color=UP, lw=2.2, label="increase"),
         plt.Line2D([0], [0], color=DOWN, lw=2.2, label="decrease"),
         plt.Line2D([0], [0], color=FLAT, lw=2.2, label="interval includes zero"),
         plt.Line2D([0], [0], ls="", label="* 95% CI of the change excludes zero")]
    b.legend(handles=h, frameon=False, loc="lower right", labelcolor=INK); _tag(b, "b")
    fig.tight_layout(w_pad=6)
    fig.savefig(OUT / "fig2_partners.png", dpi=220); plt.close(fig)


def fig3(W):
    T = [w for w in W if w["title"]]
    fig, ax = plt.subplots(1, 2, figsize=(15, 6))
    for a, pats, names, yl, lab in (
            (ax[0], rt.BUZZ, fb.TECH, "Titles containing the term", "a"),
            (ax[1], ro.ORGAN, fb.ENT, "Titles naming the entity", "b")):
        lines = []
        for i, (k, nm) in enumerate(names.items()):
            pc = re.compile(pats[k])
            r = fb.roll(fb.series(T, lambda w, pc=pc: pc.search(w["title"])))
            a.plot(YEARS, r, color=PAL[i], lw=2.3)
            lines.append((nm, r[-1], PAL[i]))
        a.set_xlim(Y0, Y1); a.set_ylim(bottom=0); a.set_xlabel("Year"); a.grid(alpha=0.25)
        a.set_ylabel(f"{yl} (%, {ROLL}-year rolling mean)")
        fb.endlabels(a, lines); _tag(a, lab)
    fig.tight_layout(w_pad=9); fig.subplots_adjust(right=0.9)
    fig.savefig(OUT / "fig3_title_terms.png", dpi=220); plt.close(fig)


def _mobility_panel(a):
    rows = [r for r in csv.DictReader(open(config.TABLES / "mobility_persons_net_public.csv",
                                           encoding="utf-8"))
            if r["country"] and int(r["net"]) != 0]
    rows.sort(key=lambda r: int(r["net"]))
    v = [int(r["net"]) for r in rows]
    a.barh([r["city"] for r in rows], v, color=[DOWN if x < 0 else UP for x in v])
    a.axvline(0, color=INK, lw=0.8)
    a.set_xlabel("Net balance of relocating senior investigators, arrivals 2010–2022\n(arrivals minus departures)")
    a.grid(axis="x", alpha=0.25); _tag(a, "a")


def fig5():
    """Abbildung 6: (a) Wechselsaldo, (b) Kohorten neuer Kooperationen, (c) Bindungen nach Ortswechsel."""
    import json
    J = json.load(open(config.TABLES / "paper_b_numbers.json", encoding="utf-8"))
    fig, (a, b, c) = plt.subplots(1, 3, figsize=(18, 6), gridspec_kw={"width_ratios": [1.05, 1, 1.15]})
    _mobility_panel(a)

    C = J["tie_cohorts"]; labs = list(C); x = list(range(len(labs)))
    for key, col, lab, mk in (("again", PAL[0], "Published together again in years 4–8", "o"),
                              ("one_off", PAL[1], "Remained a single joint article", "s")):
        y = [C[k][key][2] for k in labs]
        b.errorbar(x, y, yerr=[[C[k][key][2] - C[k][key][3] for k in labs],
                               [C[k][key][4] - C[k][key][2] for k in labs]],
                   color=col, lw=2.2, marker=mk, ms=7, capsize=4, label=lab)
    for i, k in enumerate(labs):
        b.text(i, 4, f"{C[k]['pairs']:,}\nnew pairs", ha="center", va="bottom", fontsize=10, color=INK)
    b.set_xticks(x); b.set_xticklabels([k.replace("-", "–") for k in labs])
    b.set_xlim(-0.4, len(labs) - 0.6); b.set_ylim(0, 100)
    b.set_xlabel("Period of the first joint article"); b.set_ylabel("Pairs of senior investigators (%)")
    b.legend(frameon=False, loc="upper center", labelcolor=INK); b.grid(axis="y", alpha=0.25); _tag(b, "b")

    R = J["tie_relocation"]; G = R["groups"]
    items = [("Partner moved along", G["moved_along"]), ("Partner in a third city", G["third_city"]),
             ("Partner stayed at the old site", G["old_site"])]
    for y, (lab, r) in enumerate(items):
        c.plot([r["lo"], r["hi"]], [y, y], color=INK, lw=1.6)
        c.plot(r["pct"], y, "o", ms=10, color=PAL[1] if "old" in lab else PAL[0], zorder=3)
        c.text(r["pct"], y + 0.2, f"{r['pct']:.0f}% of {r['ties']} ties", ha="center", va="bottom", fontsize=10, color=INK)
    for key, lab in (("same_city", "pairs at one site,\nneither moved"), ("different_cities", "pairs at\ndifferent sites")):
        v = R["controls"][key]["pct"]
        c.axvline(v, color="#8a8a8a", lw=1.2, ls=(0, (4, 3)))
        left = key == "different_cities"
        c.text(v + (-1.5 if left else 1.5), len(items) - 0.38, f"{lab}: {v:.0f}%",
               ha="right" if left else "left", va="bottom", fontsize=9.5, color=INK)
    c.set_yticks(range(len(items))); c.set_yticklabels([i[0] for i in items])
    c.set_ylim(-0.6, len(items) + 0.25); c.set_xlim(0, 100)
    c.set_xlabel("Ties with a joint article in years 3–7 after the relocation (%)")
    c.grid(axis="x", alpha=0.25); _tag(c, "c")
    fig.tight_layout(w_pad=3)
    fig.savefig(OUT / "fig6_dynamics.png", dpi=220); plt.close(fig)


def figS2():
    """Supplement: Überleben etablierter Bindungen und Landmark nach früher Intensität."""
    fig, (b, c) = plt.subplots(1, 2, figsize=(12.5, 5.6))
    pts = sorted((float(r["t_years"]), float(r["S"]))
                 for r in csv.DictReader(open(config.TABLES / "tie_survival_persons.csv", encoding="utf-8"))
                 if r["stratum"] == "all")
    b.step([p[0] for p in pts], [100 * p[1] for p in pts], where="post", color=INK, lw=2.8)
    b.axhline(50, color="#999999", ls=":", lw=1)
    b.set_xlim(0, 22); b.set_ylim(0, 100)
    b.set_xlabel("Years since the first joint article")
    b.set_ylabel("Established ties still active (%)"); b.grid(alpha=0.25); _tag(b, "a")
    S = defaultdict(list)
    for r in csv.DictReader(open(config.TABLES / "b_tie_landmark_km.csv", encoding="utf-8")):
        S[r["stratum"]].append((float(r["years_after_window"]), float(r["S"])))
    style = {"1 joint paper": (PAL[1], "1 joint article"), "2 joint papers": (PAL[4], "2 joint articles"),
             "3-4 joint papers": (PAL[5], "3–4 joint articles"),
             ">=5 joint papers": (PAL[2], "5 or more joint articles")}
    for k, (col, lab) in style.items():
        pts = sorted(S[k])
        c.step([p[0] for p in pts], [100 * p[1] for p in pts], where="post", color=col, lw=2.2, label=lab)
    c.axhline(50, color="#999999", ls=":", lw=1)
    c.set_xlim(0, 16); c.set_ylim(0, 100)
    c.set_xlabel("Years after the first three years of collaboration")
    c.set_ylabel("Continuing ties still active (%)")
    leg = c.legend(frameon=False, loc="lower left", labelcolor=INK, title="In the first three years")
    leg.get_title().set_color(INK)
    c.grid(alpha=0.25); _tag(c, "b")
    fig.tight_layout(w_pad=3)
    fig.savefig(OUT / "figS2_tie_survival.png", dpi=220); plt.close(fig)


def fig4():
    """Konzentration: Anteil der Städte an den Artikeln mit Letztautor aus der Region."""
    from radonc_network_profile import CITY_EN
    en = lambda c: CITY_EN.get(c, c)
    rows = list(csv.reader(open(config.TABLES / "b_concentration_by_year.csv", encoding="utf-8")))
    yrs = [int(y) for y in rows[0][1:-1]]
    tot = [int(x) for x in rows[-1][1:-1]]
    fig, (a, b) = plt.subplots(1, 2, figsize=(13.5, 6.2), gridspec_kw={"width_ratios": [1.15, 1]})
    lines = []
    for i, r in enumerate(rows[1:9]):
        s = fb.roll([100 * int(x) / n for x, n in zip(r[1:-1], tot)])
        a.plot(yrs, s, color=PAL[i], lw=2.2)
        lines.append((en(r[0]), s[-1], PAL[i]))
    a.set_xlim(Y0, Y1); a.set_ylim(0, None); a.set_xlabel("Year"); a.grid(alpha=0.25)
    a.set_ylabel(f"Share of articles with a localised last author (%, {ROLL}-year rolling mean)")
    fb.endlabels(a, lines); _tag(a, "a")

    C = list(csv.DictReader(open(config.TABLES / "b_concentration.csv", encoding="utf-8")))[:14]
    M = {r["faculty"]: r for r in csv.DictReader(open(config.TABLES / "b_munich.csv", encoding="utf-8"))}
    items = [(en(r["city"]), float(r["share_early"]), float(r["share_late"]), False) for r in C]
    items.sort(key=lambda t: t[2])
    k = [i for i, t in enumerate(items) if t[0] == "Munich"][0]
    sub = [("   of which TUM", float(M["TUM"]["share_early"]), float(M["TUM"]["share_late"]), True),
           ("   of which LMU", float(M["LMU"]["share_early"]), float(M["LMU"]["share_late"]), True)]
    items = items[:k] + sub + items[k:]
    for y, (lab, e, l, isub) in enumerate(items):
        col = FLAT if isub else (UP if l > e else DOWN)
        b.annotate("", xy=(l, y), xytext=(e, y),
                   arrowprops=dict(arrowstyle="-|>", color=col, lw=1.2 if isub else 2, shrinkA=0, shrinkB=0))
        b.plot(e, y, "o", ms=5 if isub else 7, mfc="white", mec=col, mew=1.4, zorder=3)
    b.set_yticks(range(len(items))); b.set_yticklabels([t[0] for t in items])
    b.set_ylim(-0.7, len(items) - 0.3); b.set_xlim(0, 20)
    b.set_xlabel("Share of articles with a localised last author (%)\ncircle: 2000–2004, arrowhead: 2021–2025")
    b.grid(axis="x", alpha=0.25); _tag(b, "b")
    fig.tight_layout(w_pad=3)
    fig.savefig(OUT / "fig4_concentration.png", dpi=220); plt.close(fig)


def fig7():
    """Erscheinungsmonat als Jahresuhr: Artikel gegen ausgeschlossene Kongressabstracts."""
    import math
    R = list(csv.DictReader(open(config.TABLES / "b_seasonality.csv", encoding="utf-8")))
    mon = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    th = [2 * math.pi * (i + 0.5) / 12 for i in range(12)]
    cl = lambda v: list(v) + [v[0]]
    f = lambda key: [float(r[key]) for r in R]
    BLUE, ORNG = PAL[0], PAL[1]
    fig = plt.figure(figsize=(13.5, 6.4))
    a = fig.add_subplot(1, 2, 1, projection="polar")
    a.set_theta_zero_location("N"); a.set_theta_direction(-1)
    a.fill_between(cl(th), cl(f("abs_lo")), cl(f("abs_hi")), color=ORNG, alpha=0.18, lw=0)
    a.plot(cl(th), cl(f("abstracts_index")), color=ORNG, lw=2.2, marker="o", ms=4)
    a.fill_between(cl(th), cl(f("lo")), cl(f("hi")), color=BLUE, alpha=0.25, lw=0)
    a.plot(cl(th), cl(f("articles_index")), color=BLUE, lw=2.4)
    tt = [2 * math.pi * i / 360 for i in range(361)]
    a.plot(tt, [100] * 361, color=INK, lw=0.9, ls=(0, (4, 3)))
    a.set_xticks(th); a.set_xticklabels(mon, fontsize=11)
    a.set_ylim(0, 300); a.set_yticks([100, 200, 300]); a.set_yticklabels(["100", "200", "300"], fontsize=8.5)
    a.set_rlabel_position(15); a.grid(alpha=0.3); a.spines["polar"].set_visible(False)
    a.tick_params(axis="x", pad=6)
    note = dict(fontsize=9.5, color=INK, ha="center", va="center")
    a.text(th[3] + 0.16, 380, "Radiother Oncol\nsupplements (ESTRO)", **note)
    a.text(th[5] + 0.05, 240, "Med Phys\n(AAPM)", **note)
    a.text((th[8] + th[9]) / 2, 455, "Int J Radiat Oncol Biol Phys\nsupplements (ASTRO)", **note)
    a.plot([], [], color=BLUE, lw=2.4, label="Full articles (analysed)")
    a.plot([], [], color=ORNG, lw=2.2, marker="o", ms=4, label="Meeting abstracts (excluded)")
    a.plot([], [], color=INK, lw=0.9, ls=(0, (4, 3)), label="100 = evenly spread over the year")
    a.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.08), ncol=1, labelcolor=INK)
    a.set_title("a", loc="left", fontweight="bold", fontsize=13, color=INK, pad=28)

    b = fig.add_subplot(1, 2, 2)
    x = list(range(12))
    b.fill_between(x, f("lo"), f("hi"), color=BLUE, alpha=0.22, lw=0)
    b.plot(x, f("articles_index"), color=BLUE, lw=2.6, marker="o", ms=5, label="Full articles, 2000–2025 (95% CI)")
    b.plot(0, f("articles_index")[0], "o", ms=7, mfc="white", mec=BLUE, mew=1.8, zorder=4,
           label="January: estimated (see legend)")
    b.axhline(100, color=INK, lw=0.9, ls=(0, (4, 3)))
    b.set_xticks(x); b.set_xticklabels(mon); b.set_xlim(-0.3, 11.3); b.set_ylim(75, 125)
    b.set_ylabel("Articles published per day (index, 100 = annual mean)")
    b.set_xlabel("Month of publication"); b.grid(alpha=0.25)
    b.legend(frameon=False, loc="upper left", labelcolor=INK); _tag(b, "b")
    fig.tight_layout(w_pad=4)
    fig.savefig(OUT / "fig7_seasonality.png", dpi=220); plt.close(fig)


if __name__ == "__main__":
    import sys
    OUT.mkdir(parents=True, exist_ok=True)
    W = [w for w in pb.load() if w["y"] and Y0 <= w["y"] <= Y1]
    if "--fig2" in sys.argv:           # nur Abbildung 2 neu zeichnen
        fig2(W); raise SystemExit
    if "--fig6" in sys.argv:           # nur Abbildung 6 (Mobilität, Bindungen) neu zeichnen
        fig5(); raise SystemExit
    if "--new" in sys.argv:            # nur Abbildungen 4 und 7 neu zeichnen
        fig4(); fig7(); raise SystemExit
    fb.OUT = OUT
    fb.fig1(W)
    fb.fig2_s1(W)                      # schreibt figS1 (und ein fig2, das gleich ersetzt wird)
    fig2(W); fig3(W); fig5()
    fb.fig5()                          # Netzwerk (fig5_network.png)
    fig4(); fig7()
    print("[figures_paper_v5] ->", OUT)
