# Run your own NextGen model

A NextGen model is a BMI library that ngen loads while it runs, from the path in your realization. You don't need an
image of your own: upload one folder with your model and its configs, and point your realization into it. The run
uses CIROH's NextGen image as it is (design: [user-models-extern.md](design/user-models-extern.md)).

## 1. Make the folder

```
my-extern/
└─ my_model/
   ├─ libmymodel.so             your BMI library (C, C++ or Fortran)
   ├─ cat-2654.ini              one config per catchment of your basin
   └─ cat-2655.ini              (or a single config.ini that every catchment uses)
```

- **The library must load in CIROH's image** (`awiciroh/ciroh-ngen-image`, Rocky Linux 9): built for Linux x86_64 on
  Rocky Linux 9 or an older Linux, with no libraries the image doesn't have. The image has no compilers, so build in a
  `rockylinux:9` container.
- **Check that it loads** before uploading, in the image the runs use:

  ```sh
  docker run --rm -v "$PWD/my-extern:/extern" --entrypoint python3 \
    awiciroh/ciroh-ngen-image@sha256:d5ee1a6c15c025f9be2f9ce140dd9cdc2e933bc30f531a41f180d45b15c8ab17 \
    -c 'import ctypes; ctypes.CDLL("/extern/my_model/libmymodel.so").register_bmi_mymodel; print("loads")'
  ```

  The name after the library is the function ngen will look for: for C, your `registration_function` (default
  `register_bmi`); for C++, your `create_function` (default `bmi_model_create`); for Fortran, `register_bmi`.
- **Names**: letters, digits, `. _ - /` only. Copy a library that is a link to another file (`libx.so -> libx.so.1`)
  as a plain file: `cp -L`.
- **The configs are for one basin** (its catchment ids) **and its dates**, if your model's config holds dates. For
  another basin, make another folder.
- Python models aren't supported this way yet: their package and its dependencies would have to be in the image.

## 2. Upload it

- **Studio**: upload a folder, choose the type *NextGen models (BMI libraries and their configs), as ngen's extern/
  folder*.
- **SDK** (`pip install "hydrowf[s3] @ git+https://github.com/Aquaveo/hydrowf-py"`):

  ```python
  from hydrowf import data

  data.upload(ogc, ["my-extern/"], {"id": "me/my-models", "version": "1.0.0",
                                    "type": "hydrowf/ngen-extern", "title": "My model for basin X"})
  ```

The folder's contents become the top of the upload: `my_model/...`.

## 3. Point your realization into it

Paths start at the run folder, where the run mounts your folder as `extern/`:

```json
{ "name": "bmi_c",
  "params": {
    "model_type_name": "MyModel",
    "library_file": "./extern/my_model/libmymodel.so",
    "registration_function": "register_bmi_mymodel",
    "init_config": "./extern/my_model/{{id}}.ini",
    "main_output_variable": "Q_OUT",
    "variables_names_map": { "precip": "atmosphere_water__liquid_equivalent_precipitation_rate" } } }
```

Give your model a `model_type_name` none of CIROH's models use (not `CFE`, `NoahOWP`, `SLOTH`, ...): the prepare
step of the earlier pipeline versions (before 0.4.0 / 0.3.0 / 0.10.0) checks a model with one of their names against
CIROH's model of that name.

Your model can be a module of a `bmi_multi` chain with CIROH's models. Its inputs connect by name, as any module's do:
to a forcing variable or an earlier module's output, through `variables_names_map`.

## 4. Run

Give your upload as the `extern` input of `hydrowf/ngiab-simulation-realization` (0.3.0 or later),
`hydrowf/ngiab-simulation-on-basin-realization` (0.2.0 or later) or `hydrowf/ngiab-realization-run` (0.9.0 or later).

Before ngen starts, the prepare step checks that `library_file` and each catchment's `init_config` are in the folder
("init_config ./extern/my_model/{{id}}.ini has no file for 3 of 40 catchments, e.g. ..."). How the models connect
is left to ngen, as it starts: an input nothing gives, or a library that doesn't load, stops the run, in ngen's log.
Two mistakes don't stop it, so look for them: a `variables_names_map` key that isn't one of the model's inputs is
ignored (the model runs on its default), and units ngen can't convert log a "Unit conversion failure" warning and
pass the values as they are.

The run's output folder (`run`) holds a copy of your `extern/` folder, library and configs included: publishing a
run's output publishes them too.
