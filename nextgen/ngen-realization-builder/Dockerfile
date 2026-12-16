# The NGIAB preprocessor (its data_processing.create_realization builds the realization), plus build_realization.py
FROM ghcr.io/aquaveo/ngiab-preprocess@sha256:6a39edcb49f5bac72936b56b1dc3fa158caea0c08e09ec7b73b80b6c726e4f81
COPY build_realization.py /opt/hydrowf/
ENTRYPOINT ["python3", "/opt/hydrowf/build_realization.py"]
