"""Bibliothek — Personen statt Autorenprofile (Datenfalle P3).

OpenAlex spaltet eine Person oft in mehrere Autorenprofile. Rund jedes zehnte
Senior-Profil ist eine Dublette. Für alles, was Personen zählt oder über die Zeit
verfolgt (Mobilität, Kooperationsdauer, Zentralität), müssen Profile deshalb zu
Personen verschmolzen werden.

  person_map()  -> {author-id: kanonische id}  (gecacht in cache/senior_person_map.json)

Regel (konservativ, aus radonc_network_profile.merge_map): gleicher Nachname;
erste Vornamen gleich, Präfix oder Initiale; zweite Vornamen/Initialen ohne
Widerspruch.
"""
from __future__ import annotations

import json

import config
import radonc_common as rc
import radonc_geo as g
from radonc_network_profile import merge_map


_CACHE = ("senior_person_map_articles.json" if config.ARTICLES_ONLY
          else "senior_person_map.json")


def person_map(cache: str = _CACHE, rebuild: bool = False) -> dict:
    path = config.CACHE / cache
    if path.exists() and not rebuild:
        return json.load(open(path, encoding="utf-8"))
    sid, _ = g.load_senior_set()
    names = {}
    for w in rc.read_jsonl("refs.jsonl"):
        for a in w.get("authorships", []):
            au = a.get("author") or {}
            if au.get("id") in sid:
                names[au["id"]] = au.get("display_name", names.get(au["id"], au["id"]))
    canon = merge_map(names)
    json.dump(canon, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=0)
    return canon


if __name__ == "__main__":
    m = person_map(rebuild=True)
    print(f"[persons] {len(m)} Senior-Profile -> {len(set(m.values()))} Personen")
