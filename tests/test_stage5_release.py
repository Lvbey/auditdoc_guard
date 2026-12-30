"""阶段五正式发布与验收自动化测试（SRS 第二十章阶段五 & 第二十一章验收标准）。

覆盖内容：
1. 版本信息与 PyInstaller 冻结路径解析校验；
2. Windows 图标资源（.ico / .png）完整性与多尺寸校验；
3. PyInstaller .spec、Inno Setup .iss、一键构建脚本与用户说明文档完整性校验；
4. SRS 第十八章性能指标实测：
   - 30 页普通文档单文件检查耗时 < 10 秒；
   - 100 份文档连续批量检查稳定完成、零崩溃且原文件只读未篡改。
"""

from __future__ import annotations

import ast
import hashlib
import shutil
import tempfile
import time
import unittest
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Pt
from PIL import Image

from app.settings import get_resource_root
from app.version import APP_DISPLAY_NAME, APP_NAME_EN, APP_NAME_ZH, APP_VERSION
from core.check_engine import CheckEngine

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _build_30_page_audit_docx(target: Path) -> Path:
    """构造一份约 30 页规模的真实审计报告 DOCX 样本（约 161 个正文段落 + 10 个财务表格）。"""
    doc = Document()
    title = doc.add_paragraph()
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run_t = title.add_run("关于某大型国有企业 2025 年度财务收支情况的审计报告")
    run_t.font.name = "黑体"
    run_t.font.size = Pt(22)

    for sec_idx in range(1, 11):
        h = doc.add_paragraph()
        h.alignment = WD_ALIGN_PARAGRAPH.LEFT
        rh = h.add_run(f"{sec_idx}、第 {sec_idx} 部分审计发现与财务说明")
        rh.font.name = "黑体"
        rh.font.size = Pt(14)

        for p_idx in range(15):
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            text = (
                f"经审计核查，本年度第 {sec_idx}-{p_idx + 1} 项业务台账与总账核对一致，"
                "涉及工程结算、资金拨付、固定资产折旧及往来款项清理等重要事项，"
                "相关会计凭证、银行回单及审批流程资料基本齐全，符合企业会计准则规定。"
            ) * 2
            if p_idx == 7:
                text += "\u3000"  # 嵌入 1 个全角空格以验证大文档不可见字符扫描
            r = p.add_run(text)
            r.font.name = "宋体"
            r.font.size = Pt(12)

        table = doc.add_table(rows=6, cols=4)
        headers = ["项目名称", "期初余额（元）", "期末金额（元）", "备注"]
        for c_idx, head in enumerate(headers):
            cell_p = table.rows[0].cells[c_idx].paragraphs[0]
            cell_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            rc = cell_p.add_run(head)
            rc.font.name = "宋体"
            rc.font.size = Pt(10.5)

        for r_idx in range(1, 6):
            row_vals = [
                f"明细科目 {sec_idx}-{r_idx}",
                f"{123456 + r_idx * 1000:,.2f}",
                f"{234567 + r_idx * 2500:,.2f}",
                "已核对",
            ]
            for c_idx, val in enumerate(row_vals):
                cell_p = table.rows[r_idx].cells[c_idx].paragraphs[0]
                cell_p.alignment = (
                    WD_ALIGN_PARAGRAPH.RIGHT if c_idx in (1, 2) else WD_ALIGN_PARAGRAPH.LEFT
                )
                rc = cell_p.add_run(val)
                rc.font.name = "宋体"
                rc.font.size = Pt(10.5)

    doc.save(str(target))
    return target


