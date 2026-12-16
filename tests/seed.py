"""The dev seed (hydrowf-core design model-content-in-tools.md): every group's entries.yaml, loaded and checked
together, since NextGen uses TEEHR's entries. Seed them into a registry in GROUPS order."""
from pathlib import Path

import yaml

from hydrowf_core.models import ENTRIES
from hydrowf_core.models.entries import Entry, Pipeline
from hydrowf_core.registry import check

ROOT = Path(__file__).parents[1]
GROUPS = ("evaluation", "fim", "nextgen")                  # each uses only the ones before it
FILES = [ROOT / group / "entries.yaml" for group in GROUPS]


class SeedError(Exception):
    pass


def load_entries(files: list[Path] = FILES) -> list[Entry]:
    entries = [entry for path in files for entry in ENTRIES.validate_python(yaml.safe_load(path.read_text()))]
    problems = check(entries)
    if problems:
        raise SeedError("; ".join(problems))
    return entries


def find_pipeline(entries: list[Entry], id: str, version: str) -> Pipeline:
    found = next((x for x in entries if isinstance(x, Pipeline) and (x.id, x.version) == (id, version)), None)
    if found is None:
        raise SeedError(f"pipeline {id}@{version} is not in the seed")
    return found
