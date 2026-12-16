"""ngen-realization-builder: a model chain (hydrowf/ngen-model-chain 1.0.0 or 1.1.0) in, a portable NextGen
realization out. The NGIAB preprocessor's own code (data_processing.create_realization) builds it as 0.1.0 does; then
each of the chain's connections ("<model>.<input> <- <source>.<name>") replaces that input's entry in its module's
variables_names_map, checked against the model catalog (hydrowf/ngen-model-catalog) first, since ngen runs a
misspelt input as if it weren't there and passes values whose units it can't convert as they are (hydrowf-core
design module-connections.md). Every problem fails the step, all of them listed; a source that runs later in the
chain is allowed and logged, as ngen hands it the value of the time step before."""
import json
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from data_processing.create_realization import ALL_SLOTH_MODEL_PARAMS, create_modular_realization, validate_models
from data_processing.file_paths import FilePaths

LINE = re.compile(r"([a-z0-9_-]+)\.([A-Za-z0-9_~]+) <- ([a-z0-9_-]+)\.([A-Za-z0-9_~]+)")


def fail(message):
    sys.exit(f"ngen-realization-builder: {message}")


def build(models):
    try:
        warnings = validate_models(models, routing=True)
    except ValueError as err:                  # no models, or one upstream doesn't know
        fail(str(err))
    if warnings:
        fail("the chain can't run: " + "; ".join(warnings))
    with tempfile.TemporaryDirectory() as tmp:
        folder = str(Path(tmp) / "chain")      # absolute: a bare name lands inside upstream's install
        config = FilePaths(folder).config_dir
        config.mkdir(parents=True)              # upstream writes into it without making it
        create_modular_realization(folder, datetime(2000, 1, 1), datetime(2000, 1, 2), models, routing=True,
                                   gage_id=None)     # no gage: calibrated parameters are calibration's business
        realization = json.loads((config / "realization.json").read_text())
    for key in ("time", "output_root", "routing"):
        realization.pop(key, None)
    realization["global"].pop("forcing", None)
    return realization


def units_problem(wanted, given, groups):
    """Why a value in `given` units can't feed an input that wants `wanted` units, or None when ngen can pass it:
    groups maps each unit string the catalog knows to its group (units in one group convert into each other), or to
    None when UDUNITS can't read it; a unit string missing from groups is one the catalog gives no units for."""
    want, have = groups.get(wanted), groups.get(given)
    if want and have and want != have:
        return f'units "{given}" don\'t convert into "{wanted}": ngen would pass the values as they are'
    return None


def check(line, models, catalog, offers):
    """A connection's (model, input, the name to read, note), or the problem with it (a str). `offers`: each chain
    model's outputs -> the name its module offers each under (its variables_names_map may rename one)."""
    match = LINE.fullmatch(line)
    if not match:
        return "isn't <model>.<input> <- <source>.<name>"
    model, put, source, name = match.groups()
    if model not in models:
        return f"{model} isn't in the chain ({', '.join(models)})"
    inputs = catalog["models"][model]["inputs"]
    if put not in inputs:
        return f'{model} has no input "{put}" (its inputs: {", ".join(inputs)})'
    note = None
    if source == "forcing":
        if name not in catalog["forcing"]:
            return f'"{name}" isn\'t a forcing variable ({", ".join(catalog["forcing"])})'
        given, read, others = catalog["forcing"][name], name, models
    else:
        if source not in models or source == model:
            return f"{source} isn't another model in the chain"
        outputs = catalog["models"][source]["outputs"]
        if name not in outputs:
            return f'{source} has no output "{name}" (its outputs: {", ".join(outputs)})'
        if source == "sloth" and name not in ALL_SLOTH_MODEL_PARAMS:     # SLoTH gets only upstream's constants
            return f'sloth can\'t output "{name}" here (it outputs: {", ".join(ALL_SLOTH_MODEL_PARAMS)})'
        given, read, others = outputs[name], offers[source][name], [m for m in models if m != source]
        if models.index(source) > models.index(model):
            note = f"{model}.{put} reads {source}.{name} from the time step before (feedback)"
    twins = [m for m in others if read in offers[m].values()]
    if twins:                                    # ngen finds a source by its name alone
        return f'{", ".join(twins)} also offer "{read}": ngen can\'t tell them apart'
    problem = units_problem(inputs[put], given, catalog["units"])
    return problem or (model, put, read, note)


def connect(realization, models, connections, catalog):
    """Apply the connections to the realization's modules (one per model, in the chain's order), or fail listing
    every problem; then give SLoTH the constants the modules now read from it, as upstream does."""
    modules = realization["global"]["formulations"][0]["params"]["modules"]
    if len(set(models)) != len(models) or len(modules) != len(models):
        fail("connections need each model once in the chain, each with its own module")
    missing = [m for m in models if m not in catalog["models"]]
    if missing:
        fail(f"the model catalog doesn't know {', '.join(missing)}")
    offers = {m: {o: (module["params"].get("variables_names_map") or {}).get(o, o)
                  for o in catalog["models"][m]["outputs"]} for m, module in zip(models, modules)}
    problems, done, notes = [], {}, []
    for n, line in enumerate(connections, 1):
        found = check(line, models, catalog, offers)
        if isinstance(found, str):
            problems.append(f"line {n}: {found}")
            continue
        model, put, name, note = found
        if (model, put) in done:
            problems.append(f"line {n}: {model}.{put} is already connected on line {done[model, put]}")
            continue
        done[model, put] = n
        params = modules[models.index(model)]["params"]
        params["variables_names_map"] = {**(params.get("variables_names_map") or {}), put: name}
        notes += [note] if note else []
    if problems:
        fail("the connections can't be used:\n  " + "\n  ".join(problems))
    if "sloth" in models:
        constants = {v + ALL_SLOTH_MODEL_PARAMS[v]: 0.0 for m in modules
                     for v in (m["params"].get("variables_names_map") or {}).values() if v in ALL_SLOTH_MODEL_PARAMS}
        modules[models.index("sloth")]["params"]["model_params"] = (
            constants or {"sloth_dummy_param(1,double,1,node)": 0.0})   # upstream's: SLoTH needs one
    return notes


if __name__ == "__main__":
    chain, catalog, out = sys.argv[1:4]
    chain = json.loads(Path(chain).read_text())
    models = chain["models"]
    realization = build(models)
    notes = connect(realization, models, chain["connections"], json.loads(Path(catalog).read_text())) \
        if chain.get("connections") else []
    Path(out).write_text(json.dumps(realization, indent=2))
    print(f"ngen-realization-builder: built {' -> '.join(models)}", flush=True)
    for note in notes:
        print(f"ngen-realization-builder: {note}", flush=True)
