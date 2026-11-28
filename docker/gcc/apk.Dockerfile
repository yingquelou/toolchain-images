# syntax=docker/dockerfile:1
# check=skip=InvalidDefaultArgInFrom
#
# gcc 派生镜像（apk 族）：底座是上游 docker-images 发布的 alpine:<suite>（minirootfs）。
# 底座由构建计划从上游清单里选，用 --build-arg BASE_IMAGE 传进来，不在这里写死——
# 写死会让四元组失去意义（换套件、换架构还得改文件）。
ARG BASE_IMAGE
FROM ${BASE_IMAGE}

# 只用于打标签，便于从镜像反查它对应的基础镜像
ARG BASE_REF=""
LABEL org.opencontainers.image.base.name="${BASE_REF}"
LABEL org.opencontainers.image.source="https://github.com/yingquelou/compiler-images"
LABEL org.opencontainers.image.title="gcc" \
      org.opencontainers.image.description="build-base + cmake + ninja (apk)"

RUN apk add --no-cache build-base cmake ninja doas \
    && mkdir -p /etc/doas.d \
    && printf 'permit persist :wheel\n' > /etc/doas.d/doas.conf \
    && rm -rf /var/cache/apk/*

CMD ["/bin/sh"]
