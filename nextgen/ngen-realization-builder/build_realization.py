"""ngen-realization-builder: a model chain (hydrowf/ngen-model-chain 1.0.0, 1.1.0 or 1.2.0) in, a portable NextGen
realization (hydrowf/ngen-realization 2.0.0) out. The NGIAB preprocessor's own code (data_processing.create_realization)
builds each chain as 0.1.0 does; then each of its connections ("<model>.<input> <- <source>.<name>") replaces that
input's entry in its module's variables_names_map, checked against the model catalog (hydrowf/ngiab-models-catalog)
first, since ngen runs a misspelt input as if it weren't there and passes values whose units it can't convert as they
are (docs/design/module-connections.md). A 1.2.0 chain's groups are catchments that run their own chain: each gets
that chain's formulation under `catchments`, and the top-level chain runs everywhere else
(docs/design/per-catchment-chains.md). Every problem fails the step, all of them listed; a source that runs later in a
chain is allowed and logged, as ngen hands it the value of the time step before."""
import copy
import json
import re
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from data_processing.create_realization import ALL_SLOTH_MODEL_PARAMS, create_modular_realization, validate_models
from data_processing.file_paths import FilePaths

LINE = re.compile(r"([a-z0-9_-]+)\.([A-Za-z0-9_~]+) <- ([a-z0-9_-]+)\.([A-Za-z0-9_~]+)")
MAX_CATCHMENTS = 500        # hydrowf/ngen-realization 2.0.0's limit on catchments with their own formulations


def fail(message):
    sys.exit(f"ngen-realization-builder: {message}")


def build(models):
    """The realization upstream builds for the models, without its per-run keys, or why it can't (a str)."""
    try:
        warnings = validate_models(models, routing=True)
    except ValueError as err:                  # no models, or one upstream doesn't know
        return str(err)
    if warnings:
        return "the chain can't run: " + "; ".join(warnings)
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
    """Apply the connections to the realization's modules (one per model, in the chain's order), then give SLoTH the
    constants the modules now read from it, as upstream does: (notes, problems). With a problem that stops all the
    connections, it's the only one; with any problem the realization is left as it was."""
    modules = realization["global"]["formulations"][0]["params"]["modules"]
    if len(set(models)) != len(models) or len(modules) != len(models):
        return [], ["connections need each model once in the chain, each with its own module"]
    missing = [m for m in models if m not in catalog["models"]]
    if missing:
        return [], [f"the model catalog doesn't know {', '.join(missing)}"]
    offers = {m: {o: (module["params"].get("variables_names_map") or {}).get(o, o)
                  for o in catalog["models"][m]["outputs"]} for m, module in zip(models, modules)}
    problems, done, notes, names = [], {}, [], {}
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
        names.setdefault(model, {})[put] = name
        notes += [note] if note else []
    if problems:
        return [], problems
    for model, these in names.items():
        params = modules[models.index(model)]["params"]
        params["variables_names_map"] = {**(params.get("variables_names_map") or {}), **these}
    if "sloth" in models:
        constants = {v + ALL_SLOTH_MODEL_PARAMS[v]: 0.0 for m in modules
                     for v in (m["params"].get("variables_names_map") or {}).values() if v in ALL_SLOTH_MODEL_PARAMS}
        modules[models.index("sloth")]["params"]["model_params"] = (
            constants or {"sloth_dummy_param(1,double,1,node)": 0.0})   # upstream's: SLoTH needs one
    return notes, []


def main_output_note(realization, models, catalog):
    """A note when the chain's main output isn't a depth (ngen asks each catchment for it in m, and passes a value it
    can't convert as it is, with a warning), else None, also when the catalog doesn't give its units."""
    main = realization["global"]["formulations"][0]["params"].get("main_output_variable")
    for model in reversed(models):               # the last model that outputs it is the one ngen reads
        units = catalog["models"].get(model, {}).get("outputs", {}).get(main)
        if units is not None:
            group, depth = catalog["units"].get(units), catalog["units"].get("m")
            if group and depth and group != depth:
                return f'the main output {model}.{main} is in "{units}", not a depth: ngen passes it as it is'
            return None
    return None


def make_chain(models, connections, catalog):
    """One chain's (realization, notes, problems); the realization is None when it can't be built."""
    realization = build(models)
    if isinstance(realization, str):
        return None, [], [realization]
    notes, problems = connect(realization, models, connections, catalog) if connections else ([], [])
    note = main_output_note(realization, models, catalog)
    return realization, notes + ([note] if note else []), problems


def make(chain, catalog):
    """The realization for a chain and its groups, and the notes to log; fails listing every problem."""
    groups = chain.get("groups") or []
    realization, notes, problems = make_chain(chain["models"], chain.get("connections") or [], catalog)
    if not groups:                               # 0.3.0's messages
        if realization is None or problems and not problems[0].startswith("line "):    # one that stops them all
            fail(problems[0])
        if problems:
            fail("the connections can't be used:\n  " + "\n  ".join(problems))
        return realization, notes
    problems, notes = [f"chain: {p}" for p in problems], [f"chain: {n}" for n in notes]
    made, owner, catchments = {}, {}, {}
    for g, group in enumerate(groups, 1):
        key = json.dumps([group["models"], group.get("connections") or []])
        if key not in made:                      # each distinct chain is built once
            made[key] = make_chain(group["models"], group.get("connections") or [], catalog)
            notes += [f"group {g}: {n}" for n in made[key][1]]
        built, _, found = made[key]
        problems += [f"group {g}: {p}" for p in found]
        for cat in group["catchments"]:
            if cat in owner:
                where = "named twice" if owner[cat] == g else f"already in group {owner[cat]}"
                problems.append(f"group {g}: {cat} is {where}")
                continue
            owner[cat] = g
            if built is not None and not found:
                catchments[cat] = {"formulations": copy.deepcopy(built["global"]["formulations"])}
    if len(owner) > MAX_CATCHMENTS:
        problems.append(f"the groups name {len(owner)} catchments; a realization may give at most {MAX_CATCHMENTS} "
                        "their own formulations")
    if problems:
        fail("the chain can't be used:\n  " + "\n  ".join(problems))
    realization["catchments"] = catchments
    return realization, notes


if __name__ == "__main__":
    chain, catalog, out = sys.argv[1:4]
    chain = json.loads(Path(chain).read_text())
    realization, notes = make(chain, json.loads(Path(catalog).read_text()))
    Path(out).write_text(json.dumps(realization, indent=2))
    print("ngen-realization-builder: built " + " -> ".join(chain["models"])
          + "".join(f"; group {g} ({len(group['catchments'])} catchment{'s' * (len(group['catchments']) > 1)}): "
                    + " -> ".join(group["models"])
                    for g, group in enumerate(chain.get("groups") or [], 1)), flush=True)
    for note in notes:
        print(f"ngen-realization-builder: {note}", flush=True)
