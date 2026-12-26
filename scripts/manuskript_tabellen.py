"""Erzeugt die Supplement-Tabellen S1 bis S11 des Manuskripts als Markdown aus den Ausgaben.

Damit steht in den Tabellen keine von Hand übertragene Zahl. Mit --pruefen <manuskript.md>
wird verglichen, ob jede Tabellenzeile wörtlich im Manuskript steht.

Aufruf:  python manuskript_tabellen.py                                 (v5, outputs/)
         RADONC_RULES=v6 python manuskript_tabellen.py --pruefen <md>  (v6, outputs/regeln_v6)
"""
from __future__ import annotations

import csv
import json
import re
import sys
from collections import Counter

import regelstand  # noqa: F401  (lenkt config auf den Regelstand um)
import config
import radonc_common as rc
from radonc_paperb import wilson

T = config.TABLES
MIN = 5


def rd(n):
    return list(csv.DictReader(open(T / n, encoding="utf-8")))


def raw(n):
    return list(csv.reader(open(T / n, encoding="utf-8")))[1:]


def n0(x):
    return f"{int(float(x)):,}"


def sg(x):
    return f"{float(x):+.1f}".replace("-", "−")


def row(*c):
    return "| " + " | ".join(str(x) for x in c) + " |"


EN = {"München": "Munich", "Wien": "Vienna", "Zürich": "Zurich"}
LAND = {"DE": "Germany", "AT": "Austria", "CH": "Switzerland"}
TERM = {"SBRT/SABR": "SBRT/SABR", "MR-guided RT": "MR-guided radiotherapy", "adaptive RT": "adaptive radiotherapy",
        "IGRT": "image-guided radiotherapy"}


def leading_cities():
    """Mitglieder je Community und Stadt."""
    C = {}
    for r in rd("network_nodes.csv"):
        C.setdefault(int(r["community"]), Counter())[EN.get(r["stadt"], r["stadt"])] += 1
    return C


