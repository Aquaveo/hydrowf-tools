"""Realization schema 2.0.1 (hydrowf-core graph-hint.md §2.1): 2.0.0 with a graph hint. Studio no longer draws it
and the model catalog it names is withdrawn, but the schema stays as published: it takes what 2.0.0 takes, but for
one case it can't help (below), and its hint is still checked when it is published."""
import copy
import json

import pytest

from hydrowf_core.models.entries import config_problems, graph_problem
from test_ngen_realization import ENTRIES, FIXTURES, NGEN, portable

SCHEMAS = {e.version: e.json_schema for e in ENTRIES if e.id == "hydrowf/ngen-realization"}
CHAINS = sorted((FIXTURES / "chains").glob("*.json"))


def mutated():
    """Realizations each schema version must judge the same: the fixtures, and ones broken in different ways."""
    base = portable(json.loads((FIXTURES / "chains" / "sloth-nom-cfe.json").read_text()))
    cases = {}
    no_modules = copy.deepcopy(base)
    del no_modules["global"]["formulations"][0]["params"]["modules"]
    cases["bmi_multi without modules"] = no_modules
    no_library = copy.deepcopy(base)
    del no_library["global"]["formulations"][0]["params"]["modules"][1]["params"]["library_file"]
    cases["a C module without its library"] = no_library
    deeper = copy.deepcopy(base)
    deeper["global"]["formulations"][0]["params"]["modules"][0]["params"]["modules"] = []
    cases["a module holding modules"] = deeper
    cases["per-run keys"] = {**base, "time": {}}
    return cases


CASES = {p.stem: portable(json.loads(p.read_text())) for p in NGEN + CHAINS} | mutated()


@pytest.mark.parametrize("value", CASES.values(), ids=CASES.keys())
def test_2_0_1_takes_and_refuses_what_2_0_0_does(value):
    assert config_problems(value, SCHEMAS["2.0.1"]) == config_problems(value, SCHEMAS["2.0.0"])


def test_the_one_difference_modules_on_a_formulation_that_isn_t_bmi_multi():
    # The hint's nodes pointer needs formulation params to declare modules as an array of modules for every
    # formulation; 2.0.0 checks modules only under bmi_multi. ngen ignores modules elsewhere and nothing writes it.
    base = portable(json.loads((FIXTURES / "chains" / "sloth-nom-cfe.json").read_text()))
    single = {**base, "global": {**base["global"], "formulations": [
        copy.deepcopy(base["global"]["formulations"][0]["params"]["modules"][2])]}}
    single["global"]["formulations"][0]["params"]["modules"] = "x"
    assert config_problems(single, SCHEMAS["2.0.0"]) == []
    assert config_problems(single, SCHEMAS["2.0.1"]) != []


def test_the_hint_is_checked_when_the_schema_is_published():
    assert graph_problem(SCHEMAS["2.0.1"]) is None
    broken = copy.deepcopy(SCHEMAS["2.0.1"])
    broken["x-hydrowf-graph"]["node_name"] = "/params/model_params"
    assert "node_name" in graph_problem(broken)
