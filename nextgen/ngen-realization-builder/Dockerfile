# Two tools in one image (design docs/design/plain-ngen-run.md): build_realization.py (a model chain -> a model setup,
# with the NGIAB preprocessor's own data_processing.create_realization) and prepare_realization.py (a setup and a run
# folder -> the realization ngen runs, every check first). The checks use models.json: what the models of the image
# ngiab-run runs take and give, and its libraries, written by probe.py in a stage FROM that same image (a test keeps
# the digest equal to ngiab-run's).
FROM awiciroh/ciroh-ngen-image@sha256:d5ee1a6c15c025f9be2f9ce140dd9cdc2e933bc30f531a41f180d45b15c8ab17 AS probe
COPY probe.py /opt/hydrowf/
COPY probe-run/ /work/
WORKDIR /work
RUN python3 /opt/hydrowf/probe.py > /opt/hydrowf/models.json

FROM ghcr.io/aquaveo/ngiab-preprocess@sha256:6a39edcb49f5bac72936b56b1dc3fa158caea0c08e09ec7b73b80b6c726e4f81
COPY build_realization.py prepare_realization.py /opt/hydrowf/
COPY --from=probe /opt/hydrowf/models.json /opt/hydrowf/
ENTRYPOINT ["python3", "/opt/hydrowf/build_realization.py"]
