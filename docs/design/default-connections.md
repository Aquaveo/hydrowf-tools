# A model chain's graph: the hint and NextGen's default connections

Status: approved 2026-12-17.

## 1. Summary

The studio draws a config's wiring when its schema carries `x-hydrowf-graph` (hydrowf-core
`docs/design/graph-hint.md`; hydrowf-studio `docs/design/graph-tab.md`). For a NextGen model chain that needs two
things from the NextGen side:

- **The hint**, in a new `hydrowf/ngen-model-chain` 1.5.0: the models are the nodes, `connections` the edges.
- **The default connections.** A chain only lists the connections it changes: `hydrowf/sloth-nom-cfe-chain` is
  `{"models": ["sloth", "nom", "cfe"]}`, yet CFE reads NoahOWP's `QINSUR` and `EVAPOTRANS` and SLoTH's ice
  fractions. CIROH's preprocessor (`data_processing.create_realization`, in the builder image) chooses those. They
  are exported from it as a config, `hydrowf/ngen-default-connections`, and a test checks them against what the
  builder writes.

## 2. Where the defaults come from

The preprocessor keeps one `ModelSpec` per model in `MODEL_REGISTRY`:

- `variables_names_map`: its inputs' sources "assuming NO coupling": a forcing field (`APCP_surface`) or a SLoTH
  constant (`sloth_pet`, `sloth_ice_fraction_schaake`, …, listed in `ALL_SLOTH_MODEL_PARAMS`);
- `overrides`: `(provider, {input: output})` pairs, "applied when the provider precedes this model in the run
  order", later pairs winning (CFE: `nom` gives `QINSUR` and `EVAPOTRANS`; `snow17` gives `raim`).

`create_modular_realization` starts each model from its map and applies the overrides whose provider ran earlier.
Defaults depend on each model and the models before it, not on whole chains, so one table covers every chain; it
is the hint's rule (graph-hint.md §3) with `ordered: true` and `sources: [forcing]`.

## 3. The export

`nextgen/ngen-realization-builder/default_connections.py`, run in the builder image, prints
`{"connections": [{model, input, from, output}, …]}` (`--entry` prints it as the YAML entry):

- for each model in `MODEL_REGISTRY` with a modular fragment, in registry order:
  - its map's entries: `from` is `sloth` for a name in `ALL_SLOTH_MODEL_PARAMS`, else `forcing`;
  - then each override pair's entries, `from` the provider.

## 4. The entries (nextgen/entries.yaml)

- **Schema** `hydrowf/ngen-model-chain` 1.5.0: 1.4.0, plus `title: Connections` on `connections` and
  ```yaml
  x-hydrowf-graph:
    nodes: /models
    edges: /connections
    from: from
    from_port: output
    to: model
    to_port: input
    sources: [forcing]
    ordered: true
    groups: /groups
    group_label: catchments
    defaults: hydrowf/ngen-default-connections
  ```
- **Schema** `hydrowf/ngen-connections` 1.0.0: `{connections: [...]}`, rows as in the chain's
  `$defs/connections` with `from` any model or `forcing` (a config can't share its schema's id).
- **Config** `hydrowf/ngen-default-connections`, its version the builder tool's (0.6.0 to start): the export's
  output. A new builder image means a new version.
- **Re-pinned on dev:** the builder tool and every pipeline whose chain input lists 1.4.0 get a version that also
  lists 1.5.0; the example chains get a version following 1.5.0. Their content doesn't change.

## 5. Edge cases

| Case | What happens |
|---|---|
| A chain listing SLoTH after a model that reads it | Upstream keeps SLoTH where the chain lists it and still wires the model to its constants, which no earlier module gives; `ordered` would drop those defaults. The builder (new version) refuses such a chain, saying to put SLoTH first, so the order drawn is the order run |
| Models upstream wires that no chain names (`dhbv2_daily`, `summa`) | Exported, never drawn: no chain can list them |
| Models upstream lists but hasn't wired (`pet`, `sft`, `smp`, commented out) | Not exported: no fragment |
| An override whose provider comes after the model | Not applied, as upstream |
| The builder image upgraded and the export not re-run | The drift test (§6) fails in the new image |
| Calibrated gage parameters (`_handle_calibrated_params`) | Parameters, not connections: out of scope |

## 6. The drift test

In the builder image, with the other builder tests: for every `ngen-model-chain` config in `entries.yaml` and its
groups, apply the exported defaults and the chain's connections by the hint's rule, and compare with the
`variables_names_map` of each module the builder writes. Any difference fails, naming the model and input. The
chains and expected maps are written to a JSON fixture that the studio's `graphOf` tests read.

## 7. Phases

| # | Phase |
|---|---|
| 1 | The export, the drift test, the fixture; the builder refusing SLoTH out of place |
| 2 | The entries: chain 1.5.0 with the hint, the defaults schema and config, re-pinned tools, pipelines and examples; seeded and checked in the studio |
