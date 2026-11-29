"""派生构建计划的 CLI。

四元组与上游 docker-images 同构，只是 `variant` 这一维是派生变体（gcc/clang/nodejs）：

    python3 scripts/derived-plan.py --manifest base-images.json \\
        --distro alpine --suite 3.24 --arch x86_64 --variant gcc

留空的维度等于放大范围（`--max-jobs` 是护栏）。基础镜像（发行版、套件、架构、平台串）
一律来自上游清单，本仓库不维护第二份。
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from derivedplan import engine  # noqa: E402
from derivedplan.api import (  # noqa: E402
    DEFAULT_MAX_JOBS, DEFAULT_OWNER, DEFAULT_REGISTRY)


def main(argv):
    tools = engine.load_tools()
    parser = argparse.ArgumentParser(
        description="在 docker-images 的基础镜像之上解析派生构建范围",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--manifest", default="",
                        help="上游 docker-images 的 base-images.json（必需，除 --list-tools/--doctor）")
    parser.add_argument("--distro", default="", help="基础发行版，留空=清单里全部")
    parser.add_argument("--suite", default="", help="套件/版本或清单别名（3.24 / latest），留空=全部")
    parser.add_argument("--arch", default="",
                        help="架构，留空=该套件全部；也接受 docker 写法（amd64 = alpine 的 x86_64）")
    parser.add_argument("--variant", default="",
                        help="派生变体（取值见 --list-tools），留空=全部")
    parser.add_argument("--registry", default=DEFAULT_REGISTRY, help="镜像仓库")
    parser.add_argument("--owner", default=DEFAULT_OWNER, help="镜像命名空间")
    parser.add_argument("--github-output", action="store_true",
                        help="把矩阵写入 $GITHUB_OUTPUT")
    parser.add_argument("--confirm", action="store_true",
                        help="确认本次计划超过 --max-jobs 阈值")
    env_max = os.environ.get("MAX_JOBS", "").strip()
    parser.add_argument("--max-jobs", type=int,
                        default=int(env_max) if env_max.isdigit() else DEFAULT_MAX_JOBS,
                        help="大范围护栏：任务数超过该值需要 --confirm（默认 %d）" % DEFAULT_MAX_JOBS)
    parser.add_argument("--list-tools", action="store_true", help="列出派生变体后退出")
    parser.add_argument("--list-packages", action="store_true",
                        help="只打印包名（每个变体一行），给 registry-gc 之类用")
    parser.add_argument("--doctor", action="store_true", help="自检 Dockerfile 后退出")
    args = parser.parse_args(argv)

    if args.list_packages:
        for tool in tools:
            print(tool.name)
        return 0
    if args.list_tools:
        return engine.list_tools(tools)
    if args.doctor:
        from derivedplan import doctor

        return doctor.run(tools)

    head, bases = engine.load_bases(args)
    return engine.run(args, tools, head, bases)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
