"""AuditDoc Guard 命令行工具（支持阶段一解析、阶段二规则检查、阶段四报告导出与可信分页映射）。

用法示例：
    python cli.py check tests/samples/sample_audit_full.docx --export-xlsx report.xlsx --export-html report.html
    python cli.py check tests/samples/sample_audit_full.docx --map-pages
    python cli.py inspect tests/samples/sample_fonts.docx
    python cli.py profiles
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from checks.invisible_char_checker import InvisibleCharChecker
from core.check_engine import CheckEngine, CheckOptions
from core.document_parser import DocumentParser, DocumentValidationError
from core.models import DocumentCheckResult, Severity
from core.page_mapper import PageMapper
from reports.excel_report import export_excel_report
from reports.html_report import export_html_report
from rules.rule_manager import RuleManager


def inspect_single_file(file_path: Path, invisible_only: bool = False) -> Dict[str, Any]:
    parser = DocumentParser()
    checker = InvisibleCharChecker()
    try:
        doc = parser.parse(file_path)
    except DocumentValidationError as exc:
        return {
            "file_name": file_path.name,
            "status": "error",
            "error_code": exc.code,
            "error_message": exc.message,
        }

    inv_findings = checker.scan_document(doc)

    if invisible_only:
        return {
            "file_name": doc.file_name,
            "status": "ok",
            "sha256": doc.sha256,
            "invisible_char_count": len(inv_findings),
            "invisible_chars": [f.to_dict() for f in inv_findings],
            "parse_limitations": doc.parse_limitations,
        }

    return {
        "status": "ok",
        "summary": doc.to_summary_dict(),
        "sections": [s.to_dict() for s in doc.sections],
        "paragraphs": [p.to_dict() for p in doc.paragraphs],
        "tables": [t.to_dict() for t in doc.tables],
        "invisible_char_count": len(inv_findings),
        "invisible_chars": [f.to_dict() for f in inv_findings],
    }


def _print_inspect_report(result: Dict[str, Any], invisible_only: bool = False) -> None:
    if result.get("status") != "ok":
        print(f"[失败] {result['file_name']}: ({result['error_code']}) {result['error_message']}")
        return

    if invisible_only:
        print(f"=== {result['file_name']}（不可见字符专项扫描） ===")
        print(f"发现异常字符数: {result['invisible_char_count']}")
        for idx, item in enumerate(result["invisible_chars"], start=1):
            print(
                f"  {idx}. [{item['position']}] {item['char_name']} ({item['unicode_code']}) "
                f"上下文: {item['highlighted_context']}"
            )
        return

    s = result["summary"]
    print(f"=== AuditDoc Guard 解析摘要：{s['file_name']} ===")
    print(
        f"结构统计: 正文段落={s['body_paragraph_count']}, 表格={s['body_table_count']}, "
        f"分节={s['section_count']}, 不可见字符={result['invisible_char_count']}"
    )


def _print_check_result(res: DocumentCheckResult, only_errors: bool = False) -> None:
    if res.status != "ok":
        print(f"[检查失败] {res.file_name}: ({res.error_code}) {res.error_message}")
        return

    st = res.statistics
    print(f"=== AuditDoc Guard 格式检查报告：{res.file_name} ===")
    print(f"使用规范: {res.profile_name} (v{res.profile_version}) | SHA-256: {res.sha256[:16]}...")
    print(
        f"统计: 段落={st.paragraph_count}, 表格={st.table_count}, 单元格={st.cell_count}, "
        f"字符={st.char_count} | 错误={st.error_count}, 警告={st.warning_count}, "
        f"待确认={st.needs_confirmation_count}, 提示={st.info_count}, 通过项={st.passed_check_count}"
    )

    shown = [
        i for i in res.issues if (not only_errors or i.severity == Severity.ERROR)
    ]
    for iss in shown:
        risk = f" [{iss.risk_type}]" if iss.risk_type else ""
        pg = f" [第{iss.page_number}页]" if iss.page_number is not None else ""
        print(
            f"  #{iss.issue_id} [{iss.severity.value}]{risk} [{iss.category.value}]{pg} "
            f"{iss.location.format_position()} | {iss.check_item}: "
            f"实际={iss.actual_value} / 期望={iss.expected_value} ({iss.rule_id})"
        )


def main(argv: List[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="auditdoc-guard",
        description="审计文档卫士（AuditDoc Guard）核心解析、规则检查与报告导出命令行工具",
    )
    sub = ap.add_subparsers(dest="command", required=True)

    p_inspect = sub.add_parser("inspect", help="阶段一：底层 OOXML 结构与不可见字符解析")
    p_inspect.add_argument("target", help="DOCX 文件路径或目录")
    p_inspect.add_argument("--json", action="store_true", dest="as_json")
    p_inspect.add_argument("--invisible-only", action="store_true")

    p_check = sub.add_parser("check", help="阶段二/四：执行完整 YAML 规范格式检查与报告导出")
    p_check.add_argument("target", help="DOCX 文件路径或目录")
    p_check.add_argument(
        "--profile",
        default="audit_report_reference",
        help="检查规范 ID 或 YAML 路径（默认 audit_report_reference）",
    )
    p_check.add_argument("--json", action="store_true", dest="as_json")
    p_check.add_argument("--only-errors", action="store_true")
    p_check.add_argument("--map-pages", action="store_true", help="尝试调用本地渲染引擎执行可信页码映射")
    p_check.add_argument("--export-xlsx", dest="export_xlsx", help="导出 Excel (XLSX) 检查报告路径")
    p_check.add_argument("--export-html", dest="export_html", help="导出离线独立 HTML 检查报告路径")

    sub.add_parser("profiles", help="列出所有可用检查规范")

    args = ap.parse_args(argv)

    if args.command == "profiles":
        rm = RuleManager()
        for item in rm.list_profiles():
            tag = "[参考模板]" if item["is_reference_template"] else "[自定义]"
            print(f"- {item['id']} {tag}: {item['name']} (v{item['version']})")
        return 0

    target = Path(args.target)
    files = sorted(target.glob("*.docx")) if target.is_dir() else [target]

    if args.command == "inspect":
        results = [inspect_single_file(f, invisible_only=args.invisible_only) for f in files]
        if args.as_json:
            payload: Any = results[0] if len(results) == 1 and not target.is_dir() else results
            print(json.dumps(payload, ensure_ascii=False, indent=2))
        else:
            for r in results:
                _print_inspect_report(r, invisible_only=args.invisible_only)
        return 1 if (not target.is_dir() and results and results[0].get("status") != "ok") else 0

    engine = CheckEngine()
    mapper = PageMapper()
    results_obj: List[DocumentCheckResult] = []
    for f in files:
        if args.map_pages:
            try:
                doc = engine.parser.parse(f)
                cfg = engine.rule_manager.load_profile(args.profile)
                res = engine.check_parsed_document(doc, cfg, CheckOptions())
                mapper.map_document_pages(f, doc, res)
                results_obj.append(res)
            except DocumentValidationError as exc:
                results_obj.append(
                    DocumentCheckResult(
                        file_name=f.name,
                        file_path=str(f),
                        status="error",
                        error_code=exc.code,
                        error_message=exc.message,
                    )
                )
        else:
            results_obj.append(engine.check_file(f, profile=args.profile, options=CheckOptions()))

    if args.export_xlsx:
        out_x = export_excel_report(results_obj, args.export_xlsx)
        if not args.as_json:
            print(f"[已导出 Excel 报告] {out_x}")
    if args.export_html:
        out_h = export_html_report(results_obj, args.export_html)
        if not args.as_json:
            print(f"[已导出 HTML 报告] {out_h}")

    if args.as_json:
        payload = (
            results_obj[0].to_dict()
            if len(results_obj) == 1 and not target.is_dir()
            else [r.to_dict() for r in results_obj]
        )
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for r in results_obj:
            _print_check_result(r, only_errors=args.only_errors)
            print()

    return 1 if (not target.is_dir() and results_obj and results_obj[0].status != "ok") else 0


if __name__ == "__main__":
    raise SystemExit(main())
