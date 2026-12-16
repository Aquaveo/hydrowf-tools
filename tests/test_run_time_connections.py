"""ngiab-run 2.8.0 checks each module connection where ngen runs, against what its image's own models take and give
(models.json, written by probe.py when the image is built): design docs/design/run-time-connection-check.md."""
import copy
import json
import runpy
import shutil
import subprocess
import sys

import pytest

from seed import ROOT
from test_ngen_realization import run_folder, setup  # noqa: F401

RUN = ROOT / "nextgen" / "ngiab-run"
MODELS = ROOT / "tests" / "fixtures" / "ngiab-run-models.json"     # what probe.py wrote in the image built FROM this
NGEN_IMAGE = "awiciroh/ciroh-ngen-image@sha256:d5ee1a6c15c025f9be2f9ce140dd9cdc2e933bc30f531a41f180d45b15c8ab17"
CHAINS = ROOT / "tests" / "fixtures" / "ngen-realizations" / "chains"
RUNS = ["dhbv2", "lstm", "lstm_rust", "sloth-nom-casam", "sloth-nom-cfe-lstm", "sloth-nom-cfe", "snow17-nom-sac-sma"]


@pytest.fixture
def script(tmp_path):
    """ngiab_run.py with models.json next to it, as in the image."""
    shutil.copy(RUN / "ngiab_run.py", tmp_path / "ngiab_run.py")
    shutil.copy(MODELS, tmp_path / "models.json")
    return runpy.run_path(str(tmp_path / "ngiab_run.py"))


def chain(name):
    return json.loads((CHAINS / f"{name}.json").read_text())["global"]["formulations"][0]


def params(formulation, model_type_name):
    return next(m["params"] for m in formulation["params"]["modules"]
                if m["params"]["model_type_name"] == model_type_name)


def test_the_models_json_the_tests_use_is_the_one_the_image_builds():
    lines = (RUN / "Dockerfile").read_text().splitlines()
    assert [line.split()[1] for line in lines if line.startswith("FROM ")] == [NGEN_IMAGE, NGEN_IMAGE]
    assert "RUN python3 /opt/hydrowf/probe.py > /opt/hydrowf/models.json" in lines
    assert "COPY --from=probe /opt/hydrowf/models.json /opt/hydrowf/" in lines     # next to ngiab_run.py: checked
    assert sorted(json.loads(MODELS.read_text())) == ["forcing", "models", "units"]


@pytest.mark.parametrize("name", RUNS)
def test_upstreams_chains_that_ngen_runs_pass(script, name, capsys):
    assert script["connection_problems"](chain(name)) == []
    assert "doesn't describe" not in capsys.readouterr().out          # each module was checked


@pytest.mark.parametrize("name, problems", [
    ("nom-cfe", [f"CFE.{put} reads sloth_{put}, which no module and no forcing variable gives"
                 for put in ("ice_fraction_schaake", "ice_fraction_xinanjiang", "soil_moisture_profile")]),
    ("snow17-sac-sma", ["bmi_fortran_sac.pet reads sloth_pet, which no module and no forcing variable gives"]),
])
def test_a_source_nothing_gives_is_a_problem_as_ngen_stops_at_start_up_on_it(script, name, problems):
    # ngen: "cannot find available data provider to satisfy set of deferred provisions ... {sloth_ice_fraction_schaake}"
    assert script["connection_problems"](chain(name)) == problems


PRECIP = "atmosphere_water__liquid_equivalent_precipitation_rate"


def broken(change):
    formulation = copy.deepcopy(chain("sloth-nom-cfe"))
    change(formulation)
    return formulation


@pytest.mark.parametrize("change, problem", [
    (lambda f: params(f, "CFE")["variables_names_map"].update(precip="QINSUR"),
     "CFE has no input precip (its inputs: "),
    (lambda f: params(f, "CFE")["variables_names_map"].update({PRECIP: "QINSURR"}),
     f"CFE.{PRECIP} reads QINSURR, which no module and no forcing variable gives"),
    (lambda f: params(f, "SLOTH")["model_params"].update({"QINSUR(1,double,m s-1,node)": 0.0}),
     f"CFE.{PRECIP} reads QINSUR, which SLOTH and NoahOWP all give: ngen would take one of them by the name alone"),
    (lambda f: params(f, "CFE")["variables_names_map"].update({PRECIP: "sloth_ice_fraction_schaake"}),
     f'CFE.{PRECIP} reads sloth_ice_fraction_schaake from SLOTH in "m", which doesn\'t convert into "mm h-1": '
     "ngen would pass the values as they are"),
], ids=["unknown input", "unknown source", "two sources", "units"])
def test_a_connection_ngen_would_get_wrong_is_a_problem(script, change, problem):
    found = script["connection_problems"](broken(change))
    assert len(found) == 1 and found[0].startswith(problem), found


