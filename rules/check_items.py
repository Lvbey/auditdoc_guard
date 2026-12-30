"""细粒度检查项注册表（兼容层）——实际事实来源已迁移至 ``rules.check_catalog``。

历史背景：早期版本以「8 大模块 → 子项」的固定树管理检查项开关，并在规范
YAML 顶层持久化 ``check_items:`` 节。现在检查项已改为「对象 × 属性」的可自由
组装目录（``check_catalog.CATALOG``），本模块保留原有函数名作为薄封装，供
引擎与旧测试平滑过渡：

- ``CHECK_MODULES`` / ``ITEMS_BY_MODULE``：按目录分组展示（分组 ID 与原模块 ID 一致）。
- ``extract_enabled_map`` / ``apply_enabled_map_to_config``：读写规范 ``checks`` 节。
- ``filter_issues_by_enabled``：按目录项过滤问题。
- ``describe_*``：读取目录项在当前规范下的可读值。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

from rules.check_catalog import (
    CATALOG,
    CATALOG_BY_GROUP,
    CHECK_GROUPS,
    CatalogItem,
    checks_summary,
    enabled_rule_filter,
    filter_issues_by_checks,
    format_item_value,
    merge_checks_with_config,
    read_checks,
    sync_checks_from_config,
    write_checks,
)

# 8 大模块（父级分组），顺序即 UI 展示顺序；ID 与 check_catalog 分组 ID 一致
MODULE_FONT = "font"
MODULE_ALIGNMENT = "alignment"
MODULE_PARAGRAPH = "paragraph"
MODULE_TABLE = "table"
MODULE_AMOUNT = "amount"
MODULE_INVISIBLE = "invisible_chars"
MODULE_PAGE = "page"
MODULE_HIDDEN = "hidden_info"

CHECK_MODULES: List[Tuple[str, str]] = list(CHECK_GROUPS)

ALIGN_CN = {
    "LEFT": "左对齐",
    "CENTER": "居中",
    "RIGHT": "右对齐",
    "JUSTIFY": "两端对齐",
    "DISTRIBUTE": "分散对齐",
}
ORIENT_CN = {"PORTRAIT": "纵向", "LANDSCAPE": "横向"}
SUSPECTED_CN = {
    "needs_confirmation": "待确认",
    "treat_as_amount": "直接按金额检查",
    "ignore": "忽略",
}

# 目录项即检查子项（保持 ``CheckItem`` 别名与 ``CHECK_ITEMS`` 名称兼容旧引用）
CheckItem = CatalogItem
CHECK_ITEMS: List[CatalogItem] = list(CATALOG)
ITEMS_BY_MODULE: Dict[str, List[CatalogItem]] = {m: list(items) for m, items in CATALOG_BY_GROUP.items()}


def describe_item_value(config: Dict[str, Any], item_id: str) -> str:
    """读取某目录项在当前规范配置下的可读值（用于 UI 展示）。"""
    it = next((x for x in CATALOG if x.item_id == item_id), None)
    if it is None:
        return "—"
    checks = merge_checks_with_config(config if isinstance(config, dict) else {})
    st = checks.get(item_id) or {}
    return format_item_value(it, st.get("value"))


def describe_all_values(config: Dict[str, Any]) -> Dict[str, str]:
    """读取全部目录项在当前规范配置下的可读值：{item_id: 文本}。"""
    checks = merge_checks_with_config(config if isinstance(config, dict) else {})
    return {it.item_id: format_item_value(it, (checks.get(it.item_id) or {}).get("value")) for it in CATALOG}


def default_enabled_map() -> Dict[str, bool]:
    """全部目录项默认启用。"""
    return {it.item_id: True for it in CATALOG}


def normalize_enabled_map(raw: Any) -> Dict[str, bool]:
    """把任意形态归一化为 {item_id: bool}；未知键忽略，缺省启用。"""
    enabled = default_enabled_map()
    if isinstance(raw, dict):
        for k, v in raw.items():
            key = str(k)
            if key in enabled:
                enabled[key] = bool(v)
    return enabled


def extract_checks(config: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    """从规范读取组装结果（无 ``checks`` 节时按角色配置反推）。"""
    cfg = config if isinstance(config, dict) else {}
    return merge_checks_with_config(cfg)


def extract_enabled_map(config: Dict[str, Any]) -> Dict[str, bool]:
    """从规范配置读取各目录项启用状态。

    优先级：``checks`` 节 > 旧 ``check_items`` 节（自动迁移） > 按底层角色配置反推。
    """
    checks = extract_checks(config)
    return {iid: bool(st.get("enabled", False)) for iid, st in checks.items()}


def merge_enabled_with_profile(
    config: Dict[str, Any], overrides: Optional[Dict[str, bool]] = None
) -> Dict[str, bool]:
    """规范持久化状态 + 本次任务的临时覆盖。"""
    enabled = extract_enabled_map(config)
    if overrides:
        for k, v in overrides.items():
            if k in enabled:
                enabled[k] = bool(v)
    return enabled


def item_matches_rule(item: CatalogItem, rule_id: str) -> bool:
    """判断 rule_id 是否属于该目录项。"""
    if not rule_id or not item.rule_patterns:
        return False
    from rules.check_catalog import _match_pattern

    return any(_match_pattern(rule_id, pat) for pat in item.rule_patterns)


def find_item_for_rule(rule_id: str) -> Optional[CatalogItem]:
    from rules.check_catalog import find_item_for_rule as _find

    return _find(rule_id)


def disabled_rule_filter(enabled: Dict[str, bool]):
    """返回判断函数：rule_id 对应的目录项被禁用时返回 True。"""
    checks = {iid: {"enabled": on, "value": None} for iid, on in enabled.items()}
    return enabled_rule_filter(checks)


def filter_issues_by_enabled(issues, enabled: Dict[str, bool]) -> Tuple[list, int]:
    """按启用的目录项过滤问题列表；返回 (保留的问题, 被过滤数量)。"""
    checks = {iid: {"enabled": bool(on), "value": None} for iid, on in enabled.items()}
    return filter_issues_by_checks(issues, checks)


def apply_enabled_map_to_config(
    config: Dict[str, Any], enabled: Dict[str, bool]
) -> Dict[str, Any]:
    """把启用状态写回规范 ``checks`` 节（保留既有值；就地修改并返回）。"""
    cfg = config if isinstance(config, dict) else {}
    checks = extract_checks(cfg)
    for iid, on in enabled.items():
        if iid in checks:
            checks[iid] = dict(checks[iid], enabled=bool(on))
    write_checks(cfg, checks)
    return cfg


def apply_checks_to_config(
    config: Dict[str, Any], checks: Dict[str, Dict[str, Any]]
) -> Dict[str, Any]:
    """把完整组装结果（启用 + 值）写回规范（同步底层角色配置节）。"""
    return write_checks(config, checks)


def sync_legacy_bool_keys(config: Dict[str, Any]) -> Dict[str, Any]:
    """把 checks 节中 flag 型项的启用状态同步到底层布尔键。

    检查器（不可见字符 / 隐藏信息 / 分节差异 / 金额一致性等）直接读取
    ``invisible_chars.check_*``、``hidden_info.check_*``、``page.check_section_differences``
    等旧布尔键；以 checks 节为准回写，保证检查器行为与组装结果一致。
    """
    if not isinstance(config, dict):
        return config
    checks = merge_checks_with_config(config)
    write_checks(config, checks)
    return config


def module_enabled(enabled: Dict[str, bool], module: str) -> bool:
    """分组下存在任一启用的项即视为分组启用。"""
    items = ITEMS_BY_MODULE.get(module, [])
    return any(enabled.get(it.item_id, False) for it in items) if items else False


def set_module_enabled(enabled: Dict[str, bool], module: str, value: bool) -> None:
    for it in ITEMS_BY_MODULE.get(module, []):
        enabled[it.item_id] = value


def set_all_enabled(enabled: Dict[str, bool], value: bool) -> None:
    for it in CATALOG:
        enabled[it.item_id] = value


def group_summary(checks: Dict[str, Dict[str, Any]]) -> Dict[str, List[Tuple[str, str]]]:
    """按分组汇总启用的检查项（供检查页只读展示）。"""
    return checks_summary(checks)
