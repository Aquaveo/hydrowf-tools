# Run CIROH's NextGen image as it is; check realizations in our own tools

Status: approved 2026-12-16; done 2026-12-17 (§8). Since 2026-12-22 (prepare 1.3.0, builder 0.9.0) there is no
`models.json` and no probe stage: prepare checks the files and catchments a realization names, ngen the connections. Replaces [run-time-connection-check.md](run-time-connection-check.md) §2 (the checks in
ngiab-run's wrapper) and changes how chains name their connections ([module-connections.md](module-connections.md)).

## 1. Summary

- **The run step goes back to CIROH's image, unchanged.** `hydrowf/ngiab-run@3.0.0` is `awiciroh/ciroh-ngen-image`
  at its pinned digest, running its own `HelloNGEN.sh`, as 2.1.1 did. Nothing of ours runs inside it.
- **A new tool, `hydrowf/ngen-realization-prepare@1.0.0`, does everything the wrapper did**: it merges the model setup
  with the run folder's time, forcing, output root and routing, and runs every check (§4.3) before ngen starts.
- **The finished realization reaches ngen by a nested mount**: the run step takes it as a file input at
  `ngen-run/config/realization.json`, inside its run folder input, where it covers the folder's own (§3, proven on
  kind).
- **Model facts still come from the image that runs the models.** The prepare tool's image (the builder's) is built
  with a probe stage `FROM` the same CIROH digest, and a test fails if the two digests differ (§4.4).
- **Chains name connections with four fields**, `model`, `input`, `from`, `output`, instead of
  `"cfe.x <- nom.y"` (chain schema 1.4.0, builder 0.6.0, §4.2). The studio gets a generic table field for lists of
  flat objects (§4.6).

## 2. Why

| Today (ngiab-run 2.8.0) | Problem |
|---|---|
| Our wrapper (`ngiab_run.py`) runs inside CIROH's image, then `exec`s `HelloNGEN.sh` | Every CIROH release means rebuilding our image on top of it; our code shares ngen's container |
| NextGen checks live in the run image | The run image is the large one; the checks belong with the other NextGen tools |
| `"cfe.<input> <- nom.<output>"` strings | A small syntax users must learn; the form shows it as a text box |

What stays: the checks themselves (with the open decisions in §6), `models.json` built from the image that runs
the models, and no backward compatibility (old entries are withdrawn, §4.7).

## 3. The nested mount (prototype, 2026-12-16: YES)

A pipeline step's file and directory inputs are Argo input artifacts, each mounted at its `path`
(`hydrowf-core/src/hydrowf_core/adapters/argo.py:773`). A file whose path is inside a directory input's path is
mounted over that spot:

```
 step pod
   init container: downloads each input into a scratch volume
   main container sees:
     /work/ngen-run                          ← the run folder (unpacked .tgz)
     /work/ngen-run/config/realization.json  ← our file, bind-mounted over the folder's own
   wait container: archives /work/ngen-run through the same view
```

Prototype workflow on kind (Argo v4.1.6), deleted afterwards:

| Check | Result |
|---|---|
| file from another step's output, nested in the folder | seen in place of the folder's own |
| file from a config (Argo `raw` artifact), nested | same |
| the folder's other files | still there |
| `config/*realization*.json` (what HelloNGEN.sh looks for) | matches one file |
| writing in the folder (`outputs/`, `config/`, the mounted file) | works |
| the folder the step saves (`ngen-run.tgz`) | holds the mounted file, as last written |

Limits: the file must have the folder's realization file name (`config/realization.json`, as NGIAB's data
preparation writes it; the prepare tool checks this, §5). It is Kubernetes behaviour: the HPC adapter will need its
own way (copy the file in after unpacking). Core has no rule for or against nested input paths; a core test will
keep them working (§7).

## 4. Design

### 4.1 Pipelines

```
 LEGEND
   ⟦ name ⟧                     a CONFIG entry: a value that follows a schema entry
   ⟨ name ⟩                     a SCHEMA entry: the rules a config's value follows
   ┌ step ──────────┐           a STEP: runs a TOOL entry (a container image)
   │ tool id@version│
   └────────────────┘
   ── datatype ──►               DATA between steps: a file or folder, labelled with its datatype entry
   ( name: type )                a plain pipeline INPUT given at run time (string, date, a data source)
   ◆ name                       a pipeline OUTPUT (kept after the run)
```

