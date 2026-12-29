# ngen-run-owp

NextGen built only from NOAA-OWP sources: no CIROH image, fork or scripts. `run-ngen <run folder> [processes]`
runs an NGIAB-layout run folder (`config/*.gpkg`, `config/realization.json`), serial or with MPI, like
[ngiab-run](../ngiab-run/) does with the CIROH image.

- **Sources** (the Dockerfile's `ARG` pins, set above its first `FROM`):
  - `NOAA-OWP/ngen` 6ff86e77, with its extern models;
  - `NOAA-OWP/cfe` f9182df (2026-04). ngen pins CFE at 2024-04, and our CFE configs need a current one. CFE is built
    with its own CMake (`-DNGEN=ON`), because ngen's `extern/cfe/CMakeLists.txt` lists the 2024 sources (no
    `nash_cascade.c`);
  - `NOAA-OWP/noah-owp-modular` 0242a96. ngen's 2024 pin rejects `stomatal_resistance_option` 4, which current
    NGIAB configs use.

  The submodules are moved by hand, so the build sets `-DNGEN_UPDATE_GIT_SUBMODULES=OFF`; without it, configure
  resets them. The image is Ubuntu 24.04 with Python 3.12, like ngen's CI.
- **No routing.** `NGEN_WITH_ROUTING=OFF`. `run-ngen` hands ngen a copy of the realization without its `routing`
  block, leaves the folder's own file as it is, and `outputs/troute` stays empty. t-route master reads only
  hydrofabric v4, and its last v2.2-era version still fails on NGIAB v2.2 geopackages; the CIROH fork carries those
  fixes.
- **A failed run fails.** Noah-OWP's Fortran `stop` ends ngen with status 0. So when ngen writes nothing to the
  output folder, `run-ngen` exits 1.
- **Contract:** [tool.json](tool.json), carried by the image as label `org.hydrowf.tool`. The studio reads it when
  the tool is added from the image (Library → Add a tool).

## Build

```sh
docker build --build-arg HYDROWF_TOOL="$(cat tool.json)" -t localhost/ngen-owp-only:<version> .
kind load docker-image localhost/ngen-owp-only:<version> --name hydrowf     # the dev cluster
```

`HYDROWF_TOOL` is passed by hand. The tag release in `images.yml` doesn't pass it yet, so an image it builds has an
empty `org.hydrowf.tool`. Pass it there before releasing this tool to ghcr.io.

In the dev registry, `hydrowf/ngen-run-owp@0.1.1` names `localhost/ngen-owp-only:0.1.1`. Don't use 0.1.0: its older
Noah-OWP fails on current configs and the run is reported as successful.

## Checked

On the same run folder (10 catchments, SLoTH + PET + CFE and SLoTH + Noah-OWP + CFE), 4-rank `ngen-run-owp` output
equals serial CIROH `ngiab-run` output exactly, both alone and as an Argo step in a studio pipeline.

## Known: the CIROH image under MPI

The CIROH run image (`awiciroh/ciroh-ngen-image`, digest d5ee1a6c) misreads NetCDF forcings with MPI. With 4 ranks,
some catchments get another catchment's forcing rows, or none: 5 of 10 in the first test, 9 of 10 differing (max
4.7e-05) in a pipeline run. Serial CIROH runs and 4-rank runs of this image read every row correctly. Until it is
fixed upstream, compare parallel `ngiab-run` results with a serial run before trusting them.
