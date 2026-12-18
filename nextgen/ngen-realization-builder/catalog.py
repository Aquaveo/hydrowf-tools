"""The catalog of a run image's models (hydrowf/ngen-model-catalog 1.0.0; hydrowf-core design graph-hint.md §2.1):
models.json, as probe.py wrote it, keyed by the model_type_name a realization names each model with (prepare's own
KEYS), each with its short name as label; the forcing as a source. Clients draw a realization's connections from it.

    python3 catalog.py models.json > catalog.json"""
import json
import runpy
import sys
from pathlib import Path

KEYS = runpy.run_path(str(Path(__file__).with_name("prepare_realization.py")))["KEYS"]   # model_type_name -> name


def catalog(models):
    """The catalog value of models.json's content."""
    nodes = {kind: {"label": name, "inputs": models["models"][name]["inputs"],
                    "outputs": models["models"][name]["outputs"]}
             for kind, name in KEYS.items() if name in models["models"]}
    return {"nodes": nodes, "sources": {"forcing": models["forcing"]}}


if __name__ == "__main__":
    print(json.dumps(catalog(json.loads(Path(sys.argv[1]).read_text())), indent=2))
