# ngen-realization-builder

Builds a portable NextGen realization from a model chain: a config of schema `hydrowf/ngen-model-chain` (1.0.0, the
models in order; 1.3.0, plus connections and groups of catchments that run their own chain). A group's catchments get
its chain's formulation under the realization's `catchments`; the top-level chain runs everywhere else. Whether the
connections' names and units fit the models is checked by ngiab-run, against its own image's models
([run-time-connection-check.md](../../docs/design/run-time-connection-check.md)).

- Image: the NGIAB preprocessor (`ghcr.io/aquaveo/ngiab-preprocess`, pinned by digest), whose
  `data_processing.create_realization` builds the realization, plus `build_realization.py`
- Arguments: `<chain.json> <out realization.json>`
- Designs: hydrowf-core `docs/design/realization-builder.md`, and [module-connections.md](../../docs/design/module-connections.md)
  and [per-catchment-chains.md](../../docs/design/per-catchment-chains.md) here
- Every problem in a chain's connections or groups fails the run, all of them listed (with their group): a line that
  isn't a connection, a model not in its chain, an input connected twice, a catchment in two groups, and a chain whose
  models read SLoTH's constants without SLoTH (ngen would stop at start-up)
