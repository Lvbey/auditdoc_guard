"""表格单元格内容空格检查模块。

检测表格单元格中「数字内容」与「文字内容」左右（首尾）或中间是否夹有多余空格，例如：
- 数字：``" 1,234.56"``、``"1 234.56"``、``"2024 年 "``
- 文字：``" 主营业务收入"``、``"应收 账款"``、``"合计  "``

规则：
1. 只检查表格单元格（含嵌套表格、页眉页脚中的表格），逐单元格逐段落扫描。
2. 「数字内容」：去除千分位逗号、小数点、正负号、百分号与常见货币符号后为纯数字，
   或为日期 / 序号形态（如 ``2024-12-31``、``1.``）。单个空格包裹的数字也判为问题。
3. 「文字内容」：含汉字的单元格文本。
4. 首尾空格与中间空格分别描述（``leading`` / ``trailing`` / ``inner``），同一段落只报一条，
   建议文案区分「删除首尾空格」与「删除数字/文字中间的空格」。
5. 两项各自受规范 ``table.cell_whitespace.check_number`` / ``check_text`` 控制，默认关闭。
6. 严格只读，不修改原文档。

与「不可见字符」模块的边界：后者关注 Unicode 码点（连续 2 个以上普通空格、全角空格、
制表符等）；本模块关注业务语义——数字 / 文字内容不应被空格切断或包裹，单个空格也报。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from core.models import (
    CheckIssue,
    IssueCategory,
    ParsedCell,
    ParsedDocument,
    ParsedParagraph,
    Severity,
    TableColumnType,
)

RULE_NUMBER = "TBL-WS-NUMBER"
RULE_TEXT = "TBL-WS-TEXT"

# 空白字符：Python re 的 \s 已覆盖 Unicode 空白（普通空格、不换行空格、全角空格、
# 窄不换行空格、制表符等），无需逐个枚举
_WS_CHARS = " \u00A0\u3000\u202F\t"
_LEAD_RE = re.compile(r"^\s+")
_TRAIL_RE = re.compile(r"\s+$")
_INNER_RE = re.compile(r"\S+(\s+)\S+")

# 数字内容：允许千分位、小数、正负号、百分号；不允许夹杂字母 / 汉字（如 "RMB 100" 不算）
_NUM_CORE = re.compile(
    r"^[\-\+−]?\(?\s*"
    r"(?:\d{1,3}(?:,\d{3})+|\d+)"          # 整数（含千分位）
    r"(?:\.\d+)?"                            # 小数
    r"\s*\)?\s*[%％‰]?$"
)
_DATE_RE = re.compile(r"^\d{4}[-/.年]\d{1,2}(?:[-/.月]\d{1,2}日?)?月?$")
_SERIAL_DOT_RE = re.compile(r"^\d{1,4}[.、．]$")
_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")


def _is_number_content(stripped: str) -> bool:
    """判断去首尾空白后的内容是否为「数字内容」（纯数字 / 日期 / 序号）。

    千分位逗号误打成空格（如 ``"1 234.56"``）去掉空格后仍是数字，同样视为数字内容。
    """
    if not stripped:
        return False
    if _DATE_RE.match(stripped) or _SERIAL_DOT_RE.match(stripped):
        return True
    if _NUM_CORE.match(stripped):
        return True
    # 去掉内部空格后再判一次：覆盖 "1 234.56" 这类被空格切断的数字
    collapsed = re.sub(r"\s+", "", stripped)
    return collapsed != stripped and bool(_NUM_CORE.match(collapsed))


def _is_text_content(stripped: str) -> bool:
    """判断去首尾空白后的内容是否为「文字内容」（含汉字且非纯数字）。"""
    if not stripped:
        return False
    return bool(_CJK_RE.search(stripped)) and not _is_number_content(stripped)


def find_whitespace_issues(text: str, kind: str) -> List[Tuple[str, str]]:
    """找出文本中的空格问题。

    kind: ``"number"`` 或 ``"text"``。
    返回 [(位置类型, 空格子串), ...]，位置类型 ∈ {"leading", "trailing", "inner"}。
    首尾有空格时只报首尾（已足够定位）；首尾干净时再报中间空格。
    """
    if not text or not text.strip(_WS_CHARS):
        return []
    out: List[Tuple[str, str]] = []
    lead = _LEAD_RE.match(text)
    trail = _TRAIL_RE.search(text)
    if lead:
        out.append(("leading", lead.group(0)))
    if trail:
        out.append(("trailing", trail.group(0)))
    if out:
        return out

    stripped = text.strip(_WS_CHARS)
    # 首尾干净：中间只要有空格即问题（数字被空格切断、词语被空格拆开）
    m = _INNER_RE.search(stripped)
    if m:
        out.append(("inner", m.group(1)))
    return out


def _visible(ws: str) -> str:
    return (
        ws.replace("\u00A0", "·")
        .replace("\u3000", "【全角空格】")
        .replace("\u202F", "·")
        .replace("\t", "→")
        .replace(" ", "␣")
    )


_POS_CN = {"leading": "左侧", "trailing": "右侧", "inner": "中间"}
_KIND_CN = {"number": "数字", "text": "文字"}


def _build_issue(
    doc: ParsedDocument,
    para: ParsedParagraph,
    kind: str,
    pos: str,
    ws: str,
    col_type: Optional[TableColumnType],
) -> CheckIssue:
    rule_id = RULE_NUMBER if kind == "number" else RULE_TEXT
    kind_cn = _KIND_CN[kind]
    pos_cn = _POS_CN[pos]
    # 对应文本保留原始空格（含首尾），便于在 Word 中原样查找；
    # 过长时截断中间内容但保留首尾空格
    raw = para.text
    if len(raw) > 30:
        lead_ws = _LEAD_RE.match(raw).group(0) if _LEAD_RE.match(raw) else ""
        trail_ws = _TRAIL_RE.search(raw).group(0) if _TRAIL_RE.search(raw) else ""
        raw = f"{lead_ws}{raw.strip(_WS_CHARS)[:24]}…{trail_ws}"
    # 建议文案用可见化形式标出空格，用户才知道要删什么
    raw_visible = _visible(raw)
    col_note = f"（{col_type.value}）" if col_type and col_type != TableColumnType.UNKNOWN else ""
    if pos == "inner":
        actual = f"{kind_cn}「{raw_visible}」{pos_cn}夹有空格：{_visible(ws)}"
        expected = f"{kind_cn}内容中间不应有空格"
        if kind == "number":
            suggestion = (
                f"请删除「{raw_visible}」中间的空格（{_visible(ws)}）；"
                f"若原意为千分位，应改为「{raw_visible.replace(_visible(ws), ',')}」。"
            )
        else:
            suggestion = f"请删除「{raw_visible}」中间的空格（{_visible(ws)}），改为「{_visible(raw.replace(ws, '', 1))}」。"
    else:
        actual = f"{kind_cn}「{raw_visible}」{pos_cn}有空格：{_visible(ws)}"
        expected = f"{kind_cn}内容{pos_cn}不应有空格"
        fixed = raw[len(ws):] if pos == "leading" else raw[: -len(ws)]
        suggestion = f"请删除「{raw_visible}」{pos_cn}的空格（{_visible(ws)}），改为「{fixed}」。"
    return CheckIssue(
        issue_id=0,
        file_name=doc.file_name,
        location=para.location,
        category=IssueCategory.TABLE,
        check_item=f"表格{kind_cn}内容空格",
        actual_value=f"{actual}{col_note}",
        expected_value=expected,
        severity=Severity.WARNING,
        rule_id=rule_id,
        suggestion=suggestion,
        text_snippet=raw,  # 保留原始空格，便于在 Word 中原样查找
    )


class TableCellWhitespaceChecker:
    """表格单元格数字 / 文字内容空格检查器。"""

    def check(self, doc: ParsedDocument, config: Dict[str, Any]) -> Tuple[List[CheckIssue], int]:
        issues: List[CheckIssue] = []
        passed = 0

        table_cfg = config.get("table") if isinstance(config, dict) else None
        ws_cfg = table_cfg.get("cell_whitespace") if isinstance(table_cfg, dict) else None
        if not isinstance(ws_cfg, dict):
            return issues, passed
        check_number = bool(ws_cfg.get("check_number", False))
        check_text = bool(ws_cfg.get("check_text", False))
        if not check_number and not check_text:
            return issues, passed

        # 延迟导入避免循环依赖
        from checks.table_checker import classify_table_columns

        amt_cfg = table_cfg.get("amount") if isinstance(table_cfg.get("amount"), dict) else None
        seen: set = set()

        for table in doc.iter_all_tables():
            _, _, col_types = classify_table_columns(table, amt_cfg=amt_cfg)
            for row in table.rows:
                for cell in row.cells:
                    if cell.is_merged_continuation:
                        continue
                    col_type = col_types.get(cell.col_index, TableColumnType.UNKNOWN)
                    c_issues, c_passed = self._check_cell(doc, cell, col_type, check_number, check_text, seen)
                    issues.extend(c_issues)
                    passed += c_passed
        return issues, passed

    def _check_cell(
        self,
        doc: ParsedDocument,
        cell: ParsedCell,
        col_type: TableColumnType,
        check_number: bool,
        check_text: bool,
        seen: set,
    ) -> Tuple[List[CheckIssue], int]:
        issues: List[CheckIssue] = []
        passed = 0
        for para in cell.paragraphs:
            text = para.text
            if not text or not text.strip(_WS_CHARS):
                continue
            stripped = text.strip(_WS_CHARS)
            kind: Optional[str] = None
            if check_number and _is_number_content(stripped):
                kind = "number"
            elif check_text and _is_text_content(stripped):
                kind = "text"
            if kind is None:
                continue

            found = find_whitespace_issues(text, kind)
            if not found:
                passed += 1
                continue
            for pos, ws in found:
                key = (id(para), kind, pos)  # 同一段落同一位置只报一次
                if key in seen:
                    continue
                seen.add(key)
                issues.append(_build_issue(doc, para, kind, pos, ws, col_type))
        return issues, passed
