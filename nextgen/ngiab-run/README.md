# ngiab-run

Runs NextGen (ngen + t-route) on an NGIAB run folder from ngiab-preprocess and returns
the folder with `outputs/ngen` and `outputs/troute` filled in.

- Image: `awiciroh/ciroh-ngen-image` v2.1.0, pinned by digest
  (https://github.com/CIROH-UA/NGIAB-CloudInfra), run as it is: no `baseCommand`, the arguments go to its
  ENTRYPOINT, `/ngen/HelloNGEN.sh`, in auto mode: `<run dir> auto <cores> local`
- From 3.0.0 ([plain-ngen-run.md](../../docs/design/plain-ngen-run.md)), an optional `realization` file input at
  `ngen-run/config/realization.json`, inside the run folder's path: the realization ngen-realization-prepare wrote
  for this folder, mounted over the folder's own, which HelloNGEN.sh then runs. Without it, the folder's own runs.
  The checks 2.7.0 and 2.8.0 made in a wrapper of ours (their image, `ghcr.io/aquaveo/ngiab-run`, is no longer
  built) are ngen-realization-prepare's, in [../ngen-realization-builder](../ngen-realization-builder)
- `coresMin` is the number of MPI processes
- The run folder is staged as a writable copy because ngen writes into it

TODO: measure RAM on a real run.
