"""检查插件注册表（热加载扩展检查能力，无需重新打包软件）。

插件来源目录：``~/.auditdoc_guard/plugins/``（可在设置中查看），启动时扫描：

1. ``*.py``  — Python 插件。模块级必须定义 ``PLUGIN: dict``（元数据），可选定义
   ``check(doc, config) -> (issues, passed)``。适合需要解析 OOXML 结构的复杂检查。
2. ``*.rules.yaml`` — 声明式规则文件。用正则 / 关键词匹配段落或单元格文本，
   零代码，由通用引擎 ``checks.plugin_rule_checker`` 执行。

插件元数据（``PLUGIN`` 字典或 YAML 顶层 ``plugin:`` 节）：
    id          唯一前缀（建议 ``mycompany.xxx``，避免与内置冲突）
    name        显示名称
    version     版本号
    description 说明
    items       目录项列表，每项：
        id            稳定 ID（写入规范 checks 节；必须以插件 id 为前缀）
        group         所属分组：font / alignment / paragraph / table / amount /
                      invisible_chars / page / hidden_info / plugin（插件专用组）
        label         中文名（规范页组装器显示）
        rule_id       该项产出的 rule_id（用于引擎细粒度过滤）
        path          规范 YAML 配置路径（列表），如 ["my_plugin", "enable"]
        value_kind    值类型：flag(默认，仅开关) | bool | number | int | text | choice
        unit          数值单位（可选）
        default       默认值（flag 型为 False）
        description   说明文案
    module      挂载的检查模块（决定何时执行）：paragraph / table / amount / page …
                缺省按 items 的 group 推导。

安全说明：Python 插件是任意代码，只会从用户本机插件目录加载，不从网络获取。
单个插件加载失败不影响主程序与其他插件。
"""

from __future__ import annotations

import importlib.util
import sys
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from rules.check_catalog import VK_BOOL, VK_CHOICE, VK_FLAG, VK_INT, VK_NUMBER, VK_TEXT, CatalogItem

PLUGIN_GROUP = "plugin"
PLUGIN_GROUP_LABEL = "插件扩展"

_VALID_KINDS = {VK_FLAG, VK_BOOL, VK_NUMBER, VK_INT, VK_TEXT, VK_CHOICE}

# group → 引擎模块
_GROUP_TO_MODULE = {
    "font": "font",
    "alignment": "alignment",
    "paragraph": "paragraph",
    "table": "table",
    "amount": "amount",
    "invisible_chars": "invisible_chars",
    "page": "page",
    "hidden_info": "hidden_info",
    PLUGIN_GROUP: "paragraph",  # 插件项默认随段落模块执行
}

VALID_GROUPS = set(_GROUP_TO_MODULE)


@dataclass
class LoadedPlugin:
    """一个已加载的插件。"""

    plugin_id: str
    name: str
    version: str
    description: str
    source: Path
    kind: str  # "python" | "rules"
    items: List[CatalogItem] = field(default_factory=list)
    module: str = "paragraph"
    check: Optional[Callable] = None
    rules: List[Dict[str, Any]] = field(default_factory=list)


class PluginError(Exception):
    pass


# ── 目录 / 路径 ──

def get_plugins_dir() -> Path:
    from app.settings import get_app_data_dir

    return get_app_data_dir() / "plugins"


# ── 元数据校验 ──

def _validate_items(raw_items: Any, plugin_id: str) -> List[CatalogItem]:
    if not isinstance(raw_items, list) or not raw_items:
        raise PluginError("items 必须为非空列表")
    out: List[CatalogItem] = []
    seen: set = set()
    for idx, raw in enumerate(raw_items):
        if not isinstance(raw, dict):
            raise PluginError(f"items[{idx}] 必须为映射")
        iid = str(raw.get("id", "")).strip()
        label = str(raw.get("label", "")).strip()
        rule_id = str(raw.get("rule_id", "")).strip()
        group = str(raw.get("group", PLUGIN_GROUP)).strip()
        if not iid or not label or not rule_id:
            raise PluginError(f"items[{idx}] 缺少 id / label / rule_id")
        if not iid.startswith(plugin_id + "."):
            raise PluginError(f"items[{idx}] id「{iid}」必须以插件 id「{plugin_id}.」开头")
        if group not in VALID_GROUPS:
            raise PluginError(f"items[{idx}] group「{group}」无效，可选：{sorted(VALID_GROUPS)}")
        if iid in seen:
            raise PluginError(f"items[{idx}] id「{iid}」重复")
        seen.add(iid)
        path = raw.get("path")
        if path is not None and not isinstance(path, list):
            raise PluginError(f"items[{idx}] path 必须为列表")
        value_kind = str(raw.get("value_kind", VK_FLAG)).strip()
        if value_kind not in _VALID_KINDS:
            raise PluginError(f"items[{idx}] value_kind「{value_kind}」无效，可选：{sorted(_VALID_KINDS)}")
        unit = str(raw.get("unit", ""))
        if value_kind == VK_NUMBER and not unit:
            unit = ""  # 数值项单位可选
        out.append(
            CatalogItem(
                item_id=iid,
                group=group,
                label=label,
                value_kind=value_kind,
                rule_patterns=(rule_id,),
                path=tuple(str(p) for p in path) if path else (),
                default_value=raw.get("default", False),
                description=str(raw.get("description", "")),
                unit=unit,
            )
        )
    return out


