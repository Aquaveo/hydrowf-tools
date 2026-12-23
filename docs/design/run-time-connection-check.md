# Checking module connections where ngen runs

Status: withdrawn (2026-12-22): prepare 1.3.0 has no `models.json` and checks no connections; ngen checks them as it
starts, and the two mistakes §1 lists it runs through are left to the run's log. Was: accepted (2026-12-16). Replaces the model catalog config as the way connections are checked
(module-connections.md §3, per-catchment-chains.md §3.2).

## 1. Problem

ngen accepts a bad module connection without an error, and the run's results are wrong:

- an input name it doesn't know (a typo in `variables_names_map`) is ignored, and the model runs on its default;
- units that don't convert only log a warning, and the values are passed as they are;
- when two modules offer the same name, ngen picks one by name alone.

Today the realization builder checks a chain's `connections` against `hydrowf/ngiab-models-catalog`, a config that
records the variables and units of the models in one ngen image. That has three weaknesses:

1. **It can be stale.** The catalog describes an image, but it's published separately from it. Each pipeline has to
   pass the catalog that matches the image of its `run` step, and a test (catalog `image` = the `FROM` of
   ngiab-run's Dockerfile) is the only thing that keeps them together.
2. **It covers chains only.** A realization config (`ngen-realization` 2.0.0, saved from a run or edited by hand) goes
   straight to ngen. Nothing checks its `variables_names_map` entries.
3. **It's an extra input users see and can't do anything with.** Each pipeline that builds a realization has a
   `catalog` input, and the catalog is a large JSON document.

## 2. Proposal

The facts about the models belong to the image that runs them, so the image carries them, and the step that runs
ngen checks every realization against them before ngen starts.

```
 before                                          after
 ──────                                          ─────
 catalog config ──▶ builder (checks chains)      builder (no catalog) ──▶ realization
                      │                                                       │
                      ▼                                                       ▼
                 realization ──▶ ngiab-run       ngiab-run: models.json (built into the image)
                                 (no check)        checks every realization, then runs ngen
```

### 2.1 The image describes its models

`ngiab-run`'s Dockerfile gets a build stage that runs the probe (`probe.py`, moved here from the catalog tool, now
without the image name it recorded) on the same base image, and copies its output to `/opt/hydrowf/models.json`. The file has the catalog's content
without `image`: each model's inputs and outputs with units, the forcing variables, and the unit groups.

The probe starts each model from a config in a run folder, and reads the forcing variables from its forcing file.
The build uses `nextgen/ngiab-run/probe-run/` (88 KB, committed): catchment cat-2654's config for each model, taken
from a run folder prepared for all nine (the gage-01031510 run of 2026-12-16), with their companion files (SNOW17's
and SAC-SMA's `params-cat-2654.txt`), and the forcing file cut to that catchment and one time step. The configs point
only at paths inside the image. (The test run folder in `ngiab-run/tests/ngen-run` has CFE and NOAH-OWP configs only.)
The `models.json` this builds is the same as catalog 1.0.0's value without `image`.

The description is built from the image itself, so it can't describe the wrong one. Like the catalog today, it
comes from one config per model: a model whose names depend on its config (LSTM's inputs follow its trained model's
settings) is described for that config.

### 2.2 ngiab-run checks the connections

`problems()` in `ngiab_run.py` already checks each formulation that runs (the global one and each catchment's own)
for libraries and `init_config` files. It gets a check of each module's `variables_names_map`:

Each input of each module is checked, as ngen reads it: by its `variables_names_map` name, else its own name.

| Entry `input: source` | Result |
|---|---|
| a `variables_names_map` key that's neither an input nor an output of the model | problem: no such input, with its inputs listed |
| `source` is a forcing variable, or an output (after renames) of another module in the formulation | checked |
| `source` is offered by two modules, or by a module and the forcing | problem: ambiguous, naming both |
| the source's units don't convert into the input's | problem, naming both units |
| `source` is offered by nobody | problem: nothing offers it (ngen would stop at start-up, §2.3) |
| the model isn't in `models.json` (a `model_type_name` the probe doesn't know) | note in the log: not checked |
| units UDUNITS can't read | not judged |

Messages name modules by their `model_type_name` (`CFE`, `bmi_lstm`), as the realization does.

An entry whose key is one of the model's outputs is a rename of that output: it changes what the module offers,
and isn't checked as an input.

A problem stops the step before ngen starts, with every problem listed, as the library and `init_config` checks do
now. The builder's two notes move here as log lines: a source that runs later in the chain (ngen uses its previous
time step), and a main output that isn't a depth (dhbv2).

