# Upstream ngiab_data_preprocess from PyPI (CIROH-UA/NGIAB_data_preprocess v5.0.0, which has our #273, #275 and
# #276), on the base of its aws_tools/aws.dockerfile. The PyPI wheel carries the package data (templates) and
# its version, so no git and no fork.
FROM amazonlinux:2023 AS build
COPY --from=ghcr.io/astral-sh/uv:0.12.3 /uv /bin/
RUN dnf -y install python3.11 python3.11-devel cmake gcc gcc-c++ make geos geos-devel
WORKDIR /app
ARG NGIAB_PREPROCESS_VERSION=5.0.0
RUN uv venv -p /usr/bin/python3.11 \
    && echo "scikit-build-core<0.10" > /tmp/build-constraints.txt \
    && VIRTUAL_ENV=/app/.venv uv pip install "ngiab_data_preprocess==${NGIAB_PREPROCESS_VERSION}" \
       --build-constraint /tmp/build-constraints.txt

FROM amazonlinux:2023
RUN dnf -y install python3.11 && dnf clean all && rm -rf /var/cache/dnf
COPY --from=build /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH"
