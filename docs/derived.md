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

## 4. 只重建部分架构：按 digest 合并

`docker buildx build --platform` 一次可以推多架构索引，但重新构建子集时直接推会丢掉
没重建的平台。所以：

- **全量**（本次架构 = 上游 `arches`）：一次 buildx 构建直接推最终标签，别名一起打；
- **增量**（只重建部分架构）：把本次结果**按 digest**推上去（`push-by-digest=true`，
  不占任何标签，digest 从 `--metadata-file` 里取），读出它的平台引用，再把已发布索引里
  **本次没重建**的平台引用一起 `imagetools create` 成最终索引。

早先这里用的是稳定的 `staging-<suite>` 标签，问题是这个内部名字会永久留在包的版本列表里
（GHCR 没有“只删标签”的接口，而它的清单又被最终索引引用着，删不掉）。改成按 digest 推
之后，中间结果从头到尾不占标签：构建成功它就是最终索引里的一层，构建失败或平台被替换掉
时，它变成无标签无引用的孤儿版本，由 [registry-gc.py](#7-注册表回收) 回收。
上游 `oci-rootfs-layout.py --merge` 是同一个思路（直接合成 OCI layout 再 `skopeo copy --all`）。

两处构建都带 `--provenance=false --sbom=false`。buildx 默认会往索引里塞一条
`platform: unknown/unknown` 的 attestation 清单，GHCR 的 OS/Arch 页会把它当成第二个
“平台”显示，`docker buildx imagetools inspect` 也会多一行；本仓库的镜像不需要这些
证明（底座与来源都由清单和标签表达），所以一律关掉。合并时 `index-digests.py` 也会
跳过 `unknown` 条目，即使上游索引里残留了 attestation 也不会被继承。

副作用要记住：关掉 provenance 之后，**单平台构建推上去的是单个 manifest 而不是索引**
（以前那条 attestation 顺带把结果撑成了索引）。所以 `index-digests.py` 走 `--ref`
读引用，索引按 platform 逐条列、单 manifest 平台从镜像配置读，两种形态都不会解析错；
写死在“一定是索引”上会直接挂掉单架构发布。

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

## 6. 发布被 GHCR 拒了怎么办

`buildx --push` 报下面两种错，原因是**包**的授权，不是工作流写错了：

| 报错 | 原因 | 处理 |
| --- | --- | --- |
| `denied: installation not allowed to Write organization package` | 工作流令牌没有 `packages: write` | 工作流已声明该权限；若仍出现，检查仓库 Settings → Actions → Workflow permissions 是否被组织策略限制 |
| `denied: permission_denied: write_package` | 令牌有 `packages: write`，但**这个包**没给本仓库的 Actions 写权限（包是早先用个人令牌 `docker push` 建出来的，不会自动授权给工作流） | 二选一：① 包的 Settings → Manage Actions access 里把 `compiler-images` 加为 Write；② 配仓库 secret `GHCR_TOKEN`（PAT，至少 `write:packages`），工作流会优先用它 |

第二种是“旧包 + 新 CI”的典型坑：`gcc` / `clang` / `node` 三个包是手工推的，所以第一次
在 Actions 里发布会被拒一次。换一个全新的包名（例如 `gcc2`）不会有这个问题，因为由工作流
创建的包会自动把该仓库加进访问列表。

## 7. 注册表回收

多架构镜像在 GHCR 里是「索引 + 若干子清单」，子清单没有标签；加上增量构建产生的中间
结果，包版本列表会攒下一堆看不见的版本。回收逻辑只有一份，在上游
`docker-images/scripts/registry-gc.py`：从真实标签出发沿索引递归展开，走得到的保留，
其余删除（只带内部标签 `staging-` 的也算其余）。

本仓库的 `gc.yml` 用 `actions/checkout` 的 `sparse-checkout: scripts` 取上游脚本，
包名来自 `derived-plan.py --list-packages`，所以新增变体自动纳入回收。每周一自动盘点，
发现孤儿会在 Actions 上打 warning；真删在工作流里勾 `apply`（需要 `GHCR_TOKEN`——工作流
令牌没有 `delete:packages`，删用户级包的版本会 404），或本地跑同一条命令。