### 2.3 A source nothing offers

A prototype run of this check on the nine chains in `tests/fixtures/ngen-realizations/chains` (built by the builder
from upstream's defaults) found 7 clean and 2 with entries nothing offers:

- `nom-cfe`: CFE's `ice_fraction_schaake`, `ice_fraction_xinanjiang` and `soil_moisture_profile` read `sloth_*`
  names, with no SLoTH in the chain;
- `snow17-sac-sma`: SAC-SMA's `pet` reads `sloth_pet`, with no SLoTH.

ngen doesn't run these. Run on the test folder with SLoTH taken out, it stops before the first time step:

```
Multi BMI formulation cannot be created from config: cannot find available data provider to satisfy set of
deferred provisions for nested module at index 1: {sloth_ice_fraction_schaake}
```

So a source nothing offers is a problem, with no exceptions, and these two chains need SLoTH. The builder says so
before the run. Upstream's `validate_models` refuses `[nom, cfe]` ("CFE requires SLoTH"), but lets `[snow17, sac-sma]`
through, so the builder checks too: upstream's defaults read SLoTH's constants by their names
(`ALL_SLOTH_MODEL_PARAMS`, which the builder already has), and a chain whose modules read one of them without `sloth`
in the chain is refused with `its models read sloth_pet from SLoTH: add sloth to the chain`. This needs no model
description.

### 2.4 The builder

`ngen-realization-builder` 0.5.0 drops the `catalog` input. It still:

- checks each connection's form (the schema's pattern), that its models are in the chain, and that an input isn't
  connected twice;
- refuses a chain whose modules read SLoTH's constants without SLoTH in it (§2.3);
- writes the connections into `variables_names_map`, following a source's own rename;
- gives SLoTH the constants the modules read from it;
- builds the groups (per-catchment-chains.md).

It no longer checks names or units; ngiab-run does, for chains and realization configs alike.

### 2.5 Registry entries, and removing the catalog

No backward compatibility: the catalog, and everything that uses it, goes.

New versions:

| Entry | Change |
|---|---|
| tool `ngiab-run` 2.8.0 | `models.json` in the image, the connection check |
| tool `ngen-realization-builder` 0.5.0 | no `catalog` input; reads chain schemas 1.0.0 and 1.3.0 |
| schema `ngen-model-chain` 1.3.0 | 1.2.0's fields (`connections`, `groups`); the `connections` description no longer points at the catalog |
| pipelines `ngen-build-realization` 0.5.0, `ngiab-simulation` 0.18.0, `ngiab-simulation-on-basin` 0.7.0 | builder 0.5.0 without `catalog`, ngiab-run 2.8.0, chain schemas 1.0.0 and 1.3.0 |
| pipeline `ngiab-realization-run` 0.6.0 | ngiab-run 2.8.0, so realization configs are checked |
| configs `sloth-nom-cfe-raw-rain-chain` 0.2.0, `gage-01031510-mixed-chain` 0.2.0 | the same values, following schema 1.3.0 |