```
 ngiab-simulation-on-basin 0.8.0      (ngiab-simulation 0.19.0: the same, after its subset step)

 ( basin: data hydrowf/ngen-basin )         ⟦ chains: configs following ⟨ngen-model-chain@1.4.0⟩ ⟧
 ( start_date, end_date: strings )            e.g. ⟦ hydrowf/gage-01031510-mixed-chain@0.3.0 ⟧
                │                                        │  one branch per chain (for_each)
                ▼                                        ▼
 ┌ prepare-model-data ──────────────────┐   ┌ chain-to-realization ─────────────────────┐
 │ tool hydrowf/ngiab-model-data@0.1.0  │   │ tool hydrowf/ngen-realization-builder@0.6.0│
 │ subset data, forcings, model configs │   │ chain → model setup; chain rules only     │
 └──────────────────────────────────────┘   └───────────────────────────────────────────┘
                │                                        │
         ngen-run (folder)                     ngen-realization-file (the setup) ──► ◆ realization
                │                                        │                       ("Save as config" →
                │                                        │                        a config following ⟨ngen-realization@2.0.0⟩)
                ▼                                        ▼
 ┌ prepare-realization ────────────────────────────────────────────────────────────────┐
 │ tool hydrowf/ngen-realization-prepare@1.0.0     (same image: models.json from CIROH's │
 │ setup + run folder → realization                 digest, the one the run step uses)   │
 │ merges time / forcing / output_root / routing;  checks: models.json + run folder     │
 └─────────────────────────────────────────────────────────────────────────────────────┘
                │                                        │
         ngen-run (folder,                     ngen-run-realization (file)
         from prepare-model-data)                        │
                ▼                                        ▼
 ┌ run ────────────────────────────────────────────────────────────────────────────────┐
 │ tool hydrowf/ngiab-run@3.0.0          image: CIROH's, unchanged (its HelloNGEN.sh)   │
 │   /work/ngen-run                          ◄── the folder                             │
 │   /work/ngen-run/config/realization.json  ◄── the file, mounted over the folder's own│
 └─────────────────────────────────────────────────────────────────────────────────────┘
                │
         ngen-run (folder, with outputs) ──► ◆ run
                ▼
 ┌ convert ─────────────────────────────┐
 │ tool hydrowf/ngiab-to-cng@0.7.0      │ ── ngen-cng (folder) ──► ◆ cng
 └──────────────────────────────────────┘
```

```
 ngiab-realization-run 0.7.0

 ( ngen_run: data hydrowf/ngen-run )      ⟦ realization: a config following ⟨ngen-realization@2.0.0⟩ ⟧
                 │                          e.g. ⟦ studio-a/saved-realization@0.1.0 ⟧
                 │                                          │ (the setup input takes a config,
                 │                                          │  since its datatype names that schema)
                 ▼                                          ▼
        ┌ prepare-realization ─────────────────────────────────────┐
        │ tool hydrowf/ngen-realization-prepare@1.0.0              │
        └──────────────────────────────────────────────────────────┘
                 │ ngen-run-realization (file)
                 ▼
        ┌ run: tool hydrowf/ngiab-run@3.0.0 ┐ ── ngen-run ──► ┌ convert: tool hydrowf/ngiab-to-cng@0.7.0 ┐
        └───────────────────────────────────┘    (folder)     └───────────────────────────────────────────┘
              ▲ ngen-run (folder, the input)                         │                    │
                                                                     ▼                    ▼
                                                                  ◆ run                ◆ cng
```

```
 ngen-build-realization 0.6.0

 ⟦ chain: a config following ⟨ngen-model-chain@1.4.0⟩ ⟧
                 │
                 ▼
        ┌ build-realization ───────────────────────────┐
        │ tool hydrowf/ngen-realization-builder@0.6.0  │
        └──────────────────────────────────────────────┘
                 │ ngen-realization-file (the setup)
                 ▼
        ◆ realization
```

The builder still runs alongside `prepare-model-data`; the prepare step waits for both.

### 4.2 Builder 0.6.0 and chain schema 1.4.0

Only the connection format changes; the builder still knows no model facts.

```yaml
models: [sloth, nom, cfe]
connections:
  - model: cfe          # enum: the nine models
    input: atmosphere_water__liquid_equivalent_precipitation_rate
    from: nom           # enum: the nine models, or forcing
    output: QINSUR      # the output's name, or the forcing variable's
groups:
  - catchments: [cat-2654]
    models: [lstm]
    connections: [...]  # the same four fields
```

All four fields required, no others. The schema now checks the model names; the builder keeps the rules a schema
can't express: `model` and `from` are in the chain, `from` isn't `model`, an input isn't connected twice, SLoTH's
outputs are its constants, SLoTH-constant readers need `sloth`. It follows the source module's renames as 0.5.0 does.

