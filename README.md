# 工具链镜像

在 [docker-images](https://github.com/yingquelou/docker-images) 发布的发行版基础镜像之上装好
工具链的**派生镜像**，发布在 `ghcr.io/yingquelou/<工具名>`，一个工具一个包；当前覆盖
`gcc`、`clang`、`node`。

底座、套件、架构全部跟随上游：`gcc:3.24.4` 就是「alpine 3.24.4 minirootfs + gcc」，
平台与那个底座完全同构。

## 镜像

| 包 | 内容 | 标签 | 底座 |
| --- | --- | --- | --- |
| `ghcr.io/yingquelou/gcc` | gcc + binutils + make 等 | `<suite>`、`<distro>` | Alpine、Debian 系 |
| `ghcr.io/yingquelou/clang` | clang + lld + make 等 | `<suite>`、`<distro>` | Alpine、Debian 系 |
| `ghcr.io/yingquelou/node` | node + npm + pnpm | `<suite>`、`<distro>` | 只有 Alpine |

## 标签语义

- **`<suite>`**：底座的套件号或版本，如 `gcc:3.24.4`（alpine 3.24.4）、`gcc:bookworm`。
  精确引用用这个。
- **`<distro>`**：该发行版**最新套件**的别名，如 `gcc:alpine`、`gcc:debian`。别名只在
  上游把该发行版的 `latest` 移过去时才前进，不会因为重建旧套件而回退。

## 拉取与运行

```bash
# Alpine 底座（CMD 为 sh）
docker run --rm -it ghcr.io/yingquelou/gcc:3.24.4 gcc --version
docker run --rm -it ghcr.io/yingquelou/node:alpine node -v

# Debian 底座
docker run --rm -it --platform linux/arm64 ghcr.io/yingquelou/clang:bookworm clang --version
```

## 注意事项

- **平台跟底座一致**：底座没有的架构这里也没有。`gcc:alpine` 是 Alpine 官方全部 9 个架构，
  `gcc:bookworm` 是 Debian bookworm 的 8 个架构。
- **node 只有 Alpine 底座**：Debian / Ubuntu 仓库里的 node 版本明显落后，pnpm 还得 `npm -g`
  装；要 deb 版应该走 NodeSource 或官方 tarball，那是另一套取舍，暂不在矩阵里。
- 镜像是「底座 + 工具链」，没有额外瘦身，体积明显大于同名底座。

## 维护者

构建范围同样由四元组 `<distro>-<suite>-<arch>-<variant>` 控制，`variant` 在这里是
`gcc` / `clang` / `node`；底座与平台串一律从上游清单 `base-images.json` 解析，本仓库不维护
第二份发行版清单。开发流程、Actions、加新变体见
[docs/development.md](https://github.com/yingquelou/compiler-images/blob/master/docs/development.md)；
增量发布与索引合并的取舍见
[docs/derived.md](https://github.com/yingquelou/compiler-images/blob/master/docs/derived.md)。
