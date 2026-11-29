# syntax=docker/dockerfile:1
# check=skip=InvalidDefaultArgInFrom
#
# clang 派生镜像（apk 族）。不依赖 gcc 镜像：每个变体都直接从上游底座构建，
# 这样任何变体都能单独重建某个架构。
ARG BASE_IMAGE
FROM ${BASE_IMAGE}

ARG BASE_REF=""
LABEL org.opencontainers.image.base.name="${BASE_REF}"
LABEL org.opencontainers.image.source="https://github.com/yingquelou/toolchain-images"
LABEL org.opencontainers.image.title="clang" \
      org.opencontainers.image.description="clang + clang-dev + extra tools + cmake + ninja (apk)"

RUN apk add --no-cache build-base cmake ninja clang clang-dev clang-extra-tools doas \
    && mkdir -p /etc/doas.d \
    && printf 'permit persist :wheel\n' > /etc/doas.d/doas.conf \
    && rm -rf /var/cache/apk/*

CMD ["/bin/sh"]
