"""Realization schema 2.0.1 (hydrowf-core graph-hint.md §2.1): 2.0.0 with a graph hint whose arrows come from the
model catalog. It takes exactly what 2.0.0 takes; its hint is checked; and the hint's rule (§3, the one prepare checks
with) draws the starter realizations fully: every input fed by one module or the forcing."""
import copy
import json

import pytest

from hydrowf_core.models.entries import config_problems, graph_problem
from test_ngen_realization import ENTRIES, FIXTURES, NGEN, portable

SCHEMAS = {e.version: e.json_schema for e in ENTRIES if e.id == "hydrowf/ngen-realization"}
CATALOG = next(e for e in ENTRIES if e.id == "hydrowf/ngiab-ciroh-models-catalog").value
HINT = SCHEMAS["2.0.1"]["x-hydrowf-graph"]
CHAINS = sorted((FIXTURES / "chains").glob("*.json"))


def at(value, pointer):
    for part in pointer.split("/")[1:]:
        value = value[int(part)] if isinstance(value, list) else value[part]
    return value


def edges(value):
    """{(group, node, input): [givers]} by design §3: an input reads its node_inputs name (else its own) from the
    one other node, or source, that gives that name (outputs renamed by their node's node_inputs too)."""
    groups = {"": at(value, HINT["root"]), **{k: v for k, v in value.get("catchments", {}).items()}}
    found = {}
    for label, group in groups.items():
        nodes = [(at(n, HINT["node_name"]), at(n, HINT["node_inputs"]) if "variables_names_map" in n["params"] else {})
                 for n in at(group, HINT["nodes"])]
        gives = {}
        for i, (name, names) in enumerate(nodes):
            for out in CATALOG["nodes"].get(name, {}).get("outputs", {}):
                gives.setdefault(names.get(out, out), []).append(i)
        for i, (name, names) in enumerate(nodes):
            for put in CATALOG["nodes"].get(name, {}).get("inputs", {}):
                read = names.get(put, put)
                givers = [nodes[j][0] for j in gives.get(read, []) if j != i]
                givers += [s for s, given in CATALOG["sources"].items() if read in given]
                found[(label, name, put)] = givers
    return found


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


def test_the_hint_is_checked_when_the_schema_is_published():
    assert graph_problem(SCHEMAS["2.0.1"]) is None
    broken = copy.deepcopy(SCHEMAS["2.0.1"])
    broken["x-hydrowf-graph"]["node_name"] = "/params/model_params"
    assert "node_name" in graph_problem(broken)


@pytest.mark.parametrize("starter", ["hydrowf/sloth-nom-cfe-realization", "hydrowf/lstm-realization"])
def test_a_starter_s_every_input_is_fed_by_exactly_one_module_or_the_forcing(starter):
    value = next(e for e in ENTRIES if e.id == starter and e.version == "0.3.0").value
    found = edges(value)
    assert found and {k: v for k, v in found.items() if len(v) != 1} == {}


def test_the_sloth_nom_cfe_graph_has_the_arrows_its_chain_draws():
    value = next(e for e in ENTRIES if e.id == "hydrowf/sloth-nom-cfe-realization" and e.version == "0.3.0").value
    found = edges(value)
    assert found[("", "CFE", "atmosphere_water__liquid_equivalent_precipitation_rate")] == ["NoahOWP"]
    assert found[("", "CFE", "ice_fraction_schaake")] == ["SLOTH"]
    assert found[("", "NoahOWP", "PRCPNONC")] == ["forcing"]
