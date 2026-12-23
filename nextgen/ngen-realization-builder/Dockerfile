# Two tools in one image (design docs/design/plain-ngen-run.md): build_realization.py (a model chain -> a model setup,
# with the NGIAB preprocessor's own data_processing.create_realization) and prepare_realization.py (a setup and a run
# folder -> the realization ngen runs, the files it names checked first; ngen checks how the models connect).
FROM ghcr.io/aquaveo/ngiab-preprocess@sha256:6a39edcb49f5bac72936b56b1dc3fa158caea0c08e09ec7b73b80b6c726e4f81
COPY build_realization.py prepare_realization.py /opt/hydrowf/
ENTRYPOINT ["python3", "/opt/hydrowf/build_realization.py"]
