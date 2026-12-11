#!/usr/bin/env bash
# ngiab-to-cng's web-map previews, in a container, on ngiab-run's test folder: each gridded COG has a preview in
# EPSG:3857, 4-band uint8 RGBA, viridis from the COG's minimum (#440154) to its maximum (#fde725), a missing
# cell clear, listed in the manifest with role "overview"; the COG itself keeps its native grid and values.
# The manifest's properties name the run's chain of models (the test folder's: SLOTH NoahOWP CFE), and a
# realization's per-catchment formulations add their models and are counted.
#
#   nextgen/ngiab-to-cng/tests/previews.sh      (from the repository root; needs Docker)
#
# Image: hydrowf/ngiab-to-cng:0.7.0 (built from this folder), or TO_CNG.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../../.." && pwd)
TEST_RUN=$ROOT/nextgen/ngiab-run/tests/ngen-run
TO_CNG=${TO_CNG:-hydrowf/ngiab-to-cng:0.7.0}
ME="$(id -u):$(id -g)"

W=$(mktemp -d)
trap 'rm -rf "$W"' EXIT
docker run --rm --network none --user "$ME" -v "$TEST_RUN:/in/ngen-run:ro" -v "$W:/out" "$TO_CNG" \
  /in/ngen-run --output /out/cng --run-id test --configuration-name ngiab_test >/dev/null

docker run --rm --network none --user "$ME" -v "$W:/w:ro" --entrypoint python "$TO_CNG" -I -c '
import json
import numpy as np
import rasterio

m = json.load(open("/w/cng/manifest.json"))
assert m["manifest_version"] == "0.6", m["manifest_version"]
assert m["properties"] == {"ngen:formulation": "bmi_multi", "ngen:models": ["SLOTH", "NoahOWP", "CFE"], "ngen:overrides": 0}, m.get("properties")
# the period is what was simulated (the forcing, copied as is, may span more)
sim = [o["value_time"] for o in m["outputs"] if o.get("value_time") and not o["path"].startswith("timeseries/forcings")]
assert m["start_datetime"][:19] == min(s[0] for s in sim).replace(" ", "T"), (m["start_datetime"], sim)
cogs = [o for o in m["outputs"] if o["path"].startswith("gridded/cog/")]
previews = {o["path"]: o for o in m["outputs"] if o.get("role") == "overview"}
assert cogs and len(previews) == len(cogs), (len(cogs), sorted(previews))
for cog in cogs:
    path = cog["path"].replace("gridded/cog/", "gridded/preview/")
    preview = previews[path]
    assert preview["format"] == "cog" and preview["colormap"] == "viridis" and "role" not in cog, preview
    with rasterio.open("/w/cng/" + cog["path"]) as src:
        assert src.count == 1 and src.crs.to_epsg() != 3857 and src.dtypes[0] == "float32"
    with rasterio.open("/w/cng/" + path) as src:
        assert src.crs.to_epsg() == 3857 and src.count == 4 and set(src.dtypes) == {"uint8"}, (src.crs, src.dtypes)
        assert src.compression.name.lower() == "deflate", src.compression
        rgba = src.read()
    seen = rgba[3] == 255
    assert seen.any() and set(np.unique(rgba[3])) <= {0, 255}, np.unique(rgba[3])
    assert not rgba[:3, ~seen].any(), "a clear cell has a colour"
    colours = {tuple(int(c) for c in rgba[:3, y, x]) for y, x in zip(*np.nonzero(seen))}
    lo, hi = preview["range"]
    if hi > lo:                                    # a flat field is all one middle colour
        assert (0x44, 0x01, 0x54) in colours and (0xfd, 0xe7, 0x25) in colours, (path, sorted(colours)[:3])
print(f"previews: {len(previews)} COGs, each with an EPSG:3857 viridis RGBA overview")
'

# A realization with per-catchment formulations: ngen:models adds their models (once each), ngen:overrides counts them
docker run --rm --network none --user "$ME" -v "$TEST_RUN:/in/ngen-run:ro" -v "$W:/w" --entrypoint python "$TO_CNG" -I -c '
import json, pathlib, sys
sys.path.insert(0, "/app")
from ngiab_to_cng import model_chain
doc = json.load(open("/in/ngen-run/config/realization.json"))
lstm = {"name": "bmi_multi", "params": {"model_type_name": "bmi_multi", "main_output_variable": "q", "modules": [
    {"name": "bmi_python", "params": {"model_type_name": "bmi_lstm", "main_output_variable": "q"}}]}}
cfe = doc["global"]["formulations"][0]["params"]["modules"][2]                      # a model the global one has
doc["catchments"] = {"cat-2655": {"formulations": [lstm]}, "cat-2657": {"formulations": [cfe]}}
path = pathlib.Path("/w/overrides.json")
path.write_text(json.dumps(doc))
chain = model_chain(path)
assert chain == {"ngen:formulation": "bmi_multi", "ngen:models": ["SLOTH", "NoahOWP", "CFE", "bmi_lstm"],
                 "ngen:overrides": 2}, chain
print("model chain: the overrides add bmi_lstm once, and are counted")
'
