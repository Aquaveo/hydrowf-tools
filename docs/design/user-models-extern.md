# Users' own BMI models: an `extern` folder they upload (option a)

Status: approved 2026-12-22; prototype §5 done (YES); §4 done.

## 1. Summary

- **A user's model is data, not a new kind of entry.** ngen loads a BMI model from the path in the realization
  (`library_file`), the way the ngen tutorial links its `extern/` folder into the run folder. We do the same: the user
  uploads one folder (the model library and its per-catchment configs) and the run mounts it at `ngen-run/extern`.
- **One new datatype, `hydrowf/ngen-extern`**, and an optional `extern` input on the prepare and run tools and on the
  three realization pipelines. All of it is in `nextgen/entries.yaml`; core, ogc, registry and studio don't change
  (the studio already uploads folders: `frontend/src/upload.js`).
- **No new code in the prepare tool.** It already looks for relative `library_file` and `init_config` paths in the
  run folder (`prepare_realization.py` `library_found`, `formulation_problems`). Once `extern` is mounted there, the
  checks find the user's files, and a missing catchment config fails before ngen starts.
- **The run image stays CIROH's**, unchanged. ngen runs in the run folder (`HelloNGEN.sh` `cd "${workdir}"`), so
  `./extern/...` resolves there.

## 2. Why

| Today | Problem |
|---|---|
| A realization can only use the models inside CIROH's image | A user with their own BMI model can't run it on the platform |
| `ngiab-model-data` writes configs for CIROH's nine models only (`--models`) | A user's model has no configs, even when its library is in the image |
| NGIAB's docs say "rebuild the image" for a new model | That needs Docker, a public registry and a tool of their own; ngen itself doesn't need it |

Options (b) (a user's own config generator tool) and (c) (a template filler of ours) produce the same
`hydrowf/ngen-extern` folder, so they can come later without changing anything here.

## 3. What the user brings

One folder, uploaded once (studio: upload a folder, type "NextGen models"; SDK: `hydrowf.data.upload`):

```
my-extern/
└─ my_model/
   ├─ libmymodel.so             the BMI library (C, C++ or Fortran)
   ├─ cat-2654.ini              one config per catchment of the basin (or one shared config.ini)
   └─ cat-2655.ini
```

and a realization whose module points into it, relative to the run folder:

```json
{ "name": "bmi_c", "params": {
    "model_type_name": "MyModel",
    "library_file": "./extern/my_model/libmymodel.so",
    "init_config": "./extern/my_model/{{id}}.ini",
    "registration_function": "register_bmi_mymodel",
    "main_output_variable": "Q_OUT",
    "variables_names_map": {"precip": "atmosphere_water__liquid_equivalent_precipitation_rate"} } }
```

Rules for the user (the doc page, §4.6):

- The library must load in CIROH's image: Linux x86_64, built on Rocky Linux 9 or older (its C library), with no
  libraries the image lacks. CIROH's image has no compilers (checked 2026-12-22: no gcc, cmake or gfortran), so
  build in a `rockylinux:9` container.
- Copy symlinked libraries as files (`cp -L`): an upload holds files only.
- File names: letters, digits, `. _ - /` (`upload.js` `objectNameProblem`).
- The configs are for one basin and one set of dates. Another basin needs another folder.

## 4. Changes (`nextgen/entries.yaml`, `tests/`, `docs/`)

### 4.1 Datatype `hydrowf/ngen-extern@1.0.0`

```yaml
- kind: datatype
  id: hydrowf/ngen-extern
  version: 1.0.0
  title: NextGen models (BMI libraries and their configs), as ngen's extern/ folder
  storage: {driver: stac, format: other}
```

Stored as files (`archive: none`), as an upload is. No `holds`: that is for data whose own files name their folder
(`ngen-run`); here only the realization names it, and each port says where it goes.

### 4.2 `hydrowf/ngen-realization-prepare@1.2.0`

1.1.0 with the same image digest and one more input:

```yaml
- name: extern
  type: directory
  data: hydrowf/ngen-extern
  path: ngen-run/extern
  optional: true
  description: the user's models (BMI libraries and their configs), for ./extern/... paths in the realization
```

### 4.3 `hydrowf/ngiab-run@3.1.0`

3.0.1 with the same input as §4.2.

### 4.4 Pipelines

Each gets an optional pipeline input `extern` (`data: hydrowf/ngen-extern`) fed to both its prepare and run steps,
and moves to prepare 1.2.0 and ngiab-run 3.1.0:

| Pipeline | From | To |
|---|---|---|
| `hydrowf/ngiab-simulation-realization` | 0.2.0 | 0.3.0 |
| `hydrowf/ngiab-simulation-on-basin-realization` | 0.1.0 | 0.2.0 |
| `hydrowf/ngiab-realization-run` | 0.8.0 | 0.9.0 |

The old versions stay: without `extern` the new ones do exactly what they did.

### 4.5 Test

`tests/`: every pipeline step on ngiab-run 3.1.0 or prepare 1.2.0 that gets `extern` has a sibling step that gets the
same input. Feeding it to run only would let a realization pass prepare's checks wrongly (or fail them while the run
would work).

