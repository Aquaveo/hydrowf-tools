"""Users' own BMI models (docs/design/user-models-extern.md): an uploaded extern/ folder (hydrowf/ngen-extern) mounted
at ngen-run/extern for prepare 1.2.0 and ngiab-run 3.1.0, given to the realization pipelines as one optional input."""
import pytest
from test_ngiab_split import tasks
from test_plain_ngen_run import SAVED, entry
from test_realization_builder import ENTRIES, templates

from hydrowf_core.adapters.argo import render
from hydrowf_core.models.entries import Pipeline
from seed import find_pipeline

EXTERN = "hydrowf/ngen-extern"
TOOLS = [(entry("hydrowf/ngen-realization-prepare", "1.1.0"), entry("hydrowf/ngen-realization-prepare", "1.2.0")),
         (entry("hydrowf/ngiab-run", "3.0.1"), entry("hydrowf/ngiab-run", "3.1.0"))]
NEW = {(new.id, new.version) for _, new in TOOLS}
USERS = [p for p in ENTRIES if isinstance(p, Pipeline)                  # on prepare 1.2.0 (1.3.0: test_realization_prepare)
         and any(s.tool.key() == (TOOLS[0][1].id, TOOLS[0][1].version) for s in p.steps)]
OLD = {id: find_pipeline(ENTRIES, id, version) for id, version in (
    ("hydrowf/ngiab-simulation-realization", "0.2.0"), ("hydrowf/ngiab-realization-run", "0.8.0"),
    ("hydrowf/ngiab-simulation-on-basin-realization", "0.1.0"))}
OLD_TOOL = {old.id: old.version for old, _ in TOOLS}
FOLDER = "s3://my-bucket/users/u1/data/alice/my-models/1.0.0/"         # where an upload of the folder lives
VALUES = {"ngen_run": "s3://my-bucket/runs/r1/", "realization": "alice/lstm@0.1.0"}


def rendered(values):
    entries = [*ENTRIES, *SAVED]
    pipeline = find_pipeline(entries, "hydrowf/ngiab-realization-run", "0.9.0")
    return render(pipeline, entries, values, lambda image: None, name="job-1")


def staged(template):
    return {a["name"]: a["path"] for a in template["inputs"]["artifacts"]}


def keys(task):
    return {a["name"]: a["s3"]["key"] for a in task["arguments"]["artifacts"] if "s3" in a}


@pytest.mark.parametrize("old, new", TOOLS, ids=lambda t: t.id)
def test_the_new_tool_is_the_old_one_with_the_extern_folder_inside_the_run_folder(old, new):
    *same, extern = new.inputs
    assert [p.model_dump() for p in same] == [p.model_dump() for p in old.inputs]
    folder = next(p for p in old.inputs if p.name == "ngen_run")
    assert (extern.name, extern.type, extern.data, extern.optional) == ("extern", "directory", EXTERN, True)
    assert extern.path == f"{folder.path}/extern"           # ngen runs in the run folder: ./extern/... resolves there
    assert new.model_dump(exclude={"version", "inputs"}) == old.model_dump(exclude={"version", "inputs"})


def test_the_three_realization_pipelines_take_it():
    assert {(p.id, p.version) for p in USERS} == {("hydrowf/ngiab-simulation-realization", "0.3.0"),
                                                  ("hydrowf/ngiab-realization-run", "0.9.0"),
                                                  ("hydrowf/ngiab-simulation-on-basin-realization", "0.2.0")}


@pytest.mark.parametrize("pipeline, old", [(p, OLD[p.id]) for p in USERS], ids=lambda p: f"{p.id}@{p.version}")
def test_each_pipeline_is_its_old_version_with_extern_and_the_new_tools(pipeline, old):
    found = pipeline.model_dump(exclude={"version"}, exclude_none=True)
    found["inputs"] = [i for i in found["inputs"] if i["name"] != "extern"]
    for step in found["steps"]:
        if step["inputs"].pop("extern", None):
            step["tool"]["version"] = OLD_TOOL[step["tool"]["id"]]
    assert found == old.model_dump(exclude={"version"}, exclude_none=True)


@pytest.mark.parametrize("pipeline", USERS, ids=lambda p: f"{p.id}@{p.version}")
def test_prepare_and_run_see_the_same_extern_folder(pipeline):
    """Fed to one only, prepare would check a realization against files the run doesn't have, or the reverse."""
    [given] = [i for i in pipeline.inputs if i.name == "extern"]
    assert (given.type, given.data, given.optional) == ("directory", EXTERN, True)
    steps = [s for s in pipeline.steps if s.tool.key() in NEW]
    assert {s.tool.id for s in steps} == {new.id for _, new in TOOLS}
    assert [s.inputs["extern"].model_dump(exclude_none=True) for s in steps] == [{"input": "extern"}] * len(steps)


def test_an_uploaded_folder_is_staged_inside_the_run_folder_of_both_steps():
    workflow = rendered({**VALUES, "extern": FOLDER})
    steps, given = templates(workflow), tasks(workflow)
    for name, tool in (("prepare-realization", TOOLS[0][1]), ("run", TOOLS[1][1])):
        assert staged(steps[f"step-{name}"])["extern"] == f"{tool.workdir}/ngen-run/extern"
        assert keys(given[name])["extern"] == "users/u1/data/alice/my-models/1.0.0/"


def test_without_it_the_steps_stage_what_they_did_before():
    steps = templates(rendered(VALUES))
    assert set(staged(steps["step-prepare-realization"])) == {"ngen-run", "setup"}
    assert set(staged(steps["step-run"])) == {"ngen-run", "realization"}
