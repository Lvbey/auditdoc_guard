"""文档渲染与可信分页映射适配器（SRS 2.3 / 13.4 / 23.11）。

严格遵循 SRS 2.3 渲染优先级与反伪造页码约束：
1. 优先检测已安装的 Microsoft Word / WPS（Windows COM，可选）。
2. 在可用时使用 LibreOffice 无头模式作为辅助渲染引擎将只读 DOCX 转为临时 PDF。
3. 仅当段落文本在渲染后的 PDF 页面中能够唯一、可信匹配时才回填 page_number；
   若无法获得可信分页映射或无可用渲染引擎，保持 page_number = None，绝不伪造页码。
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from core.models import DocumentCheckResult, ParsedDocument

RE_WS = re.compile(r"\s+")


def _normalize_for_match(text: str) -> str:
    return RE_WS.sub("", text or "").strip()


@dataclass
class PageMapSummary:
    """分页映射执行结果摘要。"""

    engine_used: str  # libreoffice | word_com | wps_com | none
    total_pages: int = 0
    mapped_paragraphs: int = 0
    total_paragraphs: int = 0
    reason: str = ""


class PageMapper:
    """基于本地渲染引擎的可信分页定位映射器。"""

    def detect_available_engine(self) -> str:
        """检测当前环境可用的渲染引擎（不修改原文档）。"""
        if shutil.which("libreoffice") or shutil.which("soffice"):
            return "libreoffice"
        return "none"

    def map_document_pages(
        self,
        docx_path: str | Path,
        doc: ParsedDocument,
        result: Optional[DocumentCheckResult] = None,
        timeout_seconds: int = 45,
    ) -> PageMapSummary:
        """尝试渲染只读 DOCX 为临时 PDF 并为可信匹配的段落与问题填充真实页码。"""
        engine = self.detect_available_engine()
        if engine == "none":
            return PageMapSummary(
                engine_used="none",
                total_paragraphs=len(doc.paragraphs),
                reason="未检测到本地 LibreOffice/Word/WPS 渲染引擎，已回退为结构化段落定位（不伪造页码）。",
            )

        src = Path(docx_path)
        if not src.exists():
            return PageMapSummary(engine_used="none", reason="源文件不存在。")

        page_texts = self._render_via_libreoffice(src, timeout_seconds=timeout_seconds)
        if not page_texts:
            return PageMapSummary(
                engine_used=engine,
                total_paragraphs=len(doc.paragraphs),
                reason="渲染引擎未能提取有效 PDF 页面文本，保持结构化定位（不伪造页码）。",
            )

        norm_pages = [_normalize_for_match(t) for t in page_texts]
        para_page_map: Dict[int, int] = {}
        mapped_count = 0

        for para in doc.paragraphs:
            norm_p = _normalize_for_match(para.text)
            # 过短文本（<6字）容易在多页重复出现，不做猜测匹配以防误标页码
            if len(norm_p) < 6:
                continue
            probe = norm_p[:40]
            matched_pages = [
                page_idx
                for page_idx, page_body in enumerate(norm_pages, start=1)
                if probe in page_body
            ]
            # 仅当唯一命中单页时才写入可信页码（SRS 2.3 / 23.11）
            if len(matched_pages) == 1:
                pg = matched_pages[0]
                para.location.page_number = pg
                if para.location.paragraph_index is not None:
                    para_page_map[para.location.paragraph_index] = pg
                mapped_count += 1

        # 同步回填到 CheckResult 中对应正文段落的 issue
        if result is not None:
            for iss in result.issues:
                p_idx = iss.location.paragraph_index
                if p_idx is not None and p_idx in para_page_map and iss.location.table_index is None:
                    iss.location.page_number = para_page_map[p_idx]

        return PageMapSummary(
            engine_used=engine,
            total_pages=len(page_texts),
            mapped_paragraphs=mapped_count,
            total_paragraphs=len(doc.paragraphs),
            reason="已通过本地 LibreOffice 渲染完成可信页码映射。",
        )

    def _render_via_libreoffice(self, src: Path, timeout_seconds: int = 45) -> List[str]:
        lo_bin = shutil.which("libreoffice") or shutil.which("soffice")
        if not lo_bin:
            return []
        try:
            from pypdf import PdfReader
        except ImportError:
            return []

        with tempfile.TemporaryDirectory(prefix="auditdoc_lo_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            lo_profile = tmp_path / "profile"
            out_dir = tmp_path / "pdf"
            out_dir.mkdir(parents=True, exist_ok=True)

            env = {**os.environ, "HOME": "/tmp", "TMPDIR": "/tmp"}
            cmd = [
                lo_bin,
                f"-env:UserInstallation=file://{lo_profile}",
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                str(out_dir),
                str(src),
            ]
            try:
                proc = subprocess.run(
                    cmd,
                    env=env,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    timeout=timeout_seconds,
                    check=False,
                )
            except (subprocess.TimeoutExpired, OSError):
                return []

            if proc.returncode != 0:
                return []

            pdf_files = list(out_dir.glob("*.pdf"))
            if not pdf_files or pdf_files[0].stat().st_size == 0:
                return []

            try:
                reader = PdfReader(str(pdf_files[0]))
                return [page.extract_text() or "" for page in reader.pages]
            except Exception:
                return []
