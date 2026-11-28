"""读上游 docker-images 的 `base-images.json`。

清单是本仓库唯一的基础镜像来源：发行版、套件、架构、平台串都以它为准。这里只做两件事
——校验结构、把目标整理成 `BaseTarget`，不做任何筛选（筛选在 engine 里）。
"""

import json

from .api import BaseTarget, die, warn


def _guess_family(item):
    """兼容没有 family 字段的旧清单：按基础变体名反推包管理器族。"""
    variant = item.get("variant", "")
    if variant in ("minirootfs",) or item.get("kind", "").startswith("alpine"):
        return "apk"
    return "deb"


def load(path):
    """返回 (清单头信息, [BaseTarget])。清单读不出来就是硬错误，不降级。"""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except OSError as exc:
        die("读不到基础镜像清单 %s：%s\n先用 docker-images 生成：\n"
            "  python3 scripts/build-plan.py --manifest base-images.json\n"
            "或从 Actions 下载 artifact（名字 base-images）" % (path, exc))
    except ValueError as exc:
        die("基础镜像清单 %s 不是合法 JSON：%s" % (path, exc))

    if data.get("schema") != 1:
        die("清单 %s 的 schema=%r，本仓库只认 schema: 1（重新生成一份）"
            % (path, data.get("schema")))
    items = data.get("targets") or []
    if not items:
        die("清单 %s 里没有任何 targets" % path)

    aliases = set()
    for key in ("latest", "lts"):
        aliases.update((data.get("aliases") or {}).get(key) or [])

    targets = []
    missing_family = 0
    for item in items:
        family = item.get("family")
        if not family:
            family = _guess_family(item)
            missing_family += 1
        tags = list(item.get("tags") or [])
        targets.append(BaseTarget(
            distro=item.get("distro", ""),
            family=family,
            suite=item.get("suite", ""),
            variant=item.get("variant", ""),
            kind=item.get("kind", ""),
            image=item.get("image", ""),
            tags=tags,
            arches=list(item.get("arches") or []),
            platforms=dict(item.get("platforms") or {}),
            # 上游把“官方最新”标在两种地方：目标的 tags 里有 latest（Alpine），
            # 或顶层 aliases.latest 里点名了 distro:suite（Debian/Ubuntu）
            latest_alias=("latest" in tags
                          or ("%s:%s" % (item.get("distro", ""), item.get("suite", ""))) in aliases),
        ))
    if missing_family:
        warn("清单里有 %d 个目标没有 family 字段（旧版清单），已按基础变体名推断；"
             "重新生成清单可消除这条警告" % missing_family)

    head = {
        "schema": data.get("schema"),
        "generated": data.get("generated", ""),
        "registry": data.get("registry", ""),
        "aliases": data.get("aliases") or {},
        "count": len(targets),
    }
    return head, targets
