"""ngen-realization-builder: a model chain (hydrowf/ngen-model-chain 1.0.0 or 1.4.0) in, a portable NextGen realization
(hydrowf/ngen-realization 2.0.0) out. The NGIAB preprocessor's own code (data_processing.create_realization) builds
each chain as 0.1.0 does; then each of its connections ({model, input, from, output}: `from` a model of the chain,
or forcing) replaces that input's entry in its module's variables_names_map (docs/design/module-connections.md,
plain-ngen-run.md). A chain's groups are catchments that run their own chain: each gets that chain's formulation
under `catchments`, and the top-level chain runs everywhere else (docs/design/per-catchment-chains.md). Whether the
names and units fit is ngen-realization-prepare's to check, against the models of the image that runs them; here, a
connection must name models of its chain, and a chain whose modules read SLoTH's constants must have SLoTH. Every
problem fails the step, all of them listed."""
import copy
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

from data_processing.create_realization import ALL_SLOTH_MODEL_PARAMS, create_modular_realization, validate_models
from data_processing.file_paths import FilePaths

FIELDS = ("model", "input", "from", "output")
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


def connect(realization, models, connections):
    """Apply the connections to the realization's modules (one per model, in the chain's order), then give SLoTH the
    constants the modules now read from it, as upstream does: the problems, the realization left as it was with any.
    With a problem that stops all the connections, it's the only one."""
    modules = realization["global"]["formulations"][0]["params"]["modules"]
    if len(set(models)) != len(models) or len(modules) != len(models):
        return ["connections need each model once in the chain, each with its own module"]
    problems, done, names = [], {}, {}
    for n, connection in enumerate(connections, 1):
        if not isinstance(connection, dict) or sorted(connection) != sorted(FIELDS) \
                or not all(isinstance(v, str) and v for v in connection.values()):
            problems.append(f"connection {n}: needs model, input, from and output, each a name, and nothing else")
            continue
        model, put, source, name = (connection[field] for field in FIELDS)
        if model not in models:
            problems.append(f"connection {n}: {model} isn't in the chain ({', '.join(models)})")
        elif source != "forcing" and (source not in models or source == model):
            problems.append(f"connection {n}: {source} isn't another model in the chain")
        elif source == "sloth" and name not in ALL_SLOTH_MODEL_PARAMS:     # SLoTH gets only upstream's constants
            problems.append(f'connection {n}: sloth can\'t output "{name}" here (it outputs: '
                            f'{", ".join(ALL_SLOTH_MODEL_PARAMS)})')
        elif (model, put) in done:
            problems.append(f"connection {n}: {model}'s {put} is already connected by connection {done[model, put]}")
        else:
            done[model, put] = n
            renamed = {} if source == "forcing" else \
                modules[models.index(source)]["params"].get("variables_names_map") or {}
            # shortcut: follows any variables_names_map entry, so naming one of the source's inputs reads what that
            # input reads; telling inputs from outputs needs the models' description, which only prepare has
            names.setdefault(model, {})[put] = renamed.get(name, name)      # the name its module offers it under
    if problems:
        return problems
    for model, these in names.items():
        params = modules[models.index(model)]["params"]
        params["variables_names_map"] = {**(params.get("variables_names_map") or {}), **these}
    if "sloth" in models:
        constants = {v + ALL_SLOTH_MODEL_PARAMS[v]: 0.0 for m in modules
                     for v in (m["params"].get("variables_names_map") or {}).values() if v in ALL_SLOTH_MODEL_PARAMS}
        modules[models.index("sloth")]["params"]["model_params"] = (
            constants or {"sloth_dummy_param(1,double,1,node)": 0.0})   # upstream's: SLoTH needs one
    return []


def sloth_problem(realization, models):
    """Why the chain can't run for SLoTH, or None: upstream's wiring reads some inputs from SLoTH's constants, and
    ngen stops at start-up when nothing gives one ("cannot find available data provider"). Upstream keeps SLoTH where
    the chain lists it, so a model before it would read what no earlier module gives; and the chain's graph draws a
    default only from a model before its reader (docs/design/default-connections.md)."""
    if "sloth" in models:
        modules = realization["global"]["formulations"][0]["params"]["modules"]
        reads = [(module["params"].get("variables_names_map") or {}).values() for module in modules]
        early = [model for model, names in zip(models, reads[:models.index("sloth")])
                 if any(v in ALL_SLOTH_MODEL_PARAMS for v in names)]
        return f"sloth comes after {', '.join(early)}, which read{'s' if len(early) == 1 else ''} its constants: " \
               f"put sloth first" if early else None
    read = [v for f in realization["global"]["formulations"] for m in f["params"].get("modules") or [f]
            for v in (m["params"].get("variables_names_map") or {}).values() if v in ALL_SLOTH_MODEL_PARAMS]
    if read:
        return f"its models read {', '.join(dict.fromkeys(read))} from SLoTH: add sloth to the chain"
    return None


def make_chain(models, connections):
    """One chain's (realization, problems); the realization is None when it can't be built."""
    realization = build(models)
    if isinstance(realization, str):
        return None, [realization]
    problems = connect(realization, models, connections) if connections else []
    problem = None if problems else sloth_problem(realization, models)
    return realization, problems + ([problem] if problem else [])


def make(chain):
    """The realization for a chain and its groups; fails listing every problem."""
    groups = chain.get("groups") or []
    realization, problems = make_chain(chain["models"], chain.get("connections") or [])
    if not groups:
        if realization is None or problems and not problems[0].startswith("connection "):  # one that stops all
            fail(problems[0])
        if problems:
            fail("the connections can't be used:\n  " + "\n  ".join(problems))
        return realization
    problems = [f"chain: {p}" for p in problems]
    made, owner, catchments = {}, {}, {}
    for g, group in enumerate(groups, 1):
        key = json.dumps([group["models"], group.get("connections") or []])
        if key not in made:                      # each distinct chain is built once
            made[key] = make_chain(group["models"], group.get("connections") or [])
        built, found = made[key]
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
    return realization


if __name__ == "__main__":
    chain, out = sys.argv[1:3]
    chain = json.loads(Path(chain).read_text())
    Path(out).write_text(json.dumps(make(chain), indent=2))
    print("ngen-realization-builder: built " + " -> ".join(chain["models"])
          + "".join(f"; group {g} ({len(group['catchments'])} catchment{'s' * (len(group['catchments']) > 1)}): "
                    + " -> ".join(group["models"])
                    for g, group in enumerate(chain.get("groups") or [], 1)), flush=True)
