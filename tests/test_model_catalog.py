"""The model catalog (hydrowf-core design graph-hint.md §2.1): the seeded config is catalog.py's output on the
models.json the builder image's build probes, so the realization graph draws what prepare checks."""
import json
import runpy

from seed import ROOT
from test_ngen_realization import ENTRIES

TOOL = ROOT / "nextgen" / "ngen-realization-builder"
MODELS = json.loads((ROOT / "tests" / "fixtures" / "ngen-models.json").read_text())
catalog = runpy.run_path(str(TOOL / "catalog.py"))["catalog"]


def test_the_seeded_catalog_is_catalog_py_on_the_image_s_models_json():
    seeded = next(e for e in ENTRIES if e.id == "hydrowf/ngiab-ciroh-models-catalog")
    assert seeded.value == catalog(MODELS)


def test_each_model_is_keyed_as_realizations_name_it_and_labelled_as_chains_do():
    value = catalog(MODELS)
    assert value["nodes"]["CFE"]["label"] == "cfe" and value["nodes"]["NoahOWP"]["label"] == "nom"
    assert "QINSUR" in value["nodes"]["NoahOWP"]["outputs"]
    assert {n["label"] for n in value["nodes"].values()} == set(MODELS["models"])     # every probed model, once
    assert value["sources"] == {"forcing": MODELS["forcing"]}
