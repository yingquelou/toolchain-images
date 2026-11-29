# syntax=docker/dockerfile:1
# check=skip=InvalidDefaultArgInFrom
#
# clang 派生镜像（deb 族）：Debian/Ubuntu 的 clang 走发行版仓库，包名与 Alpine 不同
# （clang-extra-tools → clang-tools）。
ARG BASE_IMAGE
FROM ${BASE_IMAGE}

ARG BASE_REF=""
LABEL org.opencontainers.image.base.name="${BASE_REF}"
LABEL org.opencontainers.image.source="https://github.com/yingquelou/toolchain-images"
LABEL org.opencontainers.image.title="clang" \
      org.opencontainers.image.description="clang + clang-tools + cmake + ninja (deb)"

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        build-essential cmake ninja-build clang clang-tools sudo ca-certificates \
    && rm -rf /var/lib/apt/lists/*

CMD ["/bin/sh"]
