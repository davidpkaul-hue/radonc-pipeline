"""Modul 1b — Dokumenttyp-Bereinigung (nur Vollartikel).

OpenAlex führt Kongress-Abstracts (ASTRO in IJROBP, ESTRO in Radiotherapy and
Oncology, DEGRO in Strahlentherapie und Onkologie, AAPM in Medical Physics,
Röntgenkongress in RöFo), Errata, Leserbriefe und Nachrufe als type "article".
Dieses Modul lädt die bibliografischen Angaben (Heft, Seiten) nach, stuft jeden
Datensatz ein und schreibt den bereinigten Analyse-Korpus.

  fetch_biblio()  -> cache/biblio.jsonl            ({id, biblio, doi, language}); resumierbar
  build()         -> cache/refs_articles.jsonl     (nur Vollartikel)
                     cache/doctype_excluded.jsonl  ({id, year, reason})
                     outputs/tables/doctype_by_year.csv

Regeln (classify): siehe REASONS. Jede Regel ist konservativ gewählt und in
docs/METHODS.md beschrieben. Die Einstufung ist eine Heuristik, kein Register.

Aufruf:  python radonc_doctype.py            # fetch (falls nötig) + build
         python radonc_doctype.py --build    # nur einstufen (kein Netz)
"""
from __future__ import annotations

import csv
import json
import re
import sys
import unicodedata
from collections import Counter, defaultdict

import config
import radonc_common as rc
import regelstand


def _short(wid: str) -> str:
    return wid.rstrip("/").split("/")[-1]


