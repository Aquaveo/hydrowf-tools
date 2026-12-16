# The same ngen image ngiab-run builds on (so the same model libraries), plus probe.py. The run folder is mounted
# read-only at /src and copied, since the models write next to their configs.
FROM awiciroh/ciroh-ngen-image@sha256:d5ee1a6c15c025f9be2f9ce140dd9cdc2e933bc30f531a41f180d45b15c8ab17
COPY probe.py /opt/hydrowf/
WORKDIR /work
ENTRYPOINT ["sh", "-c", "cp -r /src/. /work && exec python3 /opt/hydrowf/probe.py \"$@\"", "probe"]
