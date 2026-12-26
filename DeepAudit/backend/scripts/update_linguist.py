"""Régénère app/services/linguist.json depuis une copie de github.com/github-linguist/linguist (licence MIT).

Usage : python scripts/update_linguist.py <dossier linguist>
"""

import json
import sys
from pathlib import Path

import yaml

source = Path(sys.argv[1]) / "lib/linguist"
load = lambda name: yaml.safe_load((source / name).read_text())  # noqa: E731

languages = load("languages.yml")
index = {"extensions": {}, "filenames": {}, "interpreters": {}, "aliases": {}}
for name, spec in languages.items():
    for key in ("extensions", "filenames", "interpreters"):
        for value in spec.get(key, []):
            index[key].setdefault(value.lower() if key == "extensions" else value, []).append(name)
    for alias in [name, name.replace(" ", "-"), *spec.get("aliases", [])]:
        index["aliases"].setdefault(alias.lower(), name)

heuristics = load("heuristics.yml")
output = {
    "version": (source / "VERSION").read_text().strip(),
    "license": "github-linguist, licence MIT, Copyright (c) 2017 GitHub, Inc.",
    "types": {name: spec["type"] for name, spec in languages.items()},
    "groups": {name: spec["group"] for name, spec in languages.items() if "group" in spec},
    **index,
    "generic": load("generic.yml")["extensions"],
    "popular": load("popular.yml"),
    "heuristics": heuristics["disambiguations"],
    "named_patterns": heuristics["named_patterns"],
}
target = Path(__file__).parents[1] / "app/services/linguist.json"
target.write_text(json.dumps(output, ensure_ascii=False, indent=0, sort_keys=True) + "\n")
print(f"{len(languages)} langages, Linguist {output['version']}, {target.stat().st_size // 1024} Ko")
