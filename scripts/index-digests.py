#!/usr/bin/env python3
"""从 `docker buildx imagetools inspect --raw` 的输出里取出清单引用。

用途：把「已发布索引」和「本次构建出来的索引」按平台拼起来，重新合成一个索引。
输出每行一个 `repo@sha256:...`（直接喂给 `imagetools create`），这样可以跨索引搬运
manifest，不用为了重建一个架构就留一堆 `<tag>-<arch>` 标签。

用法：
  docker buildx imagetools inspect --raw ghcr.io/yingquelou/gcc:3.24.4 \\
    | python3 scripts/index-digests.py --repo ghcr.io/yingquelou/gcc \\
        --exclude-platforms linux/amd64,linux/arm64
"""

import argparse
import json
import sys


def platform_of(manifest):
    """索引条目里描述的平台串；attestation 之类没有 platform 的返回空串。"""
    info = manifest.get("platform") or {}
    parts = [info.get("os", ""), info.get("architecture", "")]
    if info.get("variant"):
        parts.append(info["variant"])
    if not all(parts[:2]):
        return ""
    return "/".join(parts)


def main(argv):
    parser = argparse.ArgumentParser(description="列出索引里的 manifest 引用")
    parser.add_argument("--repo", required=True, help="镜像仓库（不含标签）")
    parser.add_argument("--exclude-platforms", default="",
                        help="逗号分隔，跳过这些平台（本次要重建的）")
    parser.add_argument("--list-platforms", action="store_true",
                        help="改为打印平台串（核对用）")
    args = parser.parse_args(argv)

    try:
        data = json.load(sys.stdin)
    except ValueError as exc:
        print("输入不是 JSON：%s" % exc, file=sys.stderr)
        return 2

    # 单平台 manifest 没有 manifests 字段：当作只有一个条目
    if "manifests" not in data:
        ref = data.get("config", {}).get("digest") or data.get("digest", "")
        if args.list_platforms:
            print(platform_of(data))
        elif ref:
            print("%s@%s" % (args.repo, ref))
        return 0

    excluded = {item for item in args.exclude_platforms.split(",") if item}
    for item in data.get("manifests") or []:
        platform = platform_of(item)
        if not platform or platform.startswith("unknown"):
            continue
        if platform in excluded:
            continue
        if args.list_platforms:
            print(platform)
        else:
            print("%s@%s" % (args.repo, item["digest"]))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
