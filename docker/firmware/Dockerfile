# PlatformIO toolchain for all non-USB firmware work: native/native_sanitized
# Unity tests, dev_c6/release_c6 builds and compiledb generation. g++ ships the
# ASan/UBSan runtimes (libasan8/libubsan1) that env:native_sanitized links with
# -fsanitize=address,undefined; listing them explicitly keeps the dependency
# visible. Toolchains and core are cached in the platformio-cache volume.
FROM python:3.13.9-slim-trixie

RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       g++ make git ca-certificates libasan8 libubsan1 \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir platformio==6.2.0

WORKDIR /work
ENTRYPOINT ["/bin/bash", "-c"]
