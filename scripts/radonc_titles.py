"""Modul 10 — Buzzword-Hype-Cycle aus Paper-Titeln.

Modul 1 hat die Titel nicht mitgezogen -> hier werden sie für die Korpus-Paper
nachgeladen (Batch über ids.openalex-Filter, resumierbar) und der Anteil von
Technik-/Themen-Begriffen je Jahr als „Hype-Cycle" geplottet.

  fetch_titles()  -> cache/titles.jsonl  ({id, title, year}); resumierbar
  hype_cycle()    -> outputs/figures/buzzword_hype.png, tables/buzzword_by_year.csv

Aufruf:  python radonc_titles.py            # fetch (falls nötig) + Analyse
         python radonc_titles.py --fetch    # nur Titel nachladen
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter, defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import config
import radonc_common as rc

Y_FROM, Y_TO = config.YEAR_FROM, 2025
ROLL = 7

# Begriff -> Regex, ZWEISPRACHIG (engl. + dt.). Titel werden lowercase gematcht.
# ~10 % der frühen Titel sind deutsch -> sonst werden Anstiege überzeichnet.
BUZZ = {
    "IMRT": r"\bimrt\b|intensity[- ]modulated (?!proton|particle|ion)|intensitätsmodulierte (?!protonen)",  # nicht IMPT
    "IGRT": r"\bigrt\b|image[- ]guided|bildgeführt|bildgesteuert",
    "VMAT": r"\bvmat\b|volumetric[- ]modulated|rapidarc",
    "SBRT/SABR": r"\bsbrt\b|\bsabr\b|stereotactic body|stereotactic ablative|"
                 r"körperstereotax|stereotaktische bestrahlung",
    "Stereotaxie": r"stereotac|stereotak|radiosurger|radiochirurg|\bsrs\b",
    "Protonen": r"\bproton",                       # deckt proton/Protonen
    "Schwerionen/Carbon": r"carbon[- ]ion|heavy[- ]ion|schwerion|kohlenstoffion",
    "Brachytherapie": r"brachytherap",             # engl./dt. gleich
    "MR-Linac/MRgRT": r"mr[- ]?linac|mri?[- ]guided|mrgrt|mr[- ]geführt",
    "Hypofraktionierung": r"hypofraction|hypofraktion",
    "Adaptiv": r"adaptiv(?!e immun|e clustering|e statistical|e iterative|e response|e mesh|e lasso|ity)",  # adaptive + adaptiv, nicht Immunologie/Statistik
    "Radiomics": r"radiomic",
    "KI/Deep Learning": r"deep learning|machine learning|artificial intelligence|"
                        r"neural network|künstliche intelligenz|"
                        r"maschinelles lernen|neuronale netz",
    "Immuntherapie": r"immunotherap|immuntherap|immune checkpoint|"
                     r"checkpoint[- ]inhibitor|\bnivolumab|\bpembrolizumab",
    # daten-getrieben ergänzt (am Korpus als starke Riser identifiziert):
    "Prostata": r"prostat",                        # Organ-Trend, größter nach Protonen
    "Oligometastasen": r"oligometasta",            # Oligometastasen-Paradigma
    "Re-Bestrahlung": r"re-?irradiat|re-?bestrahl|\bsalvage\b",
}


def _short(wid: str) -> str:
    return wid.rstrip("/").split("/")[-1]


def fetch_titles(out: str = "titles.jsonl", batch: int = 100) -> int:
    """Lädt Titel für alle Korpus-Paper nach. Resumierbar: überspringt, was schon
    in titles.jsonl steht. Rückgabe: in diesem Lauf neu geholte Titel."""
    path = config.CACHE / out
    # Titel für ALLE Datensätze (raw=True): die Dokumenttyp-Bereinigung braucht sie.
    years = {w["id"]: w.get("publication_year")
             for w in rc.read_jsonl(config.CORPUS_ALL, raw=True)}
    done = set()
    if path.exists():
        done = {r["id"] for r in rc.read_jsonl(out, raw=True)}
    todo = [i for i in years if i not in done]
    print(f"[Modul 10] Titel: {len(done)} vorhanden, {len(todo)} zu laden")
    n = 0
    with open(path, "a", encoding="utf-8") as f:
        for k in range(0, len(todo), batch):
            chunk = todo[k:k + batch]
            ids = "|".join(_short(i) for i in chunk)
            data = rc._get("works", {"filter": f"ids.openalex:{ids}",
                                     "select": "id,title,publication_year",
                                     "per-page": batch})
            for rec in data.get("results", []):
                f.write(json.dumps({"id": rec["id"], "title": rec.get("title") or "",
                                    "year": rec.get("publication_year")},
                                   ensure_ascii=False) + "\n")
                n += 1
            f.flush()
            if (k // batch) % 10 == 0:
                print(f"  ... {k + len(chunk)}/{len(todo)}")
    print(f"[Modul 10] {n} Titel neu geladen -> {path}")
    return n


def hype_cycle(src: str = "titles.jsonl"):
    pats = {k: re.compile(v) for k, v in BUZZ.items()}
    per = {k: Counter() for k in BUZZ}      # term -> year -> hits
    tot = Counter()                          # year -> #titel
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
    # CSV
    p = config.TABLES / "buzzword_by_year.csv"
    with open(p, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["jahr", "n_titel"] + list(BUZZ))
        for y in years:
            wr.writerow([y, tot[y]] + [round(100 * per[k][y] / tot[y], 2) for k in BUZZ])
    print(f"[Modul 10] Tabelle -> {p.name}  ({sum(tot.values())} Titel)")

    def roll(s):
        return [sum(s[max(0, i-ROLL//2):i+ROLL//2+1]) / len(s[max(0, i-ROLL//2):i+ROLL//2+1])
                for i in range(len(s))]

    # die dynamischsten Begriffe zeigen (nach Spitzen-Anteil)
    peak = {k: max((per[k][y] / tot[y] for y in years), default=0) for k in BUZZ}
    show = sorted(BUZZ, key=lambda k: -peak[k])[:10]
    cmap = plt.get_cmap("tab10")
    fig, ax = plt.subplots(figsize=(13, 7))
    for i, k in enumerate(show):
        ax.plot(years, roll([100 * per[k][y] / tot[y] for y in years]),
                label=k, color=cmap(i), lw=2.4)
    ax.set_xlabel("Jahr")
    ax.set_ylabel(f"Anteil der Titel mit Begriff (%, {ROLL}-J-Mittel)")
    ax.set_title("DACH-Radioonkologie — Buzzword-Hype-Cycle der Titel (2000–2025)")
    ax.legend(loc="center left", bbox_to_anchor=(1.01, 0.5), frameon=False)
    ax.grid(alpha=0.3)
    fig.tight_layout(); fig.savefig(config.FIGURES / "buzzword_hype.png", dpi=150)
    plt.close(fig)
    print(f"[Modul 10] Abbildung -> buzzword_hype.png")
    # Kurzbefund: Anfang vs Ende
    print("\nAnteil 2000-2004 -> 2021-2025:")
    for k in show:
        e = 100 * sum(per[k][y] for y in years if y <= 2004) / max(1, sum(tot[y] for y in years if y <= 2004))
        l = 100 * sum(per[k][y] for y in years if y >= 2021) / max(1, sum(tot[y] for y in years if y >= 2021))
        print(f"  {k:<20} {e:4.1f}% -> {l:4.1f}%")


if __name__ == "__main__":
    if "--fetch" in sys.argv:
        fetch_titles()
    else:
        fetch_titles()
        hype_cycle()
