"""ngiab-run: with --realization (a file: a config written as one, or what an earlier step wrote), write the
run's realization from it (hydrowf/ngen-realization 1.0.0 or 2.0.0) and check it; then run NGIAB's HelloNGEN.sh
as before. The realization holds the model setup (global.formulations, and with 2.0.0 catchments' own formulations);
time, global.forcing, output_root and routing come from the run folder's own realization, which matches its
forcings."""
import glob
import json
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ID = "{" "{id}" "}"        # ngen's catchment placeholder, kept split so no template engine fills it


def fail(message):
    sys.exit(f"ngiab-run: {message}")


def the_one(run_dir, pattern, what):
    found = glob.glob(os.path.join(run_dir, "config", pattern))
    if len(found) != 1:
        fail(f"config/ should hold one {what} ({pattern}), not {len(found)}")
    return found[0]


def modules(formulations):
    """The formulations and a bmi_multi's modules (the schema allows no deeper nesting)."""
    for formulation in formulations:
        yield formulation
        yield from formulation["params"].get("modules", [])


def library_readable(path):
    """As ngen's AbstractCLibBmiAdapter on Linux: the path, else .so <-> .dylib, else the path + .so."""
    base, ext = os.path.splitext(path)
    other = {".so": base + ".dylib", ".dylib": base + ".so"}.get(ext, path + ".so")
    return os.access(path, os.R_OK) or os.access(other, os.R_OK)


def catchments(run_dir):
    gpkg = the_one(run_dir, "*.gpkg", "hydrofabric")
    try:
        with closing(sqlite3.connect(Path(gpkg).resolve().as_uri() + "?mode=ro", uri=True)) as db:
            return [row[0] for row in db.execute("SELECT divide_id FROM divides")]
    except sqlite3.Error as err:
        fail(f"can't read the catchments from {os.path.basename(gpkg)}: {err}")


def formulation_problems(formulations, run_dir, ids, where=""):
    """What would stop `formulations` running; ids() gives the catchments they run in (read only if needed)."""
    found = []
    for formulation in modules(formulations):
        params, name = formulation["params"], formulation["name"]
        what = f"{where}{name} {params.get('model_type_name', '')}".strip()
        library = params.get("library_file")
        if library and not library_readable(os.path.join(run_dir, library)):      # ngen runs in the run folder
            found.append(f"{what}: library_file {library} doesn't exist in this image")
        pattern = params.get("init_config", "")
        if ID in pattern:
            some = ids()
            missing = [i for i in some if not os.path.isfile(os.path.join(run_dir, pattern.replace(ID, i)))]
            if missing:
                found.append(f"{what}: init_config {pattern} has no file for {len(missing)} of {len(some)} "
                             f"catchments, e.g. {pattern.replace(ID, missing[0])}")
        elif pattern and not os.path.exists(os.path.join(run_dir, pattern)):     # exists: SLoTH's is /dev/null
            found.append(f"{what}: init_config {pattern} doesn't exist")
        if name == "bmi_multi":
            outputs = [m["params"].get("main_output_variable") for m in params["modules"]]
            if params.get("main_output_variable") not in outputs:
                found.append(f"{where}bmi_multi: main_output_variable {params.get('main_output_variable')} isn't "
                             f"one of its modules' ({', '.join(map(str, outputs))})")
    return found


def problems(realization, run_dir):
    """What would stop the realization running here. ngen runs a catchment's own formulation (catchments) where
    there is one and the global one everywhere else, so each is checked for the catchments it runs in."""
    overrides = realization.get("catchments") or {}
    every = catchments(run_dir) if overrides else None
    found = []
    if overrides:
        known = set(every)
        unknown = [c for c in overrides if c not in known]
        if unknown:
            more = f" and {len(unknown) - 10} more" if len(unknown) > 10 else ""
            some = ", ".join(every[:5]) + (", ..." if len(every) > 5 else "")
            them = "catchment {} isn't" if len(unknown) == 1 else "catchments {} aren't"
            found.append(f"{them.format(', '.join(unknown[:10]) + more)} in this run's hydrofabric (its "
                         f"{len(every)}: {some}); the config was made for another basin")
        overrides = {c: o for c, o in overrides.items() if c in known}

    def everywhere_else():
        nonlocal every
        every = catchments(run_dir) if every is None else every
        return [i for i in every if i not in overrides]

    found += formulation_problems(realization["global"]["formulations"], run_dir, everywhere_else)
    for catchment, override in overrides.items():
        found += formulation_problems(override["formulations"], run_dir, lambda c=catchment: [c], f"{catchment}: ")
    return found


def read_json(path, what):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError) as err:
        fail(f"can't read {what}: {err}")


def write_realization(run_dir, config_path):
    target = the_one(run_dir, "*realization*.json", "realization")      # the one HelloNGEN.sh runs
    name = os.path.relpath(target, run_dir)
    folder = read_json(target, name)
    missing = [key for key in ("time", "output_root") if key not in folder]
    if not isinstance(folder.get("global"), dict) or "forcing" not in folder["global"]:
        missing.append("global.forcing")
    if missing:
        fail(f"{name} has no {', '.join(missing)} to run the config with")
    config = read_json(config_path, "the realization")
    if not isinstance(config, dict) or not isinstance(config.get("global"), dict) \
            or not isinstance(config["global"].get("formulations"), list):
        fail("the realization has no global.formulations to run")
    try:                                        # a file isn't schema-checked as a config is: say, don't crash
        realization = {"global": {**config["global"], "forcing": folder["global"]["forcing"]},
                       **{key: folder[key] for key in ("time", "output_root", "routing") if key in folder},
                       **({"catchments": {c: {**o, "forcing": folder["global"]["forcing"]}     # ngen wants one each
                                          for c, o in config["catchments"].items()}} if config.get("catchments") else {})}
        found = problems(realization, run_dir)
    except (KeyError, TypeError, AttributeError) as err:
        fail(f"the realization isn't one ngen can read: {type(err).__name__} {err}")
    if found:
        fail("the realization can't run here:\n  " + "\n  ".join(found))
    with open(target, "w") as f:
        json.dump(realization, f, indent=2)
    print(f"ngiab-run: wrote {name} from the config", flush=True)        # flushed: exec drops Python's buffers
    return realization


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["--realization"]:               # without it, the folder's own runs, as 2.1.1 ran it
        given, args = args[1], args[2:]
        write_realization(args[0], given)
    os.execv("/ngen/HelloNGEN.sh", ["/ngen/HelloNGEN.sh", *args])
