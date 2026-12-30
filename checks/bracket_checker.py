"""括号配对检查模块（新增：中英文括号混用包裹检测）。

检测同一段落 / 单元格内「左右括号不是同一种类型」的情况，例如：
- 中文左括号配英文右括号：（2024 年度）→ （2024 年度)
- 英文左括号配中文右括号：(见附注）→ (见附注）

规则：
1. 逐段落扫描正文、表格单元格、页眉页脚、脚注尾注、文本框。
2. 按括号出现顺序做栈匹配：遇到左括号入栈，遇到右括号弹出栈顶；栈顶左括号与当前右括号
   属于不同「括号族」即判定为混用。
3. 括号族：圆括号（）/ ( )、方括号 [ ] / ［ ］、花括号 { } / ｛ ｝、书名号《》/〈〉。
   同族内的中英文配对视为合法（如 (见附注）中的 ( 与 ）属同族不同形 → 混用）。
4. 同段落内同类混用只报一次（按实际文本去重），避免刷屏。
5. 严格只读，不修改原文档。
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
    build_paragraph_snippet,
)

# 括号族定义：族名 → (中文左, 中文右, 英文左, 英文右)
_BRACKET_FAMILIES: Dict[str, Tuple[str, str, str, str]] = {
    "round": ("（", "）", "(", ")"),
    "square": ("［", "］", "[", "]"),
    "curly": ("｛", "｝", "{", "}"),
    "angle": ("《", "》", "〈", "〉"),
}

# 左括号 → (族名, 是否中文)；右括号同上
_LEFT_MAP: Dict[str, Tuple[str, bool]] = {}
_RIGHT_MAP: Dict[str, Tuple[str, bool]] = {}
for _fam, (cl, cr, el, er) in _BRACKET_FAMILIES.items():
    _LEFT_MAP[cl] = (_fam, True)
    _LEFT_MAP[el] = (_fam, False)
    _RIGHT_MAP[cr] = (_fam, True)
    _RIGHT_MAP[er] = (_fam, False)

_ALL_BRACKETS = set(_LEFT_MAP) | set(_RIGHT_MAP)
_BRACKET_RE = re.compile("[" + re.escape("".join(_ALL_BRACKETS)) + "]")

_FAMILY_CN = {"round": "圆括号", "square": "方括号", "curly": "花括号", "angle": "书名号/尖括号"}


def find_mismatched_brackets(text: str) -> List[Tuple[int, int, str, str]]:
    """找出文本中混用包裹的括号对。

    返回 [(左括号位置, 右括号位置, 左括号字符, 右括号字符), ...]。
    """
    out: List[Tuple[int, int, str, str]] = []
    stack: List[Tuple[int, str, str, bool]] = []  # (位置, 左括号, 族名, 是否中文)

    for idx, ch in enumerate(text):
        if ch in _LEFT_MAP:
            fam, is_cn = _LEFT_MAP[ch]
            stack.append((idx, ch, fam, is_cn))
        elif ch in _RIGHT_MAP:
            fam, is_cn = _RIGHT_MAP[ch]
            if not stack:
                continue  # 孤立右括号：不在此检查范围（属配对完整性问题）
            lpos, lch, lfam, lcn = stack.pop()
            if lfam != fam:
                # 跨族嵌套（如「（[注]）」）是合法的，只要各自闭合正确
                continue
            if lcn != is_cn:
                out.append((lpos, idx, lch, ch))
    return out


def _describe(left: str, right: str) -> str:
    def _side(ch: str, is_left: bool) -> str:
        _, is_cn = (_LEFT_MAP if is_left else _RIGHT_MAP)[ch]
        return f"{'中文' if is_cn else '英文'}{ch}"

    return f"{_side(left, True)} … {_side(right, False)}"


class BracketChecker:
    """中英文括号混用包裹检查器。"""

    def check(self, doc: ParsedDocument, config: Dict[str, Any]) -> Tuple[List[CheckIssue], int]:
        issues: List[CheckIssue] = []
        passed = 0

        cfg = config.get("bracket_check", {}) if isinstance(config, dict) else {}
        if not isinstance(cfg, dict) or not cfg.get("check_mixed_brackets", False):
            return issues, passed

        seen: set = set()
        for para in doc.iter_all_paragraphs():
            if not para.text or not _BRACKET_RE.search(para.text):
                continue
            mismatches = find_mismatched_brackets(para.text)
            if not mismatches:
                if _BRACKET_RE.search(para.text):
                    passed += 1
                continue
            snippet = build_paragraph_snippet(para)
            for lpos, rpos, lch, rch in mismatches:
                inner = para.text[lpos + 1 : rpos].strip()
                key = (lch, rch, inner[:20])
                if key in seen:
                    continue
                seen.add(key)
                ctx_start = max(0, lpos - 8)
                ctx_end = min(len(para.text), rpos + 9)
                context = para.text[ctx_start:ctx_end]
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=doc.file_name,
                        location=para.location,
                        category=IssueCategory.PARAGRAPH,
                        check_item="括号混用",
                        actual_value=f"{_describe(lch, rch)}包裹「{inner[:20] or '空'}」",
                        expected_value="左右括号使用同一语言类型（如「（…）」或「(…)」）",
                        severity=Severity.ERROR,
                        rule_id="BRK-MIXED-PAIR",
                        suggestion=f"请将 {lch}…{rch} 统一为同一种括号，如「（{inner[:20]}）」或「({inner[:20]})」。",
                        text_snippet=context[:48],
                    )
                )
        return issues, passed
