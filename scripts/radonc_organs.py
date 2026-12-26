"""Modul 11 — Tumor-/Organ-Trends aus Titeln.

Welche Tumorentitäten bestrahlt die DACH-Radioonkologie, und wie verschiebt sich
das über die Zeit? Nutzt die in Modul 10 nachgeladenen Titel (cache/titles.jsonl)
und zählt bilinguale Entitäts-Begriffe je Jahr.

Schreibt:
  outputs/tables/organ_by_year.csv
  outputs/figures/organ_trends.png

Aufruf:  python radonc_organs.py   (setzt cache/titles.jsonl voraus, s. radonc_titles.py)
"""
from __future__ import annotations

import csv
import re
from collections import Counter

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import config
import radonc_common as rc

Y_FROM, Y_TO = config.YEAR_FROM, 2025
ROLL = 7

# Entität -> Regex, zweisprachig. Titel werden lowercase gematcht.
ORGAN = {
    "Prostata": r"prostat",
    "Brust/Mamma": r"breast|mamma|\bbrust",
    "Lunge": r"\blungs?\b(?!\s+(?:dose|doses|toxicit|tissue|function|injur|damage|sparing|volume|motion))|"
             r"nsclc|\bsclc\b|pulmonary (?:nodule|lesion|metasta|tumou?r|carcinoma|cancer)|bronchial|bronchus|"
             r"lungenkarzinom|lungenkrebs|lungentumor|bronchialkarzinom",
    "Hirn/ZNS": r"glioma|glioblastom|\bbrain\b|cerebral|intracranial|meningiom|"
                r"\bcns\b|astrocytom|medulloblastom|hirn|zerebral",
    "Kopf-Hals": r"head and neck|head & neck|head-and-neck|nasopharyng|oropharyng|"
                 r"hypopharyng|laryng|\blarynx\b|oral cavity|salivary|kopf-hals|kopf-/hals|mundhöhle",
    "GI/Abdomen": r"rectal|rectum|colorectal|\banal\b|esophag|oesophag|gastric|rektum|rektal|ösophag|magenkarzinom|"
                  r"pancrea|hepatocellular|\bliver\b|\bhcc\b|cholangio|biliary|leber",
    "Gynäkologie": r"cervix|cervical (?:cancer|carcinoma|tumou?r|neoplas|intraepithelial)|uterine|endometri|vaginal|vulva|gyn[ae]?ecolog|"
                   r"gynaecolog|zervix|ovarian",
    "Lymphom": r"lymphoma|lymphom|hodgkin",
    "Sarkom": r"sarcoma|sarkom",
    "Haut/Melanom": r"melanom|\bskin\b|cutaneous|merkel",
    "Metastasen": r"metasta(?!sis[- ]free|ses[- ]free)",   # nicht der Endpunkt "metastasis-free survival"
    "Pädiatrie": r"p[ae]diatric|childhood|\bchild(?:ren)?\b|kinder",
}


def organ_trends(src: str = "titles.jsonl"):
    pats = {k: re.compile(v) for k, v in ORGAN.items()}
    per = {k: Counter() for k in ORGAN}
    tot = Counter()
    for r in rc.read_jsonl(src):
        y = r.get("year")
        if y is None or not (Y_FROM <= y <= Y_TO):
            continue
        t = (r.get("title") or "").lower()
        if not t:
            continue
        tot[y] += 1
        for k, pat in pats.items():
            if pat.search(t):
                per[k][y] += 1

    years = [y for y in range(Y_FROM, Y_TO + 1) if tot[y]]
    p = config.TABLES / "organ_by_year.csv"
    with open(p, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["jahr", "n_titel"] + list(ORGAN))
        for y in years:
            wr.writerow([y, tot[y]] + [round(100 * per[k][y] / tot[y], 2) for k in ORGAN])
    print(f"[Modul 11] Tabelle -> {p.name}")

    def roll(s):
        return [sum(s[max(0, i-ROLL//2):i+ROLL//2+1]) / len(s[max(0, i-ROLL//2):i+ROLL//2+1])
                for i in range(len(s))]

    peak = {k: max((per[k][y] / tot[y] for y in years), default=0) for k in ORGAN}
    show = sorted(ORGAN, key=lambda k: -peak[k])[:10]
    cmap = plt.get_cmap("tab10")
    fig, ax = plt.subplots(figsize=(13, 7))
    for i, k in enumerate(show):
        ax.plot(years, roll([100 * per[k][y] / tot[y] for y in years]),
                label=k, color=cmap(i), lw=2.4)
    ax.set_xlabel("Jahr")
    ax.set_ylabel(f"Anteil der Titel mit Entität (%, {ROLL}-J-Mittel)")
    ax.set_title("DACH-Radioonkologie — welche Tumoren? Entitäts-Trends der Titel "
                 "(2000–2025)")
    ax.legend(loc="center left", bbox_to_anchor=(1.01, 0.5), frameon=False)
    ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(config.FIGURES / "organ_trends.png", dpi=150)
    plt.close(fig)
    print(f"[Modul 11] Abbildung -> organ_trends.png")
    print("\nAnteil 2000-2004 -> 2021-2025:")
    for k in show:
        e = 100 * sum(per[k][y] for y in years if y <= 2004) / max(1, sum(tot[y] for y in years if y <= 2004))
        l = 100 * sum(per[k][y] for y in years if y >= 2021) / max(1, sum(tot[y] for y in years if y >= 2021))
        print(f"  {k:<16} {e:4.1f}% -> {l:4.1f}%")


if __name__ == "__main__":
    organ_trends()
