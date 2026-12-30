"""不可见字符专项扫描器（SRS 第八章）。

阶段二扩展：保留阶段一 scan_document() 接口 100% 兼容，新增 check(doc, config)
适配器将扫描结果转换为统一的 CheckIssue 列表以接入 CheckEngine。
安全要求（SRS 8.5）：默认仅报告，绝不自动删除或修改原始文档。
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any, Dict, List, Tuple

from core.models import (
    CheckIssue,
    InvisibleCharFinding,
    IssueCategory,
    ParsedDocument,
    ParsedParagraph,
    Severity,
)

LISTED_INVISIBLE_CHARS: Dict[int, str] = {
    0x200B: "零宽空格",
    0x200C: "零宽非连接符",
    0x200D: "零宽连接符",
    0xFEFF: "BOM",
    0x00A0: "不换行空格",
    0x202F: "窄不换行空格",
    0x3000: "全角空格",
    0x0009: "制表符",
    0x00AD: "软连字符",
    0x200E: "左至右标记",
    0x200F: "右至左标记",
    0x202A: "双向控制字符(LRE)",
    0x202B: "双向控制字符(RLE)",
    0x202C: "双向控制字符(PDF)",
    0x202D: "双向控制字符(LRO)",
    0x202E: "双向控制字符(RLO)",
    0x2066: "双向隔离字符(LRI)",
    0x2067: "双向隔离字符(RLI)",
    0x2068: "双向隔离字符(FSI)",
    0x2069: "双向隔离字符(PDI)",
}

ABNORMAL_LINEBREAKS: Dict[int, str] = {
    0x000B: "异常换行符(垂直制表符)",
    0x2028: "异常换行符(行分隔符)",
    0x2029: "异常换行符(段分隔符)",
}

CONSECUTIVE_SPACES_RE = re.compile(r" {2,}")


def format_unicode_code(cp: int) -> str:
    return f"U+{cp:04X}"


def _build_context(text: str, start: int, end: int, token: str, window: int = 12) -> tuple[str, str, str]:
    before = text[max(0, start - window) : start]
    after = text[end : min(len(text), end + window)]
    highlighted = f"{before}[{token}]{after}"
    return before, after, highlighted


def _visible(s: str) -> str:
    """把空白类字符转为可见占位符，避免上下文本身全是空格时无法辨认。"""
    if not s:
        return ""
    return (
        s.replace("\u00a0", "·")
        .replace("\u3000", "【全角空格】")
        .replace("\t", "→")
        .replace(" ", "␣")
    )


def _build_locatable_snippet(f: InvisibleCharFinding) -> str:
    """构造可直接在原文中查找的定位文本（字符偏移 + 前后文 + 段首预览）。"""
    parts: List[str] = [f"字符位置：段内第 {f.char_offset + 1} 个字符"]
    before = _visible(f.context_before)
    after = _visible(f.context_after)
    if before or after:
        parts.append(f"前文：…{before} | 后文：{after}…")
    return "\n".join(parts)


class InvisibleCharChecker:
    """只读不可见字符扫描器。"""

    def __init__(
        self,
        check_consecutive_spaces: bool = True,
        check_tabs: bool = True,
        check_fullwidth_space: bool = True,
        context_window: int = 12,
        check_listed_invisible: bool = True,
        check_control_chars: bool = True,
        check_special_whitespace: bool = True,
    ):
        self.check_consecutive_spaces = check_consecutive_spaces
        self.check_tabs = check_tabs
        self.check_fullwidth_space = check_fullwidth_space
        self.check_listed_invisible = check_listed_invisible
        self.check_control_chars = check_control_chars
        self.check_special_whitespace = check_special_whitespace
        self.context_window = context_window

    def scan_paragraph(self, file_name: str, paragraph: ParsedParagraph) -> List[InvisibleCharFinding]:
        text = paragraph.text
        if not text:
            return []

        findings: List[InvisibleCharFinding] = []

        for idx, ch in enumerate(text):
            cp = ord(ch)

            if cp in LISTED_INVISIBLE_CHARS:
                if cp == 0x0009 and not self.check_tabs:
                    continue
                if cp == 0x3000 and not self.check_fullwidth_space:
                    continue
                if not self.check_listed_invisible:
                    continue
                code_str = format_unicode_code(cp)
                before, after, highlighted = _build_context(
                    text, idx, idx + 1, code_str, self.context_window
                )
                findings.append(
                    InvisibleCharFinding(
                        file_name=file_name,
                        location=paragraph.location,
                        char_name=LISTED_INVISIBLE_CHARS[cp],
                        unicode_code=code_str,
                        raw_char=ch,
                        char_offset=idx,
                        context_before=before,
                        context_after=after,
                        highlighted_context=highlighted,
                        category="listed_invisible",
                        suggestion="人工确认后清理",
                    )
                )
                continue

            if cp in ABNORMAL_LINEBREAKS:
                if not self.check_control_chars:
                    continue
                code_str = format_unicode_code(cp)
                before, after, highlighted = _build_context(
                    text, idx, idx + 1, code_str, self.context_window
                )
                findings.append(
                    InvisibleCharFinding(
                        file_name=file_name,
                        location=paragraph.location,
                        char_name=ABNORMAL_LINEBREAKS[cp],
                        unicode_code=code_str,
                        raw_char=ch,
                        char_offset=idx,
                        context_before=before,
                        context_after=after,
                        highlighted_context=highlighted,
                        category="abnormal_linebreak",
                        suggestion="人工确认是否需要替换为正常段落或换行",
                    )
                )
                continue

            cat = unicodedata.category(ch)
            if cat == "Cc" and cp not in (0x000A, 0x000D, 0x000C):
                if not self.check_control_chars:
                    continue
                code_str = format_unicode_code(cp)
                before, after, highlighted = _build_context(
                    text, idx, idx + 1, code_str, self.context_window
                )
                findings.append(
                    InvisibleCharFinding(
                        file_name=file_name,
                        location=paragraph.location,
                        char_name="异常控制字符",
                        unicode_code=code_str,
                        raw_char=ch,
                        char_offset=idx,
                        context_before=before,
                        context_after=after,
                        highlighted_context=highlighted,
                        category="control_char",
                        suggestion="人工确认后清理",
                    )
                )
                continue

            if cat == "Zs" and cp != 0x0020:
                if not self.check_special_whitespace:
                    continue
                code_str = format_unicode_code(cp)
                uni_name = unicodedata.name(ch, "特殊Unicode空白字符")
                before, after, highlighted = _build_context(
                    text, idx, idx + 1, code_str, self.context_window
                )
                findings.append(
                    InvisibleCharFinding(
                        file_name=file_name,
                        location=paragraph.location,
                        char_name=f"特殊空白字符({uni_name})",
                        unicode_code=code_str,
                        raw_char=ch,
                        char_offset=idx,
                        context_before=before,
                        context_after=after,
                        highlighted_context=highlighted,
                        category="special_whitespace",
                        suggestion="人工确认后替换为普通空格或清理",
                    )
                )

        if self.check_consecutive_spaces:
            for match in CONSECUTIVE_SPACES_RE.finditer(text):
                start, end = match.span()
                count = end - start
                token = f"连续空格×{count}"
                before, after, highlighted = _build_context(
                    text, start, end, token, self.context_window
                )
                findings.append(
                    InvisibleCharFinding(
                        file_name=file_name,
                        location=paragraph.location,
                        char_name=f"连续空格（{count}个）",
                        unicode_code=f"U+0020×{count}",
                        raw_char=match.group(0),
                        char_offset=start,
                        context_before=before,
                        context_after=after,
                        highlighted_context=highlighted,
                        category="consecutive_spaces",
                        suggestion="人工确认是否应使用缩进或制表位替代连续空格",
                    )
                )

        return findings

    def scan_document(self, doc: ParsedDocument) -> List[InvisibleCharFinding]:
        all_findings: List[InvisibleCharFinding] = []
        for para in doc.iter_all_paragraphs():
            all_findings.extend(self.scan_paragraph(doc.file_name, para))
        return all_findings

    def check(self, doc: ParsedDocument, config: Dict[str, Any]) -> Tuple[List[CheckIssue], int]:
        """阶段二统一检查引擎适配接口。"""
        inv_cfg = config.get("invisible_chars", {}) if isinstance(config, dict) else {}
        scanner = InvisibleCharChecker(
            check_consecutive_spaces=bool(inv_cfg.get("check_consecutive_spaces", True)),
            check_tabs=bool(inv_cfg.get("check_tabs", True)),
            check_fullwidth_space=bool(inv_cfg.get("check_fullwidth_space", True)),
            check_listed_invisible=bool(inv_cfg.get("check_listed_invisible", True)),
            check_control_chars=bool(inv_cfg.get("check_control_chars", True)),
            check_special_whitespace=bool(inv_cfg.get("check_special_whitespace", True)),
            context_window=self.context_window,
        )
        findings = scanner.scan_document(doc)
        issues: List[CheckIssue] = []
        for f in findings:
            # 零宽/双向/BOM/控制字符为警告，制表符/全角空格/连续空格按提示或警告区分
            sev = Severity.WARNING if f.category in ("listed_invisible", "control_char", "abnormal_linebreak") else Severity.INFO
            if f.unicode_code in ("U+0009", "U+3000"):
                sev = Severity.INFO
            issues.append(
                CheckIssue(
                    issue_id=0,
                    file_name=f.file_name,
                    location=f.location,
                    category=IssueCategory.INVISIBLE_CHAR,
                    check_item=f"不可见字符：{f.char_name}",
                    actual_value=f"{f.char_name} ({f.unicode_code})",
                    expected_value="无异常不可见字符",
                    severity=sev,
                    rule_id=f"INV-{f.unicode_code}",
                    suggestion=f.suggestion,
                    text_snippet=_build_locatable_snippet(f),
                )
            )
        passed = 1 if not issues else 0
        return issues, passed
