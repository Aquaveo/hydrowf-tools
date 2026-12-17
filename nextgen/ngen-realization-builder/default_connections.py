"""default_connections: NextGen's default connections, from the NGIAB preprocessor in the builder image, as rows of
the model chain's graph hint (docs/design/default-connections.md): {model, input, from, output}, each model's own map
(from forcing, or sloth for SLoTH's constants), then its overrides (from their provider), in upstream's order. A later
row for the same model and input wins when its source is in the chain before the model (the hint's `ordered` rule).

    python3 default_connections.py                 {"connections": [...]}, for hydrowf/ngen-default-connections
    python3 default_connections.py --chains FILE   also each chain of FILE ([{models, connections}]) as the builder
                                                   builds it: {"models", "connections", "maps": [{input: name}, ...]}
                                                   per module, for the drift test (tests/test_default_connections.py)
"""
import json
import sys

from data_processing.create_realization import ALL_SLOTH_MODEL_PARAMS, MODEL_REGISTRY


def rows():
    """Every default connection upstream wires, for the models it can build (a modular fragment), in its order."""
    found = []
    for model, spec in MODEL_REGISTRY.items():
        if spec.realization_fragment is None:          # listed upstream, not wired yet
            continue
        for put, name in spec.variables_names_map.items():
            source = "sloth" if name in ALL_SLOTH_MODEL_PARAMS else "forcing"
            found.append({"model": model, "input": put, "from": source, "output": name})
        for provider, overrides in spec.overrides:
            found += [{"model": model, "input": put, "from": provider, "output": name}
                      for put, name in overrides.items()]
    return found


def built(chains):
    """Each chain as build_realization's make_chain builds it: the variables_names_map of each module."""
    from build_realization import make_chain   # beside this script, in the image as in the repo
    out = []
    for chain in chains:
        realization, problems = make_chain(chain["models"], chain.get("connections") or [])
        if realization is None or problems:
            sys.exit(f"default_connections: {chain['models']} can't be built: {'; '.join(problems)}")
        formulation = realization["global"]["formulations"][0]
        modules = formulation["params"].get("modules") or [formulation]
        out.append({**chain, "maps": [m["params"].get("variables_names_map") or {} for m in modules]})
    return out


if __name__ == "__main__":
    result = {"connections": rows()}
    if sys.argv[1:2] == ["--chains"]:
        with open(sys.argv[2], encoding="utf-8") as f:
            result["chains"] = built(json.load(f))
    print(json.dumps(result, indent=1))