def tables() -> dict:
    J = json.load(open(T / "paper_b_numbers.json", encoding="utf-8"))
    t, a = J["trends"], J["trends_all_records"]
    out = {}
    ex = Counter(r["reason"] for r in rc.read_jsonl("doctype_excluded.jsonl", raw=True))
    out["S1"] = [f"| {n0(ex[k])} |" for k in ("abstract_code", "non_research", "supplement_no_refs", "single_page_no_refs",
                                              "no_pages_no_refs", "duplicate")] + [f"| Total | {n0(sum(ex.values()))} |"]
    s2 = lambda lab, x: row(lab, n0(x["n_papers"]), f"{x['authors']['early']['mean']:.1f} → {x['authors']['late']['mean']:.1f}",
                            *(f"{x[m]['early']['pct']} → {x[m]['late']['pct']}" for m in ("international", "international_led", "multicentre")))
    out["S2"] = [s2("Full articles (reported)", t), s2("All records, uncleaned", a)]
    names = {"Physics / eng": "Physics / engineering / computer science", "Industry": "Industry",
             "Medical onc": "Medical oncology / haematology / internal medicine", "Biology": "Biology / basic science",
             "ENT": "ENT / head and neck / maxillofacial", "Gynaec": "Gynaecology / senology", "Pneum": "Pneumology",
             "Ophth": "Ophthalmology"}
    D = rd("b_disciplines.csv")
    clear = {r["discipline"] for r in D if float(r["change_ci95_low"]) > 0 or float(r["change_ci95_high"]) < 0}
    assert len(clear) == 8 and all(any(d.startswith(k) for k in names) for d in clear), clear
    out["S3"] = []
    for k, lab in names.items():
        r = next(r for r in D if r["discipline"].startswith(k))
        out["S3"].append(row(lab, r["prev_ident_2000-2004"], r["prev_ident_2005-2020"], r["prev_ident_2021-2025"],
                             f"{sg(r['change_ident_pp'])} ({sg(r['change_ci95_low'])} to {sg(r['change_ci95_high'])})",
                             f"{r['prev_all_2000-2004']} → {r['prev_all_2021-2025']}"))
    s4 = [("IMRT", "tech_IMRT"), ("SBRT/SABR", "tech_SBRT/SABR"), ("Stereotactic radiotherapy/radiosurgery", "tech_Stereotaxie"),
          ("Protons", "tech_Protonen"), ("Brachytherapy", "tech_Brachytherapie"), ("MR-Linac/MR-guided radiotherapy", "tech_MR-Linac/MRgRT"),
          ("Adaptive radiotherapy", "tech_Adaptiv"), ("Artificial intelligence/deep learning", "tech_KI/Deep Learning"),
          ("Prostate", "entity_Prostata"), ("Metastases", "entity_Metastasen"), ("Brain/central nervous system", "entity_Hirn/ZNS"),
          ("Brain/central nervous system, without brain metastases", "entity_Hirn/ZNS ohne Metastasen"), ("Lung", "entity_Lunge"),
          ("Breast", "entity_Brust/Mamma"), ("Head and neck", "entity_Kopf-Hals"), ("Gynaecological", "entity_Gynäkologie"),
          ("Lymphoma", "entity_Lymphom")]
    pv = lambda p: "<0.001" if p < .001 else f"{p:.3f}" if p < .0095 else f"{p:.2f}" if p < .095 else f"{p:.1f}"
    ci = lambda x: f"{x['pct']} ({abs(x['lo'])}–{x['hi']})"
    out["S4"] = [row(lab, ci(t[k]["early"]), ci(t[k]["late"]), pv(t[k]["p"])) for lab, k in s4]
    out["S5"] = []
    for lab, k in (("Metastases", "Metastasen"), ("Lung", "Lunge"), ("Prostate", "Prostata"),
                   ("Brain/central nervous system", "Hirn/ZNS"), ("Breast", "Brust/Mamma")):
        c = J["coupling"][k]; e, l = c["early"], c["late"]
        out["S5"].append(row(lab, f"{e['tech_within_entity_pct']} → {l['tech_within_entity_pct']}",
                             f"{e['tech_outside_entity_pct']} → {l['tech_outside_entity_pct']}",
                             str(c["rise_pp"]).replace("-", "−"), str(c["rise_via_tech_pp"]).replace("-", "−")))
    M = {r["faculty"]: r for r in rd("b_munich.csv")}
    nE, nL = J["concentration"]["early"]["n"], J["concentration"]["late"]["n"]
    out["S6"] = []
    for r in rd("b_concentration.csv")[:14]:
        c = EN.get(r["city"], r["city"])
        out["S6"].append(row(c, LAND[r["country"]], n0(r["n_2000_2025"]), r["share_pct"],
                             f"{r['share_early']} ({r['lo_early']}–{r['hi_early']})", f"{r['share_late']} ({r['lo_late']}–{r['hi_late']})"))
        if c == "Munich":
            for f in ("LMU", "TUM"):
                m = M[f]
                w = lambda k, n: "{:.1f} ({:.1f}–{:.1f})".format(100 * k / n, *wilson(k, n))
                out["S6"].append(row(f"of which {f}", "", m["n_2000_2025"], f"{100 * int(m['n_2000_2025']) / J['concentration']['assigned']:.1f}",
                                     w(int(m["n_early"]), nE), w(int(m["n_late"]), nL)).replace("|  |", "| |"))
    small = lambda x: "<5" if 0 < int(x) < MIN else str(x)
    stab, lead = J["network"]["stability"], leading_cities()
    out["S7"] = []
    for i, r in enumerate(rd("network_community_profile.csv")):
        n = int(r["members"])
        L = sorted(((c, k) for c, k in lead[int(r["community"])].items() if k >= MIN), key=lambda x: (-x[1], x[0]))
        cut = L[2][1] if len(L) > 2 else 0
        L = [x for x in L if x[1] >= cut]
        terms = "; ".join(re.sub(r"(\d)x \(.*?\)", r"\1×", q) for q in r["enriched_terms"].split("; ")) or "none"
        for k, v in TERM.items():
            terms = re.sub(rf"(?<![\w-]){re.escape(k)}(?= \d)", v, terms)
        out["S7"].append(row(i + 1, n, ", ".join(f"{c} ({k})" for c, k in L) if n >= 10 else "not named",
                             " / ".join(small(r[c]) for c in ("DE", "AT", "CH")), terms, f"{stab[i]:.2f}"))
    out["S8"] = []
    for r in rd("b_hub_number.csv"):
        k = int(r["senior_individuals"])
        out["S8"].append(row(r["hub_number"], n0(r["authors"]), r["pct"], r["cum_pct"], small(k), "" if 0 < k < MIN else r["senior_pct"]))
    out["S9"] = [row(r[0].replace("-", "–"), n0(r[1]), f"{r[2]}% ({r[3]}–{r[4]})", f"{r[5]}% ({r[6]}–{r[7]})", n0(r[8]),
                     f"{r[9]}% ({r[10]}–{r[11]})", f"{r[12]}% ({r[13]}–{r[14]})") for r in raw("b_tie_cohorts.csv")]
    G, K = J["tie_relocation"]["groups"], J["tie_relocation"]["controls"]
    out["S10"] = [row(lab, G[k]["ties"], G[k]["movers"], f"{G[k]['pct']} ({G[k]['lo']}–{G[k]['hi']})", f"{G[k]['per_year_before']:.2f}",
                      f"{G[k]['per_year_after']:.2f}") for lab, k in (("Stayed at the old site", "old_site"), ("In a third city", "third_city"),
                                                                       ("Moved along", "moved_along"))]
    out["S10"] += [row(f"Comparison: {lab}, neither moved", f"{K[k]['pair_years']:,} pair-years", "", K[k]["pct"], f"{K[k]['per_year_before']:.2f}",
                       f"{K[k]['per_year_after']:.2f}").replace("|  |", "| |") for lab, k in (("same site", "same_city"), ("different sites", "different_cities"))]
    mon = "January (estimated),February,March,April,May,June,July,August,September,October,November,December".split(",")
    h = lambda x: int(float(x) + .5)
    z = lambda a, b, c: f"{h(a)} ({h(b)}–{h(c)})"
    out["S11"] = [row(m, n0(r[1]), z(*r[2:5]), n0(r[5]), z(*r[6:9])) for m, r in zip(mon, raw("b_seasonality.csv"))]
    return out


if __name__ == "__main__":
    X = tables()
    if "--pruefen" in sys.argv:
        md = open(sys.argv[sys.argv.index("--pruefen") + 1], encoding="utf-8").read()
        bad = [(k, r) for k, R in X.items() for r in R if r not in md]
        print(f"[tabellen] {regelstand.RULES}: {sum(map(len, X.values()))} Zeilen geprüft, {len(bad)} abweichend")
        for b in bad:
            print("  ", *b)
        raise SystemExit(bool(bad))
    for k, R in X.items():
        print(f"## {k}", *R, sep="\n")
