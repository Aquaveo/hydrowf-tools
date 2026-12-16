"""The dev seed files: what hydrowf-ogc checked by loading its registry/entries.yaml at startup, now that the seed
lives here (hydrowf-core design model-content-in-tools.md)."""
import collections

import pytest
import yaml

from hydrowf_core.models import ENTRIES
from hydrowf_core.registry import check
from seed import FILES, GROUPS, load_entries


def group(path):
    return ENTRIES.validate_python(yaml.safe_load(path.read_text()))


def test_the_seed_loads_and_checks_as_a_whole():
    assert load_entries()


@pytest.mark.parametrize("n", range(len(GROUPS)), ids=GROUPS)
def test_each_group_needs_only_the_ones_seeded_before_it(n):
    # hydrowf_registry.seed checks each entry against what is stored, so a group seeded before what it uses fails
    entries = [entry for path in FILES[:n + 1] for entry in group(path)]
    assert check(entries) == []


def test_an_id_lives_in_one_group():
    where = collections.defaultdict(set)
    for name, path in zip(GROUPS, FILES):
        for entry in group(path):
            where[entry.id].add(name)
    assert {i: g for i, g in where.items() if len(g) > 1} == {}


def test_no_version_twice():
    keys = collections.Counter((e.kind, e.id, e.version) for e in load_entries())
    assert [k for k, n in keys.items() if n > 1] == []
