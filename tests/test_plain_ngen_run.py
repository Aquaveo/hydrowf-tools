"""CIROH's NextGen image as it is, the realization prepared in a step of its own (docs/design/plain-ngen-run.md):
ngiab-run 3.0.0, ngen-realization-prepare 1.0.0, the new datatype, and the pipelines that wire prepare between the
builder (or a saved config) and run, rendered for Argo. The prepare script itself: test_realization_prepare.py."""
import json

import pytest
from test_ngiab_split import BASIN, LSTM
from test_realization_builder import ENTRIES, INPUTS, templates

from hydrowf_core.adapters.argo import render
from hydrowf_core.models import ENTRIES as KINDS
from seed import find_pipeline


def entry(id, version):
    return next(e for e in ENTRIES if e.id == id and e.version == version)


RUN = entry("hydrowf/ngiab-run", "3.0.0")
PLAIN = entry("hydrowf/ngiab-run", "2.1.1")                # CIROH's image, before any wrapper of ours
PREPARE = entry("hydrowf/ngen-realization-prepare", "1.0.0")
BUILDER = entry("hydrowf/ngen-realization-builder", "0.6.0")
RUN_REALIZATION = entry("hydrowf/ngen-run-realization", "1.0.0")
CHAINS = ["hydrowf/sloth-nom-cfe-raw-rain-chain@0.3.0", "hydrowf/gage-01031510-mixed-chain@0.3.0"]
SAVED = KINDS.validate_python([{**LSTM, "id": "alice/lstm", "type": {**LSTM["type"], "version": "2.0.0"}}])
PIPELINES = [("hydrowf/ngiab-simulation", "0.19.0", {**INPUTS, "chains": CHAINS}),
             ("hydrowf/ngiab-simulation-on-basin", "0.8.0", {**BASIN, "chains": CHAINS}),
             ("hydrowf/ngiab-realization-run", "0.7.0", {"ngen_run": "s3://my-bucket/runs/r1/",
                                                         "realization": "alice/lstm@0.1.0"})]


def rendered(id, version, values):
    entries = [*ENTRIES, *SAVED]
    return render(find_pipeline(entries, id, version), entries, values, lambda image: None, name="job-1")


# ---- the tools

def test_run_3_0_0_is_cirohs_image_as_2_1_1_ran_it_with_an_optional_realization():
    assert RUN.image == PLAIN.image and RUN.command is None and RUN.args == PLAIN.args and RUN.files == {}
    folder, realization = RUN.inputs
    assert folder.model_dump() == PLAIN.inputs[0].model_dump()
    assert realization.optional and realization.data == RUN_REALIZATION.id
    assert realization.path == f"{folder.path}/config/realization.json"         # inside the folder: mounted over it
    assert [o.model_dump() for o in RUN.outputs] == [o.model_dump() for o in PLAIN.outputs]


def test_prepare_shares_the_builders_image_and_writes_a_run_realization():
    assert PREPARE.image == BUILDER.image and PREPARE.command == ["python3", "/opt/hydrowf/prepare_realization.py"]
    assert PREPARE.args == ["{setup}", "{ngen_run}", "{workdir}/realization.json"]
    folder, setup = PREPARE.inputs
    assert (folder.name, folder.data, setup.name, setup.data) == (
        "ngen_run", "hydrowf/ngen-run", "setup", "hydrowf/ngen-realization-file")
    [out] = PREPARE.outputs
    assert (out.data, out.path) == (RUN_REALIZATION.id, "realization.json")


def test_a_run_realization_is_never_offered_to_save_as_a_config():
    """It holds one run's dates and paths; the setup, which doesn't, still names its schema."""
    assert RUN_REALIZATION.config_schema is None
    setup = entry("hydrowf/ngen-realization-file", "1.1.0")
    assert (setup.config_schema.id, setup.config_schema.version) == ("hydrowf/ngen-realization", "2.0.0")


# ---- the pipelines

@pytest.mark.parametrize("id, version, values", PIPELINES, ids=lambda v: v if isinstance(v, str) else "")
def test_prepare_runs_between_the_setup_and_cirohs_image_on_the_same_folder(id, version, values):
    found = find_pipeline([*ENTRIES, *SAVED], id, version)
    steps = {s.name: s for s in found.steps}
    prepare, run = steps["prepare-realization"], steps["run"]
    assert (prepare.tool.id, prepare.tool.version, run.tool.version) == (PREPARE.id, PREPARE.version, RUN.version)
    assert prepare.inputs["ngen_run"] == run.inputs["ngen_run"]                  # the folder it prepared for
    assert run.inputs["realization"].model_dump(exclude_none=True) == {
        "step": "prepare-realization", "output": "realization"}
    builder = steps.get("chain-to-realization")
    if builder:
        assert builder.tool.version == BUILDER.version
        assert prepare.inputs["setup"].model_dump(exclude_none=True) == {
            "step": "chain-to-realization", "output": "realization"}
    else:
        assert prepare.inputs["setup"].model_dump(exclude_none=True) == {"input": "realization"}


@pytest.mark.parametrize("id, version, values", PIPELINES, ids=lambda v: v if isinstance(v, str) else "")
def test_the_run_step_gets_the_folder_and_the_file_nested_in_it(id, version, values):
    """The prototype (design 3): Argo mounts the file over the folder's own config/realization.json."""
    runs = [t for name, t in templates(rendered(id, version, values)).items() if name.startswith("step-run")]
    assert runs
    for run in runs:
        assert run["container"]["image"] == RUN.image and "command" not in run["container"]
        paths = {a["name"]: a["path"] for a in run["inputs"]["artifacts"]}
        assert paths == {"ngen-run": f"{RUN.workdir}/ngen-run",                  # Argo names: dashes
                         "realization": f"{RUN.workdir}/ngen-run/config/realization.json"}
        assert run["container"]["args"] == [f"{RUN.workdir}/ngen-run", "auto", "4", "local"]


def test_a_saved_realization_reaches_prepare_as_its_setup_file():
    workflow = rendered(*PIPELINES[2])
    prepare = templates(workflow)["step-prepare-realization"]
    [setup] = [a for a in prepare["inputs"]["artifacts"] if a["name"] == "setup"]
    assert setup["path"] == f"{PREPARE.workdir}/inputs/setup.json"
    assert json.loads(setup["raw"]["data"]) == LSTM["value"]
    assert prepare["container"]["args"] == [f"{PREPARE.workdir}/inputs/setup.json", f"{PREPARE.workdir}/ngen-run",
                                            f"{PREPARE.workdir}/realization.json"]
