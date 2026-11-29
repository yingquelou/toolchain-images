# 开发与维护

本仓库只做 L2 派生镜像：`variant` 维是 `gcc` / `clang` / `node`。基础镜像的发行版、套件、
架构、平台串**一律来自上游清单**（`base-images.json`），本仓库不维护第二份；能不能在某类
底座上派生，按包管理器族（`apk` / `deb`）声明，不看发行版名。

```
gcc/alpine/3.24.4     ← 本仓库：alpine 3.24.4 底座 + gcc 工具链
alpine/3.24.4         ← 上游：alpine 3.24.4 minirootfs（多架构索引）
```

## 快速上手

```bash
# 1. 生成基础镜像清单（在上游仓库里跑，不需要构建）
cd ../base-images && python3 scripts/build-plan.py --distro alpine --manifest base-images.json

# 2. 看当前有哪些派生变体
cd ../toolchain-images
python3 scripts/derived-plan.py --manifest ../base-images/base-images.json --list-tools

# 3. 解析一个四元组
python3 scripts/derived-plan.py --manifest ../base-images/base-images.json \
    --distro alpine --suite 3.24 --arch x86_64 --variant gcc

# 4. 构建（只验证不推送）
MSYS_NO_PATHCONV=1 bash scripts/publish-derived.sh \
    --dockerfile docker/gcc/apk.Dockerfile \
    --base-image ghcr.io/yingquelou/alpine:3.24.4 \
    --platforms "linux/amd64" --tag local/gcc:test --no-push
```

本地用 compose 也可以，`BASE_IMAGE` 默认取上游 alpine 最新版：

```bash
docker compose build gcc                       # 默认底座
BASE_IMAGE=ghcr.io/yingquelou/alpine:3.24.4 docker compose build gcc
```

## 四元组与范围

| 维度 | 本仓库取值 | 留空含义 |
| --- | --- | --- |
| `distro` | 清单里的基础发行版（alpine / debian / ubuntu / deepin …） | 全部 |
| `suite` | 套件/版本或清单别名（`3.24`、`latest`） | 全部 |
| `arch` | 架构名，也接受 docker 写法（`amd64` = alpine 的 `x86_64`） | 该套件全部 |
| `variant` | 派生变体：`gcc` / `clang` / `node`（`--list-tools`） | 全部 |

从后往前每缺一维范围就放大一层；全留空等于全量。超过 20 个任务需要 `--confirm`
（`--max-jobs` 可调），避免一次误触发把几十个 job 跑起来。

## 发布命名

每个套件一个多架构标签，别名只在“该套件是上游的最新版”时才移动：

```
ghcr.io/yingquelou/gcc:3.24.4       该套件的多架构索引（精确引用）
ghcr.io/yingquelou/gcc:alpine       别名：alpine 的最新套件（来自上游 latest 标记）
```

只重建部分架构时先把结果按 digest 推上去（不占标签），再把已发布索引里其余平台并回来，
标签不会丢平台，包版本列表里也不会出现中间名字。取舍与细节见 [derived.md](derived.md)。

## Actions

只有手动触发（`workflow_dispatch`），输入就是四元组四个字段：

```bash
gh workflow run derived.yml -f variant=gcc -f distro=alpine -f suite=3.24 -f arch=x86_64
```

基础镜像清单依次从 `manifest_url`、上游运行产物、现场用上游脚本生成三种方式取；跨仓库
下载 artifact 需要 `MANIFEST_TOKEN`（PAT），没配时自动退回第三种（慢一些，但拿到的是真清单）。
`publish=false` 只构建验证 Dockerfile，不推注册表。

## 加一个派生变体

新增 `scripts/derivedplan/specs/<name>.py`（导出一个 `Tool`，声明族 → Dockerfile），
再放对应的 Dockerfile：

```python
TOOL = Tool(
    name="rust",
    dockerfiles={"apk": "docker/rust/apk.Dockerfile",
                 "deb": "docker/rust/deb.Dockerfile"},
)
```

`python3 scripts/derived-plan.py --doctor` 会检查 Dockerfile 是否存在、是否用
`ARG BASE_IMAGE` + `FROM ${BASE_IMAGE}` 接底座（写死底座会让四元组失效）。上游新增一个
deb 系发行版时，已声明 `deb` 的变体自动出现在矩阵里，这里不用改。

发布成功后不用手改 topics：工具名从 `scripts/derivedplan/specs/*.py` 自动派生，
跑一次上游脚本对账即可（判定与写回只有一份实现，在本仓库是复用）：

```bash
python3 ../base-images/scripts/repo-topics.py --decl .github/topics.json
python3 ../base-images/scripts/repo-topics.py --decl .github/topics.json --apply
```

`.github/topics.json` 只声明固定项（`toolchain` / `compiler` / `llvm` 这类别名），
新工具名不必写。别直接 `gh api -X PUT .../topics`：那是整体覆盖语义，漏抄就丢 topic。

## 目录

| 路径 | 内容 |
| --- | --- |
| `scripts/derived-plan.py` | 四元组解析的 CLI：构建计划 / Actions 矩阵 |
| `scripts/derivedplan/` | 解析层：`engine.py` 通用逻辑、`manifest.py` 读上游清单、`specs/` 一变体一文件 |
| `scripts/publish-derived.sh` | 构建 + 推送 + 增量合并（CI 与本地同一入口） |
| `scripts/index-digests.py` | 从镜像引用取各平台的 manifest 引用（合并索引时用，兼容单 manifest） |
| `docker/<variant>/<family>.Dockerfile` | 按包管理器族分文件（安装命令不同，没法共享） |
| `compose.yaml` | 本地开发的便利入口，底座用 `BASE_IMAGE` 覆盖 |
