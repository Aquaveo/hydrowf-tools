# hydrowf-tools

The containerized tools hydrowf runs (NextGen, FIM, evaluation): their images, their CWL v1.2 descriptions,
and the registry entries a dev registry starts with. The hydrowf platform (hydrowf-core, -ogc, -registry, -py, the
studio) knows no model: everything model-specific lives here (hydrowf-core design `model-content-in-tools.md`).

## Layout

| Path | Contents |
|---|---|
| `nextgen/<tool>/` | `<tool>.cwl`, `tests/job.yml`, `README.md`; a `Dockerfile` (and the tool's script) when we build its image |
| `fim/<tool>/` | same, for FIM tools |
| `evaluation/<tool>/` | same, for model-agnostic evaluation tools (e.g. `teehr-evaluate`) |
| `pipelines/` | CWL Workflows that chain tools |
| `<group>/entries.yaml` | the dev seed: the group's registry entries (tools, datatypes, schemas, configs, data, pipelines) |
| `tests/` | tests of the seed and of the scripts its tools run (`uv run --python 3.12 pytest`) |
| `hints/` | the `hydrowf:` hint vocabulary and the supported CWL subset |
| `docs/design/` | designs of the tools here (e.g. [TEEHR evaluation](docs/design/teehr-evaluation.md)) |
| `docs/` | guides for users of the tools, e.g. [Run your own NextGen model](docs/run-your-own-model.md) |

## The dev seed

In production the registry is the source of truth: entries are published to it (SDK, studio). A dev registry
starts from the seed files, in this order, since each group uses only the ones before it:

```sh
for group in evaluation fim nextgen; do
  python -m hydrowf_registry.seed $group/entries.yaml      # in the registry's environment (e.g. its container)
done
```

A new tool version or pipeline version is a new entry here; a stored version is never changed. `tests/test_seed.py`
checks the files load, check and keep that order.

## Conventions

- One CommandLineTool per folder; the folder name, file name and `id` match.
- Only the CWL subset in [hints/README.md](hints/README.md). No JavaScript.
- Images are pinned by version tag or digest, never `:latest`.
- Upstream first: fix bugs in the tool's own repo; this repo only describes how to run it.
- Every tool has a `tests/job.yml` that runs with `cwltool`. Test data is not committed.

## Validate and run

```sh
uv tool install cwltool
cwltool --validate nextgen/ngiab-teehr/ngiab-teehr.cwl
cd nextgen/ngiab-teehr/tests && cwltoo
```