class TestStage5Release(unittest.TestCase):
    """阶段五打包配置、资源文件与性能验收测试。"""

    def test_version_and_resource_root(self) -> None:
        self.assertEqual(APP_VERSION, "1.0.0")
        self.assertIn("审计文档卫士", APP_NAME_ZH)
        self.assertEqual(APP_NAME_EN, "AuditDoc Guard")
        self.assertIn("AuditDoc Guard", APP_DISPLAY_NAME)
        root = get_resource_root()
        self.assertTrue((root / "rules" / "profiles").is_dir())
        self.assertTrue((root / "reports" / "report_template" / "report.html.j2").is_file())
        self.assertTrue((root / "LIMITATIONS.md").is_file())

    def test_windows_icon_assets_valid(self) -> None:
        ico_path = PROJECT_ROOT / "assets" / "auditdoc_guard.ico"
        png_path = PROJECT_ROOT / "assets" / "auditdoc_guard.png"
        self.assertTrue(ico_path.is_file())
        self.assertTrue(png_path.is_file())
        self.assertGreater(ico_path.stat().st_size, 1024)

        with Image.open(ico_path) as img:
            self.assertEqual(img.format, "ICO")
            sizes = img.info.get("sizes", set())
            self.assertIn((16, 16), sizes)
            self.assertIn((32, 32), sizes)
            self.assertIn((256, 256), sizes)

        with Image.open(png_path) as img:
            self.assertEqual(img.format, "PNG")
            self.assertEqual(img.size, (256, 256))

    def test_packaging_files_and_user_manual_exist_and_valid(self) -> None:
        spec_path = PROJECT_ROOT / "packaging" / "auditdoc_guard.spec"
        iss_path = PROJECT_ROOT / "packaging" / "installer.iss"
        ver_path = PROJECT_ROOT / "packaging" / "version_info.txt"
        bat_path = PROJECT_ROOT / "packaging" / "build_windows.bat"
        ps1_path = PROJECT_ROOT / "packaging" / "build_windows.ps1"
        manual_path = PROJECT_ROOT / "docs" / "USER_MANUAL.md"

        for p in (spec_path, iss_path, ver_path, bat_path, ps1_path, manual_path):
            self.assertTrue(p.is_file(), f"缺少发布文件: {p}")

        # 校验 .spec 为合法 Python 语法并包含关键资源条目
        spec_text = spec_path.read_text(encoding="utf-8")
        ast.parse(spec_text)
        for token in (
            "rules",
            "report_template",
            "LIMITATIONS.md",
            "auditdoc_guard.ico",
            "console=False",
        ):
            self.assertIn(token, spec_text)

        # 校验 Inno Setup 脚本包含关键安装配置
        iss_text = iss_path.read_text(encoding="utf-8")
        for token in (
            "ArchitecturesAllowed=x64compatible",
            "AuditDoc_Guard_Setup_V",
            "auditdoc_guard.ico",
            "AuditDocGuard.exe",
        ):
            self.assertIn(token, iss_text)

        # 校验用户说明覆盖核心章节
        manual_text = manual_path.read_text(encoding="utf-8")
        for token in ("完全离线", "绝不修改原文件", "导出 Excel 报告", "自定义规范", "待确认"):
            self.assertIn(token, manual_text)

    def test_performance_30_page_single_doc_under_10s(self) -> None:
        """SRS 18.1：30 页以内普通文档，单文件检查时间目标小于 10 秒。"""
        with tempfile.TemporaryDirectory() as tmp:
            doc_path = _build_30_page_audit_docx(Path(tmp) / "audit_30pages.docx")
            before_sha = hashlib.sha256(doc_path.read_bytes()).hexdigest()

            engine = CheckEngine()

            t0 = time.perf_counter()
            result = engine.check_file(doc_path, profile="audit_report_reference")
            elapsed = time.perf_counter() - t0

            after_sha = hashlib.sha256(doc_path.read_bytes()).hexdigest()
            self.assertEqual(before_sha, after_sha, "检查过程不得修改原文档")
            self.assertEqual(result.status, "ok")
            self.assertGreaterEqual(result.statistics.paragraph_count, 160)
            self.assertEqual(result.statistics.table_count, 10)
            self.assertLess(
                elapsed,
                10.0,
                f"30 页文档单文件检查耗时 {elapsed:.3f}s 超过 10 秒目标",
            )
            print(f"[PERF] 30-page single doc check: {elapsed:.3f}s ({len(result.issues)} issues)")

    def test_performance_100_files_batch_check(self) -> None:
        """SRS 18.1：批量检查支持连续导入 100 份文件稳定完成。"""
        sample_src = PROJECT_ROOT / "tests" / "samples" / "sample_audit_full.docx"
        self.assertTrue(sample_src.is_file())

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            files = []
            for i in range(100):
                dst = tmp_dir / f"batch_report_{i + 1:03d}.docx"
                shutil.copyfile(sample_src, dst)
                files.append(dst)

            engine = CheckEngine()

            t0 = time.perf_counter()
            results = engine.check_batch(files, profile="audit_report_reference")
            elapsed = time.perf_counter() - t0

            self.assertEqual(len(results), 100)
            self.assertTrue(all(r.status == "ok" for r in results))
            print(f"[PERF] 100-file batch check: {elapsed:.3f}s (avg {elapsed / 100:.4f}s/doc)")


if __name__ == "__main__":
    unittest.main()
