"""Different models in different catchments (docs/design/per-catchment-chains.md): chain schema 1.2.0's groups, and
the realization builder's script (nextgen/ngen-realization-builder/) run with the step's arguments against a
stand-in for the preprocessor's data_processing that builds, for each chain, the realization upstream builds for it
(tests/fixtures/ngen-realizations/chains)."""
import json
import subprocess
import sys

import pytest
from hydrowf_core.adapters.argo import render
from hydrowf_core.models.entries import config_problems
from seed import ROOT, find_pipeline, load_entries
from test_module_connections import ngen_image
from test_ngen_realization import FIXTURES, portable
from test_realization_builder import STUB

ENTRIES = load_entries()


def entry(id, version):
    return next(e for e in ENTRIES if e.id == id and e.version == version)


BUILDER = entry("hydrowf/ngen-realization-builder", "0.4.0")
SCRIPT = ROOT / "nextgen" / "ngen-realization-builder" / "build_realization.py"
CATALOG = entry("hydrowf/ngiab-models-catalog", "1.0.0").value
CHAIN = entry("hydrowf/ngen-model-chain", "1.2.0").json_schema
REALIZATION = entry("hydrowf/ngen-realization", "2.0.0").json_schema
PRECIP = "atmosphere_water__liquid_equivalent_precipitation_rate"
BUILT = {" ".join(models): json.loads((FIXTURES / "chains" / f"{name}.json").read_text()) for models, name in [
    (["sloth", "nom", "cfe"], "sloth-nom-cfe"), (["snow17", "nom", "sac-sma"], "snow17-nom-sac-sma"),
    (["lstm"], "lstm"), (["dhbv2"], "dhbv2")]}
# upstream's: the SLoTH constants it may hand out; and a create_modular_realization that writes the chain's own
STAND_IN = STUB["create_realization.py"].replace(
    "write_text(os.environ['BUILT'])", "write_text(json.dumps(json.loads(os.environ['BUILT'])[' '.join(models)]))")
SLOTH = ("ALL_SLOTH_MODEL_PARAMS = {'sloth_ice_fraction_schaake': '(1,double,m,node)', "
         "'sloth_ice_fraction_xinanjiang': '(1,double,1,node)', 'sloth_soil_moisture_profile': '(1,double,1,node)'}\n")


def build(tmp_path, chain):
    """The builder's script, run with the step's arguments on the stand-in: (the finished process, the realization)."""
    package = tmp_path / "lib" / "data_processing"
    package.mkdir(parents=True)
    for name, text in {**STUB, "create_realization.py": SLOTH + STAND_IN}.items():
        (package / name).write_text(text)
    (tmp_path / "chain.json").write_text(json.dumps(chain))
    (tmp_path / "catalog.json").write_text(json.dumps(CATALOG))
    values = {"chain": str(tmp_path / "chain.json"), "catalog": str(tmp_path / "catalog.json"),
              "workdir": str(tmp_path), "cpu": 1, "run": "r"}
    argv = [str(SCRIPT), *BUILDER.argv(values)]
    code = (f"import runpy, sys; sys.path.insert(0, {str(tmp_path / 'lib')!r}); sys.argv = {argv!r}; "
            "runpy.run_path(sys.argv[0], run_name='__main__')")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True,
                          env={"BUILT": json.dumps(BUILT)})
    out = tmp_path / "realization.json"
    return done, json.loads(out.read_text()) if out.exists() else None


def built(models):
    return portable(BUILT[" ".join(models)])


def cfe_map(formulations):
    cfe = next(m for m in formulations[0]["params"]["modules"] if m["params"]["model_type_name"] == "CFE")
    return cfe["params"]["variables_names_map"]


MIXED = {"models": ["sloth", "nom", "cfe"],
         "groups": [{"catchments": ["cat-1001", "cat-1002"], "models": ["snow17", "nom", "sac-sma"]},
                    {"catchments": ["cat-1007"], "models": ["lstm"]}]}


def test_the_schema_takes_groups_and_older_chains():
    assert config_problems(MIXED, CHAIN) == []
    assert config_problems({"models": ["lstm"], "connections": [f"cfe.{PRECIP} <- forcing.APCP_surface"]}, CHAIN) == []
    assert config_problems({"models": ["lstm"], "groups": [{"catchments": ["1001"], "models": ["lstm"]}]}, CHAIN)
    assert config_problems({"models": ["lstm"], "groups": [{"catchments": [], "models": ["lstm"]}]}, CHAIN)


