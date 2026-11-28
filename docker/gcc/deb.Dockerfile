# syntax=docker/dockerfile:1
# check=skip=InvalidDefaultArgInFrom
#
# gcc 派生镜像（deb 族）：底座是上游 docker-images 发布的 debian/ubuntu/deepin:<suite>。
# 与 apk 族的唯一差别是安装命令，这也是「按族一个 Dockerfile」的原因。
ARG BASE_IMAGE
FROM ${BASE_IMAGE}

ARG BASE_REF=""
LABEL org.opencontainers.image.base.name="${BASE_REF}"
LABEL org.opencontainers.image.source="https://github.com/yingquelou/compiler-images"
LABEL org.opencontainers.image.title="gcc" \
      org.opencontainers.image.description="build-essential + cmake + ninja (deb)"

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
        build-essential gcc g++ make cmake ninja-build sudo ca-certificates \
    && rm -rf /var/lib/apt/lists/*

CMD ["/bin/sh"]
