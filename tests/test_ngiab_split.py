"""The preparation in two steps and one realization input (hydrowf-core docs/design/realization-builder.md 12):
ngiab-subset, ngiab-model-data, ngiab-run 2.5.0's script, and ngiab-realization-run 0.3.0 on Argo
(the chain run pipelines are withdrawn); ngiab-run 2.6.0 and the pipelines on it, without run's realization
output; ngiab-run 2.7.0, the same script in its own image (nextgen/ngiab-run/), and the pipelines on it."""
import json
import subprocess
import sys

import pytest
from test_ngen_realization import CFE, FOLDER_KEYS, FORCING, run_folder, setup  # noqa: F401
from test_realization_builder import ENTRIES, hello_ngen_args, templates

from hydrowf_core.adapters.argo import BadInputs, render
from hydrowf_core.models import ENTRIES as KINDS
from seed import find_pipeline

RUN = next(e for e in ENTRIES if e.id == "hydrowf/ngiab-run" and e.version == "2.5.0")
RUN_26 = next(e for e in ENTRIES if e.id == "hydrowf/ngiab-run" and e.version == "2.6.0")
RUN_27 = next(e for e in ENTRIES if e.id == "hydrowf/ngiab-run" and e.version == "2.7.0")
LSTM = next(e for e in ENTRIES if e.id == "hydrowf/lstm-realization").model_dump(mode="json", exclude_none=True)


def tasks(workflow):
    return {t["name"]: t for t in workflow["spec"]["templates"][0]["dag"]["tasks"]}


def reads(task):
    return {a["name"]: a["from"] for a in task["arguments"]["artifacts"]}


# ---- ngiab-run 2.5.0's script: one realization file, or the folder's own


def run_script(folder, realization=None, tool=RUN):
    """The tool's embedded script run as the step runs it, HelloNGEN.sh recorded, not run: (process, saved
    realization). 2.7.0's and 2.8.0's script, in their images, left the repo with ngiab-run 3.0.0."""
    script, workdir = folder.parent / "ngiab_run.py", folder.parent
    script.write_text(tool.files[".hydrowf/ngiab_run.py"])
    values = {"ngen_run": str(folder), "workdir": str(workdir), "cpu": 4, "run": "r", "realization": None}
    if realization is not None:
        values["realization"] = str(workdir / "given.json")
        (workdir / "given.json").write_text(json.dumps(realization))
    argv = tool.argv(values)
    argv[0] = str(script)                                  # the embedded script's path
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
    ("hydrowf/ngiab-realization-run", "0.4.0",
     {"ngen_run": "s3://my-bucket/runs/r1/", "realization": "alice/lstm@0.1.0"}),
], ids=["realization-run"])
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
    assert [i.model_dump() for i in RUN_27.inputs] == [i.model_dump() for i in RUN_26.inputs]
    assert [o.model_dump() for o in RUN_27.outputs] == [o.model_dump() for o in RUN_26.outputs]


REALIZATION_RUN = {"ngen_run": "s3://my-bucket/runs/r1/", "realization": "alice/lstm@0.1.0"}


# ngiab-run 2.8.0 and the pipelines on it were withdrawn for 3.0.0 (docs/design/plain-ngen-run.md)
@pytest.mark.parametrize("pipeline, version, inputs, run", [
    ("hydrowf/ngiab-realization-run", "0.5.0", REALIZATION_RUN, RUN_27),
], ids=["realization-run on 2.7.0"])
def test_the_pipelines_on_run_2_7_0_on_run_its_image(pipeline, version, inputs, run):
    config = KINDS.validate_python([{**LSTM, "id": "alice/lstm", "type": {**LSTM["type"], "version": "2.0.0"}}])
    entries = [*ENTRIES, *config]
    workflow = render(find_pipeline(entries, pipeline, version), entries, inputs, lambda image: None, name="job-1")
    runs = [t for name, t in templates(workflow).items() if name.startswith("step-run")]
    assert runs and all(t["container"]["image"] == run.image for t in runs)
    assert all(t["container"]["command"] == ["python3", "/opt/hydrowf/ngiab_run.py"] for t in runs)
    assert all(".hydrowf" not in json.dumps(t) for t in runs)            # no script staged in the work folder
