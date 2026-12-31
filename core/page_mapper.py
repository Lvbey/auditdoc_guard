"""文档渲染与可信分页映射适配器（SRS 2.3 / 13.4 / 23.11）。

严格遵循 SRS 2.3 渲染优先级与反伪造页码约束：
1. 优先使用已安装的 Microsoft Word / WPS（Windows COM）将只读 DOCX 转为临时 PDF；
2. Word/WPS 不可用时回退 LibreOffice 无头模式；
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
# 不可见/零宽字符：PDF 渲染时会丢弃，匹配前必须一并剔除，否则含此类字符的段落永远匹配不上
RE_INVISIBLE = re.compile(r"[\u200b\u200c\u200d\u2060\ufeff\u00ad]")

# COM ProgID 探测顺序（Word 优先，其次 WPS）
_COM_PROGIDS = ("Word.Application", "KWPS.Application", "WPS.Application")

_PS_COM_RENDER_TEMPLATE = r"""
$prog = '@@STATUS@@'
function Log($m) { Add-Content -Path $prog -Value $m -Encoding UTF8 }
$ErrorActionPreference = 'Stop'
$app = $null
$doc = $null
try {
    $app = New-Object -ComObject '@@PROGID@@'
    $app.Visible = $false
    try { $app.DisplayAlerts = 0 } catch {}
    $doc = $app.Documents.Open('@@SRC@@', $false, $true)   # ConfirmConversions=false, ReadOnly=true
    try { $doc.Repaginate() } catch {}
    $doc.ExportAsFixedFormat('@@PDF@@', 17)   # wdExportFormatPDF = 17
    Log 'OK'
} catch {
    Log ('ERR:' + $_.Exception.Message)
} finally {
    if ($doc -ne $null) { try { $doc.Close($false) } catch {} }
    if ($app -ne $null) { try { $app.Quit() } catch {} }
}
"""


def _fill_ps_template(src: str, pdf: str, status: str, progid: str) -> str:
    """填充 PowerShell 模板占位符（不能用 str.format——PS 花括号会冲突）。"""
    return (
        _PS_COM_RENDER_TEMPLATE
        .replace("@@SRC@@", src.replace("'", "''"))
        .replace("@@PDF@@", pdf.replace("'", "''"))
        .replace("@@STATUS@@", status.replace("'", "''"))
        .replace("@@PROGID@@", progid)
    )


def _normalize_for_match(text: str) -> str:
    text = RE_INVISIBLE.sub("", text or "")
    return RE_WS.sub("", text).strip()


@dataclass
class PageMapSummary:
    """分页映射执行结果摘要。"""

    engine_used: str  # word_com | wps_com | libreoffice | none
    total_pages: int = 0
    mapped_paragraphs: int = 0
    total_paragraphs: int = 0
    reason: str = ""


class PageMapper:
    """基于本地渲染引擎的可信分页定位映射器。"""

    def detect_available_engine(self) -> str:
        """检测当前环境可用的渲染引擎（不修改原文档）。"""
        for progid in _COM_PROGIDS:
            if self._com_progid_registered(progid):
                return "word_com" if progid.startswith("Word") else "wps_com"
        if shutil.which("libreoffice") or shutil.which("soffice"):
            return "libreoffice"
        return "none"

    @staticmethod
    def _com_progid_registered(progid: str) -> bool:
        """检查 COM ProgID 是否已注册（仅 Windows）。"""
        if os.name != "nt":
            return False
        try:
            import winreg

            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, progid))
            return True
        except OSError:
            return False
        except Exception:
            return False

    def map_document_pages(
        self,
        docx_path: str | Path,
        doc: ParsedDocument,
        result: Optional[DocumentCheckResult] = None,
        timeout_seconds: int = 60,
    ) -> PageMapSummary:
        """渲染只读 DOCX 为临时 PDF，为可信匹配的段落与问题填充真实页码。"""
        engine = self.detect_available_engine()
        if engine == "none":
            return PageMapSummary(
                engine_used="none",
                total_paragraphs=len(doc.paragraphs),
                reason="未检测到本地 Word/WPS/LibreOffice 渲染引擎，已回退为结构化段落定位（不伪造页码）。",
            )

        src = Path(docx_path)
        if not src.exists():
            return PageMapSummary(engine_used="none", reason="源文件不存在。")

        page_texts: List[str] = []
        used_engine = engine
        if engine in ("word_com", "wps_com"):
            page_texts = self._render_via_com(src, engine, timeout_seconds=timeout_seconds)
            if not page_texts:
                # COM 渲染失败时回退 LibreOffice
                if shutil.which("libreoffice") or shutil.which("soffice"):
                    page_texts = self._render_via_libreoffice(src, timeout_seconds=timeout_seconds)
                    used_engine = "libreoffice" if page_texts else engine
                if not page_texts:
                    return PageMapSummary(
                        engine_used=engine,
                        total_paragraphs=len(doc.paragraphs),
                        reason="Word/WPS 渲染未能提取有效页面文本，保持结构化定位（不伪造页码）。",
                    )
        else:
            page_texts = self._render_via_libreoffice(src, timeout_seconds=timeout_seconds)
            if not page_texts:
                return PageMapSummary(
                    engine_used=engine,
                    total_paragraphs=len(doc.paragraphs),
                    reason="渲染引擎未能提取有效 PDF 页面文本，保持结构化定位（不伪造页码）。",
                )

        return self._match_paragraphs_to_pages(page_texts, doc, result, used_engine)

    def _match_paragraphs_to_pages(
        self,
        page_texts: List[str],
        doc: ParsedDocument,
        result: Optional[DocumentCheckResult],
        engine: str,
    ) -> PageMapSummary:
        """归一化文本后按页匹配段落与表格单元格，仅唯一命中时写入可信页码。"""
        norm_pages = [_normalize_for_match(t) for t in page_texts]
        # 定位键 -> 页码：正文用 ("p", paragraph_index)，表格用 ("t", table_index, row, col)
        location_page_map: Dict[tuple, int] = {}
        mapped_count = 0
        total_units = 0

        def find_page(text: str) -> Optional[int]:
            """文本唯一命中单页时返回页码，否则 None（短文本/多页命中均不猜测）。"""
            norm_t = _normalize_for_match(text)
            if len(norm_t) < 6:
                return None
            probe = norm_t[:40]
            hits = [
                idx for idx, body in enumerate(norm_pages, start=1)
                if probe in body
            ]
            return hits[0] if len(hits) == 1 else None

        # 1. 正文段落
        for para in doc.paragraphs:
            total_units += 1
            pg = find_page(para.text)
            if pg is not None and para.location.paragraph_index is not None:
                para.location.page_number = pg
                location_page_map[("p", para.location.paragraph_index)] = pg
                mapped_count += 1

        # 2. 表格单元格（正文、页眉、页脚区域的表格）
        for tbl in doc.tables:
            for row in tbl.rows:
                for cell in row.cells:
                    cell_text = "".join(p.text for p in cell.paragraphs)
                    total_units += 1
                    pg = find_page(cell_text)
                    if pg is None:
                        # 单元格整体匹配失败时退回段落级匹配
                        for p in cell.paragraphs:
                            pg = find_page(p.text)
                            if pg is not None:
                                break
                    if pg is not None and cell.row_index is not None and cell.col_index is not None:
                        location_page_map[("t", tbl.table_index, cell.row_index, cell.col_index)] = pg
                        mapped_count += 1

        # 3. 回填到 issues：按定位键精确匹配
        if result is not None:
            for iss in result.issues:
                loc = iss.location
                pg = None
                if loc.table_index is not None:
                    if loc.row_index is not None and loc.col_index is not None:
                        pg = location_page_map.get(("t", loc.table_index, loc.row_index, loc.col_index))
                elif loc.paragraph_index is not None:
                    pg = location_page_map.get(("p", loc.paragraph_index))
                if pg is not None:
                    loc.page_number = pg

        return PageMapSummary(
            engine_used=engine,
            total_pages=len(page_texts),
            mapped_paragraphs=mapped_count,
            total_paragraphs=total_units,
            reason="已通过本地渲染引擎完成可信页码映射。",
        )

    def _render_via_com(
        self, src: Path, engine: str, timeout_seconds: int = 60
    ) -> List[str]:
        """通过 PowerShell 内嵌 COM 调用 Word/WPS 导出 PDF 并提取各页文本。"""
        if os.name != "nt":
            return []
        try:
            from pypdf import PdfReader
        except ImportError:
            return []

        progid = "Word.Application" if engine == "word_com" else "KWPS.Application"
        ps_bin = shutil.which("powershell") or shutil.which("pwsh")
        if not ps_bin:
            return []

        with tempfile.TemporaryDirectory(prefix="auditdoc_com_") as tmp_dir:
            tmp_path = Path(tmp_dir)
            out_pdf = tmp_path / "out.pdf"
            status_file = tmp_path / "status.txt"

            script = _fill_ps_template(
                src=str(src),
                pdf=str(out_pdf),
                status=str(status_file),
                progid=progid,
            )
            # 注意：不能用 capture_output=True——COM 子进程（WINWORD.EXE）会继承
            # 管道句柄，即使 PowerShell 退出后管道也不关闭，导致永久阻塞。
            # 状态通过文件传递，stdout/stderr 全部丢弃。
            creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.Popen(  # noqa: S603 - 固定参数调用系统 PowerShell
                [ps_bin, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                 "-Command", script],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creationflags,
            )
            try:
                proc.wait(timeout=timeout_seconds)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)
                return []
            except OSError:
                return []

            status_text = ""
            if status_file.exists():
                status_text = status_file.read_text(encoding="utf-8-sig", errors="ignore").strip()
            if "OK" not in status_text:
                return []

            if not out_pdf.exists() or out_pdf.stat().st_size < 100:
                return []
            try:
                reader = PdfReader(str(out_pdf))
                return [page.extract_text() or "" for page in reader.pages]
            except Exception:
                return []

    def _render_via_libreoffice(
        self, src: Path, timeout_seconds: int = 45
    ) -> List[str]:
        """LibreOffice 无头模式渲染 DOCX 为 PDF 并提取各页文本（后备引擎）。"""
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
                f"--convert-to", "pdf",
                "--outdir", str(out_dir),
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
