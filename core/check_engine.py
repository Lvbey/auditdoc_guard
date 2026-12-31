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
from checks.bracket_checker import BracketChecker
from checks.body_number_checker import BodyNumberChecker
from checks.font_checker import FontChecker
from checks.hidden_info_checker import HiddenInfoChecker
from checks.invisible_char_checker import InvisibleCharChecker
from checks.page_checker import PageChecker
from checks.paragraph_checker import ParagraphChecker
from checks.plugin_rule_checker import PluginRuleChecker
from checks.table_cell_whitespace_checker import TableCellWhitespaceChecker
from checks.table_checker import TableChecker
from core.document_classifier import DocumentClassifier
from core.document_parser import DocumentParser, DocumentValidationError
from core.models import (
    CheckIssue,
    CheckStatistics,
    ContentArea,
    DocumentCheckResult,
    IssueCategory,
    LocationRef,
    ParsedDocument,
    Severity,
)
from rules.check_catalog import register_plugin_items
from rules.check_items import (
    ITEMS_BY_MODULE,
    filter_issues_by_enabled,
    module_enabled,
)
from rules.plugins import LoadedPlugin, load_plugins
from rules.rule_manager import RuleManager


class _PluginAdapter:
    """把 Python 插件的 check(doc, config) 适配为引擎检查器。"""

    def __init__(self, plugin: LoadedPlugin) -> None:
        self._plugin = plugin

    def check(self, doc: ParsedDocument, config: Dict[str, Any]):
        try:
            return self._plugin.check(doc, config)  # type: ignore[misc]
        except Exception as exc:  # noqa: BLE001 — 插件异常不能拖垮整次检查
            issue = CheckIssue(
                issue_id=0,
                file_name=doc.file_name,
                location=doc.paragraphs[0].location if doc.paragraphs else LocationRef(area=ContentArea.BODY),
                category=IssueCategory.PARAGRAPH,
                check_item=f"插件「{self._plugin.name}」执行出错",
                actual_value=str(exc)[:200],
                expected_value="插件正常执行",
                severity=Severity.WARNING,
                rule_id="PLUGIN-ERROR",
                suggestion=f"请检查插件文件 {self._plugin.source.name}，或暂时移出插件目录。",
                text_snippet="",
            )
            return [issue], 0


# 8 大模块开关字段名 ↔ 注册表模块 ID
_OPTION_FIELD_TO_MODULE = {
    "check_font": "font",
    "check_alignment": "alignment",
    "check_paragraph": "paragraph",
    "check_table": "table",
    "check_amount": "amount",
    "check_invisible_chars": "invisible_chars",
    "check_page": "page",
    "check_hidden_info": "hidden_info",
}


@dataclass
class CheckOptions:
    """检查任务模块开关（SRS 4.2：默认启用全部检查项目）。

    ``enabled_items``：细粒度子项启用状态（{item_id: bool}）。
    为 None 时表示全部启用；不为 None 时模块开关自动按子项状态推导
    （模块下任一子项启用即视为模块启用），无需再单独维护模块开关。
    """

    check_font: bool = True
    check_alignment: bool = True
    check_paragraph: bool = True
    check_table: bool = True
    check_amount: bool = True
    check_invisible_chars: bool = True
    check_page: bool = True
    check_hidden_info: bool = True
    enabled_items: Optional[Dict[str, bool]] = None

    def is_module_enabled(self, module: str) -> bool:
        """细粒度子项优先：有子项状态时按子项推导，否则用模块开关。"""
        if self.enabled_items is not None:
            return module_enabled(self.enabled_items, module)
        field_name = next(
            (k for k, v in _OPTION_FIELD_TO_MODULE.items() if v == module), None
        )
        return bool(getattr(self, field_name)) if field_name else True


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
        self.cell_whitespace_checker = TableCellWhitespaceChecker()
        self.amount_checker = AmountChecker()
        self.bracket_checker = BracketChecker()
        self.body_number_checker = BodyNumberChecker()
        self.invisible_char_checker = InvisibleCharChecker()
        self.page_checker = PageChecker()
        self.hidden_info_checker = HiddenInfoChecker()

        # 插件扩展（Python 插件 + 声明式规则）；加载失败不影响内置检查
        self.plugins, self.plugin_errors = load_plugins()
        _rejected = register_plugin_items([it for p in self.plugins for it in p.items])
        if _rejected:
            self.plugin_errors.append(f"以下插件目录项与内置/其他插件冲突，已忽略：{', '.join(_rejected)}")
        self.plugin_rule_checker = PluginRuleChecker(self.plugins)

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
        skipped_count = 0

        checkers = [
            ("font", self.font_checker),
            ("alignment", self.alignment_checker),
            ("paragraph", self.paragraph_checker),
            ("table", self.table_checker),
            ("table", self.cell_whitespace_checker),  # 单元格数字 / 文字空格归入表格类
            ("amount", self.amount_checker),
            ("paragraph", self.bracket_checker),  # 括号混用归入段落排版类
            ("paragraph", self.body_number_checker),  # 正文千分位数字归入段落排版类
            ("invisible_chars", self.invisible_char_checker),
            ("page", self.page_checker),
            ("hidden_info", self.hidden_info_checker),
        ]
        for module, checker in checkers:
            if not opts.is_module_enabled(module):
                continue
            issues, passed = checker.check(doc, config)
            # 细粒度子项过滤：被禁用子项产生的问题不进入结果
            if opts.enabled_items is not None:
                issues, removed = filter_issues_by_enabled(issues, opts.enabled_items)
                if removed:
                    skipped_count += removed
            all_issues.extend(issues)
            total_passed += passed

        # 插件检查器不受内置模块开关控制：规则引擎 / Python 插件各自按目录项启用状态
        # 决定是否执行，产出再经同一套细粒度过滤，保证「规范未勾选 → 不报」。
        if self.plugins:
            plugin_checkers: List[Any] = [self.plugin_rule_checker]
            plugin_checkers.extend(_PluginAdapter(p) for p in self.plugins if p.kind == "python" and p.check is not None)
            for checker in plugin_checkers:
                if isinstance(checker, PluginRuleChecker) and opts.enabled_items is not None:
                    issues, passed = checker.check_with_items(doc, config, opts.enabled_items)
                else:
                    issues, passed = checker.check(doc, config)
                if opts.enabled_items is not None:
                    issues, removed = filter_issues_by_enabled(issues, opts.enabled_items)
                    if removed:
                        skipped_count += removed
                all_issues.extend(issues)
                total_passed += passed

        # 3. 统一分配连续问题序号（1-based）
        for idx, iss in enumerate(all_issues, start=1):
            iss.issue_id = idx

        # 4. 汇总统计指标（SRS 13.1）
        stats = self._compute_statistics(doc, all_issues, total_passed)

        parse_limitations = list(doc.parse_limitations)
        if skipped_count:
            parse_limitations.append(
                f"已按检查项配置跳过 {skipped_count} 处被禁用子项的问题。"
            )

        return DocumentCheckResult(
            file_name=doc.file_name,
            file_path=doc.file_path,
            sha256=doc.sha256,
            profile_name=profile_name,
            profile_version=profile_version,
            status="ok",
            statistics=stats,
            issues=all_issues,
            parse_limitations=parse_limitations,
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
