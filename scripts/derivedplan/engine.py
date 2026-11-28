"""派生矩阵的解析引擎。

输入：上游清单（基础镜像真相）+ `specs/` 下的工具链声明。
输出：人类可读的构建计划、Actions 矩阵。

同构于 docker-images：四个维度都允许留空放大范围，`--max-jobs` 是护栏，
未知取值直接报错并列出可选值，不做“猜一个”的降级。
"""

import json
import os
import sys

from . import api, manifest
from .api import DEFAULT_MAX_JOBS, die, image_ref, staging_tag, tokens, warn


# ---------------------------------------------------------------- 工具链
def load_tools():
    """`specs/` 自动发现：一个工具链一个文件，新增不需要登记。"""
    from .specs import load_specs

    return load_specs()


def wanted_tools(tools, value):
    requested = tokens(value)
    known = [tool.name for tool in tools]
    if not requested:
        return list(tools)
    unknown = [item for item in requested if item not in known]
    if unknown:
        die("未知派生变体：%s（可选：%s）" % (" ".join(unknown), " ".join(known)))
    return [tool for tool in tools if tool.name in requested]


# ---------------------------------------------------------------- 基础目标
def filter_bases(targets, distro_tokens, suite_tokens):
    """按 distro / suite 收窄上游目标；suite 也接受清单里的别名（系列号、latest）。"""
    kept = targets
    if distro_tokens:
        known = sorted({item.distro for item in kept})
        unknown = [item for item in distro_tokens if item not in known]
        if unknown:
            die("清单里没有这些发行版：%s\n可用的：%s"
                % (" ".join(unknown), " ".join(known) or "（空）"))
        kept = [item for item in kept if item.distro in distro_tokens]

    if suite_tokens:
        picked = [item for item in kept
                  if any(tok in item.tags or tok == item.suite for tok in suite_tokens)]
        if not picked:
            names = sorted({"%s:%s" % (item.distro, item.suite) for item in kept})
            die("套件过滤没有匹配到任何基础镜像：%s\n可选值：%s"
                % (" ".join(suite_tokens), " ".join(names)))
        kept = picked
    return kept


def candidate_bases(tool, targets):
    """该工具链能在这份清单上用哪些底座。

    只有“族被支持 + 变体名匹配”的目标才算：Alpine 的 wsl 是加工产物，不是可派生底座。
    """
    return [item for item in targets
            if item.family in tool.families
            and item.variant == tool.base_variant_for(item.family)]


def known_arch_tokens(bases):
    """可用于 --arch 的写法：发行版架构名 + docker 平台里的架构名（amd64 / arm / 386 …）。"""
    known = set()
    for base in bases:
        known.update(base.arches)
        for arch in base.arches:
            parts = base.platform_for(arch).split("/")
            if len(parts) > 1:
                known.add(parts[1])
    return known


def resolve_arches(base, arch_tokens):
    """把 --arch 解析成该底座真实的架构名（amd64 在 Alpine 上等于 x86_64）。"""
    if not arch_tokens:
        return list(base.arches)
    kept = []
    for token in arch_tokens:
        if token in base.arches:
            kept.append(token)
            continue
        kept += [arch for arch in base.arches
                 if base.platform_for(arch).split("/")[1:2] == [token]]
    return [arch for arch in base.arches if arch in kept]


def build_jobs(tools, bases, arch_tokens, registry, owner):
    jobs = []
    for tool in tools:
        for base in candidate_bases(tool, bases):
            dockerfile = tool.dockerfile_for(base.family)
            if not dockerfile:
                warn("%s 不支持 %s 族，跳过 %s/%s"
                     % (tool.name, base.family, base.distro, base.suite))
                continue
            arches = resolve_arches(base, arch_tokens)
            if not arches:
                warn("%s/%s 没有请求的架构，跳过 %s" % (base.distro, base.suite, tool.name))
                continue
            tags = [image_ref(tool.name, base.suite, registry, owner)]
            if base.latest_alias:
                # 上游别名（latest/lts）指向的套件才移动 `<tool>:<distro>`
                tags.append(image_ref(tool.name, base.distro, registry, owner))
            jobs.append(api.Job(
                tool=tool,
                base=base,
                arches=arches,
                dockerfile=dockerfile,
                tags=tags,
                staging=image_ref(tool.name, staging_tag(base.suite), registry, owner),
            ))
    jobs.sort(key=lambda job: (job.tool.order, job.base.distro, job.base.suite))
    return jobs


