"""离线独立 HTML 检查报告导出模块（SRS 第十四章 14.2 / 14.3）。

使用 Jinja2 渲染零外部网络依赖的独立 HTML 文件，支持：
- 浏览器直接离线打开
- 检查统计卡片与文件概况
- 前端多条件筛选与关键词搜索
- 打印友好样式（@media print）
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import List, Sequence

from jinja2 import Environment, FileSystemLoader, select_autoescape

from app.settings import get_resource_root
from core.models import DocumentCheckResult, IssueCategory
from ui.state import aggregate_statistics, collect_all_issues

TEMPLATE_DIR = get_resource_root() / "reports" / "report_template"


def export_html_report(
    results: Sequence[DocumentCheckResult], output_path: str | Path
) -> Path:
    """将单份或多份检查结果导出为独立离线 HTML 报告。"""
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    template_dir = get_resource_root() / "reports" / "report_template"
    env = Environment(
        loader=FileSystemLoader(str(template_dir)),
        autoescape=select_autoescape(["html", "j2"]),
    )
    template = env.get_template("report.html.j2")

    stats = aggregate_statistics(results)
    issues = collect_all_issues(results)
    file_names = list(dict.fromkeys(r.file_name for r in results))
    categories = [c.value for c in IssueCategory]

    limitations: List[str] = []
    for res in results:
        for lim in res.parse_limitations:
            if lim not in limitations:
                limitations.append(lim)

    html = template.render(
        generated_at=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        stats=stats,
        results=results,
        issues=issues,
        file_names=file_names,
        categories=categories,
        limitations=limitations,
    )
    out.write_text(html, encoding="utf-8")
    return out
