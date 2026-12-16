# Different models in different catchments

> The model catalog this design describes (a published config the builder checked connections against) is gone:
> ngiab-run checks every connection against its own image's models instead, see
> [run-time-connection-check.md](run-time-connection-check.md).

Status: accepted 2026-12-16. Follows [module-connections.md](module-connections.md) (chains and their
connections) and hydrowf-core design `realization-builder.md` (the model chain and the builder).

## 1. What we have today

A model chain (`hydrowf/ngen-model-chain` 1.1.0) names the models a realization runs, in order, and how their
inputs connect. The builder (`ngen-realization-builder` 0.3.0) turns it into a realization whose one global
formulation runs in **every** catchment of the basin.

Everything after the builder already handles different formulations in different catchments:

- **The realization.** `hydrowf/ngen-realization` 2.0.0 has `catchments`: a catchment id → its own formulations,
  which ngen runs there instead of the global one.
- **The run.** `ngiab-run` 2.7.0 writes those overrides into the run's realization (adding the folder's forcing to
  each, which ngen wants), refuses a catchment that isn't in the basin, and checks each formulation's libraries and
  `init_config` files for the catchments it runs in.
- **The data.** `prepare-model-data` prepares all nine models' config files for every catchment, so any model can
  run in any catchment of the folder.
- **The outputs.** `ngiab-to-cng` reads each catchment's output on its own (a catchment's columns are its own
  model's variables), and since 0.7.0 its STAC Item lists the models of every catchment's formulation.

The only way to use any of that is to hand-edit a realization's JSON.

## 2. The problem

A user can't say "these catchments run SAC-SMA, this one LSTM, the rest CFE" in a chain, the one form that's safe to
write (the builder does the wiring). Typical reasons: snow-dominated headwaters, a catchment where a trained LSTM
does better, comparing two models on part of a basin while the rest stays fixed.

## 3. The solution

### 3.1 Schema `hydrowf/ngen-model-chain` 1.2.0

1.1.0 plus `groups`: catchments that run their own chain. The top-level chain runs everywhere else.

```yaml
models: [sloth, nom, cfe]                   # every catchment no group names
connections: []
groups:
- catchments: [cat-1001, cat-1002]
  models: [snow17, nom, sac-sma]
- catchments: [cat-1007]
  models: [lstm]
  connections: []                           # a group's own, as 1.1.0's
```

- A group needs `catchments` (1 to 500 ids, `^cat-[0-9]{1,10}$`; the platform's schemas can't ask for unique items, so the builder
  refuses a catchment named twice, in one group or two) and `models`; `connections` is optional,
  with 1.1.0's line format. At most 20 groups.
- 1.0.0 and 1.1.0 chains stay valid input; a 1.2.0 chain without `groups` builds exactly what 1.1.0 builds.
- A chain with groups is tied to the basin its catchments are in, as a 2.0.0 realization with `catchments` is.

### 3.2 Builder `ngen-realization-builder` 0.4.0

1. Build the top-level chain as 0.3.0 does: upstream's `create_modular_realization`, then the connections.
2. For each group, build its chain the same way (each distinct models + connections once), and give each of its
   catchments that formulation under `catchments`.
3. Fail, listing every problem, when: a catchment is in two groups; there are more than 500 catchments in all (the
   realization schema's limit); a group's chain can't be built or its connections can't be used (the messages
   0.3.0 gives, prefixed with the group: `group 2: line 1: …`).
4. Log, without failing, when a group's main output isn't a depth (its catalog units aren't in `m`'s group). ngen
   asks every catchment for its main output in `m` and passes a value it can't convert as it is, with a warning;
   dHBV2 (`m h-1`) is the one model that does this today, alone or mixed. A chain without groups logs the note too; its realization is
   1.1.0's.

Whether a catchment is in the basin isn't checked here: the builder runs before (and apart from) the subset, and
`ngiab-run` already refuses unknown catchments, naming them.

### 3.3 Pipelines

New versions that use builder 0.4.0 and list schema 1.2.0 beside 1.0.0 and 1.1.0; nothing else changes:

| Pipeline | From | To |
|---|---|---|
| `hydrowf/ngen-build-realization` | 0.3.0 | 0.4.0 |
| `hydrowf/ngiab-simulation` | 0.16.0 | 0.17.0 |
| `hydrowf/ngiab-simulation-on-basin` | 0.5.0 | 0.6.0 |

The studio needs no change: its config form follows the schema. Picking catchment ids on a map is out of scope
(§5); the ids are in the basin's hydrofabric and in a run's STAC Item.

### 3.4 One example config

`hydrowf/gage-01031510-mixed-chain` 0.1.0: SLoTH → NOAH-OWP → CFE everywhere, SNOW-17 → NOAH-OWP → SAC-SMA in two
of the basin's ten catchments, LSTM in one. It doubles as the live test's input.

## 4. Testing

**Tests** (`tests/test_per_catchment_chains.py`, the builder's script run on the stand-in for upstream that
`test_module_connections.py` uses, extended to build each chain from its own fixture realization):

- A 1.2.0 chain without groups builds the same realization as 1.1.0.
- Each group's catchments get their group's formulation; others get none (the global one runs there).
- A group's connections land in that group's modules only.
- A catchment in two groups, more than 500 catchments, an unknown model in a group, and a bad connection line in a
  group each fail, all problems listed with their group.
- A dHBV2 group logs the main-output note and still builds.
- The realization the builder writes validates against `ngen-realization` 2.0.0.
- Every published chain config validates against its schema (the seed tests already do this).

**On kind**, `ngiab-simulation-on-basin@0.6.0` on `gage-01031510` with the example config:

- The run's realization has the two `catchments` overrides, and `ngiab-run`'s check passes.
- Each catchment's output columns are its own model's (SAC-SMA's in the two, LSTM's in one, CFE's elsewhere).
- The STAC Item lists all three chains' models.
- A config naming a catchment outside the basin fails at `ngiab-run` with that catchment's id.

Streamflow isn't compared number for number with an earlier run: ngen's output already differs between two runs of
the same inputs (3 of 10 catchments, found 2026-12-15).

## 5. Out of scope

- Groups chosen by catchment attributes (elevation, aridity): a later group form (`where:`) if wanted. It needs the
  basin's hydrofabric at build time, so the builder would run after the subset.
- Picking catchments on a map in the studio.
- Per-catchment model parameters (calibration's business).
- Converting main outputs that aren't depths (§3.2.4): an ngen matter, alone or mixed.