# ---------------------------------------------------------------- 输出
def describe(jobs):
    lines = []
    for job in jobs:
        extra = ["%s 底座 %s" % (job.base.family, job.base.variant)]
        if job.reuse:
            extra.append("官方 %d 个架构，本次只重建 %d 个（合并已发布索引）"
                         % (len(job.base.arches), len(job.arches)))
        if len(job.tags) > 1:
            extra.append("别名 %s" % job.tags[1].rsplit(":", 1)[1])
        lines.append("  %-26s %-40s %s  [%s]"
                     % (job.name, " ".join(job.arches), job.dockerfile,
                        "；".join(extra)))
    return lines


def run(args, tools, head, bases):
    """主流程：四维过滤 → 护栏 → 计划 / 矩阵。"""
    selected_tools = wanted_tools(tools, args.variant)
    bases = filter_bases(bases, tokens(args.distro), tokens(args.suite))
    arch_tokens = tokens(args.arch)

    known = known_arch_tokens(bases)
    unknown_arches = [item for item in arch_tokens if item not in known]
    if unknown_arches:
        die("这些架构在选中的底座里不存在：%s\n可用的：%s"
            % (" ".join(unknown_arches), " ".join(sorted(known))))

    jobs = build_jobs(selected_tools, bases, arch_tokens, args.registry, args.owner)
    if not jobs:
        # 说清楚是“族不支持”还是“清单里没有底座”，否则用户只能猜
        detail = []
        for tool in selected_tools:
            supported = "/".join(tool.families)
            seen = sorted({"%s(%s)" % (item.distro, item.family) for item in bases})
            detail.append("%s 只支持 %s 族，清单里选中的底座是 %s"
                          % (tool.name, supported, " ".join(seen) or "（空）"))
        die("没有任何可构建的派生目标\n  " + "\n  ".join(detail))

    if len(jobs) > args.max_jobs and not args.confirm:
        print("", file=sys.stderr)
        print("计划范围超过护栏（%d > %d 个任务）：" % (len(jobs), args.max_jobs),
              file=sys.stderr)
        for job in jobs:
            print("  %s（%d 个架构）" % (job.name, len(job.arches)), file=sys.stderr)
        die("范围过大，请缩小四元组（例如补 --distro/--suite/--arch），"
            "或确需大范围时打开 confirm")

    print("派生构建计划（四元组：distro-suite-arch-variant；variant = 派生变体）")
    print("  基础清单：%s，%d 个目标，生成于 %s"
          % (args.manifest or "（未提供，按命名约定推断）", head["count"],
             head.get("generated") or "-"))
    print("  范围：variant=%s distro=%s suite=%s arch=%s"
          % (" ".join(tool.name for tool in selected_tools),
             " ".join(tokens(args.distro)) or "all",
             " ".join(tokens(args.suite)) or "all",
             " ".join(arch_tokens) or "all"))
    print("  目标 %d 个：" % len(jobs))
    for line in describe(jobs):
        print(line)

    entries = [job.entry() for job in jobs]
    if args.github_output:
        path = os.environ.get("GITHUB_OUTPUT")
        if not path:
            warn("没有 GITHUB_OUTPUT，跳过输出（本地预览模式）")
        else:
            with open(path, "a", encoding="utf-8") as handle:
                handle.write("matrix=%s\n" % json.dumps({"include": entries},
                                                        separators=(",", ":")))
                handle.write("count=%d\n" % len(entries))
                handle.write("platforms=%s\n" % " ".join(
                    sorted({p for job in jobs for p in job.platforms})))
    else:
        print("\n--json--")
        print(json.dumps({"include": entries}, indent=2, ensure_ascii=False))
    return 0


def list_tools(tools):
    """`--list-tools`：新增工具链时一张表看全。"""
    print("已注册的派生变体（specs/ 自动发现）")
    for tool in tools:
        families = " ".join(
            "%s→%s（%s）" % (family, tool.base_variant_for(family), path)
            for family, path in tool.dockerfiles.items())
        print("  %-8s %s%s" % (tool.name, families, ("  [%s]" % tool.note) if tool.note else ""))
    return 0


def load_bases(args):
    if not args.manifest:
        die("需要 --manifest <base-images.json>（上游 docker-images 的清单）。\n"
            "本地生成：cd ../docker-images && python3 scripts/build-plan.py "
            "--manifest base-images.json\n"
            "Actions：下载 docker-images 运行产物 base-images（工作流默认自动下载）")
    head, bases = manifest.load(args.manifest)
    return head, bases


__all__ = ["DEFAULT_MAX_JOBS", "load_tools", "load_bases", "run", "list_tools",
           "build_jobs", "candidate_bases"]
