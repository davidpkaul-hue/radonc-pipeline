"""Regelstand der Pipeline (RO-Filter und Dublettenregel).

  v5             Stand des Manuskripts v5 (Standard, reproduziert dessen Zahlen)
  v6             RO-Filter und Dublettenregel nach der Handprüfung vom Dezember 2026 korrigiert
  v6-filter      nur der korrigierte RO-Filter      (zum Zerlegen der Unterschiede)
  v6-dubletten   nur die korrigierte Dublettenregel (zum Zerlegen der Unterschiede)

Umschalten mit der Umgebungsvariable RADONC_RULES. Jeder Stand außer v5 liest und
schreibt in eigenen Unterordnern (cache/regeln_<stand>, outputs/regeln_<stand>), damit
der alte Stand erhalten bleibt. radonc_regelvergleich.py legt sie an und rechnet neu.

Mit RADONC_SUBDIR lässt sich auch v5 in einen Unterordner rechnen (Kontrolllauf).
"""
from __future__ import annotations

import os

import config

RULES = os.environ.get("RADONC_RULES", "v5").lower()
if RULES not in ("v5", "v6", "v6-filter", "v6-dubletten"):
    raise ValueError(f"RADONC_RULES={RULES!r} unbekannt")

RO_FILTER_V6 = RULES in ("v6", "v6-filter")
DUPLICATES_V6 = RULES in ("v6", "v6-dubletten")
SUBDIR = os.environ.get("RADONC_SUBDIR") or ("" if RULES == "v5" else f"regeln_{RULES}")

if SUBDIR:
    config.CACHE = config.ROOT / "cache" / SUBDIR
    config.OUTPUTS = config.ROOT / "outputs" / SUBDIR
    config.FIGURES = config.OUTPUTS / "figures"
    config.TABLES = config.OUTPUTS / "tables"
    for _d in (config.CACHE, config.FIGURES / "en", config.TABLES, config.OUTPUTS / "validation"):
        _d.mkdir(parents=True, exist_ok=True)
