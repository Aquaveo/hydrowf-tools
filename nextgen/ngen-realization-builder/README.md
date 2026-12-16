# ngen-realization-builder

Builds a portable NextGen realization from a model chain: a config of schema `hydrowf/ngen-model-chain` (1.0.0, the
models in order, or 1.1.0, plus connections), checked against the model catalog `hydrowf/ngiab-models-catalog`.

- Image: the NGIAB preprocessor (`ghcr.io/aquaveo/ngiab-preprocess`, pinned by digest), whose
  `data_processing.create_realization` builds the realization, plus `build_realization.py`
- Arguments: `<chain.json> <catalog.json> <out realization.json>`
- Designs: hydrowf-core `docs/design/realization-builder.md`, and [module-connections.md](../../docs/design/module-connections.md) here
- Every problem in a chain's connections fails the run, all of them listed; a source that runs later in the chain
  is allowed and logged as a feedback
