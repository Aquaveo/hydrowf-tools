"""ngen-realization-prepare: a model setup (hydrowf/ngen-realization 2.0.0: a saved config, or the builder's file)
and a run folder in, the realization ngen runs on that folder out (design plain-ngen-run.md):

    prepare_realization.py <setup.json> <run folder> <out realization.json>

The setup holds the models (global.formulations, and catchments' own formulations); time, global.forcing,
output_root and routing come from the run folder's own config/realization.json, which matches its forcings. The run
step mounts the result over that file, so ngen (CIROH's image, unchanged) runs it. Every problem that would stop
the run, or make ngen run something other than what the setup says, fails this step, all of them listed; nothing is
written then."""
import functools
import glob
import json
import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

ID = "{" "{id}" "}"        # ngen's catchment placeholder, kept split so no template engine fills it
MODELS = Path(__file__).with_name("models.json")     # what the run image's models take and give: probe.py, at build
REALIZATION = os.path.join("config", "realization.json")      # where NGIAB's preparation writes it
KEYS = {"SLOTH": "sloth", "NoahOWP": "nom", "CFE": "cfe", "CASAM": "casam", "SNOW17": "snow17",   # model_type_name
        "bmi_fortran_sac": "sac-sma", "bmi_lstm": "lstm", "bmi_rust": "lstm_rust", "DeltaModelBmi": "dhbv2"}


def fail(message):
    sys.exit(f"ngen-realization-prepare: {message}")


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


def library_found(library, run_dir):
    """As ngen's AbstractCLibBmiAdapter on Linux: the path, else .so <-> .dylib, else the path + .so. ngen runs in
    the run folder; a path outside it is in the run image, whose libraries models.json lists (None: not checked)."""
    base, ext = os.path.splitext(library)
    tried = [library, {".so": base + ".dylib", ".dylib": base + ".so"}.get(ext, library + ".so")]
    if os.path.isabs(library):
        # shortcut: models.json lists /dmod/shared_libs/* only, where NGIAB's models are; list more if a realization
        # loads a library from elsewhere in the run image
        listed = (described() or {}).get("libraries")
        if listed is None:
            note(f"library_file {library} isn't checked: models.json lists no libraries")
            return True
        return any(path in listed for path in tried)
    return any(os.access(os.path.join(run_dir, path), os.R_OK) for path in tried)


def catchments(run_dir):
    gpkg = the_one(run_dir, "*.gpkg", "hydrofabric")
    try:
        with closing(sqlite3.connect(Path(gpkg).resolve().as_uri() + "?mode=ro", uri=True)) as db:
            return [row[0] for row in db.execute("SELECT divide_id FROM divides")]
    except sqlite3.Error as err:
        fail(f"can't read the catchments from {os.path.basename(gpkg)}: {err}")


@functools.cache
def described():
    """models.json, or None where there is none (the script run on its own, as the tests do)."""
    try:
        return json.loads(MODELS.read_text())
    except FileNotFoundError:
        return None


def note(text):
    print(f"ngen-realization-prepare: {text}", flush=True)


def sloth_outputs(module):
    """SLoTH outputs the constants its model_params name: "<name>(<size>,<type>,<units>,<location>)"."""
    return {k.split("(")[0]: k.split("(")[1].split(",")[2] for k in module["params"].get("model_params") or {}}


def convertible(given, wanted, groups):
    """Whether ngen converts `given` units into `wanted`; units UDUNITS can't read (group None), or that the image
    doesn't describe, aren't judged."""
    have, want = groups.get(given), groups.get(wanted)
    return not (have and want and have != want)


