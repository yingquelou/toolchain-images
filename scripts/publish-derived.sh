#!/bin/bash
# 构建并发布一个派生变体（一次 buildx 调用覆盖该套件的所有架构）。
#
# 用法（CI 与本地通用）：
#   scripts/publish-derived.sh \
#       --dockerfile docker/gcc/apk.Dockerfile \
#       --base-image ghcr.io/yingquelou/alpine:3.24.4 \
#       --platforms "linux/amd64 linux/arm64" \
#       --tag ghcr.io/yingquelou/gcc:3.24.4 \
#       --tag ghcr.io/yingquelou/gcc:alpine
#
# 只重建部分架构时加 --reuse：先把本次结果推到 staging 标签，再把已发布索引里
# 其余平台的 manifest 一起并入最终标签（否则标签会丢掉没重建的平台）。
# staging 是稳定名字（staging-<suite>），每次覆盖同一个，不会无限膨胀。
#
# DRY_RUN=1（或 --dry-run）只打印将执行的命令。
set -euo pipefail

usage() {
    sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//'
}

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
CONTEXT=${CONTEXT:-$SCRIPT_DIR/..}
# Windows 的 Git Bash：docker 是原生程序，不认 /e/... 这种路径（CI 上没有 cygpath，走不到这里）
if command -v cygpath >/dev/null 2>&1; then
    CONTEXT=$(cygpath -w "$CONTEXT")
fi
DOCKERFILE=""
BASE_IMAGE=""
PLATFORMS=""
STAGING=""
REUSE=0
PUSH=1
TAGS=()
DRY=${DRY_RUN:-0}

log()  { printf '[%s] %s\n' "$(date +%H:%M:%S)" "$*"; }
die()  { printf '[%s] ERROR: %s\n' "$(date +%H:%M:%S)" "$*" >&2; exit 1; }
run()  {
    if [ "$DRY" = "1" ]; then
        printf '  DRY: %s\n' "$*"
    else
        log "$*"
        "$@"
    fi
}

while [ $# -gt 0 ]; do
    case "$1" in
        --dockerfile)   DOCKERFILE=$2; shift 2 ;;
        --base-image)   BASE_IMAGE=$2; shift 2 ;;
        --platforms)    PLATFORMS=$2; shift 2 ;;
        --tag)          TAGS+=("$2"); shift 2 ;;
        --staging)      STAGING=$2; shift 2 ;;
        --context)      CONTEXT=$2; shift 2 ;;
        --reuse)        REUSE=1; shift ;;
        --no-reuse)     REUSE=0; shift ;;
        --no-push)      PUSH=0; shift ;;
        --dry-run)      DRY=1; shift ;;
        -h|--help)      usage; exit 0 ;;
        *)              die "未知参数：$1（--help 看用法）" ;;
    esac
done

[ -n "$DOCKERFILE" ] || die "缺 --dockerfile"
[ -n "$BASE_IMAGE" ] || die "缺 --base-image（来自上游清单的 image）"
[ -n "$PLATFORMS" ]  || die "缺 --platforms"
[ ${#TAGS[@]} -gt 0 ] || die "缺 --tag"
[ -f "$CONTEXT/$DOCKERFILE" ] || [ -f "$DOCKERFILE" ] || die "找不到 Dockerfile：$DOCKERFILE"

PRIMARY=${TAGS[0]}
PRIMARY_REPO=${PRIMARY%:*}
# buildx 只认逗号分隔
PLATFORM_CSV=$(printf '%s' "$PLATFORMS" | tr ' ' ',')

log "变体镜像 $PRIMARY（${#TAGS[@]} 个标签），平台 $PLATFORM_CSV"
log "底座 $BASE_IMAGE，Dockerfile $DOCKERFILE，reuse=$REUSE，push=$PUSH"

build() {
    local target=$1
    local args=(buildx build
        --platform "$PLATFORM_CSV"
        --build-arg "BASE_IMAGE=$BASE_IMAGE"
        --build-arg "BASE_REF=$BASE_IMAGE"
        -f "$DOCKERFILE")
    if [ "$PUSH" = "1" ]; then
        args+=(--push -t "$target")
    else
        # 只验证 Dockerfile 能否构建：不推注册表，也不落本地镜像
        args+=(--output type=cacheonly)
    fi
    run docker "${args[@]}" "$CONTEXT"
}

tag_extra() {
    # 其余标签指向同一个索引（别名：<tool>:<distro>）
    local tag
    for tag in "${TAGS[@]:1}"; do
        run docker buildx imagetools create -t "$tag" "$PRIMARY"
    done
}

if [ "$PUSH" = "0" ]; then
    log "只构建不发布（--no-push）：验证 Dockerfile 与底座是否可用"
    build "$PRIMARY"
    log "完成（未推送）"
    exit 0
fi

if [ "$REUSE" = "1" ]; then
    [ -n "$STAGING" ] || die "reuse 模式需要 --staging（合并用的中间标签）"
    log "增量模式：先构建到 $STAGING，再与已发布索引合并"
    build "$STAGING"

    helper="$SCRIPT_DIR/index-digests.py"
    new_refs=""
    if [ "$DRY" = "0" ]; then
        new_refs=$(docker buildx imagetools inspect --raw "$STAGING" \
            | python3 "$helper" --repo "${STAGING%:*}")
        [ -n "$new_refs" ] || die "无法从 $STAGING 读出任何平台（构建没推上去？）"
    fi

    # 已发布索引里本次没重建的平台要保留；404 说明是首次发布，不是错误
    # 两条分支都要有回显：否则首次发布时只说“增量模式”，看不出到底合并了什么
    kept=""
    if [ "$DRY" = "0" ]; then
        old=$(docker buildx imagetools inspect --raw "$PRIMARY" 2>/dev/null || true)
        if [ -n "$old" ]; then
            kept=$(printf '%s' "$old" | python3 "$helper" \
                --repo "${PRIMARY%:*}" --exclude-platforms "$PLATFORM_CSV")
            if [ -n "$kept" ]; then
                log "保留已发布的平台：$(printf '%s\n' "$kept" | wc -l) 个"
            else
                log "已发布索引里没有要保留的其他平台（首次发布，或本次覆盖了全部平台）"
            fi
        else
            log "WARN: $PRIMARY 还不存在，按首次发布处理"
        fi
    fi

    merge_args=(buildx imagetools create -t "$PRIMARY")
    if [ "$DRY" = "1" ]; then
        merge_args+=("<${STAGING} 的平台引用>" "<已发布索引保留的平台引用>")
    else
        # shellcheck disable=SC2206 - 引用列表按行拆开是有意的
        merge_args+=($kept $new_refs)
    fi
    run docker "${merge_args[@]}"
    # 合并只写了主标签，别名标签要重新指向它
    tag_extra
else
    log "全量模式：一次构建直接推最终标签（别名由 buildx 一起打）"
    args=(buildx build
        --platform "$PLATFORM_CSV"
        --build-arg "BASE_IMAGE=$BASE_IMAGE"
        --build-arg "BASE_REF=$BASE_IMAGE"
        -f "$DOCKERFILE"
        --push)
    for tag in "${TAGS[@]}"; do
        args+=(-t "$tag")
    done
    run docker "${args[@]}" "$CONTEXT"
fi

if [ "$DRY" = "0" ]; then
    log "结果："
    docker buildx imagetools inspect "$PRIMARY" | sed -n '1,12p' | sed 's/^/  /'
fi

log "完成 $PRIMARY"
