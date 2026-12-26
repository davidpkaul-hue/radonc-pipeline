"""Modul 18 — Mit welchen Fächern arbeitet die Radioonkologie zusammen?

Ordnet jede Affiliationszeile, die NICHT zur Radioonkologie gehört
(rc.is_radonc_affiliation), über zweisprachige Stichwort-Stämme einem Partnerfach
zu. Einheit ist das Paper: ein Fach zählt, wenn mindestens eine Koautoren-Zeile
ihm zugeordnet ist. Betrachtet werden Paper 2000-2025 mit mindestens einer
Radioonkologie-Zeile.

Zwei Maße:
  prevalence_all    Anteil an allen Radioonkologie-Papern. Hängt davon ab, wie
                    oft Affiliationen überhaupt eine Abteilung nennen, und das
                    schwankt über die Jahre -> nur ergänzend.
  prevalence_ident  Anteil an den Papern mit mindestens einem erkennbaren
                    Partnerfach. Robust gegen diese Schwankung -> primär.

Schreibt:
  outputs/tables/disciplines_by_period.csv
  outputs/tables/disciplines_by_year.csv
  outputs/tables/disciplines_coverage.csv
  outputs/validation/discipline_sample.csv   (nur falls noch nicht vorhanden;
                                              Spalte `gold` von Hand ausfüllen)
  outputs/figures/en/c_disciplines.png

Aufruf:  python radonc_disciplines.py
"""
from __future__ import annotations

import csv
import random
import re
from collections import Counter, defaultdict
from math import sqrt

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import config
import radonc_common as rc

Y_FROM, Y_TO = 2000, 2025
PERIODS = [("2000-2007", 2000, 2007), ("2008-2017", 2008, 2017), ("2018-2025", 2018, 2025)]
SEED, N_SAMPLE = 42, 200

# Reihenfolge = Priorität (erster Treffer gewinnt). Zweisprachige Stämme.
CAT = [
    ("Radiation biology / radiation research",
     r"radiobiolog|strahlenbiolog|radiation biolog|radiation research|strahlenforschung|"
     r"radiation protection|strahlenschutz"),
    ("Neurosurgery", r"neurosurg|neurochirurg"),
    ("ENT / head and neck / maxillofacial",
     r"otorhinolaryng|otolaryng|hals[- ]nasen|\bhno\b|head and neck surg|maxillofac|kiefer"),
    ("Urology", r"\burolog"),            # Wortgrenze: "urolog" steckt sonst in "neurolog"
    ("Gynaecology / senology",
     r"gyn[ae]+colog|gynäkolog|gynakolog|frauenklinik|frauenheilkunde|obstetric|senolog|"
     r"breast cent|brustzentrum"),
    ("Ophthalmology", r"ophthalm|augenklinik|augenheilkunde"),
    ("Surgery (general, thoracic, orthopaedic)", r"(?<!radio)surg|(?<!radio)chirurg|orthop"),
    ("Nuclear medicine", r"nuclear medicine|nuklearmedizin"),
    ("Radiology / neuroradiology", r"neuroradiolog|radiolog"),
    ("Medical oncology / haematology / internal medicine",
     r"medical oncolog|h[ae]+matolog|hämatolog|internal medicine|innere medizin|"
     r"medizinische klinik|\bmedicine i+\b|gastroenterolog|hepatolog|cardiolog|kardiolog|"
     r"endocrinolog|nephrolog"),
    ("Pathology", r"patholog"),
    ("Neurology / neuro-oncology", r"neurolog|neuro-?oncolog|neuroonkolog"),
    ("Pneumology", r"pneumolog|pulmon|lungenklinik|respiratory"),
    ("Dermatology", r"dermatolog"),
    ("Paediatrics", r"p[ae]+diatri|pädiatr|kinderklinik|kinderheilkunde|children"),
    ("Palliative care / anaesthesiology", r"palliat|an[ae]+sthes|anästhes"),
    ("Psychosocial / health services research",
     r"psycholog|psychosomat|psychiatr|nursing|pflegewissenschaft|public health|"
     r"health services|versorgungsforschung|health econom|medical ethics|medizinethik"),
    ("Statistics / epidemiology / medical informatics",
     r"biostatist|biometr|epidemiolog|statisti|medical informatics|"
     r"medizinische informatik|bioinformat|clinical trial"),
    # Hersteller mit Wortgrenze ("varian" steckt sonst in "Bavarian"). Rechtsformen
    # (GmbH, Inc, ...) zählen nur, wenn die Zeile kein Krankenhaus, keine Universität
    # und kein Forschungszentrum nennt (siehe classify).
    ("Industry",
     r"\bsiemens\b|\bvarian\b|\belekta\b|brainlab|accuray|\bphilips\b|raysearch|viewray|"
     r"ion beam applications|\b(gmbh|inc|ltd|llc|corp)\b"),
    # Technische Universitäten zählen nur ohne Medizin-Bezug in der Zeile und nicht für
    # München und Dresden, deren TU eine medizinische Fakultät hat (siehe classify).
    # "helmholtz" allein genügt nicht mehr (Helmholtz Zentrum München ist Gesundheitsforschung).
    ("Physics / engineering / computer science",
     r"physics|physik|engineer|ingenieur|informatik|computer science|mathemati|\bgsi\b|"
     r"\bcern\b|helmholtz-?zentrum dresden|\bhzdr\b|helmholtz-?zentrum berlin|schwerionenforschung|"
     r"image computing|mevis|fraunhofer|metrology|\bptb\b|robotic|"
     r"nuclear research|nuclear sciences|accelerator|institute of technology|"
     r"university of technology|technische universit|technical university|\beth\b"),
    ("Biology / basic science",
     r"biolog|biochem|genetic|molecular|immunolog|pharmacolog|max planck|chemistry|chemie"),
]
PAT = [(n, re.compile(p)) for n, p in CAT]
GENERIC = [(k, re.compile(p)) for k, p in [
    ("cancer or research centre without department",
     r"cancer cent|krebsforschung|cancer research|dkfz|tumorzentrum|comprehensive cancer|"
     r"oncology cent|cancer institute|tumor diseases|tumorerkrankungen"),
    ("oncology department, unspecified", r"oncolog|onkolog"),
    ("hospital or university without department",
     r"hospital|klinikum|universit|spital|clinic|klinik|medical school|faculty|fakult|charit"),
]]