def connection_problems(formulation, where=""):
    """Whether each input of each module in `formulation` gets a value ngen can use (design
    run-time-connection-check.md): ngen reads an input by its variables_names_map name (else its own), from the
    forcing or another module's output, and runs a misspelt input name as if it weren't there, passes values whose
    units it can't convert as they are, and takes one of two sources of a name by the name alone."""
    known = described()
    if known is None:
        note(f"{where}the connections aren't checked: there's no {MODELS}")
        return []
    parts = formulation["params"].get("modules") or [formulation]
    models = [KEYS.get(m["params"].get("model_type_name")) for m in parts]
    names = [m["params"].get("variables_names_map") or {} for m in parts]
    own = [sloth_outputs(part) if model == "sloth" else known["models"].get(model, {}).get("outputs", {})
           for part, model in zip(parts, models)]
    shown = [m["params"].get("model_type_name", m.get("name")) for m in parts]     # as the realization names it
    unknown = [shown[n] for n, model in enumerate(models) if model not in known["models"]]   # outputs unknown
    offers = {}                                               # a name -> [(module index, module, units)]
    for n in range(len(parts)):
        for output, units in own[n].items():
            offers.setdefault(names[n].get(output, output), []).append((n, shown[n], units))
    found = []
    for n, model in enumerate(models):
        what = shown[n]
        if model not in known["models"]:
            if names[n]:
                note(f"{where}{what}: a model this image doesn't describe, its connections aren't checked")
            continue
        inputs, outputs = known["models"][model]["inputs"], own[n]
        found += [f"{where}{what} has no input {put} (its inputs: {', '.join(inputs)})"
                  for put in names[n] if put not in inputs and put not in outputs]     # an output's: a rename
        for put, wanted in inputs.items():
            source = names[n].get(put, put)
            given = [o for o in offers.get(source, []) if o[0] != n]
            if source in known["forcing"]:
                given.append((None, "the forcing", known["forcing"][source]))
            if not given and unknown:
                note(f"{where}{what}.{put} reads {source}: not checked, {', '.join(unknown)} may give it")
            elif not given:
                found.append(f"{where}{what}.{put} reads {source}, which no module and no forcing variable gives")
            elif len(given) > 1:
                found.append(f"{where}{what}.{put} reads {source}, which {' and '.join(g[1] for g in given)} "
                             f"all give: ngen stops at start-up on a name two sources give")
            elif not convertible(given[0][2], wanted, known["units"]):
                found.append(f'{where}{what}.{put} reads {source} from {given[0][1]} in "{given[0][2]}", which '
                             f'doesn\'t convert into "{wanted}": ngen would pass the values as they are')
            elif given[0][0] is not None and given[0][0] > n:
                note(f"{where}{what}.{put} reads {given[0][1]}'s {source} from the time step before (it runs later)")
    main = formulation["params"].get("main_output_variable")
    units = next((own[n][main] for n in reversed(range(len(own))) if main in own[n]), None)   # by its own name;
    if units and not convertible(units, "m", known["units"]):                                # the last one ngen reads
        note(f'{where}the main output {main} is in "{units}", not a depth: ngen passes it as it is')
    return found


def formulation_problems(formulations, run_dir, ids, where=""):
    """What would stop `formulations` running; ids() gives the catchments they run in (read only if needed)."""
    found = [p for formulation in formulations for p in connection_problems(formulation, where)]
    for formulation in modules(formulations):
        params, name = formulation["params"], formulation["name"]
        what = f"{where}{name} {params.get('model_type_name', '')}".strip()
        library = params.get("library_file")
        if library and not library_found(library, run_dir):
            found.append(f"{what}: library_file {library} isn't in the run image or the run folder")
        pattern = params.get("init_config", "")    # shortcut: looked for in the run folder; an absolute path is
        # looked for in this image, right for /dev/null (SLoTH's), not for a run-image file: check it there if used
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


def folder_realization(run_dir):
    """The run folder's realization: config/realization.json, the only file HelloNGEN.sh can pick (it runs
    config/**/*realization*.json), so the one the run step's mount covers."""
    found = sorted(os.path.relpath(path, run_dir)
                   for path in glob.glob(os.path.join(run_dir, "config", "**", "*realization*.json"), recursive=True,
                                         include_hidden=True))       # find(1) sees dotfiles too
    if found != [REALIZATION]:
        fail(f"the run folder's config/ should hold one realization, {REALIZATION}, not "
             f"{', '.join(found) if found else 'none'}: the run step puts this one in its place")
    folder = read_json(os.path.join(run_dir, REALIZATION), REALIZATION)
    missing = [key for key in ("time", "output_root") if key not in folder]
    if not isinstance(folder.get("global"), dict) or "forcing" not in folder["global"]:
        missing.append("global.forcing")
    if missing:
        fail(f"{REALIZATION} has no {', '.join(missing)} to run the setup with")
    return folder


def prepare(setup_path, run_dir, out):
    folder = folder_realization(run_dir)
    config = read_json(setup_path, "the model setup")
    if not isinstance(config, dict) or not isinstance(config.get("global"), dict) \
            or not isinstance(config["global"].get("formulations"), list):
        fail("the model setup has no global.formulations to run")
    try:            # a file isn't schema-checked as a config is: say, don't crash; problems() reads it too (its
        # other input, models.json, comes from the probe, and a test keeps it equal to the image's)
        forcing = folder["global"]["forcing"]
        realization = {"global": {**config["global"], "forcing": forcing},
                       **{key: folder[key] for key in ("time", "output_root", "routing") if key in folder}}
        if config.get("catchments"):                                                  # ngen wants a forcing each
            realization["catchments"] = {c: {**o, "forcing": forcing} for c, o in config["catchments"].items()}
        found = problems(realization, run_dir)
    except (KeyError, TypeError, AttributeError, IndexError) as err:
        fail(f"the model setup isn't one ngen can read: {type(err).__name__} {err}")
    if found:
        fail("the realization can't run here:\n  " + "\n  ".join(found))
    with open(out, "w") as f:
        json.dump(realization, f, indent=2)
    print(f"ngen-realization-prepare: wrote the realization for {REALIZATION}", flush=True)
    return realization


if __name__ == "__main__":
    if len(sys.argv) != 4:
        fail("usage: prepare_realization.py <setup.json> <run folder> <out realization.json>")
    prepare(*sys.argv[1:])
