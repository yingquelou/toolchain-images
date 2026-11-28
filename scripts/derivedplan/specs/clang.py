"""clang / LLVM 工具链（clang + clang-dev + clang-extra-tools + cmake + ninja）。

与 gcc 变体互不依赖：每个变体都从上游基础镜像重建，所以可以只重建某一个变体的
某一个架构，不用先跑另一个。
"""

from ..api import Tool

TOOL = Tool(
    name="clang",
    order=20,
    dockerfiles={
        "apk": "docker/clang/apk.Dockerfile",
        "deb": "docker/clang/deb.Dockerfile",
    },
)
