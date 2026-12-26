"""Rechnet die Kennzahlen des Papers für einen Regelstand neu (siehe regelstand.py).

Der alte Stand in cache/ und outputs/ wird nur gelesen. Jeder Lauf bekommt eigene
Unterordner. Es wird nichts geladen (kein Netz), alle Eingaben kommen aus dem Cache.

Aufruf:  python radonc_regelvergleich.py v5 v6 v6-filter v6-dubletten
         v5 ist hier ein Kontrolllauf in regeln_v5-kontrolle.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ["refs.jsonl", "titles.jsonl", "biblio.jsonl", "pubdates.jsonl",
       "benchmark_groupby.json", "institution_geo.json"]
GOLD = ["validation_sample.csv", "discipline_sample.csv"]


def prepare(sub: str) -> None:
    """Eingaben als Kopie bereitstellen (auf APFS ohne zusätzlichen Platzbedarf)."""
    for src, dst, names in ((ROOT / "cache", ROOT / "cache" / sub, RAW),
                            (ROOT / "outputs" / "validation", ROOT / "outputs" / sub / "validation", GOLD)):
        dst.mkdir(parents=True, exist_ok=True)
        for n in names:
            if not (dst / n).exists():
                if subprocess.run(["cp", "-c", src / n, dst / n], capture_output=True).returncode:
                    shutil.copy2(src / n, dst / n)


def run() -> None:
    import radonc_common as rc

    def offline(*a, **k):
        raise RuntimeError("Regelvergleich läuft ohne Netz; Eingabe fehlt im Cache")
    rc._get = offline
    import radonc_doctype, radonc_geo, radonc_persons
    radonc_doctype.build()
    radonc_geo.build_radonc_senior_set(min_strict=2)
    radonc_persons.person_map(rebuild=True)
    import radonc_dynamics, radonc_paperb as pb, radonc_paperb_extra as ex, radonc_paperb_network as pn
    import radonc_paperb_ties as t1, radonc_paperb_ties2 as t2, validation_baselines
    validation_baselines.main()
    W = pb.load()
    pb.trends(W)
    pb.trends(pb.load(raw=True), tag="_all_records")
    pb.coupling(W); pb.benchmark(); pb.disciplines()
    pn.consensus_network(); pn.network_slices()
    t1.run()
    d = t2._load(); t2.cohorts(d); t2.relocation(d)
    ex.concentration(); ex.concentration_clinical(); ex.munich_network(); ex.seasonality(); ex.hub()
    radonc_dynamics.run()


if __name__ == "__main__":
    if os.environ.get("RADONC_REGELLAUF"):
        run()
    else:
        for rules in sys.argv[1:] or ["v5", "v6", "v6-filter", "v6-dubletten"]:
            sub = "regeln_v5-kontrolle" if rules == "v5" else f"regeln_{rules}"
            prepare(sub)
            env = dict(os.environ, RADONC_REGELLAUF="1", RADONC_RULES=rules, RADONC_SUBDIR=sub,
                       PYTHONHASHSEED="0", PYTHONUNBUFFERED="1")
            log = ROOT / "outputs" / sub / "lauf.log"
            with open(log, "w", encoding="utf-8") as f:
                rc_ = subprocess.run([sys.executable, __file__], cwd=ROOT / "scripts", env=env,
                                     stdout=f, stderr=subprocess.STDOUT).returncode
            print(f"{rules}: Ende {rc_}, Protokoll {log.relative_to(ROOT)}")