_DISCLOSURE = re.compile(r"research funding|travel, accommodations|honoraria|consulting or advisory|"
                         r"speakers.? bureau|stock and other ownership|patents, royalties")
_VENDOR = re.compile(r"\bsiemens\b|\bvarian\b|\belekta\b|brainlab|accuray|\bphilips\b|raysearch|viewray|"
                     r"ion beam applications")
_PUBLIC = re.compile(r"klinik|hospital|spital|krankenhaus|universit|helmholtz|forschungszentrum|"
                     r"research cent|zentrum|\bmvz\b|praxis|charit|institut")
_TECH_KEY = re.compile(r"physics|physik|engineer|ingenieur|informatik|computer science|mathemati|\bgsi\b|"
                       r"\bcern\b|helmholtz-?zentrum dresden|\bhzdr\b|helmholtz-?zentrum berlin|"
                       r"schwerionenforschung|image computing|mevis|fraunhofer|metrology|\bptb\b|robotic|"
                       r"nuclear research|nuclear sciences|accelerator")
# Namen, die ein zu breites Stichwort enthalten, ohne das Fach zu bezeichnen: Fakultäten und
# Graduiertenschulen ("biology" im Namen), Bioinformatik, Stiftungs- und gemeinnützige Zentren.
_BIO_NAME = re.compile(r"school for oncology and (?:developmental biology|reproduction)|grow\b.*developmental biology|"
                       r"faculty of biology,? medicine and health|biological informatics|bioinformatic")
_IND_NAME = re.compile(r"werner siemens|siemens[- ]stiftung|non-profit|nonprofit|gemeinnützig")
_MEDICAL = re.compile(r"klinik|hospital|spital|medic|medizin|carl gustav carus|rechts der isar|"
                      r"m[uü]e?nchen|munich|dresden")


