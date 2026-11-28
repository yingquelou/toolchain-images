"""node 运行时（node + npm + pnpm）。

镜像名沿用已发布的 `ghcr.io/yingquelou/node`，标签从固定的 `alpine` 变成套件号
（`node:3.24.4`）；`node:alpine` 保留为「该发行版最新套件」的别名。

只有 apk 族：Debian/Ubuntu 仓库里的 node 版本落后，pnpm 还要 npm -g 装，真要做 deb 版
应该走 NodeSource 或官方 tarball，那是另一个取舍，暂不放进矩阵。
"""

from ..api import Tool

TOOL = Tool(
    name="node",
    order=30,
    dockerfiles={
        "apk": "docker/node/apk.Dockerfile",
    },
    note="只有 apk 族",
)
