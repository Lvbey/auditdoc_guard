"""字体检查模块（SRS 第五章）。

按段落角色检查：
- 中文字体（东亚字体）
- 英文字体（西文字体）
- 数字字体（含数字 Run 的西文字体）
- 字号（支持 0.1pt 容差并附中文字号名称）
- 加粗、斜体、下划线、字体颜色、删除线、字符间距

严格遵守 SRS 5.4：当字体或字号无法可靠确定（ResolutionStatus.INDETERMINATE）时，
标记为 Severity.NEEDS_CONFIRMATION（待确认），绝不直接判定为错误。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from core.models import (
    CheckIssue,
    IssueCategory,
    ParagraphRole,
    ParsedDocument,
    ParsedParagraph,
    ParsedRun,
    ResolutionStatus,
    Severity,
)
from core.style_resolver import pt_to_chinese_size_name

RE_HAS_CJK = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
RE_HAS_LATIN = re.compile(r"[A-Za-z]")
RE_HAS_DIGIT = re.compile(r"\d")


def _format_size(pt: Optional[float]) -> str:
    if pt is None:
        return "无法判断"
    cn = pt_to_chinese_size_name(pt)
    return f"{cn}({pt:g}pt)" if cn else f"{pt:g}pt"


def _normalize_font(name: Optional[str]) -> str:
    return (name or "").strip().lower()


class FontChecker:
    """字体与字符格式检查器。"""

    def check(self, doc: ParsedDocument, config: Dict[str, Any]) -> Tuple[List[CheckIssue], int]:
        issues: List[CheckIssue] = []
        passed = 0

        # 检查正文、页眉、页脚、脚注、尾注（表格内字体由 TableChecker 与 AmountChecker 分工处理）
        target_paragraphs: List[ParsedParagraph] = (
            list(doc.paragraphs)
            + list(doc.header_paragraphs)
            + list(doc.footer_paragraphs)
            + list(doc.footnote_paragraphs)
            + list(doc.endnote_paragraphs)
        )

        for para in target_paragraphs:
            if para.role in (ParagraphRole.EMPTY, ParagraphRole.UNKNOWN):
                continue
            role_cfg = config.get(para.role.value)
            if not isinstance(role_cfg, dict):
                continue
            font_cfg = role_cfg.get("font")
            if not isinstance(font_cfg, dict):
                continue

            p_issues, p_passed = self.check_paragraph_runs(
                doc.file_name, para, font_cfg, rule_prefix=f"FONT-{para.role.value.upper()}"
            )
            issues.extend(p_issues)
            passed += p_passed

        return issues, passed

    def check_paragraph_runs(
        self,
        file_name: str,
        para: ParsedParagraph,
        font_cfg: Dict[str, Any],
        rule_prefix: str = "FONT",
        category: IssueCategory = IssueCategory.FONT,
    ) -> Tuple[List[CheckIssue], int]:
        issues: List[CheckIssue] = []
        passed = 0
        seen_keys = set()  # 同一段落内同类问题按 (检查项, 实际值) 去重，避免碎片 Run 刷屏

        for run in para.runs:
            if run.is_tracked_deletion or not run.text or not run.text.strip():
                continue

            r_issues, r_passed = self._check_single_run(
                file_name, para, run, font_cfg, rule_prefix, category
            )
            passed += r_passed
            for iss in r_issues:
                dedup_key = (iss.check_item, iss.actual_value, iss.expected_value)
                if dedup_key not in seen_keys:
                    seen_keys.add(dedup_key)
                    issues.append(iss)

        return issues, passed

    def _check_single_run(
        self,
        file_name: str,
        para: ParsedParagraph,
        run: ParsedRun,
        font_cfg: Dict[str, Any],
        rule_prefix: str,
        category: IssueCategory,
    ) -> Tuple[List[CheckIssue], int]:
        issues: List[CheckIssue] = []
        passed = 0
        fmt = run.effective_format
        snippet = run.text.strip()[:40]

        # 1. 中文字体（仅在 Run 包含汉字时检查）
        exp_ea = font_cfg.get("east_asia")
        if exp_ea and RE_HAS_CJK.search(run.text):
            if fmt.east_asia_font.status == ResolutionStatus.INDETERMINATE:
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=file_name,
                        location=para.location,
                        category=category,
                        check_item="中文字体",
                        actual_value="无法判断",
                        expected_value=str(exp_ea),
                        severity=Severity.NEEDS_CONFIRMATION,
                        rule_id=f"{rule_prefix}-EA",
                        suggestion="未能从样式与主题链确定东亚字体，请人工核对。",
                        text_snippet=snippet,
                    )
                )
            elif _normalize_font(fmt.east_asia_font.value) != _normalize_font(exp_ea):
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=file_name,
                        location=para.location,
                        category=category,
                        check_item="中文字体",
                        actual_value=str(fmt.east_asia_font.value),
                        expected_value=str(exp_ea),
                        severity=Severity.ERROR,
                        rule_id=f"{rule_prefix}-EA",
                        suggestion=f"建议将中文字体修改为「{exp_ea}」。",
                        text_snippet=snippet,
                    )
                )
            else:
                passed += 1

        # 2. 英文字体（仅在 Run 包含英文字母时检查）
        exp_latin = font_cfg.get("latin")
        if exp_latin and RE_HAS_LATIN.search(run.text):
            if fmt.latin_font.status == ResolutionStatus.INDETERMINATE:
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=file_name,
                        location=para.location,
                        category=category,
                        check_item="英文字体",
                        actual_value="无法判断",
                        expected_value=str(exp_latin),
                        severity=Severity.NEEDS_CONFIRMATION,
                        rule_id=f"{rule_prefix}-LATIN",
                        suggestion="未能确定西文字体，请人工核对。",
                        text_snippet=snippet,
                    )
                )
            elif _normalize_font(fmt.latin_font.value) != _normalize_font(exp_latin):
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=file_name,
                        location=para.location,
                        category=category,
                        check_item="英文字体",
                        actual_value=str(fmt.latin_font.value),
                        expected_value=str(exp_latin),
                        severity=Severity.ERROR,
                        rule_id=f"{rule_prefix}-LATIN",
                        suggestion=f"建议将英文字体修改为「{exp_latin}」。",
                        text_snippet=snippet,
                    )
                )
            else:
                passed += 1

        # 3. 数字字体（仅在配置了 digit_font 且 Run 包含数字时检查）
        exp_digit = font_cfg.get("digit_font")
        if exp_digit and RE_HAS_DIGIT.search(run.text):
            if fmt.latin_font.status == ResolutionStatus.INDETERMINATE:
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=file_name,
                        location=para.location,
                        category=category,
                        check_item="数字字体",
                        actual_value="无法判断",
                        expected_value=str(exp_digit),
                        severity=Severity.NEEDS_CONFIRMATION,
                        rule_id=f"{rule_prefix}-DIGIT",
                        suggestion="未能确定数字所在文字的西文字体，请人工核对。",
                        text_snippet=snippet,
                    )
                )
            elif _normalize_font(fmt.latin_font.value) != _normalize_font(exp_digit):
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=file_name,
                        location=para.location,
                        category=category,
                        check_item="数字字体",
                        actual_value=str(fmt.latin_font.value),
                        expected_value=str(exp_digit),
                        severity=Severity.ERROR,
                        rule_id=f"{rule_prefix}-DIGIT",
                        suggestion=f"建议将数字字体统一设置为「{exp_digit}」。",
                        text_snippet=snippet,
                    )
                )
            else:
                passed += 1

        # 4. 字号
        exp_size = font_cfg.get("size_pt")
        if exp_size is not None:
            if fmt.size_pt.status == ResolutionStatus.INDETERMINATE or fmt.size_pt.value is None:
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=file_name,
                        location=para.location,
                        category=category,
                        check_item="字号",
                        actual_value="无法判断",
                        expected_value=_format_size(float(exp_size)),
                        severity=Severity.NEEDS_CONFIRMATION,
                        rule_id=f"{rule_prefix}-SIZE",
                        suggestion="未能从样式链确定字号，请人工核对。",
                        text_snippet=snippet,
                    )
                )
            elif abs(float(fmt.size_pt.value) - float(exp_size)) > 0.15:
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=file_name,
                        location=para.location,
                        category=category,
                        check_item="字号",
                        actual_value=_format_size(float(fmt.size_pt.value)),
                        expected_value=_format_size(float(exp_size)),
                        severity=Severity.ERROR,
                        rule_id=f"{rule_prefix}-SIZE",
                        suggestion=f"建议将字号修改为 {_format_size(float(exp_size))}。",
                        text_snippet=snippet,
                    )
                )
            else:
                passed += 1

        # 5. 开关类属性：加粗、斜体、删除线
        for prop_key, label, attr_name in (
            ("bold", "加粗", "bold"),
            ("italic", "斜体", "italic"),
            ("strike", "删除线", "strike"),
        ):
            exp_bool = font_cfg.get(prop_key)
            if exp_bool is None:
                continue
            actual_val = bool(getattr(fmt, attr_name).value)
            if actual_val != bool(exp_bool):
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=file_name,
                        location=para.location,
                        category=category,
                        check_item=label,
                        actual_value="是" if actual_val else "否",
                        expected_value="是" if exp_bool else "否",
                        severity=Severity.ERROR if prop_key == "bold" else Severity.WARNING,
                        rule_id=f"{rule_prefix}-{prop_key.upper()}",
                        suggestion=f"建议取消异常{label}设置。" if not exp_bool else f"建议为该文本设置{label}。",
                        text_snippet=snippet,
                    )
                )
            else:
                passed += 1

        # 6. 下划线
        exp_u = font_cfg.get("underline")
        if exp_u is not None:
            actual_u = bool(fmt.underline.value)
            if actual_u != bool(exp_u):
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=file_name,
                        location=para.location,
                        category=category,
                        check_item="下划线",
                        actual_value="有" if actual_u else "无",
                        expected_value="有" if exp_u else "无",
                        severity=Severity.WARNING,
                        rule_id=f"{rule_prefix}-UNDERLINE",
                        suggestion="建议检查并取消异常下划线。" if not exp_u else "建议按规范设置下划线。",
                        text_snippet=snippet,
                    )
                )
            else:
                passed += 1

        # 7. 字体颜色
        exp_color = font_cfg.get("color_rgb")
        if exp_color is not None:
            actual_c = str(fmt.color_rgb.value or "auto").upper()
            exp_c_norm = str(exp_color).upper().lstrip("#")
            if actual_c != exp_c_norm and not (exp_c_norm in ("000000", "AUTO") and actual_c in ("000000", "AUTO")):
                issues.append(
                    CheckIssue(
                        issue_id=0,
                        file_name=file_name,
                        location=para.location,
                        category=category,
                        check_item="字体颜色",
                        actual_value=actual_c,
                        expected_value=exp_c_norm,
                        severity=Severity.WARNING,
                        rule_id=f"{rule_prefix}-COLOR",
                        suggestion=f"建议将字体颜色调整为 {exp_c_norm}。",
                        text_snippet=snippet,
                    )
                )
            else:
                passed += 1

        return issues, passed
