"""A model chain's connections (docs/design/module-connections.md): chain schema 1.3.0, and the realization builder's
script (nextgen/ngen-realization-builder/, 0.5.0's image) run with the step's arguments against a stand-in for the
preprocessor's data_processing that builds upstream's own sloth -> nom -> cfe realization. Whether a connection's
names and units fit its models is ngiab-run's to check (test_run_time_connections.py)."""
import json
import subprocess
import sys

import pytest
from test_ngen_realization import FIXTURES, portable

from hydrowf_core.models.entries import config_problems
from hydrowf_core.adapters.argo import render
from seed import ROOT, find_pipeline, load_entries
from test_realization_builder import SLOTH_NOM_CFE, STUB

ENTRIES = load_entries()


def entry(id, version):
    return next(e for e in ENTRIES if e.id == id and e.version == version)


BUILDER = entry("hydrowf/ngen-realization-builder", "0.5.0")
SCRIPT = ROOT / "nextgen" / "ngen-realization-builder" / "build_realization.py"     # what 0.5.0's image runs
CHAIN_10 = entry("hydrowf/ngen-model-chain", "1.0.0").json_schema
CHAIN_13 = entry("hydrowf/ngen-model-chain", "1.3.0").json_schema
SLOTHS = {"sloth_ice_fraction_schaake(1,double,m,node)": 0.0, "sloth_ice_fraction_xinanjiang(1,double,1,node)": 0.0,
          "sloth_soil_moisture_profile(1,double,1,node)": 0.0}
PRECIP = "atmosphere_water__liquid_equivalent_precipitation_rate"
# upstream's own, for the stand-in: the SLoTH constants it may hand out, with their "(size,type,units,location)"
STUB_SLOTH = ("ALL_SLOTH_MODEL_PARAMS = {'sloth_ice_fraction_schaake': '(1,double,m,node)', "
              "'sloth_ice_fraction_xinanjiang': '(1,double,1,node)', "
              "'sloth_soil_moisture_profile': '(1,double,1,node)', "
              "'sloth_pet': '(1,double,m s-1,node)'}\n")


def build(tmp_path, chain, built=SLOTH_NOM_CFE):
    """The builder image's script, run with builder 0.5.0's arguments on the stand-in: (the finished process, the
    realization)."""
    package = tmp_path / "lib" / "data_processing"
    package.mkdir(parents=True)
    for name, text in STUB.items():
        (package / name).write_text(STUB_SLOTH + text if name == "create_realization.py" else text)
    script = tmp_path / "build_realization.py"
    script.write_text(SCRIPT.read_text())
    (tmp_path / "chain.json").write_text(json.dumps(chain))
    values = {"chain": str(tmp_path / "chain.json"), "workdir": str(tmp_path), "cpu": 1, "run": "r"}
    argv = [str(script), *BUILDER.argv(values)]
    code = (f"import runpy, sys; sys.path.insert(0, {str(tmp_path / 'lib')!r}); sys.argv = {argv!r}; "
            "runpy.run_path(sys.argv[0], run_name='__main__')")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True,
                          env={"BUILT": json.dumps(built)})
    out = tmp_path / "realization.json"
    return done, json.loads(out.read_text()) if out.exists() else None


def modules(realization):
    return {m["params"]["model_type_name"]: m["params"] for m in
            realization["global"]["formulations"][0]["params"]["modules"]}


def connected(tmp_path, *lines):
    done, realization = build(tmp_path, {"models": ["sloth", "nom", "cfe"], "connections": list(lines)})
    assert done.returncode == 0, done.stderr
    return done, modules(realization)


# ---- the builder


@pytest.mark.parametrize("chain", [{"models": ["sloth", "nom", "cfe"]},
                                   {"models": ["sloth", "nom", "cfe"], "connections": []}], ids=["1.0.0", "none"])
def test_a_chain_without_connections_builds_what_0_1_0_builds(tmp_path, chain):
    done, realization = build(tmp_path, chain)
    assert done.returncode == 0, done.stderr
    assert realization == portable(SLOTH_NOM_CFE)


def test_a_connection_from_the_forcing_replaces_only_that_input(tmp_path):
    _, built = connected(tmp_path, f"cfe.{PRECIP} <- forcing.APCP_surface")
    default = modules(portable(SLOTH_NOM_CFE))
    assert built["CFE"]["variables_names_map"] == {**default["CFE"]["variables_names_map"], PRECIP: "APCP_surface"}
    assert built["NoahOWP"] == default["NoahOWP"] and built["SLOTH"]["model_params"] == SLOTHS


