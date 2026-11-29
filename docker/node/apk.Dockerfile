# syntax=docker/dockerfile:1
# check=skip=InvalidDefaultArgInFrom
#
# node 派生镜像（apk 族）：node + npm + pnpm，直接用发行版仓库的版本。
ARG BASE_IMAGE
FROM ${BASE_IMAGE}

ARG BASE_REF=""
LABEL org.opencontainers.image.base.name="${BASE_REF}"
LABEL org.opencontainers.image.source="https://github.com/yingquelou/toolchain-images"
LABEL org.opencontainers.image.title="node" \
      org.opencontainers.image.description="node + npm + pnpm (apk)"

RUN apk add --no-cache nodejs npm pnpm doas \
    && mkdir -p /etc/doas.d \
    && printf 'permit persist :wheel\n' > /etc/doas.d/doas.conf \
    && rm -rf /var/cache/apk/*

CMD ["/bin/sh"]
