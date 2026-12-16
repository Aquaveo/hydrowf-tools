"""The preparation in two steps and one realization input (hydrowf-core docs/design/realization-builder.md 12):
ngiab-subset, ngiab-model-data, ngiab-run 2.5.0's script, and ngiab-simulation 0.12.0, ngiab-simulation-on-basin
0.1.0 and ngiab-realization-run 0.3.0 on Argo; ngiab-run 2.6.0 and the pipelines on it, without run's realization
output; ngiab-run 2.7.0, the same script in its own image (nextgen/ngiab-run/), and the pipelines on it."""
import json
import subprocess
import sys

import pytest
from test_ngen_realization import CFE, FOLDER_KEYS, FORCING, run_folder, setup  # noqa: F401
from test_realization_builder import ENTRIES, INPUTS, hello_ngen_args, templates

from hydrowf_core.adapters.argo import BadInputs, render
from hydrowf_core.models import ENTRIES as KINDS
from seed import ROOT, find_pipeline

RUN = next(e for e in ENTRIES if e.id == "hydrowf/ngiab-run" and e.version == "2.5.0")
RUN_26 = next(e for e in ENTRIES if e.id == "hydrowf/ngiab-run" and e.version == "2.6.0")
RUN_27 = next(e for e in ENTRIES if e.id == "hydrowf/ngiab-run" and e.version == "2.7.0")
IMAGE_SCRIPT = ROOT / "nextgen" / "ngiab-run" / "ngiab_run.py"                # what 2.7.0's image runs
CHAINS = ["hydrowf/sloth-nom-cfe-chain@0.1.0", "hydrowf/lstm-chain@0.1.0"]
LSTM = next(e for e in ENTRIES if e.id == "hydrowf/lstm-realization").model_dump(mode="json", exclude_none=True)


def tasks(workflow):
    return {t["name"]: t for t in workflow["spec"]["templates"][0]["dag"]["tasks"]}


def reads(task):
    return {a["name"]: a["from"] for a in task["arguments"]["artifacts"]}


# ---- ngiab-run 2.5.0's script: one realization file, or the folder's own


def run_script(folder, realization=None, tool=RUN):
    """The tool's script (embedded, or from 2.7.0 on its image's) run as the step runs it, HelloNGEN.sh recorded, not
    run: (process, saved realization)."""
    script, workdir = folder.parent / "ngiab_run.py", folder.parent
    script.write_text(tool.files[".hydrowf/ngiab_run.py"] if tool.files else IMAGE_SCRIPT.read_text())
    values = {"ngen_run": str(folder), "workdir": str(workdir), "cpu": 4, "run": "r", "realization": None}
    if realization is not None:
        values["realization"] = str(workdir / "given.json")
        (workdir / "given.json").write_text(json.dumps(realization))
    argv = tool.argv(values)
    if tool.files:
        argv[0] = str(script)                              # the embedded script's path
    else:
        argv = [str(script), *argv]                        # the image's script is the command
    code = ("import json, os, runpy, sys; "
            "os.execv = lambda path, args: (print('EXEC', json.dumps([path, args])), sys.exit(0)); "
            f"sys.argv = {argv!r}; runpy.run_path(sys.argv[0], run_name='__main__')")
    done = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
    return done, workdir / "realization.json"


def test_a_realization_file_runs_and_is_saved_without_the_folders_keys(run_folder):  # noqa: F811
    config = setup(CFE)
    done, saved = run_script(run_folder, config)
    assert done.returncode == 0, done.stderr
    written = json.loads((run_folder / "config" / "realization.json").read_text())
    assert written == {**FOLDER_KEYS, "global": {**config["global"], "forcing": FORCING}}
    assert json.loads(saved.read_text()) == config
    assert hello_ngen_args(done)[1][1:] == [str(run_folder), "auto", "4", "local"]


def test_without_one_the_folders_own_realization_runs(run_folder):  # noqa: F811
    before = (run_folder / "config" / "realization.json").read_text()
    done, saved = run_script(run_folder)
    assert done.returncode == 0, done.stderr
    assert (run_folder / "config" / "realization.json").read_text() == before
    assert json.loads(saved.read_text()) == {"global": {"formulations": [{"name": "old"}]}}


# ---- the pipelines on Argo


def test_a_simulation_cuts_once_prepares_once_and_runs_each_chain_on_that_folder():
    workflow = render(find_pipeline(ENTRIES, "hydrowf/ngiab-simulation", "0.12.0"), ENTRIES,
                      {**INPUTS, "chains": CHAINS}, lambda image: None, name="job-1")
    found = tasks(workflow)
    assert sorted(found) == ["chain-to-realization-1", "chain-to-realization-2", "convert-1", "convert-2",
                             "prepare-model-data", "run-1", "run-2", "subset"]
    assert reads(found["prepare-model-data"])["basin"] == "{{tasks.subset.outputs.artifacts.basin}}"
    steps, workdir = templates(workflow), RUN.workdir
    assert steps["step-subset"]["container"]["args"] == [
        "--output_root", workdir, "-o", f"{workdir}/ngen-run", "-s", "-i", "gage-01013500", "--subset_type", "nexus"]
    assert steps["step-prepare-model-data"]["container"]["args"][:8] == [
        "--output_root", workdir, "--vpu", "01", "-o", f"{workdir}/ngen-run", "-f", "-r"]
    for n in (1, 2):
        assert reads(found[f"run-{n}"]) == {
            "ngen-run": "{{tasks.prepare-model-data.outputs.artifacts.ngen-run}}",
            "realization": f"{{{{tasks.chain-to-realization-{n}.outputs.artifacts.realization}}}}"}
        assert steps[f"step-run-{n}"]["container"]["args"][1:5] == [
            "--write", f"{workdir}/realization.json", "--realization", f"{workdir}/inputs/realization.json"]