def test_sloth_gives_the_constants_the_modules_read_from_it_after_the_connections(tmp_path):
    _, built = connected(tmp_path, "cfe.water_potential_evaporation_flux <- sloth.sloth_pet",
                         "cfe.ice_fraction_xinanjiang <- nom.FSNO")
    cfe = built["CFE"]["variables_names_map"]
    assert cfe["water_potential_evaporation_flux"] == "sloth_pet" and cfe["ice_fraction_xinanjiang"] == "FSNO"
    assert built["SLOTH"]["model_params"] == {
        "sloth_ice_fraction_schaake(1,double,m,node)": 0.0, "sloth_soil_moisture_profile(1,double,1,node)": 0.0,
        "sloth_pet(1,double,m s-1,node)": 0.0}


def test_an_output_its_module_renames_is_read_by_its_new_name(tmp_path):
    renamed = json.loads(json.dumps(SLOTH_NOM_CFE))
    nom = modules(renamed)["NoahOWP"]["variables_names_map"]
    nom["QINSUR"] = "nom_qinsur"                 # as upstream's dhbv2 offers its runoff as "streamflow"
    done, built = build(tmp_path, {"models": ["sloth", "nom", "cfe"], "connections": [f"cfe.{PRECIP} <- nom.QINSUR"]},
                        renamed)
    assert done.returncode == 0, done.stderr
    assert modules(built)["CFE"]["variables_names_map"][PRECIP] == "nom_qinsur"


def test_names_and_units_are_left_to_ngiab_run(tmp_path):
    _, built = connected(tmp_path, "cfe.precip <- nom.QINSURF")      # ngiab-run 2.8.0 refuses both names
    assert built["CFE"]["variables_names_map"]["precip"] == "QINSURF"


@pytest.mark.parametrize("models, lines, problem", [
    (None, ["cfe.precip<-forcing.APCP_surface"], "isn't <model>.<input> <- <source>.<name>"),
    (None, ["snow17.precip <- forcing.APCP_surface"], "snow17 isn't in the chain (sloth, nom, cfe)"),
    (None, [f"cfe.{PRECIP} <- cfe.RAIN_RATE"], "cfe isn't another model in the chain"),
    (None, [f"cfe.{PRECIP} <- snow17.raim"], "snow17 isn't another model in the chain"),
    (None, [f"cfe.{PRECIP} <- forcing.APCP_surface", f"cfe.{PRECIP} <- nom.QINSUR"],
     f"line 2: cfe.{PRECIP} is already connected on line 1"),
    (None, ["cfe.water_potential_evaporation_flux <- sloth.sloth_ground_temperature"],
     'sloth can\'t output "sloth_ground_temperature" here'),
], ids=["format", "model", "itself", "source", "twice", "sloth"])
def test_a_connection_that_cant_be_used_fails_the_step_saying_why_and_writes_nothing(
        tmp_path, models, lines, problem):
    done, built = build(tmp_path, {"models": models or ["sloth", "nom", "cfe"], "connections": lines})
    assert done.returncode == 1 and "ngen-realization-builder: the connections can't be used:" in done.stderr
    assert problem in done.stderr and built is None


def test_a_model_twice_in_a_chain_with_connections_fails_the_step(tmp_path):
    done, built = build(tmp_path, {"models": ["sloth", "nom", "nom"],
                                   "connections": [f"cfe.{PRECIP} <- forcing.APCP_surface"]})
    assert done.returncode == 1 and built is None
    assert "ngen-realization-builder: connections need each model once in the chain" in done.stderr


@pytest.mark.parametrize("chain, models, problem", [
    ("nom-cfe", ["nom", "cfe"], "the chain can't run: CFE requires SLoTH"),         # upstream's validate_models
    ("snow17-sac-sma", ["snow17", "sac-sma"],                                      # which upstream lets through
     "its models read sloth_pet from SLoTH: add sloth to the chain"),
])
def test_a_chain_that_reads_sloths_constants_without_sloth_fails_the_step(tmp_path, chain, models, problem):
    """ngen stops at start-up on such a chain ("cannot find available data provider ... {sloth_...}")."""
    upstream = json.loads((FIXTURES / "chains" / f"{chain}.json").read_text())
    done, built = build(tmp_path, {"models": models}, upstream)
    assert done.returncode == 1 and built is None
    assert f"ngen-realization-builder: {problem}" in done.stderr


def test_every_problem_is_listed_at_once(tmp_path):
    done, _ = build(tmp_path, {"models": ["sloth", "nom", "cfe"],
                               "connections": ["cfe.precip = forcing.APCP_surface", "lstm.x <- nom.QINSUR"]})
    assert "line 1: isn't" in done.stderr and "line 2: lstm isn't in the chain" in done.stderr


