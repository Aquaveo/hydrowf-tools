# NGIAB's ngen image, plus ngiab_run.py: it writes the run's realization from --realization and checks it, then runs
# HelloNGEN.sh. The checks include each module connection, against models.json: what this image's own models take
# and give, described at build time by probe.py on probe-run/ (one catchment's config for each model).
FROM awiciroh/ciroh-ngen-image@sha256:d5ee1a6c15c025f9be2f9ce140dd9cdc2e933bc30f531a41f180d45b15c8ab17 AS probe
COPY probe.py /opt/hydrowf/
COPY probe-run/ /work/
WORKDIR /work
RUN python3 /opt/hydrowf/probe.py > /opt/hydrowf/models.json

FROM awiciroh/ciroh-ngen-image@sha256:d5ee1a6c15c025f9be2f9ce140dd9cdc2e933bc30f531a41f180d45b15c8ab17
COPY ngiab_run.py /opt/hydrowf/
COPY --from=probe /opt/hydrowf/models.json /opt/hydrowf/
ENTRYPOINT ["python3", "/opt/hydrowf/ngiab_run.py"]