def fetch_biblio(out: str = "biblio.jsonl", batch: int = 100) -> int:
    """Lädt biblio/doi/language für alle Datensätze nach (resumierbar)."""
    path = config.CACHE / out
    ids = [w["id"] for w in rc.read_jsonl(config.CORPUS_ALL, raw=True)]
    done = set()
    if path.exists():
        done = {r["id"] for r in rc.read_jsonl(out, raw=True)}
    todo = [i for i in ids if i not in done]
    print(f"[Modul 1b] biblio: {len(done)} vorhanden, {len(todo)} zu laden")
    n = 0
    with open(path, "a", encoding="utf-8") as f:
        for k in range(0, len(todo), batch):
            chunk = todo[k:k + batch]
            data = rc._get("works", {
                "filter": "ids.openalex:" + "|".join(_short(i) for i in chunk),
                "select": "id,biblio,doi,language", "per-page": batch})
            for rec in data.get("results", []):
                f.write(json.dumps({"id": rec["id"], "biblio": rec.get("biblio") or {},
                                    "doi": rec.get("doi"), "language": rec.get("language")},
                                   ensure_ascii=False) + "\n")
                n += 1
            f.flush()
            if (k // batch) % 20 == 0:
                print(f"  ... {k + len(chunk)}/{len(todo)}")
    print(f"[Modul 1b] {n} Datensätze neu geladen -> {path}")
    return n


# --- Einstufung ------------------------------------------------------------
REASONS = {
    "abstract_code": "Titel beginnt mit einer Abstract-Nummer (ESTRO PO-/OC-/EP-, "
                     "AAPM SU-E-T-, reine Nummern)",
    "non_research": "Erratum, Korrektur, Leserbrief/Antwort, Kommentar, Nachruf, "
                    "Editorial, Kongressankündigung",
    "supplement_no_refs": "Supplement-Heft oder Seitenzahl mit Buchstaben-Präfix "
                          "(S123, E613, e5) und keine Referenzen",
    "single_page_no_refs": "eine einzige Seite und keine Referenzen",
    "no_pages_no_refs": "keine Seitenangabe, keine Referenzen, und Abstract-"
                        "Zeitschrift oder gar keine Quelle",
    "duplicate": "zweiter Datensatz mit gleichem Titel (Repositoriums- oder PubMed-Kopie)",
}

# Zeitschriften, die Kongress-Abstracts als eigene DOI-Einträge führen.
ABSTRACT_JOURNALS = (
    "international journal of radiation oncology", "radiotherapy and oncology",
    "strahlentherapie und onkologie", "medical physics", "physica medica",
    "röfo", "nuklearmedizin", "pneumologie", "aktuelle urologie",
    "journal of clinical oncology", "european journal of cancer",
    "annals of oncology", "neuro-oncology", "brachytherapy",
)

_CODE = re.compile(
    r"^\s*\(?(?:"
    r"(?i:po|oc|ep|pd|pv|sp|pp|pb|pc|pt|ot|bp|lb|pl|ps|mo|tu|we|th|sa|fr)[\s\-‐‑–]*\d{2,}"  # PO-0808, OC-0193
    r"|(?i:su)[\s\-‐‑–]+\d{2,}"          # SU ohne Trenner ist ein Präparatcode (SU11657)
    r"|[POE][\s\-‐‑–]*\d{2,}"            # P-261, P092, O12
    r"|[poe][\s\-‐‑–]+\d{2,}"            # klein ohne Trenner ist ein Protein (p53, p38)
    r"|(?i:su|mo|tu|we|th|sa|fr)[\-‐‑–][a-zA-Z]{1,4}[\-‐‑–]"   # SU-FF-T-217, TU‐CD‐304‐03
    r"|(?i:e-?poster)"
    r"|\d{1,5}\s*(?::|\.(?!\d)|(?i:poster|oral)|$)"   # "893 poster", "166: ...", "2240"; nicht "2.5D", "1.5 T"
    r")")
_NONRES = re.compile(
    r"^\s*(?:erratum|errata|corrigend|correction(?: to\b|:)|author correction|publisher correction"
    r"|retraction|in regard to|in reply|reply to|reply:|response to|in response to|re:"
    r"|comments? (?:on|to)\b|kommentar\b|letter to|leserbrief|in memor|obituary|nachruf"
    r"|laudatio|editorial\b|book review|buchbesprechung|issue highlights|meeting report"
    r"|degro[\s\-–/]+(?:ögro|sasro|20\d\d|kongress|jahrestagung)"
    r"|preface|foreword|vorwort|mitteilungen|announcement)", re.I)
_SUPPL = re.compile(r"suppl|abstract|^\s*s\s*\d|\ds\s*$|^\s*s\s*$", re.I)
_PREFIX_PAGE = re.compile(r"^[sep]\d", re.I)


def classify(work: dict, title: str, biblio: dict | None) -> str | None:
    """Grund für den Ausschluss (Schlüssel aus REASONS) oder None = Vollartikel."""
    t = title or ""
    if _CODE.search(t):
        return "abstract_code"
    if _NONRES.search(t):
        return "non_research"
    if work.get("referenced_works"):
        return None                      # Referenzliste vorhanden -> Vollartikel
    b = biblio or {}
    issue = (b.get("issue") or "").strip()
    first = (b.get("first_page") or "").strip()
    last = (b.get("last_page") or "").strip()
    src = ((work.get("primary_location") or {}).get("source") or {})
    name = (src.get("display_name") or "").lower()
    if _SUPPL.search(issue) or _PREFIX_PAGE.match(first):
        return "supplement_no_refs"
    if first and (last == first or not last) and len(first) <= 4 and first.isdigit():
        return "single_page_no_refs"
    if (not first and not t.lstrip().startswith("[")       # übersetzte Titel älterer Originalarbeiten
            and (not name or any(name.startswith(j) for j in ABSTRACT_JOURNALS))):
        return "no_pages_no_refs"
    return None


# --- Dubletten, korrigierte Regel (Regelstand v6, siehe regelstand.py) ------
# Gleicher Titel allein genügt nicht: wiederkehrende Titel (Studienvorstellungen,
# Leitlinien-Neufassungen, Übersichten) sind eigene Artikel. Zweitabdrucke in einer anderen
# Zeitschrift, Repositoriumskopien und Konferenzfassungen gelten weiter als derselbe Artikel.
MAX_YEAR_GAP = 3
_PROCEEDINGS = re.compile(r"proceedings|lecture notes|conference|congress|symposium", re.I)
_ABSTRACT_PAGE = re.compile(r"^s\s?\d|^e\d{1,4}$", re.I)


def _fold(s: str) -> str:
    return unicodedata.normalize("NFKD", s.lower().replace("ß", "ss")).encode("ascii", "ignore").decode()


def _tokens(name: str) -> set:
    return {t for t in re.split(r"[^a-z]+", _fold(name)) if len(t) > 2}


def _same_authors(a: dict, b: dict) -> bool:
    """Mindestens die Hälfte der kürzeren Autorenliste findet sich in der anderen."""
    A, B = ([_tokens((x.get("author") or {}).get("display_name") or x.get("raw_author_name") or "")
             for x in w.get("authorships", [])] for w in (a, b))
    A, B = [t for t in A if t], [t for t in B if t]
    if not A or not B:
        return True                      # keine Angaben -> kein Gegenbeweis
    if len(A) > len(B):
        A, B = B, A
    hit = sum(any(len(x & y) >= min(2, len(x), len(y)) for y in B) for x in A)
    return 2 * hit >= len(A)


def _meta(w: dict, rec: dict | None) -> dict:
    rec = rec or {}
    b = rec.get("biblio") or {}
    src = ((w.get("primary_location") or {}).get("source") or {})
    g = lambda k: (b.get(k) or "").strip().lower()
    return {"refs": set(w.get("referenced_works") or []), "year": w.get("publication_year") or 0,
            "source": (src.get("display_name") or "").lower(), "type": src.get("type") or "",
            "doi": (rec.get("doi") or "").lower(), "volume": g("volume"), "issue": g("issue"),
            "first": g("first_page"), "last": g("last_page")}


def same_article(a: dict, b: dict, ma: dict, mb: dict) -> bool:
    """Sind zwei Datensätze mit gleichem Titel derselbe Artikel?"""
    if not _same_authors(a, b):
        return False
    common = len(ma["refs"] & mb["refs"])
    if common >= 3 and 2 * common >= min(len(ma["refs"]), len(mb["refs"])):
        return True                      # weitgehend gleiche Referenzliste
    if abs(ma["year"] - mb["year"]) > MAX_YEAR_GAP:
        return False                     # Neufassung Jahre später
    if (ma["source"] and ma["source"] == mb["source"] and ma["doi"] and mb["doi"]
            and ma["doi"] != mb["doi"] and ma["first"] and mb["first"] and ma["first"] != mb["first"]
            and not (ma["volume"] == mb["volume"] and ma["issue"] and ma["issue"] == mb["issue"])):
        return False                     # zwei Beiträge derselben Zeitschrift
    return True


def quality(m: dict, wid: str) -> tuple:
    """Rang für den behaltenen Datensatz: Zeitschriftenartikel vor Tagungsbeitrag oder Abstract
    vor Repositorium; dann DOI, Seiten, Referenzen vorhanden, Erstveröffentlichung, Länge der Liste."""
    if m["type"] == "repository" or (not m["source"] and not m["doi"]):
        tier = 0
    elif (m["type"] != "journal" or _PROCEEDINGS.search(m["source"]) or _SUPPL.search(m["issue"])
            or (_ABSTRACT_PAGE.match(m["first"]) and (m["last"] in ("", m["first"]) or m["first"][0] == "s"))):
        tier = 1
    else:
        tier = 2
    return (tier, bool(m["doi"]), bool(m["first"]), bool(m["refs"]), -m["year"], len(m["refs"]), wid)


def duplicates_v6(cand: list, tit: dict, bib: dict, norm) -> dict:
    """{entfernte id: behaltene id}. Paare gleichen Titels werden einzeln geprüft und
    zusammenhängende Paare zu einer Gruppe verbunden."""
    groups = defaultdict(list)
    for w in cand:
        k = norm(tit.get(w["id"], ""))
        if len(k) > 30:
            groups[k].append(w)
    out = {}
    for ws in groups.values():
        if len(ws) < 2:
            continue
        m = {w["id"]: _meta(w, bib.get(w["id"])) for w in ws}
        rest = list(ws)
        while rest:
            comp, queue = [], [rest.pop(0)]
            while queue:
                x = queue.pop()
                comp.append(x["id"])
                near = [y for y in rest if same_article(x, y, m[x["id"]], m[y["id"]])]
                rest = [y for y in rest if y not in near]
                queue += near
            best = max(comp, key=lambda i: quality(m[i], i))
            out.update({i: best for i in comp if i != best})
    return out


def build(dst: str = config.CORPUS_ARTICLES) -> dict:
    """Schreibt den bereinigten Korpus und die Ausschluss-Statistik."""
    bib = {r["id"]: r.get("biblio") or {} for r in rc.read_jsonl("biblio.jsonl", raw=True)}
    full_bib = ({r["id"]: r for r in rc.read_jsonl("biblio.jsonl", raw=True)}
                if regelstand.DUPLICATES_V6 else {})
    tit = {r["id"]: r.get("title") or "" for r in rc.read_jsonl("titles.jsonl", raw=True)}
    by_year = defaultdict(Counter)
    reasons = Counter()
    excluded = []

    def norm(t):
        return re.sub(r"[^a-z0-9]", "", (t or "").lower())

    def kept():
        cand = []
        for w in rc.read_jsonl(config.CORPUS_ALL, raw=True):
            y = w.get("publication_year")
            by_year[y]["all"] += 1
            r = classify(w, tit.get(w["id"], ""), bib.get(w["id"]))
            if r:
                by_year[y][r] += 1
                reasons[r] += 1
                excluded.append({"id": w["id"], "year": y, "reason": r})
                continue
            cand.append(w)
        if regelstand.DUPLICATES_V6:
            drop = duplicates_v6(cand, tit, full_bib, norm)
            for w in cand:
                y = w.get("publication_year")
                if w["id"] in drop:
                    by_year[y]["duplicate"] += 1
                    reasons["duplicate"] += 1
                    excluded.append({"id": w["id"], "year": y, "reason": "duplicate",
                                     "kept": drop[w["id"]]})
                    continue
                by_year[y]["articles"] += 1
                yield w
            return
        # Dubletten: gleicher normalisierter Titel (über 30 Zeichen); behalten wird der
        # Datensatz mit der längsten Referenzliste, bei Gleichstand der mit Seitenangabe.
        best = {}
        for w in cand:
            k = norm(tit.get(w["id"], ""))
            if len(k) <= 30:
                continue
            score = (len(w.get("referenced_works") or []),
                     bool((bib.get(w["id"]) or {}).get("first_page")), w["id"])
            if k not in best or score > best[k][0]:
                best[k] = (score, w["id"])
        for w in cand:
            y = w.get("publication_year")
            k = norm(tit.get(w["id"], ""))
            if len(k) > 30 and best[k][1] != w["id"]:
                by_year[y]["duplicate"] += 1
                reasons["duplicate"] += 1
                excluded.append({"id": w["id"], "year": y, "reason": "duplicate"})
                continue
            by_year[y]["articles"] += 1
            yield w

    n = rc.write_jsonl(dst, kept())
    rc.write_jsonl("doctype_excluded.jsonl", excluded)
    out = config.TABLES / "doctype_by_year.csv"
    cols = ["all", "articles"] + list(REASONS)
    with open(out, "w", newline="", encoding="utf-8") as f:
        wr = csv.writer(f)
        wr.writerow(["jahr"] + cols + ["anteil_ausgeschlossen_pct"])
        for y in sorted(k for k in by_year if k is not None):
            c = by_year[y]
            wr.writerow([y] + [c[k] for k in cols]
                        + [round(100 * (c["all"] - c["articles"]) / c["all"], 1)])
    tot = sum(c["all"] for c in by_year.values())
    print(f"[Modul 1b] {tot} Datensätze -> {n} Vollartikel "
          f"({tot - n} ausgeschlossen, {100 * (tot - n) / tot:.1f} %) -> {dst}")
    for k, v in reasons.most_common():
        print(f"  {k:<22}{v:>6}  {REASONS[k]}")
    print(f"[Modul 1b] Tabelle -> {out.name}")
    return {"all": tot, "articles": n, "reasons": dict(reasons)}


if __name__ == "__main__":
    if "--build" not in sys.argv:
        fetch_biblio()
    build()