# ---- the chain schema


def test_a_1_3_0_chain_may_carry_connections_one_per_line():
    assert config_problems({"models": ["sloth", "nom", "cfe"]}, CHAIN_13) == []
    assert config_problems({"models": ["nom"], "connections": ["nom.PRCPNONC <- forcing.APCP_surface"]}, CHAIN_13) == []
    assert config_problems({"models": ["nom"], "connections": ["nom.PRCPNONC = forcing.APCP_surface"]}, CHAIN_13)
    assert config_problems({"models": ["nom"], "connections": ["nom.PRCPNONC <- forcing.A\n"]}, CHAIN_13)


def test_1_3_0_takes_every_1_0_0_chain_and_no_longer_points_at_a_catalog():
    assert CHAIN_13["properties"]["models"] == CHAIN_10["properties"]["models"]
    assert "catalog" not in json.dumps(CHAIN_13)


def test_the_builder_runs_its_images_script_with_the_chain_alone():
    assert BUILDER.files == {} and BUILDER.command == ["python3", "/opt/hydrowf/build_realization.py"]
    assert f"COPY {SCRIPT.name} /opt/hydrowf/" in (SCRIPT.parent / "Dockerfile").read_text()
    assert [i.name for i in BUILDER.inputs] == ["chain"] and BUILDER.args == ["{chain}", "{workdir}/realization.json"]
    [chain] = BUILDER.inputs
    assert [s.version for s in chain.schemas] == ["1.0.0", "1.3.0"]


# ---- the pipelines

NEW = [("hydrowf/ngen-build-realization", "0.5.0"), ("hydrowf/ngiab-simulation", "0.18.0"),
       ("hydrowf/ngiab-simulation-on-basin", "0.7.0")]
CHAINS_USED = ["hydrowf/sloth-nom-cfe-chain@0.1.0", "hydrowf/sloth-nom-cfe-raw-rain-chain@0.2.0"]


@pytest.mark.parametrize("pipeline", NEW, ids=lambda p: "@".join(p))
def test_the_pipelines_build_with_0_5_0_and_run_on_2_8_0(pipeline):
    found = find_pipeline(ENTRIES, *pipeline)
    chains = next(p for p in found.inputs if p.name in ("chain", "chains"))
    assert [f"{s.id}@{s.version}" for s in chains.schemas] == [
        "hydrowf/ngen-model-chain@1.0.0", "hydrowf/ngen-model-chain@1.3.0"]
    [builder] = [s for s in found.steps if s.tool.id == BUILDER.id]
    assert builder.tool.version == "0.5.0" and list(builder.inputs) == ["chain"]
    runs = {s.tool.version for s in found.steps if s.tool.id == "hydrowf/ngiab-run"}
    assert runs == (set() if pipeline[0] == "hydrowf/ngen-build-realization" else {"2.8.0"})


def test_each_branch_builds_its_chain_alone():
    values = {"feature": "gage-01031510", "start_date": "2017-10-01", "end_date": "2017-10-08",
              "hydrofabric": "s3://my-bucket/hf.gpkg", "chains": CHAINS_USED}
    workflow = render(find_pipeline(ENTRIES, "hydrowf/ngiab-simulation", "0.18.0"), ENTRIES, values,
                      lambda image: None, name="job-1")
    steps = {t["name"]: t for t in workflow["spec"]["templates"]}
    workdir = BUILDER.workdir
    for n, chain in enumerate(CHAINS_USED, 1):
        step = steps[f"step-chain-to-realization-{n}"]
        assert step["container"]["image"] == BUILDER.image
        assert step["container"]["args"] == [f"{workdir}/inputs/chain.json", f"{workdir}/realization.json"]
        given = {a["name"]: json.loads(a["raw"]["data"]) for a in step["inputs"]["artifacts"] if "raw" in a}
        assert given == {"chain": entry(*chain.split("@")).value}
    assert json.loads(workflow["metadata"]["annotations"]["hydrowf/configs"]) == {
        "chain-to-realization-1/chain": CHAINS_USED[0], "chain-to-realization-2/chain": CHAINS_USED[1]}


def test_the_example_chain_with_a_connection_builds(tmp_path):
    chain = entry("hydrowf/sloth-nom-cfe-raw-rain-chain", "0.2.0")
    assert config_problems(chain.value, CHAIN_13) == []
    done, built = build(tmp_path, chain.value)
    assert done.returncode == 0, done.stderr
    assert modules(built)["CFE"]["variables_names_map"][PRECIP] == "APCP_surface"