def test_a_source_that_runs_later_and_a_main_output_that_isnt_a_depth_are_noted(script, capsys):
    feedback = copy.deepcopy(chain("sloth-nom-cfe-lstm"))           # LSTM runs after CFE: ngen hands CFE its last value
    params(feedback, "CFE")["variables_names_map"]["ice_fraction_schaake"] = "land_surface_water__runoff_depth"
    assert script["connection_problems"](feedback) == []
    assert ("CFE.ice_fraction_schaake reads bmi_lstm's land_surface_water__runoff_depth from the time step before "
            "(it runs later)") in capsys.readouterr().out
    assert script["connection_problems"](chain("dhbv2")) == []
    noted = capsys.readouterr().out
    assert 'the main output land_surface_water__runoff_volume_flux is in "m h-1", not a depth' in noted


def test_a_module_the_image_doesnt_describe_is_noted_not_checked(script, capsys):
    custom = setup({"name": "bmi_c", "params": {"model_type_name": "mine", "main_output_variable": "q",
                                                "variables_names_map": {"x": "nowhere"}}})["global"]["formulations"][0]
    assert script["connection_problems"](custom) == []
    assert "mine: a model this image doesn't describe, its connections aren't checked" in capsys.readouterr().out


def test_without_models_json_nothing_is_checked_and_the_log_says_so(tmp_path, capsys):
    shutil.copy(RUN / "ngiab_run.py", tmp_path / "ngiab_run.py")
    assert runpy.run_path(str(tmp_path / "ngiab_run.py"))["connection_problems"](chain("nom-cfe")) == []
    assert "the connections aren't checked: there's no " in capsys.readouterr().out


def test_an_overrides_connection_problem_stops_the_step_naming_its_catchment(run_folder):  # noqa: F811
    shutil.copy(RUN / "ngiab_run.py", run_folder.parent / "ngiab_run.py")
    shutil.copy(MODELS, run_folder.parent / "models.json")
    config = {"global": {"formulations": [chain("sloth-nom-cfe")]},
              "catchments": {"cat-2": {"formulations": [chain("nom-cfe")]}}}
    (run_folder.parent / "config.json").write_text(json.dumps(config))
    before = (run_folder / "config" / "realization.json").read_text()
    code = (f"import runpy; runpy.run_path({str(run_folder.parent / 'ngiab_run.py')!r})['write_realization']"
            f"({str(run_folder)!r}, {str(run_folder.parent / 'config.json')!r})")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
    assert done.returncode == 1
    assert "cat-2: CFE.ice_fraction_schaake reads sloth_ice_fraction_schaake, which no module" in done.stderr
    assert "\n  CFE.ice_fraction_schaake" not in done.stderr               # the global chain has SLoTH
    assert (run_folder / "config" / "realization.json").read_text() == before


def test_a_module_the_image_doesnt_describe_may_feed_one_it_does(script, capsys):
    """ngen would run PET, TopModel, or a module of one's own, feeding CFE: what such a module gives isn't known."""
    mine = broken(lambda f: params(f, "NoahOWP").update(model_type_name="mine"))
    assert script["connection_problems"](mine) == []
    assert f"CFE.{PRECIP} reads QINSUR: not checked, mine may give it" in capsys.readouterr().out


def test_a_renamed_output_is_read_by_its_new_name_only(script):
    def renaming(reads):
        def change(f):
            params(f, "NoahOWP")["variables_names_map"]["QINSUR"] = "nom_qinsur"
            params(f, "CFE")["variables_names_map"][PRECIP] = reads
        return broken(change)
    assert script["connection_problems"](renaming("nom_qinsur")) == []
    assert script["connection_problems"](renaming("QINSUR")) == [
        f"CFE.{PRECIP} reads QINSUR, which no module and no forcing variable gives"]


def test_a_formulation_of_one_known_model_reads_only_the_forcing(script):
    module = next(m for m in chain("lstm")["params"]["modules"])
    alone = copy.deepcopy(module)
    put = next(iter(json.loads(MODELS.read_text())["models"]["lstm"]["inputs"]))
    alone["params"]["variables_names_map"] = {put: "QINSUR"}
    assert script["connection_problems"](copy.deepcopy(module)) == []
    assert script["connection_problems"](alone) == [
        f"bmi_lstm.{put} reads QINSUR, which no module and no forcing variable gives"]
