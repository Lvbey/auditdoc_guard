"""正文千分位数字格式检查模块。

只检查**正文段落**（不含表格、页眉页脚、脚注）中**含千位分隔符**的数字。千位分隔符既可能是
正确的逗号（``1,234.56``），也可能是误用的空格（``27 855,188.99``、``1 234.56``）——后者正是
本模块要抓的错误之一。无任何分隔符的纯数字（``1234.56``、``2024``）不在检查范围。两项独立：

1. ``BODY-NUM-INNER-WS`` — 千分位数字中间是否有空格：
   - 逗号前后夹空格：``1, 234.56``、``1 ,234``
   - 千位分隔符误用空格：``27 855,188.99``、``1 234.56``、``12 345 678``
   - 逗号分组后又被空格切断：``1,234 567``
   正确写法每组 3 位紧接逗号，不应有任何空格。
2. ``BODY-NUM-DECIMALS`` — 千分位数字末尾是否保留两位小数，如 ``1,234``、``1,234.5``、``1,234.567``。
   审计报告金额通常统一保留两位小数；仅 2 位合规。

千分位数字识别规则（避免对年份、编号等普通数字误报）：
- 首组 1～3 位，之后每组**恰好 3 位**，组间以逗号或空白分隔，可带小数。
- 相邻两组之间只隔一个普通空格且后组恰为 3 位时才视为空格分隔的千分位（``27 855``）；
  ``2024 年``、``第 1 2 章``、``共 15 项`` 这类不满足 3 位分组，不匹配。
- 逗号分隔的数字允许 ``12,34`` 这类分组不合法的写法被匹配（便于后续按小数位检查）。

两项各自受规范 ``body_number.check_inner_spaces`` / ``body_number.check_two_decimals`` 控制，默认关闭。
严格只读，不修改原文档。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

from core.models import (
    CheckIssue,
    IssueCategory,
    ParsedDocument,
    ParsedParagraph,
    Severity,
)

RULE_INNER_WS = "BODY-NUM-INNER-WS"
RULE_DECIMALS = "BODY-NUM-DECIMALS"

# 千分位数字：
#   首组 \d{1,3}，后接一至多组「分隔符 + 数字」。
#   分隔符两种形态：(a) 逗号，前后可夹空白  (b) 单个空白，且后组必须恰好 3 位
#   末尾可选小数（点号前后可夹空白）。
#   左边界排除「紧挨着的另一组数字」（如 "12345,678" 不应只匹配 "345,678"）；
#   右边界排除后继数字/逗号/另一组「空格+3位」（避免 "1 234 567" 被切成两个）。
_THOUSAND_NUM = re.compile(
    r"(?<!\d)(?<![\d,][\s])(?<![\d,])"                   # 左边界：前面不能紧跟数字/逗号（允许普通文本空格）
    r"(\d{1,3}"                                           # 首组
    r"(?:\s*,\s*\d{1,3}|\s+\d{3})+"                       # 后续组：逗号分隔（可夹空白）或 单空白+恰3位
    r"(?:\s*\.\s*\d+)?"                                  # 可选小数
    r")"
    r"(?!\d|,|\s*\.\s*\d|\s+\d{3}(?:\s*,\s*\d|\s+\d{3}|\s*\.\s*\d)*)"  # 右边界：后面不能紧跟数字/逗号/小数/更多组
)
# 逗号前后紧邻空格
_COMMA_WS = re.compile(r"\d\s+,|,\s+\d")
# 数字内部被空白切断（千位分隔符误用空格）
_INNER_CUT = re.compile(r"(?<=\d)\s+(?=\d)")


def find_thousand_numbers(text: str) -> List[Tuple[int, int, str]]:
    """找出文本中所有含千位分隔符（逗号或空格）的数字，返回 [(起始, 结束, 文本), ...]。"""
    return [(m.start(1), m.end(1), m.group(1)) for m in _THOUSAND_NUM.finditer(text)]


def has_inner_space(num: str) -> bool:
    """千分位数字中间是否有空格（逗号前后夹空格、或千位分隔符误用空格）。"""
    return bool(_COMMA_WS.search(num)) or bool(_INNER_CUT.search(num))


def decimal_places(num: str) -> int:
    """千分位数字的小数位数（无小数点为 0）。"""
    _, _, frac = num.partition(".")
    return len(frac)


def _visible(num: str) -> str:
    return num.replace(" ", "␣").replace("\u00A0", "·").replace("\u3000", "【全角空格】").replace("\t", "→")


def _normalized(num: str) -> str:
    """给出建议的正确写法：去掉所有空白，千位分隔符误用空格的改为逗号。

    例：``"1, 234.56"`` → ``"1,234.56"``；``"27 855,188.99"`` → ``"27,855,188.99"``。
    """
    out = re.sub(r"\s*,\s*", ",", num)          # 逗号两侧空白去掉
    out = re.sub(r"(?<=\d)\s+(?=\d{3}(?:\s*,|\s+\d{3}|\s*\.|$))", ",", out)  # 空格分隔的千位改逗号
    return re.sub(r"\s+", "", out)              # 其余空白（如小数点旁）一并去掉


def _build_issue(
    doc: ParsedDocument,
    para: ParsedParagraph,
    rule_id: str,
    num: str,
    decimals: int,
) -> CheckIssue:
    shown_num = _visible(num)
    pos = para.text.find(num)
    ctx_start = max(0, pos - 10)
    ctx_end = min(len(para.text), pos + len(num) + 10)
    snippet = para.text[ctx_start:ctx_end].strip()[:48]
    if rule_id == RULE_INNER_WS:
        return CheckIssue(
            issue_id=0,
            file_name=doc.file_name,
            location=para.location,
            category=IssueCategory.PARAGRAPH,
            check_item="正文千分位数字中间空格",
            actual_value=f"「{shown_num}」中间有空格",
            expected_value="千分位用逗号分隔且不加空格，如「1,234.56」",
            severity=Severity.ERROR,
            rule_id=rule_id,
            suggestion=f"请将「{shown_num}」改为「{_normalized(num)}」。",
            text_snippet=snippet,
        )
    return CheckIssue(
        issue_id=0,
        file_name=doc.file_name,
        location=para.location,
        category=IssueCategory.PARAGRAPH,
        check_item="正文千分位数字小数位",
        actual_value=f"「{_visible(num)}」保留 {decimals} 位小数",
        expected_value="千分位金额末尾保留两位小数，如「1,234.00」",
        severity=Severity.WARNING,
        rule_id=rule_id,
        suggestion=f"请将「{shown_num}」改为保留两位小数，如「{num}.00」" if decimals == 0 else f"请将「{shown_num}」四舍五入到两位小数。",
        text_snippet=snippet,
    )


class BodyNumberChecker:
    """正文千分位数字格式检查器（中间空格 / 两位小数）。"""

    def check(self, doc: ParsedDocument, config: Dict[str, Any]) -> Tuple[List[CheckIssue], int]:
        issues: List[CheckIssue] = []
        passed = 0

        cfg = config.get("body_number") if isinstance(config, dict) else None
        if not isinstance(cfg, dict):
            return issues, passed
        check_ws = bool(cfg.get("check_inner_spaces", False))
        check_dec = bool(cfg.get("check_two_decimals", False))
        if not check_ws and not check_dec:
            return issues, passed

        for para in doc.paragraphs:  # 仅正文段落，不含表格 / 页眉页脚 / 脚注
            text = para.text
            if not text or not re.search(r"\d", text):
                continue
            nums = find_thousand_numbers(text)
            if not nums:
                continue
            para_clean = True
            for _, _, num in nums:
                if check_ws and has_inner_space(num):
                    issues.append(_build_issue(doc, para, RULE_INNER_WS, num, 0))
                    para_clean = False
                if check_dec:
                    dp = decimal_places(num)
                    if dp != 2:
                        issues.append(_build_issue(doc, para, RULE_DECIMALS, num, dp))
                        para_clean = False
            if para_clean:
                passed += 1
        return issues, passed
