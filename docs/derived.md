# 派生镜像怎么接上游

本文是 [docker-images/docs/derivatives.md](../../docker-images/docs/derivatives.md) 的
落地实现说明：上游定义契约，这里说明本仓库怎么消费它、以及做了哪些取舍。

## 1. 消费哪些字段

`base-images.json`（上游 `--manifest` 产出）里，本仓库只读这些：

| 字段 | 用途 |
| --- | --- |
| `targets[].image` | 底座引用，作为 `--build-arg BASE_IMAGE` 传给 Dockerfile |
| `targets[].tags` | `latest` 在里面 → 该套件是上游最新版，才移动 `<variant>:<distro>` 别名 |
| `targets[].arches` | 本次可构建的架构全集；只重建子集时走增量合并 |
| `targets[].platforms` | 架构名 → OCI 平台串（`x86_64`→`linux/amd64`、`armhf`→`linux/arm/v6`） |
| `targets[].family` | `apk` / `deb`，决定用哪个 Dockerfile、从哪个基础变体派生 |
| `targets[].variant` | 必须等于该族要求的底座形态（`minirootfs` / `rootfs`），否则不是可派生底座 |

因此本仓库**没有任何发行版清单**，也没有架构翻译表：`--arch amd64` 能在 alpine 上命中
`x86_64`，靠的是上游给的 `platforms`；上游把 armhf 在 Alpine 上标成 `linux/arm/v6`，
这里不需要知道这件事。

## 2. 为什么按包管理器族分 Dockerfile

`apk add build-base` 与 `apt-get install build-essential` 没法用一份文件表达（在
Dockerfile 里写 `if` 会把构建逻辑变成脚本）。所以声明的是映射：

```python
Tool(name="gcc", dockerfiles={"apk": "docker/gcc/apk.Dockerfile",
                              "deb": "docker/gcc/deb.Dockerfile"})
```

新增族 = 新增一个键 + 一个文件；新增属于已有族的发行版 = 什么都不用做。这也是
`node` 只有 `apk` 的原因：deb 系的 node 要走 NodeSource 或官方 tarball，与“发行版仓库
装什么用什么”是两种策略，硬塞进同一个 Dockerfile 只会让两边都别扭。

## 3. 标签与别名

一个套件一个多架构标签，别名只在套件是上游最新版时移动：

```
<variant>:<suite>     精确引用，CI 与下游优先用它（gcc:3.24.4）
<variant>:<distro>    别名，跟随上游 latest（gcc:alpine）
```

`<variant>:latest` 故意不做：同一个工具链可能横跨多个发行版，`latest` 到底指哪条线没有
唯一答案。要“最新”请用 `<variant>:<distro>`。

## 4. 只重建部分架构：staging 与合并

`docker buildx build --platform` 一次可以推多架构索引，但重新构建子集时直接推会丢掉
没重建的平台。所以：

- **全量**（本次架构 = 上游 `arches`）：一次 buildx 构建直接推最终标签，别名一起打；
- **增量**（只重建部分架构）：先推到 `<variant>:staging-<suite>`，读出它的平台引用，
  再把已发布索引里**本次没重建**的平台引用一起 `imagetools create` 成最终索引。

`staging-<suite>` 是稳定名字，每次覆盖同一个，不会无限膨胀；代价是每个增量构建过的套件
会多一个与 `<suite>` 内容相同的标签。这是有意的取舍：GHCR 不支持删除被索引引用的清单，
留一个固定名字比每次产生 `<tag>-<arch>` 干净得多。上游 `oci-rootfs-layout.py --merge`
解决的是同一个问题（那边直接合成 OCI layout 再 `skopeo copy --all`，不产生中间标签）。

首次发布时上游索引不存在（404）按“没有要保留的平台”处理，不是错误。

## 5. 与旧形态的差异

| 旧 | 现在 |
| --- | --- |
| `Dockerfile.alpine-clang` / `Dockerfile.alpine-nodejs` 混在一个文件里、多 stage 复用 | `docker/<variant>/<family>.Dockerfile`，一变体一族一文件，互不依赖 |
| `FROM ghcr.io/yingquelou/alpine:latest` 写死 | `ARG BASE_IMAGE` 由构建计划从清单取（套件、架构都跟着四元组走） |
| 只发 `gcc:alpine` / `clang:alpine` / `node:alpine` 单架构 | 每套件一个多架构索引 `:<suite>`，`:<distro>` 保留为别名 |
| `ENTRYPOINT sh`（node）与 `CMD sh`（gcc）不一致 | 统一 `CMD ["/bin/sh"]` |
| compose 里 `platform: linux/x86_64` | 不写平台，交给本机/buildx（`linux/x86_64` 不是合法平台串） |

`node` 的镜像名沿用已发布的 `ghcr.io/yingquelou/node`，只把标签语义从固定的 `alpine`
换成套件号；`node:alpine` 仍然可用（别名），但它现在表示“alpine 的最新套件”。