### 4.3 ngen-realization-prepare 1.0.0

```
 inputs   ngen_run     directory  hydrowf/ngen-run              path ngen-run (read)
          setup        file       hydrowf/ngen-realization-file@1.1.0
                                  (names ngen-realization@2.0.0, so it also takes a saved config, studio #39)
 output   realization  file       hydrowf/ngen-run-realization@1.0.0 (new, names no schema:
                                  never offered for "Save as config"; it holds one run's dates)
 args     prepare_realization.py {setup} {ngen_run} {workdir}/realization.json
```

What it does, moved from `ngiab_run.py` with its messages:

1. The folder's realization must be `config/realization.json`, with `time`, `output_root` and `global.forcing`.
2. Merge: the setup's formulations (and `catchments`) with the folder's `time`, `global.forcing`, `output_root`,
   `routing`; each catchment override gets the forcing too.
3. Checks, every problem listed, nothing written on any:
   - override catchments are in the run folder's hydrofabric;
   - each module's `library_file` is in the run image (`models.json` lists them, §4.4) or in the run folder;
   - each `init_config` exists, for every catchment it runs in;
   - `main_output_variable` is one of its modules';
   - connections against `models.json`: a misspelt input, a source nothing gives, a name two sources give,
     units that don't convert (subject to §6).
4. Notes (log only): a source read a step late (feedback), a main output that isn't a depth, a module the image
   doesn't describe.

### 4.4 The image

One image, `ghcr.io/aquaveo/ngen-realization-builder`, holds both tools (two entries, two commands):

```dockerfile
FROM awiciroh/ciroh-ngen-image@sha256:d5ee1a6c… AS probe      # the run tool's digest: tested
COPY probe.py /opt/hydrowf/
COPY probe-run/ /work/
WORKDIR /work
RUN python3 /opt/hydrowf/probe.py > /opt/hydrowf/models.json   # + "libraries": the .so files in the image

FROM ghcr.io/aquaveo/ngiab-preprocess@sha256:6a39edcb…          # the builder's: create_realization
COPY build_realization.py prepare_realization.py /opt/hydrowf/
COPY --from=probe /opt/hydrowf/models.json /opt/hydrowf/
```

A test reads the Dockerfile's probe `FROM` digest and fails unless it equals `hydrowf/ngiab-run@3.0.0`'s image
digest in `nextgen/entries.yaml`. A new CIROH release is then: bump the digest in both, rebuild, retag.

### 4.5 ngiab-run 3.0.0

```yaml
image: awiciroh/ciroh-ngen-image@sha256:d5ee1a6c…    # no command: the image's own entrypoint
args: ["{ngen_run}", auto, "{cpu}", local]          # as 2.1.1
inputs:
  - {name: ngen_run, type: directory, data: hydrowf/ngen-run, path: ngen-run}
  - {name: realization, type: file, data: hydrowf/ngen-run-realization, optional: true,
     path: ngen-run/config/realization.json}        # nested: covers the folder's own
outputs:
  - {name: ngen_run, type: directory, data: hydrowf/ngen-run, path: ngen-run}
```

Without `realization` the folder's own realization runs, as in 2.1.1.

### 4.6 Studio: a table field (generic)

`frontend/src/configs.js` turns a schema's top-level plain properties into fields and leaves the rest to the
JSON/YAML editor. New: a top-level array whose `items` is an object with only scalar or enum properties becomes a
table, one row per item and one column per property (enum: a dropdown), with add and remove row buttons. Nothing in
it knows NextGen. `connections` inside `groups` stays in the YAML editor (groups aren't flat).

### 4.7 Entries

| Added | Removed (withdrawn in registries) |
|---|---|
| schema `ngen-model-chain` 1.4.0 | schema `ngen-model-chain` 1.3.0 |
| datatype `ngen-run-realization` 1.0.0 | |
| tools `ngen-realization-builder` 0.6.0, `ngen-realization-prepare` 1.0.0, `ngiab-run` 3.0.0 | tools `ngen-realization-builder` 0.5.0, `ngiab-run` 2.8.0 |
| pipelines `ngen-build-realization` 0.6.0, `ngiab-simulation` 0.19.0, `-on-basin` 0.8.0, `ngiab-realization-run` 0.7.0 | the 0.5.0, 0.18.0, 0.7.0 and 0.6.0 versions |
| configs `sloth-nom-cfe-raw-rain-chain`, `gage-01031510-mixed-chain` 0.3.0 | their 0.2.0 |

`probe.py` and `probe-run/` move to `nextgen/ngen-realization-builder/`, the checks to `prepare_realization.py`;
`nextgen/ngiab-run/` keeps its README and CWL, without a Dockerfile. The `ghcr.io/aquaveo/ngiab-run` image is no
longer used. The final stage is the builder's (the NGIAB preprocessor, for `create_realization`); the prepare script
needs only Python's standard library.

## 5. Edge cases

| Case | Handling |
|---|---|
| The folder's realization has another name, or there are two | prepare fails: the mount would add a second file instead of covering it |
| A chain with groups run on another basin | prepare fails: its catchments aren't in this hydrofabric |
| A saved realization config with per-run keys (2.0.0 allows `time`, `forcing`, …) | the folder's win, as in the wrapper |
| `realization-run` given a realization for a model the folder has no configs for | prepare fails on the missing `init_config` files |
| Forcing variables | checked against the probe's forcing names (NGIAB's data preparation writes the same ones). shortcut: not the run folder's own `forcings.nc`, which the slim image can't read; read it if forcing sources diverge |
| A module the image doesn't describe | a note; sources only it could give are notes too (as in 2.8.0) |
| CIROH digest changed in one place only | the digest test fails |

