# ngiab-run

Runs NextGen (ngen + t-route) on an NGIAB run folder from ngiab-preprocess and returns
the folder with `outputs/ngen` and `outputs/troute` filled in.

- Image: `awiciroh/ciroh-ngen-image` v2.1.0, pinned by digest
  (https://github.com/CIROH-UA/NGIAB-CloudInfra)
- From registry entry 2.7.0 on, the tool is this folder's image: NGIAB's ngen image plus `ngiab_run.py`. With
  `--realization <file>` it writes the run's realization from that file (schema `hydrowf/ngen-realization` 1.0.0 or
  2.0.0) and checks it, then runs `HelloNGEN.sh` with the remaining arguments; without it, it runs `HelloNGEN.sh` as
  before
- From 2.8.0, the checks include each module connection, against `/opt/hydrowf/models.json`: what the image's own
  models take and give, written at build time by `probe.py` on `probe-run/` (one catchment's config for each model,
  and a forcing file cut to one catchment and one time step). A misspelt input, a source nothing gives, a name two
  sources give, or units ngen can't convert stop the step before ngen starts
  ([run-time-connection-check.md](../../docs/design/run-time-connection-check.md))
- No `baseCommand`: the arguments go to the image's ENTRYPOINT, `/ngen/HelloNGEN.sh`,
  in auto mode: `<run dir> auto <cores> local`
- `coresMin` is the number of MPI processes
- The run folder is staged as a writable copy because ngen writes into it

TODO: measure RAM on a real run.