def _derive_module(items: List[CatalogItem], explicit: Optional[str]) -> str:
    if explicit:
        return explicit
    groups = {it.group for it in items}
    if len(groups) == 1:
        return _GROUP_TO_MODULE[next(iter(groups))]
    return "paragraph"


# ── Python 插件加载 ──

def _load_python_plugin(path: Path) -> LoadedPlugin:
    mod_name = f"adg_plugin_{path.stem}"
    spec = importlib.util.spec_from_file_location(mod_name, path)
    if spec is None or spec.loader is None:
        raise PluginError("无法创建模块 spec")
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    try:
        spec.loader.exec_module(module)
    except Exception as exc:  # noqa: BLE001
        raise PluginError(f"执行插件模块失败：{exc}\n{traceback.format_exc(limit=3)}") from exc

    meta = getattr(module, "PLUGIN", None)
    if not isinstance(meta, dict):
        raise PluginError("Python 插件必须定义模块级 PLUGIN 字典")
    plugin_id = str(meta.get("id", "")).strip()
    if not plugin_id:
        raise PluginError("PLUGIN.id 不能为空")
    items = _validate_items(meta.get("items"), plugin_id)
    check_fn = getattr(module, "check", None)
    if check_fn is not None and not callable(check_fn):
        raise PluginError("check 必须为可调用对象")
    return LoadedPlugin(
        plugin_id=plugin_id,
        name=str(meta.get("name", plugin_id)),
        version=str(meta.get("version", "1.0")),
        description=str(meta.get("description", "")),
        source=path,
        kind="python",
        items=items,
        module=_derive_module(items, meta.get("module")),
        check=check_fn,
    )


# ── 声明式规则加载 ──

def _load_rules_plugin(path: Path) -> LoadedPlugin:
    import yaml

    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise PluginError(f"YAML 解析失败：{exc}") from exc
    if not isinstance(data, dict):
        raise PluginError("规则文件顶层必须为映射")
    meta = data.get("plugin")
    if not isinstance(meta, dict):
        raise PluginError("规则文件缺少 plugin: 节")
    plugin_id = str(meta.get("id", "")).strip()
    if not plugin_id:
        raise PluginError("plugin.id 不能为空")
    items = _validate_items(meta.get("items"), plugin_id)
    rules = data.get("rules")
    if not isinstance(rules, list) or not rules:
        raise PluginError("rules 必须为非空列表")
    return LoadedPlugin(
        plugin_id=plugin_id,
        name=str(meta.get("name", plugin_id)),
        version=str(meta.get("version", "1.0")),
        description=str(meta.get("description", "")),
        source=path,
        kind="rules",
        items=items,
        module=_derive_module(items, meta.get("module")),
        rules=rules,
    )


# ── 扫描 ──

def load_plugins(plugins_dir: Optional[Path] = None) -> Tuple[List[LoadedPlugin], List[str]]:
    """扫描插件目录；返回 (已加载插件, 错误列表)。单个插件失败不影响其他。"""
    folder = Path(plugins_dir) if plugins_dir else get_plugins_dir()
    errors: List[str] = []
    plugins: List[LoadedPlugin] = []
    if not folder.exists():
        return plugins, errors

    files = sorted(folder.glob("*.py")) + sorted(folder.glob("*.rules.yaml"))
    for path in files:
        try:
            if path.suffix == ".py":
                plugins.append(_load_python_plugin(path))
            else:
                plugins.append(_load_rules_plugin(path))
        except PluginError as exc:
            errors.append(f"[{path.name}] {exc}")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"[{path.name}] 未预期错误：{exc}")
    return plugins, errors


__all__ = [
    "PLUGIN_GROUP",
    "PLUGIN_GROUP_LABEL",
    "LoadedPlugin",
    "PluginError",
    "load_plugins",
    "get_plugins_dir",
]
