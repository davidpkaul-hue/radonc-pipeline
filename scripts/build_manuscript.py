"""Baut aus einem Manuskript in Markdown zwei Word-Dateien (und ein PDF).

  <name>.docx               Einreichungsfassung: Abbildungen gesammelt am Ende
  <name>_Lesefassung.docx   Lesefassung: jede Abbildung steht hinter dem Absatz,
  <name>_Lesefassung.pdf    in dem sie zum ersten Mal zitiert wird (Tabellen im
                            Haupttext stehen ohnehin an ihrer Stelle)

Erwartet im Markdown einen Abschnitt "## Figure legends", in dem auf jede Legende
("Fig. 1 ...") eine Bildzeile ("![](pfad.png)") folgt. Abbildungen und Tabellen des
Supplements bleiben im Supplement.

Alle Schrift wird schwarz gesetzt (Überschriften, Links). Vorlage:
docs/drafts/vorlage_schrift_schwarz.docx. Braucht pandoc, für das PDF LibreOffice.

Aufruf:  python build_manuscript.py docs/drafts/Paper_Gesamt/Paper_Evolution_v5_FULL.md
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "docs" / "drafts" / "vorlage_schrift_schwarz.docx"
NOTE = ("*Reading version: figures are placed after the paragraph in which they are "
        "first cited. Not the submission file.*")


def reading_markdown(md: str) -> str:
    """Setzt jede Hauptabbildung hinter den Absatz ihrer ersten Nennung."""
    head, rest = md.split("## Figure legends", 1)
    legends, tail = rest.split("\n---\n", 1)
    figs, supp_figs = {}, []
    for m in re.finditer(r"(?m)^((?:Supplementary )?Fig\. (S?\d+) .+)\n\n(!\[\]\(.+\))", legends):
        legend, num, image = m.group(1), m.group(2), m.group(3)
        if num.startswith("S"):
            supp_figs.append(f"{image}\n\n{legend}")
        else:
            figs[num] = f"{image}\n\n{legend}"
    start = head.index("## 1. Introduction")
    front, body = head[:start], head[start:]
    paras = body.split("\n\n")
    placed = set()
    out = []
    for para in paras:
        out.append(para)
        if para.lstrip().startswith(("#", "|", "Table ")):
            continue
        for num in sorted(figs, key=int):
            if num not in placed and re.search(rf"Fig\. {num}(?!\d)", para):
                out.append(figs[num])
                placed.add(num)
    missing = sorted(set(figs) - placed, key=int)
    if missing:
        raise SystemExit(f"Abbildung(en) ohne Nennung im Text: {missing}")
    body = "\n\n".join(out).rstrip().rstrip("-").rstrip()
    front = front.replace("\n---\n\n## Abstract", f"\n{NOTE}\n\n---\n\n## Abstract", 1)
    if supp_figs:
        tail = tail.replace("### Supplementary Methods",
                            "\n\n".join(supp_figs) + "\n\n### Supplementary Methods", 1)
    return f"{front}{body}\n\n---\n{tail}"


def to_docx(md_path: Path, out: Path) -> None:
    subprocess.run(["pandoc", str(md_path), "-f", "markdown", "-o", str(out),
                    f"--reference-doc={TEMPLATE}", f"--resource-path={md_path.parent}"],
                   check=True)
    tmp = out.with_suffix(".tmp")
    with zipfile.ZipFile(out) as z, zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as o:
        for item in z.infolist():
            if item.filename.endswith("/"):
                continue
            data = z.read(item.filename)
            if item.filename in ("word/styles.xml", "word/document.xml", "word/footnotes.xml"):
                data = re.sub(r"<w:color [^>]*/>", '<w:color w:val="000000"/>',
                              data.decode("utf-8")).encode("utf-8")
            o.writestr(item, data)
    os.replace(tmp, out)


def main(src: str) -> None:
    md_path = Path(src).resolve()
    stem = md_path.name.replace("_FULL.md", "").replace(".md", "")
    out_dir = md_path.parent
    to_docx(md_path, out_dir / f"{stem}.docx")
    reading = out_dir / f".{stem}_Lesefassung.md"
    reading.write_text(reading_markdown(md_path.read_text(encoding="utf-8")), encoding="utf-8")
    docx = out_dir / f"{stem}_Lesefassung.docx"
    try:
        to_docx(reading, docx)
    finally:
        reading.unlink()
    print(f"[build] {stem}.docx und {docx.name}")
    office = shutil.which("soffice") or shutil.which("libreoffice")
    if office:
        subprocess.run([office, "--headless", "--convert-to", "pdf", "--outdir", str(out_dir),
                        str(docx)], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print(f"[build] {stem}_Lesefassung.pdf")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    main(sys.argv[1])