## 6. Decisions (settled 2026-12-16)

1. **A source nothing gives: kept.** ngen aborts on it at start-up too, so the check repeats ngen's own; it stays
   for the message, which lists every problem at once.
2. **A name two sources give, when one is the forcing: still refused, and ngen refuses it too.** ngen has no order
   between the two (ngen `origin/main` bcfb24b3b, `Bmi_Multi_Formulation`):
   - the forcing's names, CSDMS aliases included, go into `availableData` first (`.cpp:27`);
   - each module, in chain order, takes an input from `availableData` if the name is already there (`.hpp:654`),
     otherwise it waits for a later module (deferred, matched at the first step);
   - a module output whose name (after `variables_names_map`) is already in `availableData` throws "a previous
     module is using this output variable name/alias" (`.hpp:667-672`): that covers a forcing name and an earlier
     module's output alike.

   So the check is the same rule as ngen's, met earlier and with a clearer message. The probe already records the
   forcing aliases (`probe.py` `forcing()`), so the names match the ones ngen registers.

## 7. Testing

- The checks' tests (today's `tests/test_run_time_connections.py`) move to the prepare tool, with the same fixtures;
  the merge gets its own (per-run keys from the folder, overrides get the forcing).
- Builder tests in the four-field format; the schema refuses an unknown model, a missing field, an extra key.
- Entries: each pipeline wires prepare between the builder (or the config) and run; run 3.0.0's realization path is
  inside its run folder path; the digest test (§4.4).
- Core: a test that a file input nested in a directory input's path renders as two artifacts (keeps §3 allowed).
- Studio: `schemaFields` gives a table for a list of flat objects, not for nested ones; typing and row add/remove.
- Live on kind:
  1. on-basin 0.8.0 with `gage-01031510-mixed-chain@0.3.0` runs; the saved `ngen-run.tgz` holds prepare's
     realization at `config/realization.json`;
  2. a chain with `output: QINSURR` fails at `prepare-realization` with the message; `run` never starts;
  3. realization-run 0.7.0 with a misspelt CFE input fails at `prepare-realization`;
  4. ngiab-run 3.0.0 without a realization runs the folder's own.

## 8. Phases

| # | Phase | Where |
|---|---|---|
| 0 | Nested mount prototype | done (§3) |
| 1 | Read ngen's source order; settle §6 | done (§6) |
| 2 | Schema 1.4.0, builder 0.6.0, prepare tool, image, run 3.0.0, datatype, pipelines, configs, tests; tag the image, pin its digest | hydrowf-tools, one PR; smoke-tested in Docker 2026-12-16 (builder, prepare, then CIROH's image with the file bind-mounted: ngen ran the prepared realization) |
| 3 | Nested-path test | done: hydrowf-core #66 |
| 4 | Table field | done: hydrowf-studio #43 (a numbered block per row: the inspector is too narrow for a grid) |
| 5 | Seed and withdraw in the dev registry; live checks (§7) | done on kind 2026-12-17: the four checks passed (1: the saved `ngen-run.tgz` holds one `config/realization.json`, the builder's formulations with the folder's time and forcing; 2 and 3: `prepare-realization` failed with the message, `run` skipped; 4: run through a one-step test pipeline, since OGC serves pipelines, not tools: the folder's realization ran unchanged). The 4.7 entries were withdrawn and removed from `entries.yaml` |
