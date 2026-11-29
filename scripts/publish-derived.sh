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
# 只重建部分架构时加 --reuse：先把本次结果按 digest 推上去（不打任何标签），再把
# 已发布索引里其余平台的 manifest 一起并入最终标签（否则标签会丢掉没重建的平台）。
# 中间结果不占用标签，所以包版本列表里不会出现 staging-<suite> 这类内部名字；
# 万一某个平台后来没被任何索引引用，注册表侧的 registry-gc.py 会把它回收掉。
#
# DRY_RUN=1（或 --dry-run）只打印将执行的命令。
set -euo pipefail

usage() {
    sed -n '2,17p' "$0" | sed 's/^# \{0,1\}//'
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
        --staging)      die "--staging 已废弃：中间结果按 digest 推送，不再占用任何标签" ;;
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

base_args() {
    printf '%s\n' buildx build \
        --platform "$PLATFORM_CSV" \
        --build-arg "BASE_IMAGE=$BASE_IMAGE" \
        --build-arg "BASE_REF=$BASE_IMAGE" \
        --provenance=false \
        --sbom=false \
        -f "$DOCKERFILE"
}

# 只验证 Dockerfile 能否构建：不推注册表，也不落本地镜像
build_cacheonly() {
    # shellcheck disable=SC2046 - 参数按行拆开是有意的
    run docker $(base_args) --output type=cacheonly "$CONTEXT"
}

# 按 digest 推本次构建：注册表里不会多出任何标签，digest 从 --metadata-file 取。
# digest 写到 $1：不能靠函数 stdout——log 与 buildx 的输出会被 $( ) 一起吃掉。
build_digest() {
    local outfile=$1
    local meta
    meta=$(mktemp)
    if [ "$DRY" = "1" ]; then
        printf '  DRY: docker %s --output type=image,name=%s,push=true,push-by-digest=true\n' \
            "$(base_args | tr '\n' ' ')" "$PRIMARY_REPO" >&2
        echo "sha256:dry-run" > "$outfile"
        return 0
    fi
    log "docker $(base_args | tr '\n' ' ') --output type=image,name=$PRIMARY_REPO,push=true,push-by-digest=true"
    # shellcheck disable=SC2046
    docker $(base_args) \
        --metadata-file "$meta" \
        --output "type=image,name=$PRIMARY_REPO,push=true,push-by-digest=true" \
        "$CONTEXT" || return 1
    python3 - "$meta" > "$outfile" <<'PY'
import json
import sys

try:
    payload = json.load(open(sys.argv[1], encoding="utf-8"))
except Exception:
    payload = {}
print(payload.get("containerimage.digest", ""))
PY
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
    build_cacheonly
    log "完成（未推送）"
    exit 0
fi

if [ "$REUSE" = "1" ]; then
    log "增量模式：按 digest 推本次构建，再与已发布索引合并"
    digest_file=$(mktemp)
    build_digest "$digest_file" || die "构建失败（见上方 buildx 输出）"
    digest=$(cat "$digest_file")
    [ -n "$digest" ] || die "构建没有产出 digest（--metadata-file 里没有 containerimage.digest）"
    log "本次构建 $PRIMARY_REPO@$digest"

    helper="$SCRIPT_DIR/index-digests.py"
    # 关掉 provenance 后，单平台构建推上去的是单个 manifest 而不是索引；
    # helper 的 --ref 模式对两种形态（含 repo@digest）都能列出引用。
    new_refs=""
    if [ "$DRY" = "0" ]; then
        new_refs=$(python3 "$helper" --ref "$PRIMARY_REPO@$digest") \
            || die "无法从 $PRIMARY_REPO@$digest 读出平台引用"
        [ -n "$new_refs" ] || die "无法从 $PRIMARY_REPO@$digest 读出任何平台（构建没推上去？）"
    fi

    # 已发布索引里本次没重建的平台要保留；404 说明是首次发布，不是错误
    # 两条分支都要有回显：否则首次发布时只说“增量模式”，看不出到底合并了什么
    kept=""
    if [ "$DRY" = "0" ]; then
        if docker buildx imagetools inspect --raw "$PRIMARY" >/dev/null 2>&1; then
            kept=$(python3 "$helper" --ref "$PRIMARY" \
                --exclude-platforms "$PLATFORM_CSV") \
                || die "读取已发布索引 $PRIMARY 失败"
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
        merge_args+=("<$PRIMARY_REPO@$digest 的平台引用>" "<已发布索引保留的平台引用>")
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
        --provenance=false
        --sbom=false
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

    # 索引里出现 platform 为空的条目（典型是 buildx 的 attestation）会让 GHCR 的
    # OS/Arch 页多出一个 unknown/unknown。构建已关 provenance，这里再兜一次底。
    unknown=$(docker buildx imagetools inspect --raw "$PRIMARY" 2>/dev/null \
        | python3 -c '
import json, sys
try:
    data = json.load(sys.stdin)
except Exception:
    print(0)
    raise SystemExit
n = 0
for item in data.get("manifests") or []:
    if (item.get("platform") or {}).get("architecture") in (None, "", "unknown"):
        n += 1
print(n)
' 2>/dev/null || echo "")
    if [ -n "$unknown" ] && [ "$unknown" != "0" ]; then
        log "WARN: $PRIMARY 索引里有 $unknown 个没有平台的条目（attestation？），GHCR 会显示 unknown/unknown"
    fi
fi

log "完成 $PRIMARY"