### 4.6 Doc page

`docs/run-your-own-model.md`: §3 for users, with how to build a library that loads in CIROH's image and how to
upload the folder.

## 5. Prototype: a directory inside a directory input (2026-12-22: YES)

The nested mount was proven for a **file** (plain-ngen-run.md §3). Two questions for a **directory**:

1. Does a directory input at `ngen-run/extern` appear inside the run folder input when the folder has no `extern`
   (a mount point the runtime must create)? Is it in the archived `ngen-run` output?
2. Does a folder of objects in the bucket (what an upload is) stage as a directory input through a data source?

Two workflows on kind (Argo v4.1.6), rendered by core's `render` (owner `proto`), deleted afterwards. The library was
CIROH's `libcfebmi.so`, copied with `cp -L` from the pinned image; the step loading it ran that image, `cd` into the
run folder and `ctypes.CDLL("./extern/my_cfe/libcfebmi.so")`, as ngen's `dlopen` would:

| Check | A: extern from an earlier step's directory output | B: extern from a data source (`location: users/proto/runs/<A>/make-upload/extern/`) |
|---|---|---|
| `extern/my_cfe/{libcfebmi.so,cat-1.ini}` inside the run folder that has none | yes | yes |
| the run folder's own files (`config/realization.json`) | still there | still there |
| the library loads from `./extern/...` (`register_bmi_cfe` found) | yes | yes |
| the archived `ngen-run` output, read by the next step | holds `extern/` and the step's `outputs/` | same |

Notes:

- Staged files are `root`-only (files 0600, folders 0700). CIROH's image runs as root, so ngen reads them; a run
  image with another user would not.
- B's location is a kept run output, not an upload (`users/<sub>/data/<id>/<version>/`). Both are objects under a
  prefix, and `data_input` stages either as `{"s3": {"key": location}}`, so the live check (§6, step 1) is the first
  real upload.
- The kept output of A is left in kind's bucket under `users/proto/runs/`.

The fallback (mount `extern` next to the run folder and write `../extern/...`) isn't needed.

## 6. Live check

Test data from CIROH's image, so the check tests our part only (the library certainly loads there):

```
my-extern/my_cfe/libcfebmi.so    ← /dmod/shared_libs/libcfebmi.so.1.0.0 from the pinned image (cp -L)
my-extern/my_cfe/cat-*.ini       ← the basin's config/cat_config/CFE/*.ini from a prepare-model-data run
```

1. Upload `my-extern` in the studio as `hydrowf/ngen-extern` (a folder holding a binary: first time).
2. Run `ngiab-simulation-realization@0.3.0` on the basin of earlier live checks twice: the SLoTH + Noah-OWP + CFE
   realization as it is, and the same with CFE's `library_file` and `init_config` moved to `./extern/my_cfe/...`
   and `model_type_name` `MyCFE` (a model prepare doesn't know: its connections get notes, not checks).
3. Expected: both succeed and their nexus outputs are identical.
4. Expected failure: remove one `.ini` from the folder (a new upload) and prepare stops with "has no file for 1 of N
   catchments".
5. Withdraw the test data afterwards.

## 7. Out of scope

- **Python models**: ngen imports `python_type`, so `extern/` would have to be on `PYTHONPATH`, and its dependencies
  in the image's Python. Not checked.
- **A library at an absolute path in another image** (bring your own image): prepare 1.2.0 refuses an absolute
  library `models.json` doesn't list; prepare 1.3.0 (no `models.json`) leaves absolute paths to ngen.
- Options (b) and (c) for configs.
- **The studio's Connections graph** drew a model the catalog doesn't describe as a red "not in the catalog" box.
  Removed instead (2026-12-22): studio no longer draws the graph, and the catalog is withdrawn.

## 8. Risks

- The run's archived `ngen-run` output holds `extern` too (the wait container archives the folder as the run saw it),
  so every run stores another copy of the library, and publishing a run output publishes the user's library and
  configs (the guide says so).
- A library that doesn't load fails in ngen's log during the run, not in prepare: the prepare image isn't the run
  image, so it can't load the library to check it.

## 9. Order

| Step | What | Output |
|---|---|---|
| 1 | Prototype §5 on kind | YES (2026-12-22) |
| 2 | §4.1–4.6 | one hydrowf-tools PR (2026-12-22) |
| 3 | Seed the dev registry, live check §6 | results written here |
| 4 | Withdraw the test data | |
