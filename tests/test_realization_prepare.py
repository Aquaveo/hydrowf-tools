"""ngen-realization-prepare 1.0.0 (docs/design/plain-ngen-run.md): the model setup merged with the run folder's
per-run keys, and every check ngiab-run 2.8.0's wrapper made, run here on the shipped script, against what the models
of the image ngiab-run 3.0.0 runs take and give (models.json, written by probe.py in a build stage FROM that image)."""
import copy
import json
import runpy
import shutil
import subprocess
import sys

import pytest

from seed import ROOT
from test_ngen_realization import CFE, FOLDER_KEYS, FORCING, ENTRIES, run_folder, setup  # noqa: F401

TOOL = ROOT / "nextgen" / "ngen-realization-builder"
MODELS = ROOT / "tests" / "fixtures" / "ngen-models.json"     # what probe.py wrote in the image ngiab-run runs
RUN = next(e for e in ENTRIES if e.id == "hydrowf/ngiab-run" and e.version == "3.0.0")
CHAINS = ROOT / "tests" / "fixtures" / "ngen-realizations" / "chains"
RUNS = ["dhbv2", "lstm", "lstm_rust", "sloth-nom-casam", "sloth-nom-cfe-lstm", "sloth-nom-cfe", "snow17-nom-sac-sma"]


@pytest.fixture
def script(tmp_path):
    """prepare_realization.py with models.json next to it, as in the image."""
    shutil.copy(TOOL / "prepare_realization.py", tmp_path / "prepare_realization.py")
    shutil.copy(MODELS, tmp_path / "models.json")
    return runpy.run_path(str(tmp_path / "prepare_realization.py"))


def chain(name):
    return json.loads((CHAINS / f"{name}.json").read_text())["global"]["formulations"][0]


def params(formulation, model_type_name):
    return next(m["params"] for m in formulation["params"]["modules"]
                if m["params"]["model_type_name"] == model_type_name)


def test_the_models_are_probed_in_the_image_ngiab_run_runs():
    """A new CIROH release: bump the digest in both places, rebuild, retag; one place alone fails here."""
    lines = (TOOL / "Dockerfile").read_text().splitlines()
    probe = next(line.split()[1] for line in lines if line.startswith("FROM ") and line.endswith(" AS probe"))
    assert probe == RUN.image and RUN.image.startswith("awiciroh/ciroh-ngen-image@sha256:")
    assert "RUN python3 /opt/hydrowf/probe.py > /opt/hydrowf/models.json" in lines
    assert "COPY --from=probe /opt/hydrowf/models.json /opt/hydrowf/" in lines    # next to the scripts: checked
    assert "COPY build_realization.py prepare_realization.py /opt/hydrowf/" in lines
    assert sorted(json.loads(MODELS.read_text())) == ["forcing", "libraries", "models", "units"]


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
     f"CFE.{PRECIP} reads QINSUR, which SLOTH and NoahOWP all give: ngen stops at start-up on a name two sources give"),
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
    shutil.copy(TOOL / "prepare_realization.py", tmp_path / "prepare_realization.py")
    assert runpy.run_path(str(tmp_path / "prepare_realization.py"))["connection_problems"](chain("nom-cfe")) == []
    assert "the connections aren't checked: there's no " in capsys.readouterr().out


def prepared(folder, setup_value):
    """The script run as the step runs it: (process, the output path)."""
    shutil.copy(TOOL / "prepare_realization.py", folder.parent / "prepare_realization.py")
    shutil.copy(MODELS, folder.parent / "models.json")
    (folder.parent / "setup.json").write_text(json.dumps(setup_value))
    out = folder.parent / "out.json"
    argv = [str(folder.parent / "prepare_realization.py"), str(folder.parent / "setup.json"), str(folder), str(out)]
    return subprocess.run([sys.executable, "-I", *argv], capture_output=True, text=True), out


def test_an_overrides_connection_problem_stops_the_step_naming_its_catchment(run_folder):  # noqa: F811
    config = {"global": {"formulations": [chain("sloth-nom-cfe")]},
              "catchments": {"cat-2": {"formulations": [chain("nom-cfe")]}}}
    done, out = prepared(run_folder, config)
    assert done.returncode == 1
    assert "cat-2: CFE.ice_fraction_schaake reads sloth_ice_fraction_schaake, which no module" in done.stderr
    assert "\n  CFE.ice_fraction_schaake" not in done.stderr               # the global chain has SLoTH
    assert not out.exists()


def test_the_setup_runs_with_the_folders_keys_written_to_the_output_and_the_folder_untouched(run_folder):  # noqa: F811
    before = (run_folder / "config" / "realization.json").read_text()
    config = setup(CFE)
    done, out = prepared(run_folder, {**config, "time": {"start_time": "1999-01-01 00:00:00"}})   # the folder's wins
    assert done.returncode == 0, done.stderr
    assert json.loads(out.read_text()) == {**FOLDER_KEYS, "global": {**config["global"], "forcing": FORCING}}
    assert "wrote the realization for config/realization.json" in done.stdout
    assert (run_folder / "config" / "realization.json").read_text() == before     # the run step mounts the output


def test_each_catchments_own_formulation_gets_the_forcing(run_folder):  # noqa: F811
    done, out = prepared(run_folder, {**setup(CFE), "catchments": {"cat-1": setup(CFE)["global"]}})
    assert done.returncode == 0, done.stderr
    assert json.loads(out.read_text())["catchments"]["cat-1"]["forcing"] == FORCING