def test_on_a_saved_basin_nothing_is_cut():
    workflow = render(find_pipeline(ENTRIES, "hydrowf/ngiab-simulation-on-basin", "0.1.0"), ENTRIES,
                      {"basin": "s3://my-bucket/basins/b1/", "start_date": "2020-01-01", "end_date": "2020-02-01",
                       "chains": CHAINS[:1]}, lambda image: None, name="job-1")
    assert sorted(tasks(workflow)) == ["chain-to-realization-1", "convert-1", "prepare-model-data", "run-1"]


def test_a_realization_config_is_written_as_run_2_5_0s_file():
    config = KINDS.validate_python([{**LSTM, "id": "alice/lstm", "type": {**LSTM["type"], "version": "2.0.0"}}])
    entries = [*ENTRIES, *config]
    workflow = render(find_pipeline(entries, "hydrowf/ngiab-realization-run", "0.3.0"), entries,
                      {"ngen_run": "s3://my-bucket/runs/r1/", "realization": "alice/lstm@0.1.0"},
                      lambda image: None, name="job-1")
    [given] = [a for a in templates(workflow)["step-run"]["inputs"]["artifacts"] if a["name"] == "realization"]
    assert given["path"] == f"{RUN.workdir}/inputs/realization.json"
    assert json.loads(given["raw"]["data"]) == LSTM["value"]
    assert json.loads(workflow["metadata"]["annotations"]["hydrowf/configs"]) == {"run/realization": "alice/lstm@0.1.0"}


def test_a_1_0_0_realization_config_is_refused_saying_why():
    with pytest.raises(BadInputs, match="hydrowf/ngen-realization@1.0.0"):
        render(find_pipeline(ENTRIES, "hydrowf/ngiab-realization-run", "0.3.0"), ENTRIES,
               {"ngen_run": "s3://my-bucket/runs/r1/", "realization": "hydrowf/lstm-realization@0.1.0"},
               lambda image: None, name="job-1")


BASIN = {"basin": "s3://my-bucket/basins/b1/", "start_date": "2020-01-01", "end_date": "2020-02-01"}


@pytest.mark.parametrize("pipeline, version, inputs", [
    ("hydrowf/ngiab-simulation", "0.13.0", INPUTS),
    ("hydrowf/ngiab-simulation-on-basin", "0.2.0", BASIN),
    ("hydrowf/ngiab-simulation", "0.14.0", INPUTS),
    ("hydrowf/ngiab-simulation-on-basin", "0.3.0", BASIN),
], ids=["simulation-0.13", "on-basin-0.2", "simulation-0.14", "on-basin-0.3"])
def test_each_branchs_realization_output_is_the_one_its_run_was_given(pipeline, version, inputs):
    workflow = render(find_pipeline(ENTRIES, pipeline, version), ENTRIES, {**inputs, "chains": CHAINS},
                      lambda image: None, name="job-1")
    outputs = json.loads(workflow["metadata"]["annotations"]["hydrowf/outputs"])
    assert {k: v for k, v in outputs.items() if k.startswith("realization")} == {
        "realization_1": "chain-to-realization-1/realization", "realization_2": "chain-to-realization-2/realization"}


# ---- ngiab-run 2.6.0: no realization output, the pipelines on it


def test_run_2_6_0_has_no_realization_output_and_saves_nothing_beside_the_run(run_folder):  # noqa: F811
    assert [o.name for o in RUN_26.outputs] == ["ngen_run"]
    config = setup(CFE)
    done, saved = run_script(run_folder, config, RUN_26)
    assert done.returncode == 0, done.stderr
    written = json.loads((run_folder / "config" / "realization.json").read_text())
    assert written == {**FOLDER_KEYS, "global": {**config["global"], "forcing": FORCING}}
    assert not saved.exists()
    assert hello_ngen_args(done)[1][1:] == [str(run_folder), "auto", "4", "local"]


def test_run_2_6_0_without_a_realization_runs_the_folders_own(run_folder):  # noqa: F811
    before = (run_folder / "config" / "realization.json").read_text()
    done, saved = run_script(run_folder, tool=RUN_26)
    assert done.returncode == 0, done.stderr
    assert (run_folder / "config" / "realization.json").read_text() == before
    assert not saved.exists()