def test_a_chain_without_groups_builds_what_it_built_before(tmp_path):
    done, realization = build(tmp_path, {"models": ["sloth", "nom", "cfe"], "groups": []})
    assert done.returncode == 0, done.stderr
    assert realization == built(["sloth", "nom", "cfe"]) and "catchments" not in realization


def test_each_group_runs_its_own_chain_in_its_catchments_and_the_chain_runs_everywhere_else(tmp_path):
    done, realization = build(tmp_path, MIXED)
    assert done.returncode == 0, done.stderr
    assert realization["global"] == built(["sloth", "nom", "cfe"])["global"]
    sac, lstm = built(["snow17", "nom", "sac-sma"]), built(["lstm"])
    assert realization["catchments"] == {"cat-1001": sac["global"], "cat-1002": sac["global"],
                                         "cat-1007": lstm["global"]}
    assert config_problems(realization, REALIZATION) == []
    assert ("built sloth -> nom -> cfe; group 1 (2 catchments): snow17 -> nom -> sac-sma; "
            "group 2 (1 catchment): lstm") in done.stdout


def test_a_groups_connections_change_only_that_groups_modules(tmp_path):
    connection = f"cfe.{PRECIP} <- forcing.APCP_surface"
    done, realization = build(tmp_path, {"models": ["sloth", "nom", "cfe"], "groups": [
        {"catchments": ["cat-1001"], "models": ["sloth", "nom", "cfe"], "connections": [connection]}]})
    assert done.returncode == 0, done.stderr
    assert cfe_map(realization["catchments"]["cat-1001"]["formulations"])[PRECIP] == "APCP_surface"
    assert cfe_map(realization["global"]["formulations"])[PRECIP] == "QINSUR"


def test_every_problem_fails_the_step_listed_with_its_group(tmp_path):
    done, realization = build(tmp_path, {"models": ["nope"], "groups": [
        {"catchments": ["cat-1001", "cat-1002"], "models": ["lstm"]},
        {"catchments": ["cat-1002", "cat-1003"], "models": ["nope"]},
        {"catchments": ["cat-1004"], "models": ["sloth", "nom", "cfe"], "connections": ["cfe.nothing <- nom.QINSUR"]},
        {"catchments": ["cat-1001"], "models": ["lstm"]},
        {"catchments": ["cat-1009", "cat-1009"], "models": ["nope"]}]})
    assert done.returncode == 1 and realization is None
    assert done.stderr.startswith("ngen-realization-builder: the chain can't be used:\n")
    for problem in ["group 2: Invalid models specified: ['nope']", "group 2: cat-1002 is already in group 1",
                    'group 3: line 1: cfe has no input "nothing"', "group 4: cat-1001 is already in group 1",
                    "chain: Invalid models specified: ['nope']", "group 5: Invalid models specified: ['nope']",
                    "group 5: cat-1009 is named twice"]:
        assert problem in done.stderr


def test_more_catchments_than_a_realization_takes_fail_the_step(tmp_path):
    many = [f"cat-{n}" for n in range(1, 502)]
    done, realization = build(tmp_path, {"models": ["lstm"], "groups": [
        {"catchments": many[:300], "models": ["lstm"]}, {"catchments": many[300:], "models": ["dhbv2"]}]})
    assert done.returncode == 1 and realization is None
    assert "the groups name 501 catchments; a realization may give at most 500" in done.stderr


def test_a_main_output_that_isnt_a_depth_is_logged_and_still_built(tmp_path):
    done, realization = build(tmp_path, {"models": ["lstm"],
                                         "groups": [{"catchments": ["cat-1"], "models": ["dhbv2"]}]})
    assert done.returncode == 0, done.stderr
    assert ('group 1: the main output dhbv2.land_surface_water__runoff_volume_flux is in "m h-1", not a depth'
            in done.stdout)
    assert "chain: the main output" not in done.stdout
    assert realization["catchments"]["cat-1"] == built(["dhbv2"])["global"]


