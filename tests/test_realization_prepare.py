"""ngen-realization-prepare (docs/design/plain-ngen-run.md): the model setup merged with the run folder's per-run
keys, and the files and catchments it names checked, run here on the shipped script. How the models connect, and
libraries in the run image, ngen checks as it starts."""
import json
import shutil
import subprocess
import sys

import pytest

from seed import ROOT, find_pipeline
from test_ngen_realization import CFE, FOLDER_KEYS, FORCING, ENTRIES, run_folder, setup  # noqa: F401
from test_plain_ngen_run import entry

TOOL = ROOT / "nextgen" / "ngen-realization-builder"


def prepared(folder, setup_value):
    """The script run as the step runs it: (process, the output path)."""
    shutil.copy(TOOL / "prepare_realization.py", folder.parent / "prepare_realization.py")
    (folder.parent / "setup.json").write_text(json.dumps(setup_value))
    out = folder.parent / "out.json"
    argv = [str(folder.parent / "prepare_realization.py"), str(folder.parent / "setup.json"), str(folder), str(out)]
    return subprocess.run([sys.executable, "-I", *argv], capture_output=True, text=True), out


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
    ("/dmod/shared_libs/libnothing.so", True),       # in the run image: ngen checks it as it loads it
    ("./libs/libcfebmi.so", True), ("./libs/libcfebmi.dylib", True),
    ("./libs/libmissing.so", False)])
def test_a_relative_library_is_looked_for_in_the_run_folder(run_folder, library, found):  # noqa: F811
    done, _ = prepared(run_folder, setup({**CFE, "params": {**CFE["params"], "library_file": library}}))
    assert (done.returncode == 0) == found, done.stderr
    if not found:
        assert f"library_file {library} isn't in the run image or the run folder" in done.stderr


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


PREPARE = "hydrowf/ngen-realization-prepare"
ON_1_3_0 = [("hydrowf/ngiab-simulation-realization", "0.3.0", "0.4.0"),
            ("hydrowf/ngiab-realization-run", "0.9.0", "0.10.0"),
            ("hydrowf/ngiab-simulation-on-basin-realization", "0.2.0", "0.3.0")]


def test_prepare_1_3_0_is_1_2_0_on_the_builder_image_without_models_json():
    old, new = entry(PREPARE, "1.2.0"), entry(PREPARE, "1.3.0")
    changed = {"version", "image", "title"}
    assert new.model_dump(exclude=changed) == old.model_dump(exclude=changed)
    assert new.image.startswith("ghcr.io/aquaveo/ngen-realization-builder@sha256:") and new.image != old.image


@pytest.mark.parametrize("id, old, new", ON_1_3_0, ids=[i for i, *_ in ON_1_3_0])
def test_each_realization_pipeline_on_it_is_its_previous_version_with_prepare_1_3_0(id, old, new):
    found = find_pipeline(ENTRIES, id, new).model_dump(exclude={"version"}, exclude_none=True)
    for step in found["steps"]:
        if step["tool"]["id"] == PREPARE:
            assert step["tool"]["version"] == "1.3.0"
            step["tool"]["version"] = "1.2.0"
    assert found == find_pipeline(ENTRIES, id, old).model_dump(exclude={"version"}, exclude_none=True)
