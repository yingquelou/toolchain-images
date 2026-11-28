"""派生镜像的解析层。

- `api.py`：`Tool` / `BaseTarget` / `Job` 类型与命名规则
- `manifest.py`：读上游 docker-images 的 `base-images.json`
- `engine.py`：四维过滤、护栏、矩阵输出
- `specs/<tool>.py`：一工具链一文件，自动发现
"""