def classify(seg: str) -> str | None:
    """Erstes passendes Fach. Angaben zu Interessenkonflikten, die in den Metadaten als
    Affiliation stehen, sind keine Affiliation. Zwei Fächer haben Zusatzbedingungen
    gegen Fehlzuordnungen (Rechtsform GmbH bei Kliniken, TU-Name bei Medizin-Fakultäten)."""
    if _DISCLOSURE.search(seg):
        return None
    for n, p in PAT:
        if p.search(seg):
            if n == "Industry" and not _VENDOR.search(seg) and _PUBLIC.search(seg):
                continue
            if n.startswith("Physics") and not _TECH_KEY.search(seg) and _MEDICAL.search(seg):
                continue
            if n == "Industry" and _IND_NAME.search(seg) and not _VENDOR.search(seg.replace("werner siemens", "")):
                continue
            if n.startswith("Biology") and _BIO_NAME.search(seg):
                continue
            return n
    return None


def segments(work: dict):
    """Liefert (Autorschaft-Index, Segment-Kleinschreibung, ist_radonc)."""
    for i, a in enumerate(work.get("authorships", [])):
        for raw in (a.get("raw_affiliation_strings") or []):
            for seg in raw.split(";"):
                s = seg.strip()
                if s:
                    yield i, s, rc.is_radonc_affiliation(s)


def period_of(y: int) -> str:
    for lab, a, b in PERIODS:
        if a <= y <= b:
            return lab
    return ""


