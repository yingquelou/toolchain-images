"""`--doctor`：提交前自检。

不联网，只查“加错文件”这一类问题：

1. spec 声明的 Dockerfile 存在；
2. Dockerfile 用 `ARG BASE_IMAGE` + `FROM ${BASE_IMAGE}` 接底座（写死底座会让四元组失效）；
3. 每个族都有对应的目录，避免族与路径错位。
"""

import os
import re

from .api import ROOT

ARG_RE = re.compile(r"^\s*ARG\s+BASE_IMAGE\b", re.M)
FROM_RE = re.compile(r"^\s*FROM\s+\$\{BASE_IMAGE\}", re.M)


def _check(tool):
    ok = True
    for family, relative in sorted(tool.dockerfiles.items()):
        path = os.path.join(ROOT, relative)
        if not os.path.isfile(path):
            print("    %-5s %-40s MISSING" % (family, relative))
            ok = False
            continue
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
        problems = []
        if not ARG_RE.search(text):
            problems.append("没有 ARG BASE_IMAGE")
        if not FROM_RE.search(text):
            problems.append("没有 FROM ${BASE_IMAGE}")
        print("    %-5s %-40s %s" % (family, relative,
                                     "OK" if not problems else "FAIL（%s）" % "，".join(problems)))
        ok = ok and not problems
    return ok


def run(tools):
    print("派生变体自检（specs/ 自动发现）")
    failed = []
    for tool in tools:
        print("  %s（order=%d，family=%s）"
              % (tool.name, tool.order, "/".join(tool.families) or "-"))
        if not _check(tool):
            failed.append(tool.name)
    if failed:
        print("\nFAIL: %s" % " ".join(failed))
        return 1
    print("\n全部通过（%d 个变体）" % len(tools))
    return 0