@pytest.mark.parametrize("pipeline, version, inputs", [
    ("hydrowf/ngiab-simulation", "0.14.0", {**INPUTS, "chains": CHAINS}),
    ("hydrowf/ngiab-simulation-on-basin", "0.3.0", {**BASIN, "chains": CHAINS}),
    ("hydrowf/ngiab-realization-run", "0.4.0",
     {"ngen_run": "s3://my-bucket/runs/r1/", "realization": "alice/lstm@0.1.0"}),
], ids=["simulation", "on-basin", "realization-run"])
def test_the_pipelines_on_run_2_6_0_publish_no_realization_from_run(pipeline, version, inputs):
    config = KINDS.validate_python([{**LSTM, "id": "alice/lstm", "type": {**LSTM["type"], "version": "2.0.0"}}])
    entries = [*ENTRIES, *config]
    workflow = render(find_pipeline(entries, pipeline, version), entries, inputs, lambda image: None, name="job-1")
    outputs = json.loads(workflow["metadata"]["annotations"]["hydrowf/outputs"])
    assert not [v for v in outputs.values() if v.startswith("run") and v.endswith("/realization")]
    runs = [t for name, t in templates(workflow).items() if name.startswith("step-run")]
    assert runs and all("--write" not in t["container"]["args"] for t in runs)


# ---- ngiab-run 2.7.0: 2.6.0's script in its own image, the pipelines on it


def test_run_2_7_0_runs_its_images_script_as_2_6_0_ran_its_own():
    assert RUN_27.files == {} and RUN_27.command == ["python3", "/opt/hydrowf/ngiab_run.py"]
    assert f"COPY {IMAGE_SCRIPT.name} /opt/hydrowf/" in (IMAGE_SCRIPT.parent / "Dockerfile").read_text()
    assert [i.model_dump() for i in RUN_27.inputs] == [i.model_dump() for i in RUN_26.inputs]
    assert [o.model_dump() for o in RUN_27.outputs] == [o.model_dump() for o in RUN_26.outputs]


def test_run_2_7_0_writes_the_realization_and_runs_hello_ngen(run_folder):  # noqa: F811
    config = setup(CFE)
    done, saved = run_script(run_folder, config, RUN_27)
    assert done.returncode == 0, done.stderr
    written = json.loads((run_folder / "config" / "realization.json").read_text())
    assert written == {**FOLDER_KEYS, "global": {**config["global"], "forcing": FORCING}}
    assert not saved.exists()
    assert hello_ngen_args(done)[1][1:] == [str(run_folder), "auto", "4", "local"]


def test_run_2_7_0_without_a_realization_runs_the_folders_own(run_folder):  # noqa: F811
    before = (run_folder / "config" / "realization.json").read_text()
    done, saved = run_script(run_folder, tool=RUN_27)
    assert done.returncode == 0, done.stderr
    assert (run_folder / "config" / "realization.json").read_text() == before
    assert hello_ngen_args(done)[1][1:] == [str(run_folder), "auto", "4", "local"]


RUN_28 = next(e for e in ENTRIES if e.id == "hydrowf/ngiab-run" and e.version == "2.8.0")
REALIZATION_RUN = {"ngen_run": "s3://my-bucket/runs/r1/", "realization": "alice/lstm@0.1.0"}


def test_run_2_8_0_is_2_7_0_with_the_connections_checked_in_its_image():
    """Its image adds models.json, which ngiab_run.py checks the connections against (test_run_time_connections)."""
    assert RUN_28.command == RUN_27.command and RUN_28.args == RUN_27.args and RUN_28.files == {}
    assert [i.model_dump() for i in RUN_28.inputs] == [i.model_dump() for i in RUN_27.inputs]
    assert [o.model_dump() for o in RUN_28.outputs] == [o.model_dump() for o in RUN_27.outputs]
    assert RUN_28.image != RUN_27.image


@pytest.mark.parametrize("pipeline, version, inputs, run", [
    ("hydrowf/ngiab-realization-run", "0.5.0", REALIZATION_RUN, RUN_27),
    ("hydrowf/ngiab-simulation", "0.18.0", {**INPUTS, "chains": CHAINS}, RUN_28),
    ("hydrowf/ngiab-simulation-on-basin", "0.7.0", {**BASIN, "chains": CHAINS}, RUN_28),
    ("hydrowf/ngiab-realization-run", "0.6.0", REALIZATION_RUN, RUN_28),
], ids=["realization-run on 2.7.0", "simulation", "on-basin", "realization-run"])
def test_the_pipelines_on_run_2_7_0_on_run_its_image(pipeline, version, inputs, run):
    config = KINDS.validate_python([{**LSTM, "id": "alice/lstm", "type": {**LSTM["type"], "version": "2.0.0"}}])
    entries = [*ENTRIES, *config]
    workflow = render(find_pipeline(entries, pipeline, version), entries, inputs, lambda image: None, name="job-1")
    runs = [t for name, t in templates(workflow).items() if name.startswith("step-run")]
    assert runs and all(t["container"]["image"] == run.image for t in runs)
    assert all(t["container"]["command"] == ["python3", "/opt/hydrowf/ngiab_run.py"] for t in runs)
    assert all(".hydrowf" not in json.dumps(t) for t in runs)            # no script staged in the work folder