def run():
    n_ro = Counter(); n_ident = Counter()
    hit = defaultdict(Counter)                   # Fach -> Periode -> Paper
    n_ro_y = Counter(); n_ident_y = Counter(); hit_y = defaultdict(Counter)
    cov = defaultdict(Counter)                   # Periode -> Typ -> Segmente
    ncat = defaultdict(list)
    pool_c, pool_u = [], []
    for w in rc.read_jsonl("refs.jsonl"):
        y = w.get("publication_year")
        if not y or not (Y_FROM <= y <= Y_TO):
            continue
        pd = period_of(y)
        ro, cats, local = False, set(), []
        for _, s, is_ro in segments(w):
            low = s.lower()
            if is_ro:
                ro = True
                continue
            c = classify(low)
            if c:
                cats.add(c)
                local.append(("classified", c, s))
            else:
                g = next((k for k, p in GENERIC if p.search(low)), "other")
                local.append(("unclassified", g, s))
        if not ro:
            continue
        n_ro[pd] += 1; n_ro_y[y] += 1
        for kind, lab, s in local:
            cov[pd][kind if kind == "classified" else lab] += 1
            (pool_c if kind == "classified" else pool_u).append((lab, s))
        if cats:
            n_ident[pd] += 1; n_ident_y[y] += 1
            ncat[pd].append(len(cats))
            for c in cats:
                hit[c][pd] += 1; hit_y[c][y] += 1

    labs = [p[0] for p in PERIODS]
    e, l = labs[0], labs[-1]
    rows = []
    for c in sorted(hit, key=lambda c: -hit[c][l] / n_ident[l]):
        r = {"discipline": c}
        for p in labs:
            r[f"papers_{p}"] = hit[c][p]
            r[f"prev_ident_{p}"] = round(100 * hit[c][p] / n_ident[p], 1)
            r[f"prev_all_{p}"] = round(100 * hit[c][p] / n_ro[p], 1)
        p1, p2 = hit[c][e] / n_ident[e], hit[c][l] / n_ident[l]
        se = sqrt(p1 * (1 - p1) / n_ident[e] + p2 * (1 - p2) / n_ident[l])
        r["change_ident_pp"] = round(100 * (p2 - p1), 1)
        r["change_ci95_low"] = round(100 * (p2 - p1 - 1.96 * se), 1)
        r["change_ci95_high"] = round(100 * (p2 - p1 + 1.96 * se), 1)
        rows.append(r)
    with open(config.TABLES / "disciplines_by_period.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        wr.writeheader(); wr.writerows(rows)
    years = list(range(Y_FROM, Y_TO + 1))
    with open(config.TABLES / "disciplines_by_year.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["year", "ro_papers", "papers_with_identifiable_partner"] + [r["discipline"] for r in rows])
        for y in years:
            wr.writerow([y, n_ro_y[y], n_ident_y[y]] +
                        [round(100 * hit_y[r["discipline"]][y] / max(1, n_ident_y[y]), 2) for r in rows])
    with open(config.TABLES / "disciplines_coverage.csv", "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        kinds = ["classified", "hospital or university without department",
                 "cancer or research centre without department",
                 "oncology department, unspecified", "other"]
        wr.writerow(["period", "ro_papers", "papers_with_identifiable_partner", "pct",
                     "mean_partner_disciplines", "non_ro_segments"] + [k + " (%)" for k in kinds])
        for p in labs:
            tot = sum(cov[p].values())
            wr.writerow([p, n_ro[p], n_ident[p], round(100 * n_ident[p] / n_ro[p], 1),
                         round(sum(ncat[p]) / len(ncat[p]), 2), tot] +
                        [round(100 * cov[p][k] / tot, 1) for k in kinds])
            print(f"[Modul 18] {p}: {n_ro[p]} Radonc-Paper, {n_ident[p]} mit erkennbarem "
                  f"Partnerfach ({100 * n_ident[p] / n_ro[p]:.1f} %), "
                  f"{100 * cov[p]['classified'] / tot:.1f} % der Fremd-Zeilen klassifiziert, "
                  f"im Mittel {sum(ncat[p]) / len(ncat[p]):.2f} Fächer")
    print(f"{'Fach':<52}{e:>10}{labs[1]:>11}{l:>11}   Änderung (95 %-KI)")
    for r in rows:
        print(f"{r['discipline']:<52}{r['prev_ident_' + e]:>9.1f}%{r['prev_ident_' + labs[1]]:>10.1f}%"
              f"{r['prev_ident_' + l]:>10.1f}%   {r['change_ident_pp']:+.1f} "
              f"({r['change_ci95_low']:+.1f} bis {r['change_ci95_high']:+.1f})")

    # Handstichprobe zur Validierung (nicht überschreiben)
    vp = config.OUTPUTS / "validation" / "discipline_sample.csv"
    if not vp.exists():
        rng = random.Random(SEED)
        samp = [("classified",) + x for x in rng.sample(pool_c, int(N_SAMPLE * 0.6))] + \
               [("unclassified",) + x for x in rng.sample(pool_u, int(N_SAMPLE * 0.4))]
        rng.shuffle(samp)
        with open(vp, "w", newline="", encoding="utf-8-sig") as f:
            wr = csv.writer(f)
            wr.writerow(["nr", "affiliation_segment", "predicted", "gold", "comment"])
            for i, (kind, lab, s) in enumerate(samp, 1):
                wr.writerow([i, s, lab if kind == "classified" else "none", "", ""])
        print(f"[Modul 18] Handstichprobe -> {vp} ({len(samp)} Zeilen, Spalte 'gold' ausfüllen)")
    else:
        print(f"[Modul 18] Handstichprobe existiert bereits, nicht überschrieben: {vp.name}")

    # Abbildung: früh vs. spät (Hantel-Diagramm), englisch
    fig_dir = config.FIGURES / "en"; fig_dir.mkdir(exist_ok=True)
    rr = sorted(rows, key=lambda r: r["prev_ident_" + l])
    fig, ax = plt.subplots(figsize=(9.5, 7.5))
    for i, r in enumerate(rr):
        a, b = r["prev_ident_" + e], r["prev_ident_" + l]
        ax.plot([a, b], [i, i], color="#2e7d32" if b > a else "#c0392b", lw=2.2, alpha=0.75, zorder=1)
        ax.scatter([a], [i], s=55, color="white", edgecolor="#555", zorder=2)
        ax.scatter([b], [i], s=55, color="#1f4e79", zorder=3)
    ax.set_yticks(range(len(rr))); ax.set_yticklabels([r["discipline"] for r in rr])
    ax.set_xlabel("Radiation-oncology papers with a co-author from the discipline\n"
                  "(% of papers with an identifiable partner discipline)")
    ax.scatter([], [], s=55, color="white", edgecolor="#555", label=e.replace("-", "–"))
    ax.scatter([], [], s=55, color="#1f4e79", label=l.replace("-", "–"))
    ax.legend(frameon=False, loc="lower right"); ax.grid(axis="x", alpha=0.3)
    fig.tight_layout(); fig.savefig(fig_dir / "c_disciplines.png", dpi=200); plt.close(fig)
    print("[Modul 18] Abbildung -> en/c_disciplines.png")


if __name__ == "__main__":
    run()
