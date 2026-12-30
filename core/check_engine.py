"""统一检查引擎调度器（SRS 第四章 / 第十三章 / 第二十章阶段二）。

串联：
1. DocumentParser（只读 DOCX 解析与五项校验）
2. DocumentClassifier（确定性段落角色分类）
3. RuleManager（YAML 检查规范加载与校验）
4. 八大检查模块（字体、对齐、段落排版、表格、金额列、不可见字符、页面格式、隐藏信息）
5. 统一结果统计与容错批量执行（单个文件异常绝不中断批量任务，SRS 4.3）
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from checks.alignment_checker import AlignmentChecker
from checks.amount_checker import AmountChecker
from checks.font_checker import FontChecker
from checks.hidden_info_checker import HiddenInfoChecker
from checks.invisible_char_checker import InvisibleCharChecker
from checks.page_checker import PageChecker
from checks.paragraph_checker import ParagraphChecker
from checks.table_checker import TableChecker
from core.document_classifier import DocumentClassifier
from core.document_parser import DocumentParser, DocumentValidationError
from core.models import (
    CheckIssue,
    CheckStatistics,
    DocumentCheckResult,
    ParsedDocument,
    Severity,
)
from rules.rule_manager import RuleManager


@dataclass
class CheckOptions:
    """检查任务模块开关（SRS 4.2：默认启用全部检查项目）。"""

    check_font: bool = True
    check_alignment: bool = True
    check_paragraph: bool = True
    check_table: bool = True
    check_amount: bool = True
    check_invisible_chars: bool = True
    check_page: bool = True
    check_hidden_info: bool = True


class CheckEngine:
    """AuditDoc Guard 核心确定性检查引擎。"""

    def __init__(self, rule_manager: Optional[RuleManager] = None):
        self.parser = DocumentParser()
        self.classifier = DocumentClassifier()
        self.rule_manager = rule_manager or RuleManager()

        self.font_checker = FontChecker()
        self.alignment_checker = AlignmentChecker()
        self.paragraph_checker = ParagraphChecker()
        self.table_checker = TableChecker()
        self.amount_checker = AmountChecker()
        self.invisible_char_checker = InvisibleCharChecker()
        self.page_checker = PageChecker()
        self.hidden_info_checker = HiddenInfoChecker()

    def check_file(
        self,
        file_path: str | Path,
        profile: str | Path | Dict[str, Any] = "audit_report_reference",
        options: Optional[CheckOptions] = None,
    ) -> DocumentCheckResult:
        """执行单个 DOCX 文件的完整规则检查。"""
        path = Path(file_path)
        opts = options or CheckOptions()

        config = (
            profile
            if isinstance(profile, dict)
            else self.rule_manager.load_profile(profile)
        )
        meta = config.get("profile", {})
        profile_name = str(meta.get("name", "未命名规范"))
        profile_version = str(meta.get("version", "1.0"))

        try:
            doc = self.parser.parse(path)
        except DocumentValidationError as exc:
            return DocumentCheckResult(
                file_name=path.name,
                file_path=str(path),
                profile_name=profile_name,
                profile_version=profile_version,
                status="error",
                error_code=exc.code,
                error_message=exc.message,
            )

        return self.check_parsed_document(doc, config, opts)

    def check_parsed_document(
        self,
        doc: ParsedDocument,
        config: Dict[str, Any],
        options: Optional[CheckOptions] = None,
    ) -> DocumentCheckResult:
        """对已解析的 ParsedDocument 执行全套规则检查。"""
        opts = options or CheckOptions()
        meta = config.get("profile", {})
        profile_name = str(meta.get("name", "未命名规范"))
        profile_version = str(meta.get("version", "1.0"))

        # 1. 段落角色分类
        self.classifier.classify_document(doc, config)

        # 2. 按启用开关依次执行八大检查器
        all_issues: List[CheckIssue] = []
        total_passed = 0

        checkers = [
            (opts.check_font, self.font_checker),
            (opts.check_alignment, self.alignment_checker),
            (opts.check_paragraph, self.paragraph_checker),
            (opts.check_table, self.table_checker),
            (opts.check_amount, self.amount_checker),
            (opts.check_invisible_chars, self.invisible_char_checker),
            (opts.check_page, self.page_checker),
            (opts.check_hidden_info, self.hidden_info_checker),
        ]
        for enabled, checker in checkers:
            if not enabled:
                continue
            issues, passed = checker.check(doc, config)
            all_issues.extend(issues)
            total_passed += passed

        # 3. 统一分配连续问题序号（1-based）
        for idx, iss in enumerate(all_issues, start=1):
            iss.issue_id = idx

        # 4. 汇总统计指标（SRS 13.1）
        stats = self._compute_statistics(doc, all_issues, total_passed)

        return DocumentCheckResult(
            file_name=doc.file_name,
            file_path=doc.file_path,
            sha256=doc.sha256,
            profile_name=profile_name,
            profile_version=profile_version,
            status="ok",
            statistics=stats,
            issues=all_issues,
            parse_limitations=doc.parse_limitations,
        )

    def check_batch(
        self,
        file_paths: Sequence[str | Path],
        profile: str | Path | Dict[str, Any] = "audit_report_reference",
        options: Optional[CheckOptions] = None,
    ) -> List[DocumentCheckResult]:
        """批量检查多个 DOCX 文件（单个文件失败不影响其余文件，SRS 4.3）。"""
        config = (
            profile
            if isinstance(profile, dict)
            else self.rule_manager.load_profile(profile)
        )
        results: List[DocumentCheckResult] = []
        for fp in file_paths:
            try:
                results.append(self.check_file(fp, profile=config, options=options))
            except Exception as exc:  # 兜底防护，绝不因单文件异常中断批处理
                p = Path(fp)
                results.append(
                    DocumentCheckResult(
                        file_name=p.name,
                        file_path=str(p),
                        status="error",
                        error_code="UNEXPECTED_ERROR",
                        error_message=str(exc),
                    )
                )
        return results

    @staticmethod
    def _compute_statistics(
        doc: ParsedDocument, issues: List[CheckIssue], passed_count: int
    ) -> CheckStatistics:
        all_paras = list(doc.iter_all_paragraphs())
        all_tables = list(doc.iter_all_tables())
        cell_count = sum(
            len(row.cells) for tbl in all_tables for row in tbl.rows
        )
        char_count = sum(len(p.text) for p in all_paras)

        return CheckStatistics(
            file_count=1,
            paragraph_count=len(all_paras),
            table_count=len(all_tables),
            cell_count=cell_count,
            char_count=char_count,
            error_count=sum(1 for i in issues if i.severity == Severity.ERROR),
            warning_count=sum(1 for i in issues if i.severity == Severity.WARNING),
            needs_confirmation_count=sum(
                1 for i in issues if i.severity == Severity.NEEDS_CONFIRMATION
            ),
            info_count=sum(1 for i in issues if i.severity == Severity.INFO),
            passed_check_count=passed_count,
        )
