# ngiab-run

Runs NextGen (ngen + t-route) on an NGIAB run folder from ngiab-preprocess and returns
the folder with `outputs/ngen` and `outputs/troute` filled in.

- Image: `awiciroh/ciroh-ngen-image` v2.1.0, pinned by digest
  (https://github.com/CIROH-UA/NGIAB-CloudInfra)
- No `baseCommand`: the arguments go to the image's ENTRYPOINT, `/ngen/HelloNGEN.sh`,
  in auto mode: `<run dir> auto <cores> local`
- `coresMin` is the number of MPI processes
- The run folder is staged as a writable copy because ngen writes into it

TODO: measure RAM on a real run.

## Model catalog

`catalog/probe.py` writes the registry config `hydrowf/ngiab-models-catalog`: what each model in this image
accepts and produces, with units, plus the forcing names and which units convert. The realization builder checks a
model chain's connections against it (hydrowf-core `docs/design/module-connections.md`).

It isn't a pipeline step. A maintainer runs it when this tool's image changes, then publishes the output as a new
version of the config and points the pipelines at it. How to run it is at the top of the script.
