# ngiab-models-catalog

Writes the model catalog of an NGIAB ngen image: each model chain model's BMI inputs and outputs with their units,
the forcing variables, and which units ngen can convert between. Its output is published in the registry as the
config `hydrowf/ngiab-models-catalog`, which the realization builder checks a chain's connections against.

- Image: the same ngen image `ngiab-run` builds on (pinned by digest), plus `probe.py`, so the catalog describes the
  model libraries the runs use
- Not a pipeline step. A maintainer runs it when that image changes, then publishes the output as a new version of
  the config and points the pipelines at it:

  ```sh
  docker run --rm --network none -v <run folder>:/src:ro ghcr.io/aquaveo/ngiab-models-catalog:<version> \
      <the ngen image, as the catalog should name it> > catalog.json
  ```

  `<run folder>` is one `ngiab-models` prepared, so each model has a config to start from.
- C and Fortran models are asked through ctypes, Python ones through their class, each in its own process (the
  Fortran libraries share symbol names). casam and sloth have C++ BMIs, so their entries are written in `probe.py`
  from their source.
