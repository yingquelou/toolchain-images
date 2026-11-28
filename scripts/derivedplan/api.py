"""派生镜像（下游）的公共类型与工具。

本仓库只做一件事：在 docker-images 发布的基础镜像之上装工具链，再按四元组发布。
四元组和上游完全同构（`<distro>-<suite>-<arch>-<variant>`），区别只在 `variant`
这一维：上游是基础镜像形态（rootfs/minirootfs/wsl），这里是派生变体（gcc/clang/nodejs）。

由此得到两条硬约束，脚本里不再重复判断：

1. 基础镜像的**存在性**以上游清单（`build-images` 的 `--manifest`）为准，本仓库不自己
   枚举发行版/套件/架构；
2. 能不能在某类底座上派生，由 `Tool.families` 声明（`apk` / `deb`），不看发行版名——
   上游新增一个 deb 系发行版时，已有工具链自动可用。
"""

import os
import sys
from dataclasses import dataclass, field
from typing import Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DEFAULT_REGISTRY = os.environ.get("IMAGE_REGISTRY", "ghcr.io")
DEFAULT_OWNER = os.environ.get("IMAGE_OWNER", "yingquelou")

# 大范围护栏：一次误触发不该把 60 个 job 跑起来
DEFAULT_MAX_JOBS = 20

# 包管理器族 → 默认从哪个基础变体派生。上游的 wsl 之类是加工产物，不是可派生底座。
FAMILY_BASE_VARIANT = {
    "apk": "minirootfs",
    "deb": "rootfs",
}

# 没有清单时的兜底翻译（清单里的 platforms 才是权威，这里只服务本地试跑）。
# armhf 的差异按发行版区分不了，所以兜底表刻意只覆盖没有歧义的架构。
FALLBACK_PLATFORMS = {
    "amd64": "linux/amd64",
    "x86_64": "linux/amd64",
    "i386": "linux/386",
    "x86": "linux/386",
    "arm64": "linux/arm64",
    "aarch64": "linux/arm64",
    "armv7": "linux/arm/v7",
    "riscv64": "linux/riscv64",
    "s390x": "linux/s390x",
    "ppc64le": "linux/ppc64le",
    "loong64": "linux/loong64",
    "loongarch64": "linux/loongarch64",
}


def log(message):
    print(message)


def warn(message):
    print("WARN: %s" % message, file=sys.stderr)


def die(message):
    print("ERROR: %s" % message, file=sys.stderr)
    sys.exit(1)


def tokens(value):
    """空格/逗号分隔的输入统一拆成列表。"""
    if not value:
        return []
    return [item for item in value.replace(",", " ").split() if item]


@dataclass(frozen=True)
class Tool:
    """一个派生变体（四元组的最后一维）。

    name          变体名，也是镜像名：`ghcr.io/<owner>/<name>:<suite>`
    dockerfiles   包管理器族 → Dockerfile 路径。族决定安装命令（apk / apt），
                  所以按族分文件，而不是在 Dockerfile 里写 if
    base_variants 族 → 需要的上游基础变体，缺省取 FAMILY_BASE_VARIANT
    families      支持哪些族；不在列表里的底座会跳过（显式点名时报错）
    order         计划表与矩阵排序
    note          计划表头的补充说明
    """

    name: str
    dockerfiles: dict
    order: int = 100
    base_variants: dict = field(default_factory=dict)
    note: str = ""

    @property
    def families(self):
        return tuple(self.dockerfiles)

    def dockerfile_for(self, family):
        return self.dockerfiles.get(family, "")

    def base_variant_for(self, family):
        return self.base_variants.get(family) or FAMILY_BASE_VARIANT.get(family, "rootfs")


@dataclass
class BaseTarget:
    """上游清单里的一个基础镜像目标（已按变体过滤后的一层底座）。"""

    distro: str
    family: str
    suite: str
    variant: str
    kind: str
    image: str
    tags: Sequence[str]
    arches: Sequence[str]
    platforms: dict
    latest_alias: bool = False

    def platform_for(self, arch):
        return self.platforms.get(arch) or FALLBACK_PLATFORMS.get(arch, "linux/%s" % arch)


@dataclass
class Job:
    """一次具体的派生构建：工具 × 基础目标 × 一组架构。

    一个 job 就是一次 `docker buildx build`：同一套件下多个架构在同一次构建里完成，
    不会为每个架构留一个 `<tag>-<arch>` 标签（上游也是这个取舍）。
    """

    tool: Tool
    base: BaseTarget
    arches: Sequence[str]
    dockerfile: str
    tags: Sequence[str]
    staging: str

    @property
    def platforms(self):
        return [self.base.platform_for(arch) for arch in self.arches]

    @property
    def reuse(self):
        """只重建部分架构时必须合并已发布索引，否则标签会丢掉其余平台。"""
        return bool(self.arches) and set(self.arches) != set(self.base.arches)

    @property
    def name(self):
        return "%s/%s/%s" % (self.tool.name, self.base.distro, self.base.suite)

    def entry(self):
        """矩阵条目的字段与 `.github/workflows/derived.yml` 一一对应。"""
        return {
            "name": self.name,
            "variant": self.tool.name,
            "distro": self.base.distro,
            "family": self.base.family,
            "suite": self.base.suite,
            "base_variant": self.base.variant,
            "base_image": self.base.image,
            "arches": " ".join(self.arches),
            "platforms": " ".join(self.platforms),
            "dockerfile": self.dockerfile,
            "tags": " ".join(self.tags),
            "staging": self.staging,
            "reuse": self.reuse,
        }


def image_ref(tool_name, tag, registry=DEFAULT_REGISTRY, owner=DEFAULT_OWNER):
    return "%s/%s/%s:%s" % (registry, owner, tool_name, tag)


def staging_tag(suite):
    """合并中间产物用的稳定标签名（每次覆盖同一个，不会无限膨胀）。"""
    return "staging-%s" % suite
