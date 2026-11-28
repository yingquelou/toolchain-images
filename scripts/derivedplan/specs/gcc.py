"""gcc / C++ 工具链（build-base + cmake + ninja）。

两个族的安装命令没法共享（apk / apt），所以一族一个 Dockerfile；族名来自上游清单的
`family` 字段，因此上游新增同族的发行版会自动出现在本变体的矩阵里，不用改这里。
"""

from ..api import Tool

TOOL = Tool(
    name="gcc",
    order=10,
    dockerfiles={
        "apk": "docker/gcc/apk.Dockerfile",
        "deb": "docker/gcc/deb.Dockerfile",
    },
    note="C/C++ 工具链；apk 用 doas，deb 用 sudo",
)
