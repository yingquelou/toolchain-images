#!/usr/bin/env python3
"""列出一个镜像引用背后的 manifest 引用，用于按平台重新合成索引。

用途：把「已发布索引」和「本次构建出来的索引」按平台拼起来，重新合成一个索引。
输出每行一个 `repo@sha256:...`（直接喂给 `imagetools create`），这样可以跨索引搬运
manifest，不用为了重建一个架构就留一堆 `<tag>-<arch>` 标签。

两种输入都要能处理，因为「单平台构建」推上去的是单个 manifest 而不是索引
（buildx 关掉 provenance 之后不会再顺手塞一条 attestation 把结果变成索引）：

- 索引：按 platform 逐个列出，跳过 unknown/unknown（attestation 占位）与要重建的平台
- 单 manifest：只有一条，平台从镜像配置里读；要重建它就不输出

用法：
  python3 scripts/index-digests.py --ref ghcr.io/yingquelou/gcc:3.24.4 \\
      --exclude-platforms linux/amd64
"""

import argparse
import json
import subprocess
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


def inspect(ref, template):
    """跑一次 imagetools inspect；返回解析后的 JSON，失败返回 None。"""
    try:
        proc = subprocess.run(
            ["docker", "buildx", "imagetools", "inspect", ref, "--format", template],
            capture_output=True, text=True, check=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = getattr(exc, "stderr", "") or str(exc)
        print("读取 %s 失败：%s" % (ref, detail.strip()), file=sys.stderr)
        return None
    try:
        return json.loads(proc.stdout)
    except ValueError:
        print("%s 的输出不是 JSON" % ref, file=sys.stderr)
        return None


def describe(ref, excluded, list_platforms, repo):
    """把 ref 摊平成 [(platform, repo@digest)]，跳过要排除的平台与 unknown。"""
    data = inspect(ref, "{{json .Manifest}}")
    if data is None:
        return None

    if "manifests" in data:
        entries = []
        for item in data.get("manifests") or []:
            platform = platform_of(item)
            if not platform or platform.startswith("unknown"):
                continue
            entries.append((platform, item["digest"]))
    else:
        # 单 manifest：digest 就是这一条，平台得看镜像配置
        image = inspect(ref, "{{json .Image}}") or {}
        parts = [image.get("os") or "", image.get("architecture") or ""]
        if image.get("variant"):
            parts.append(image["variant"])
        platform = "/".join(parts) if all(parts[:2]) else ""
        entries = [(platform, data["digest"])]

    for platform, digest in entries:
        if platform and platform in excluded:
            continue
        if list_platforms:
            print(platform or "(unknown)")
        else:
            print("%s@%s" % (repo, digest))
    return 0


def main(argv):
    parser = argparse.ArgumentParser(description="列出镜像引用背后的 manifest 引用")
    parser.add_argument("--ref", help="要读的镜像引用（含标签）；不给则从 stdin 读索引 JSON")
    parser.add_argument("--repo", help="镜像仓库（不含标签）；默认取 --ref 去掉标签")
    parser.add_argument("--exclude-platforms", default="",
                        help="逗号分隔，跳过这些平台（本次要重建的）")
    parser.add_argument("--list-platforms", action="store_true",
                        help="改为打印平台串（核对用）")
    args = parser.parse_args(argv)

    excluded = {item for item in args.exclude_platforms.split(",") if item}

    if args.ref:
        # 既支持 tag（ghcr.io/o/img:tag）也支持按 digest（ghcr.io/o/img@sha256:...）
        head = args.ref.split("@", 1)[0]
        repo = args.repo or head.rsplit(":", 1)[0]
        if "/" not in repo:
            print("--ref 需要带仓库名（例如 ghcr.io/owner/image:tag）", file=sys.stderr)
            return 2
        return describe(args.ref, excluded, args.list_platforms, repo)

    if not args.repo:
        parser.error("从 stdin 读入时需要 --repo")
    try:
        data = json.load(sys.stdin)
    except ValueError as exc:
        print("输入不是 JSON：%s" % exc, file=sys.stderr)
        return 2
    if "manifests" not in data:
        print("输入不是多架构索引；改传 --ref（自动区分索引与单 manifest）", file=sys.stderr)
        return 2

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
