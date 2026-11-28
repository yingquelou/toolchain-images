"""派生变体的自动发现。

`specs/` 下每个模块导出一个 `TOOL`，新增工具链只需要新建一个文件。发现失败（没导出、
类型不对、重名）直接报错，避免静默少构建。
"""

import importlib
import pkgutil

from ..api import Tool, die


def load_specs():
    found = []
    for info in sorted(pkgutil.iter_modules(__path__), key=lambda item: item.name):
        if info.name.startswith("_"):
            continue
        module = importlib.import_module("%s.%s" % (__name__, info.name))
        tool = getattr(module, "TOOL", None)
        if tool is None:
            die("%s 没有导出 TOOL（specs/ 下每个模块都必须导出 Tool 实例）" % module.__name__)
        if not isinstance(tool, Tool):
            die("%s.TOOL 不是 derivedplan.api.Tool 实例" % module.__name__)
        found.append(tool)

    if not found:
        die("specs/ 下没有发现任何派生变体")

    names = [tool.name for tool in found]
    duplicates = sorted({name for name in names if names.count(name) > 1})
    if duplicates:
        die("派生变体重名：%s（specs/ 下每个变体只能有一个文件）" % " ".join(duplicates))

    found.sort(key=lambda tool: (tool.order, tool.name))
    return found