def test_a_chain_alone_whose_main_output_isnt_a_depth_is_logged_too(tmp_path):
    done, realization = build(tmp_path, {"models": ["dhbv2"]})
    assert done.returncode == 0, done.stderr
    assert 'the main output dhbv2.land_surface_water__runoff_volume_flux is in "m h-1"' in done.stdout
    assert realization == built(["dhbv2"])


def test_the_chain_keeps_its_plain_fields_for_the_studios_form():
    for name in ("models", "connections"):
        assert "$ref" not in CHAIN["properties"][name]


# ---- the tool, the pipelines and the example

def test_the_tool_runs_this_script_in_its_own_image_and_takes_every_chain_version():
    assert BUILDER.image.startswith("ghcr.io/aquaveo/ngen-realization-builder@sha256:")
    assert BUILDER.command == ["python3", "/opt/hydrowf/build_realization.py"] and BUILDER.files == {}
    assert BUILDER.args == entry("hydrowf/ngen-realization-builder", "0.3.0").args
    [chain] = [p for p in BUILDER.inputs if p.name == "chain"]
    assert [s.version for s in chain.schemas] == ["1.0.0", "1.1.0", "1.2.0"]


NEW = [("hydrowf/ngen-build-realization", "0.4.0"), ("hydrowf/ngiab-simulation", "0.17.0"),
       ("hydrowf/ngiab-simulation-on-basin", "0.6.0")]


@pytest.mark.parametrize("pipeline", NEW, ids=lambda p: "@".join(p))
def test_the_pipelines_take_chains_with_groups_and_build_them_with_this_builder(pipeline):
    found = find_pipeline(ENTRIES, *pipeline)
    chains = next(p for p in found.inputs if p.name in ("chain", "chains"))
    assert [s.version for s in chains.schemas if s.id == "hydrowf/ngen-model-chain"] == ["1.0.0", "1.1.0", "1.2.0"]
    [builder] = [s for s in found.steps if s.tool.id == BUILDER.id]
    assert builder.tool.version == BUILDER.version
    assert builder.inputs["catalog"].config.key() == ("hydrowf/ngiab-models-catalog", "1.0.0")
    runs = {entry(s.tool.id, s.tool.version).image for s in found.steps if s.tool.id == "hydrowf/ngiab-run"}
    assert {ngen_image(image) for image in runs} <= {CATALOG["image"]}


EXAMPLE = entry("hydrowf/gage-01031510-mixed-chain", "0.1.0")


def models_of(formulations):
    """The model_type_names a formulation runs: a bmi_multi's modules, or the one model."""
    params = formulations[0]["params"]
    return [m["params"]["model_type_name"] for m in params["modules"]] if "modules" in params \
        else [params["model_type_name"]]


def test_the_example_builds_its_three_chains_into_its_catchments(tmp_path):
    assert config_problems(EXAMPLE.value, CHAIN) == []
    done, realization = build(tmp_path, EXAMPLE.value)
    assert done.returncode == 0, done.stderr
    sac = models_of(built(["snow17", "nom", "sac-sma"])["global"]["formulations"])
    lstm = models_of(built(["lstm"])["global"]["formulations"])
    assert {cat: models_of(o["formulations"]) for cat, o in realization["catchments"].items()} == {
        "cat-2664": sac, "cat-2665": sac, "cat-2657": lstm}
    assert models_of(realization["global"]["formulations"]) == models_of(
        built(["sloth", "nom", "cfe"])["global"]["formulations"])


def test_the_example_reaches_the_builder_step_as_it_is_published():
    values = {"basin": "s3://my-bucket/basin/", "start_date": "2017-10-01", "end_date": "2017-10-08",
              "chains": [f"{EXAMPLE.id}@{EXAMPLE.version}"]}
    workflow = render(find_pipeline(ENTRIES, "hydrowf/ngiab-simulation-on-basin", "0.6.0"), ENTRIES, values,
                      lambda image: None, name="job-1")
    step = next(t for t in workflow["spec"]["templates"] if t["name"] == "step-chain-to-realization-1")
    assert step["container"]["image"] == BUILDER.image
    chain = next(a for a in step["inputs"]["artifacts"] if a["name"] == "chain")
    assert json.loads(chain["raw"]["data"]) == EXAMPLE.value
