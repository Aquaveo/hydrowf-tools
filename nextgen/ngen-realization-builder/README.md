# ngen-realization-builder

One image, two tools ([plain-ngen-run.md](../../docs/design/plain-ngen-run.md)):

- **ngen-realization-builder** (`build_realization.py <chain.json> <out setup.json>`): a model chain (schema
  `hydrowf/ngen-model-chain` 1.0.0, the models in order; 1.4.0, plus connections as `model`, `input`, `from`,
  `output`, and groups of catchments that run their own chain) in, a model setup (an ngen realization without its
  per-run keys) out. The NGIAB preprocessor's `data_processing.create_realization` builds each chain; a group's
  catchments get its chain's formulation under `catchments`. Fails, listing every problem, on a connection that names
  a model not in its chain, an input connected twice, a catchment in two groups, and models that read SLoTH's
  constants without SLoTH.
- **ngen-realization-prepare** (`prepare_realization.py <setup.json> <run folder> <out realization.json>`): the setup
  merged with the run folder's `time`, `global.forcing`, `output_root` and `routing` (from its
  `config/realization.json`, which must be its only `*realization*.json`: ngiab-run 3.0.0 mounts the result over it).
  Fails, listing every problem and writing nothing, on catchments not in the folder's hydrofabric, a relative
  `library_file` the folder lacks, a missing `init_config`, and a `main_output_variable` none of its modules gives.
  How the models connect (inputs, sources, units) and libraries in the run image aren't checked here: ngen checks
  them as it starts, except units it can't convert, which it only warns about in the run's log.

- Image: the NGIAB preprocessor (`ghcr.io/aquaveo/ngiab-preprocess`, pinned by digest) plus the two scripts
- Designs: hydrowf-core `docs/design/realization-builder.md`, and [module-connections.md](../../docs/design/module-connections.md),
  [per-catchment-chains.md](../../docs/design/per-catchment-chains.md) and
  [plain-ngen-run.md](../../docs/design/plain-ngen-run.md) here