@pytest.mark.parametrize("names", [["realization.json", "old_realization.json"], ["ngen_realization.json"],
                                   ["realization.json", "cat_config/CFE/realization.json"], []],
                         ids=["two", "another name", "one deeper", "none"])
def test_the_folder_must_hold_only_config_realization_json_which_the_mount_covers(run_folder, names):  # noqa: F811
    original = (run_folder / "config" / "realization.json").read_text()
    (run_folder / "config" / "realization.json").unlink()
    for name in names:                                  # HelloNGEN.sh runs: find config/ -name "*realization*.json"
        (run_folder / "config" / name).write_text(original)
    done, out = prepared(run_folder, setup(CFE))
    assert done.returncode == 1 and not out.exists()
    assert "the run folder's config/ should hold one realization, config/realization.json, not " in done.stderr


@pytest.mark.parametrize("library, found", [
    ("/dmod/shared_libs/libcfebmi.so.1.0.0", True), ("/dmod/shared_libs/libcfebmi", True),   # + .so, as ngen tries
    ("/dmod/shared_libs/libnothing.so", False), ("./libs/libcfebmi.so", True), ("./libs/libcfebmi.dylib", True),
    ("./libs/libmissing.so", False)])
def test_a_library_is_looked_for_in_the_run_image_or_the_run_folder(run_folder, library, found):  # noqa: F811
    done, _ = prepared(run_folder, setup({**CFE, "params": {**CFE["params"], "library_file": library}}))
    assert (done.returncode == 0) == found, done.stderr
    if not found:
        assert f"library_file {library} isn't in the run image or the run folder" in done.stderr


def test_the_image_lists_the_libraries_ngen_loads_its_models_from():
    assert "/dmod/shared_libs/libcfebmi.so.1.0.0" in json.loads(MODELS.read_text())["libraries"]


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


def without(key, inner=None):
    """A change to the folder's realization: `key` (or global.`inner`) taken out."""
    def change(folder):
        path = folder / "config" / "realization.json"
        realization = json.loads(path.read_text())
        holder, name = (realization[key], inner) if inner else (realization, key)
        del holder[name]
        path.write_text(json.dumps(realization))
    return change


def with_cfe(**params):
    return setup({**CFE, "params": {**CFE["params"], **params}})


@pytest.mark.parametrize("change, given, problem", [
    (None, {**setup(CFE), "catchments": {"cat-9": setup(CFE)["global"]}},
     "catchment cat-9 isn't in this run's hydrofabric (its 2: cat-1, cat-2); the config was made for another basin"),
    (lambda f: (f / "config" / "cat_config" / "CFE" / "cat-2.ini").unlink(), setup(CFE),
     "init_config ./config/cat_config/CFE/{{id}}.ini has no file for 1 of 2 catchments, e.g. "
     "./config/cat_config/CFE/cat-2.ini"),
    (None, with_cfe(init_config="./config/none.ini"), "init_config ./config/none.ini doesn't exist"),
    (None, setup(CFE, output="nope"), "bmi_multi: main_output_variable nope isn't one of its modules' (Q_OUT)"),
    (None, {"global": {}}, "the model setup has no global.formulations to run"),
    (None, {"global": {"formulations": [{"name": "bmi_c"}]}}, "the model setup isn't one ngen can read: KeyError"),
    (without("time"), setup(CFE), "config/realization.json has no time to run the setup with"),
    (without("output_root"), setup(CFE), "config/realization.json has no output_root to run the setup with"),
    (without("global", "forcing"), setup(CFE), "config/realization.json has no global.forcing to run the setup with"),
    (lambda f: (f / "config" / "subset.gpkg").write_text("not sqlite"), setup(CFE),
     "can't read the catchments from subset.gpkg"),
], ids=["catchment elsewhere", "init_config per catchment", "init_config", "main output", "no formulations",
        "unreadable", "folder without time", "without output_root", "without forcing", "unreadable hydrofabric"])
def test_what_would_stop_the_run_fails_the_step_saying_why_and_writes_nothing(
        run_folder, change, given, problem):  # noqa: F811
    if change:
        change(run_folder)
    done, out = prepared(run_folder, given)
    assert done.returncode == 1 and problem in done.stderr, done.stderr
    assert done.stderr.startswith("ngen-realization-prepare: ") and not out.exists()


def test_a_hidden_realization_file_counts_as_helloNGEN_sh_would_see_it(run_folder):  # noqa: F811
    (run_folder / "config" / ".old_realization.json").write_text("{}")
    done, out = prepared(run_folder, setup(CFE))
    assert done.returncode == 1 and "config/.old_realization.json" in done.stderr and not out.exists()


def test_without_a_list_of_libraries_an_image_library_isnt_checked_and_the_log_says_so(tmp_path, capsys):
    shutil.copy(TOOL / "prepare_realization.py", tmp_path / "prepare_realization.py")
    known = {k: v for k, v in json.loads(MODELS.read_text()).items() if k != "libraries"}
    (tmp_path / "models.json").write_text(json.dumps(known))
    found = runpy.run_path(str(tmp_path / "prepare_realization.py"))["library_found"]
    assert found("/dmod/shared_libs/libnothing.so", str(tmp_path))
    assert "library_file /dmod/shared_libs/libnothing.so isn't checked: models.json lists no libraries" in \
        capsys.readouterr().out
