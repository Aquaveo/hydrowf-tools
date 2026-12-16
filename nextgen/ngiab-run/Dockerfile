# NGIAB's ngen image, plus ngiab_run.py: it writes the run's realization from --realization, then runs HelloNGEN.sh
FROM awiciroh/ciroh-ngen-image@sha256:d5ee1a6c15c025f9be2f9ce140dd9cdc2e933bc30f531a41f180d45b15c8ab17
COPY ngiab_run.py /opt/hydrowf/
ENTRYPOINT ["python3", "/opt/hydrowf/ngiab_run.py"]
