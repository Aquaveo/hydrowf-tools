"""NextGen's default connections as the model chain's graph draws them (docs/design/default-connections.md): the rows
default_connections.py exports from the preprocessor, applied by the graph hint's rule (hydrowf-core graph-hint.md
§3), give each module exactly the variables_names_map the builder writes. The fixture was exported in the builder
image, with every chain built by build_realization's make_chain there."""
import json
import re

import pytest
from hydrowf_core.models.entries import graph_problem
from test_ngen_realization import FIXTURES
from test_realization_builder import SLOTH_NOM_CFE
from test_module_connections import build

from seed import ROOT, load_entries

EXPORT = json.loads((FIXTURES.parent / "graph" / "ngen-default-connections.json").read_text())
DOCKERFILE = (ROOT / "nextgen" / "ngen-realization-builder" / "Dockerfile").read_text()


def wired(models, connections, defaults):
    """What each model's inputs read, by the hint's rule with ordered and sources [forcing]: a default counts when its
    source is forcing or a model before its reader, a later one replacing an earlier; the chain's own connections
    replace the defaults for the same model and input."""
    maps = {model: {} for model in models}
    for row in defaults:
        model, source = row["model"], row["from"]
        if model in maps and (source == "forcing" or source in models[:models.index(model)]):
            maps[model][row["input"]] = row["output"]
    for row in connections:
        maps[row["model"]][row["input"]] = row["output"]
    return [maps[model] for model in models]


@pytest.mark.parametrize("chain", EXPORT["chains"], ids=lambda c: "-".join(c["models"]) + "+" * len(c["connections"]))
def test_the_graph_s_rule_gives_what_the_builder_writes(chain):
    assert wired(chain["models"], chain["connections"], EXPORT["connections"]) == chain["maps"]


def test_the_export_is_of_the_preprocessor_the_builder_runs():
    """A new preprocessor image may wire otherwise: re-export (and publish a new ngen-default-connections) with it."""
    assert re.search(rf"^FROM {re.escape(EXPORT['preprocessor'])}$", DOCKERFILE, re.M)


def test_the_rows_are_the_chain_s_connections():
    """Each row has the chain's four fields, from forcing or a model a chain can name (SLoTH reads nothing, so it is
    only ever a source); upstream also wires models no chain names yet (dhbv2_daily, summa), drawn never."""
    chain = next(e for e in load_entries() if e.id == "hydrowf/ngen-model-chain" and e.version == "1.4.0")
    models = set(chain.json_schema["$defs"]["models"]["items"]["enum"])
    assert all(sorted(row) == ["from", "input", "model", "output"] for row in EXPORT["connections"])
    assert {row["from"] for row in EXPORT["connections"]} <= models | {"forcing"}


def test_sloth_after_a_model_that_reads_it_fails_the_step(tmp_path):
    """Upstream keeps SLoTH where the chain lists it: CFE before it would read what no earlier module gives."""
    upstream = json.loads(json.dumps(SLOTH_NOM_CFE))
    modules = upstream["global"]["formulations"][0]["params"]["modules"]
    modules.append(modules.pop(0))                                     # sloth, nom, cfe -> nom, cfe, sloth
    done, built = build(tmp_path, {"models": ["nom", "cfe", "sloth"]}, upstream)
    assert done.returncode == 1 and built is None
    assert "ngen-realization-builder: sloth comes after cfe, which reads its constants: put sloth first" in done.stderr


def test_the_published_defaults_are_the_export():
    """What the graph draws as defaults is what the builder's preprocessor wires."""
    config = next(e for e in load_entries() if e.id == "hydrowf/ngen-default-connections" and e.version == "0.7.0")
    assert config.value["connections"] == EXPORT["connections"]


def test_chain_1_5_0_carries_a_graph_the_registry_accepts():
    chain = next(e for e in load_entries() if e.id == "hydrowf/ngen-model-chain" and e.version == "1.5.0")
    hint = chain.json_schema["x-hydrowf-graph"]
    assert graph_problem(chain.json_schema) is None
    assert (hint["nodes"], hint["edges"], hint["defaults"]) == ("/models", "/connections",
                                                                "hydrowf/ngen-default-connections")
    assert chain.json_schema["properties"]["connections"]["title"] == "Connections"     # the tab's name