Removed: taken out of `nextgen/entries.yaml` (the dev seed), and withdrawn in the running registry (it keeps a
withdrawn version's body, but lists and accepts it nowhere):

| Kind | Versions |
|---|---|
| schema | `ngen-model-catalog` 1.0.0; `ngen-model-chain` 1.1.0, 1.2.0 |
| config | `ngiab-models-catalog` 1.0.0; `sloth-nom-cfe-raw-rain-chain` 0.1.0; `gage-01031510-mixed-chain` 0.1.0 |
| tool | `ngen-realization-builder` 0.2.0, 0.3.0, 0.4.0 |
| pipeline | `ngen-build-realization` 0.2.0–0.4.0; `ngiab-simulation` 0.15.0–0.17.0; `ngiab-simulation-on-basin` 0.4.0–0.6.0 |

Jobs that ran one of the removed pipelines are deleted in hydrowf-ogc, with their outputs.

In the repo:

- `nextgen/ngiab-models-catalog/` goes; `probe.py` moves to `nextgen/ngiab-run/`, as the image's build stage.
- The tests that check catalogs, and that a pipeline's catalog matches its ngen image, go.
- module-connections.md and per-catchment-chains.md get a line at the top saying the catalog parts are replaced by
  this design.

## 3. Alternatives

**A schema that checks connections (JSON Schema).** It can list each model's input names (`enum`s with `if/then`),
but it can't compare two fields (the source is in this chain), check units, or find ambiguous names. And the names
belong to an image, not to the config: a schema would need a new version, and every config a new copy, for each ngen
image.

**Custom validation in the registry when a config is saved.** The registry would run NextGen code, which the
platform rule excludes (ogc, core, registry, SDK and studio know nothing about models). It would also need to know
which image a config will run in, which only the pipeline knows.

**Keep the catalog config, and add the check to ngiab-run too.** It covers realization configs, but keeps the
pinning and the test, and adds a second copy of the same facts.

**Check in the builder only, with models.json in the builder image.** The builder image is plain Python; it would
need the ngen base image (several GB) or a copy of models.json, which is the catalog again under another name.

## 4. Costs and edge cases

- **The error comes later.** A bad connection now stops the `run` step, after `prepare-model-data` (a few minutes for
  a basin), not at the builder at the start. If that's too slow, a later change can add a check-only mode to
  ngiab-run (connections don't need the run folder) and a step that runs it first.
- **Per-catchment formulations**: each one is checked with its own modules, as libraries are now; a problem names
  its catchment.
- **A formulation with one module** (not multi-BMI) has its `variables_names_map` in the formulation's own params;
  its sources can only be forcing variables.
- **SLoTH's outputs** are its `model_params` names (`name(size,type,units,location)`), not the probe's list.
- **A module the probe doesn't know** is noted and not checked, so a realization with a custom module still runs.
- **The image build takes longer**: the probe loads each of the nine models once.

## 5. Testing

- `tests/test_run_time_connections.py` (ngiab_run.py with `tests/fixtures/ngiab-run-models.json` next to it, as in
  the image):
  - the fixture is tied to the image: the Dockerfile's two `FROM`s are the digest it was built from, and its probe
    step writes `models.json` (a new base image fails this until the fixture is rebuilt from it);
  - the seven upstream chains ngen runs pass; `nom-cfe` and `snow17-sac-sma` (no SLoTH) are refused, as ngen does;
  - one test per problem in §2.2: an unknown input, an unknown source, two sources, units that don't convert;
  - the notes: a later source, dhbv2's main output, a module not in `models.json`, no `models.json` at all;
  - a per-catchment override with a problem stops the step naming its catchment, and writes nothing.
- Builder tests (`test_module_connections.py`, `test_per_catchment_chains.py`): the form, model, itself,
  twice-connected, SLoTH-constant and rename tests, without a catalog; names and units left to ngiab-run; the SLoTH
  refusal (upstream's for `[nom, cfe]`, the builder's for `[snow17, sac-sma]`); the groups.
- Entries tests: the new tool and pipeline versions, no `catalog` input on builder 0.5.0, ngiab-run 2.8.0 as 2.7.0
  plus the check, and each pipeline on the image of its ngiab-run version.
- Image: built locally, its `models.json` equals catalog 1.0.0's value without `image`; CI builds the published one.
- Live on kind:
  - `ngiab-simulation-on-basin` 0.7.0 with the gage-01031510 mixed chain runs as before;
  - the same chain with `nom.QINSURR` fails at `run` with the message naming it;
  - `ngiab-realization-run` 0.6.0 with a saved realization that has a misspelled input fails the same way.

## 6. Out of scope

- **Names as choices in the studio form.** The `connections` items are strings with a pattern, so a form can't offer
  the names as a list. That needs structured connections (`{to: {model, input}, from: {model, output}}`), a new major
  version of the chain schema, generated from `models.json`. It can follow this change; the run-time check stays the
  safety net either way.
- **Checks that names and units can't express**, such as feeding an input the wrong quantity in the right units.
