# ngen-realization-builder

Builds a portable NextGen realization from a model chain: a config of schema `hydrowf/ngen-model-chain` (1.0.0, the
models in order; 1.1.0, plus connections; 1.2.0, plus groups of catchments that run their own chain), checked
against the model catalog `hydrowf/ngiab-models-catalog`. A group's catchments get its chain's formulation under the
realization's `catchments`; the top-level chain runs everywhere else.

- Image: the NGIAB preprocessor (`ghcr.io/aquaveo/ngiab-preprocess`, pinned by digest), whose
  `data_processing.create_realization` builds the realization, plus `build_realization.py`
- Arguments: `<chain.json> <catalog.json> <out realization.json>`
- Designs: hydrowf-core `docs/design/realization-builder.md`, and [module-connections.md](../../docs/design/module-connections.md)
  and [per-catchment-chains.md](../../docs/design/per-catchment-chains.md) here
- Every problem in a chain's connections or groups fails the run, all of them listed (with their group); a source
  that runs later in a chain is allowed and logged as a feedback, and so is a main output that isn't a depth
