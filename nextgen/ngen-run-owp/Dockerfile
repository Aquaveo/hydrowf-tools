# syntax=docker/dockerfile:1
# Build (from this folder): docker build --build-arg HYDROWF_TOOL="$(cat tool.json)" -t ngen-run-owp:<version> .
# The pins below are upstream commits (README); the label org.hydrowf.tool is the tool's contract, read when it is added.
# NOAA-OWP's ngen and models only (no routing): no CIROH image, fork or scripts. Ubuntu 24.04 like ngen's CI (Python 3.12, GCC 13).
# NOAA-OWP/ngen, NOAA-OWP/cfe and NOAA-OWP/noah-owp-modular commits; each stage declares the ones it uses
ARG NGEN_SHA=6ff86e7718278af0ab255de38366c9dee8cec0f7
ARG CFE_SHA=f9182dfb3d81c407c66c5b782114173893c30cf2
ARG NOAH_SHA=0242a96c2a90b2c1501ff56a1e457a932a49c8ac
FROM ubuntu:24.04 AS build
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential gfortran cmake ninja-build git wget ca-certificates \
      python3.12-dev python3.12-venv libnetcdf-dev libnetcdf-c++4-dev libnetcdff-dev \
      libudunits2-dev libexpat1-dev libsqlite3-dev mpich libmpich-dev \
 && rm -rf /var/lib/apt/lists/*
RUN cd / && wget -q https://archives.boost.io/release/1.86.0/source/boost_1_86_0.tar.gz \
 && tar -xzf boost_1_86_0.tar.gz boost_1_86_0/boost && rm boost_1_86_0.tar.gz
ENV BOOST_ROOT=/boost_1_86_0 VIRTUAL_ENV=/opt/venv PATH=/opt/venv/bin:$PATH
RUN python3.12 -m venv /opt/venv && pip install --no-cache-dir --upgrade pip "numpy>=1.26,<3" bmipy

# ngen with its extern models (NOAA-OWP submodules), serial and MPI
ARG NGEN_SHA
RUN git clone https://github.com/NOAA-OWP/ngen.git /build/ngen && cd /build/ngen && git checkout ${NGEN_SHA} \
 && git submodule update --init --recursive --depth 1
# ngen pins CFE at 2024-04; our CFE configs need a current NOAA-OWP/cfe (and NGEN_UPDATE_GIT_SUBMODULES=OFF, or configure resets it)
ARG CFE_SHA
RUN cd /build/ngen/extern/cfe/cfe && git fetch --depth 1 origin ${CFE_SHA} && git checkout ${CFE_SHA}
# same for Noah-OWP: ngen's 2024 pin rejects stomatal_resistance_option 4, which today's NGIAB configs use
ARG NOAH_SHA
RUN cd /build/ngen/extern/noah-owp-modular/noah-owp-modular && git fetch --depth 1 origin ${NOAH_SHA} && git checkout ${NOAH_SHA}
WORKDIR /build/ngen
ARG FLAGS="-DNGEN_WITH_EXTERN_ALL=ON -DNGEN_WITH_NETCDF=ON -DNGEN_WITH_BMI_C=ON -DNGEN_WITH_BMI_FORTRAN=ON \
    -DNGEN_WITH_PYTHON=ON -DNGEN_WITH_ROUTING=OFF -DNGEN_WITH_SQLITE=ON -DNGEN_WITH_UDUNITS=ON -DUDUNITS_QUIET=ON \
    -DNGEN_WITH_TESTS=OFF -DNGEN_UPDATE_GIT_SUBMODULES=OFF -DCMAKE_BUILD_TYPE=Release -DPython_EXECUTABLE=/opt/venv/bin/python"
RUN cmake -G Ninja -B build_serial -S . ${FLAGS} -DNGEN_WITH_MPI=OFF && cmake --build build_serial -- -j $(nproc)
RUN cmake -G Ninja -B build_parallel -S . ${FLAGS} -DNGEN_WITH_MPI=ON && cmake --build build_parallel -- -j $(nproc)
# ngen's extern/cfe/CMakeLists.txt lists CFE's sources from 2024 (no nash_cascade.c); build CFE with its own CMake instead
RUN cmake -B /build/cfe -S extern/cfe/cfe -DNGEN=ON -DCMAKE_BUILD_TYPE=Release && cmake --build /build/cfe -j $(nproc)

WORKDIR /build/ngen
SHELL ["/bin/bash", "-O", "globstar", "-c"]
RUN mkdir -p /dmod/bin /dmod/shared_libs /dmod/datasets/static \
 && cp -a build_serial/ngen /dmod/bin/ngen-serial && cp -a build_parallel/ngen /dmod/bin/ngen-parallel \
 && cp -a build_parallel/partitionGenerator /dmod/bin/ \
 && cp -a build_parallel/extern-libs/*/*.so* /dmod/shared_libs/ \
 && cp -a /build/cfe/libcfebmi.so* /dmod/shared_libs/ \
 && cp -a extern/noah-owp-modular/noah-owp-modular/parameters/*.TBL /dmod/datasets/static/ \
 && ln -s ngen-parallel /dmod/bin/ngen && ls /dmod/shared_libs

FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      python3.12 libpython3.12t64 libnetcdf-dev libnetcdf-c++4-dev libnetcdff-dev libudunits2-0 libexpat1 \
      libsqlite3-0 libgfortran5 mpich ca-certificates \
 && rm -rf /var/lib/apt/lists/*
COPY --from=build /opt/venv /opt/venv
COPY --from=build /dmod /dmod
COPY run-ngen /usr/local/bin/run-ngen
RUN echo /dmod/shared_libs > /etc/ld.so.conf.d/ngen.conf && ldconfig
ENV VIRTUAL_ENV=/opt/venv PATH=/opt/venv/bin:/dmod/bin:$PATH
ARG NGEN_SHA CFE_SHA NOAH_SHA
RUN printf 'ngen https://github.com/NOAA-OWP/ngen/tree/%s\ncfe https://github.com/NOAA-OWP/cfe/tree/%s\nnoah-owp-modular https://github.com/NOAA-OWP/noah-owp-modular/tree/%s\n' "$NGEN_SHA" "$CFE_SHA" "$NOAH_SHA" > /dmod/VERSIONS \
 && ngen-serial --info | head -4 && python -c "import numpy, bmipy; print('numpy', numpy.__version__)"
ENTRYPOINT ["/usr/local/bin/run-ngen"]
ARG HYDROWF_TOOL
LABEL org.hydrowf.tool=$HYDROWF_TOOL org.opencontainers.image.version=0.1.1 \
      org.opencontainers.image.title="ngen from NOAA-OWP, no routing (no CIROH parts)" \
      org.opencontainers.image.description="NOAA-OWP/ngen@${NGEN_SHA}, NOAA-OWP/cfe@${CFE_SHA}, NOAA-OWP/noah-owp-modular@${NOAH_SHA}, Ubuntu 24.04, Python 3.12; routing is not run"
