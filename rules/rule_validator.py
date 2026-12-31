"""YAML 检查规范校验器（SRS 第十二章）。

对用户加载、编辑或导入的 YAML 规范配置执行结构与数值合法性校验，
防止非法字段、无效对齐枚举或越界数值导致检查引擎异常。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List

VALID_ALIGNMENTS = {"LEFT", "CENTER", "RIGHT", "JUSTIFY", "DISTRIBUTE"}
VALID_ORIENTATIONS = {"PORTRAIT", "LANDSCAPE"}
VALID_SUSPECTED_AMOUNT_POLICIES = {"needs_confirmation", "treat_as_amount", "ignore"}
ROLE_SECTIONS = (
    "report_title",
    "heading1",
    "heading2",
    "heading3",
    "body",
    "date",
    "signature",
    "table_title",
    "header",
    "footer",
    "footnote",
    "endnote",
)


@dataclass
class ValidationResult:
    valid: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)


class RuleValidator:
    """YAML 检查规范结构与取值校验器。"""

    def validate(self, config: Any) -> ValidationResult:
        errors: List[str] = []
        warnings: List[str] = []

        if not isinstance(config, dict):
            return ValidationResult(valid=False, errors=["规范根节点必须为 YAML 映射（字典）对象。"])

        # 1. 校验 profile 元数据
        profile = config.get("profile")
        if not isinstance(profile, dict):
            errors.append("缺少必填项 profile 元数据节。")
        else:
            if not profile.get("name") or not isinstance(profile.get("name"), str):
                errors.append("profile.name 必须为非空字符串。")
            if not profile.get("version"):
                warnings.append("建议填写 profile.version 版本号。")

        # 2. 校验各段落角色规则
        for role in ROLE_SECTIONS:
            sec = config.get(role)
            if sec is None:
                continue
            if not isinstance(sec, dict):
                errors.append(f"{role} 必须为映射对象。")
                continue
            self._validate_font_block(f"{role}.font", sec.get("font"), errors)
            self._validate_alignment(f"{role}.alignment", sec.get("alignment"), errors)
            self._validate_non_negative_num(
                f"{role}.first_line_indent_chars", sec.get("first_line_indent_chars"), errors
            )
            self._validate_non_negative_num(
                f"{role}.space_before_pt", sec.get("space_before_pt"), errors
            )
            self._validate_non_negative_num(
                f"{role}.space_after_pt", sec.get("space_after_pt"), errors
            )

        # 3. 校验表格与金额列规则
        table_cfg = config.get("table")
        if table_cfg is not None:
            if not isinstance(table_cfg, dict):
                errors.append("table 必须为映射对象。")
            else:
                for sub in ("header", "text", "amount", "serial", "quantity", "date", "ratio"):
                    sub_cfg = table_cfg.get(sub)
                    if sub_cfg is None:
                        continue
                    if not isinstance(sub_cfg, dict):
                        errors.append(f"table.{sub} 必须为映射对象。")
                        continue
                    self._validate_font_block(f"table.{sub}.font", sub_cfg.get("font"), errors)
                    self._validate_alignment(f"table.{sub}.alignment", sub_cfg.get("alignment"), errors)

                amt_cfg = table_cfg.get("amount")
                if isinstance(amt_cfg, dict):
                    dec = amt_cfg.get("decimal_places")
                    if dec is not None and (not isinstance(dec, int) or dec < 0 or dec > 6):
                        errors.append("table.amount.decimal_places 必须为 0 到 6 之间的整数。")
                    policy = amt_cfg.get("suspected_column_policy")
                    if policy is not None and str(policy).lower() not in VALID_SUSPECTED_AMOUNT_POLICIES:
                        errors.append(
                            f"table.amount.suspected_column_policy 仅支持 {sorted(VALID_SUSPECTED_AMOUNT_POLICIES)}，当前为：{policy}"
                        )
                    for kw_field in ("header_keywords", "exclude_keywords"):
                        kws = amt_cfg.get(kw_field)
                        if kws is not None and (
                            not isinstance(kws, list) or not all(isinstance(x, str) for x in kws)
                        ):
                            errors.append(f"table.amount.{kw_field} 必须为字符串列表。")

                ws_cfg = table_cfg.get("cell_whitespace")
                if ws_cfg is not None:
                    if not isinstance(ws_cfg, dict):
                        errors.append("table.cell_whitespace 必须为映射对象。")
                    else:
                        for bkey in ("check_number", "check_text"):
                            bval = ws_cfg.get(bkey)
                            if bval is not None and not isinstance(bval, bool):
                                errors.append(f"table.cell_whitespace.{bkey} 必须为布尔值（true/false）。")

        # 4. 校验页面设置规则
        page_cfg = config.get("page")
        if page_cfg is not None:
            if not isinstance(page_cfg, dict):
                errors.append("page 必须为映射对象。")
            else:
                orient = page_cfg.get("orientation")
                if orient is not None and str(orient).upper() not in VALID_ORIENTATIONS:
                    errors.append(f"page.orientation 仅支持 {sorted(VALID_ORIENTATIONS)}，当前为：{orient}")
                for mkey in (
                    "margin_top_mm",
                    "margin_bottom_mm",
                    "margin_left_mm",
                    "margin_right_mm",
                    "header_distance_mm",
                    "footer_distance_mm",
                    "margin_tolerance_mm",
                ):
                    self._validate_non_negative_num(f"page.{mkey}", page_cfg.get(mkey), errors)

        # 5. 校验正文千分位数字检查开关
        bn_cfg = config.get("body_number")
        if bn_cfg is not None:
            if not isinstance(bn_cfg, dict):
                errors.append("body_number 必须为映射对象。")
            else:
                for bkey in ("check_inner_spaces", "check_two_decimals"):
                    bval = bn_cfg.get(bkey)
                    if bval is not None and not isinstance(bval, bool):
                        errors.append(f"body_number.{bkey} 必须为布尔值（true/false）。")

        return ValidationResult(valid=len(errors) == 0, errors=errors, warnings=warnings)

    def _validate_font_block(self, path: str, font_cfg: Any, errors: List[str]) -> None:
        if font_cfg is None:
            return
        if not isinstance(font_cfg, dict):
            errors.append(f"{path} 必须为映射对象。")
            return
        sz = font_cfg.get("size_pt")
        if sz is not None:
            if not isinstance(sz, (int, float)) or sz <= 0 or sz > 200:
                errors.append(f"{path}.size_pt 必须为 (0, 200] 范围内的数值，当前为：{sz}")
        for bkey in ("bold", "italic", "underline", "strike"):
            bval = font_cfg.get(bkey)
            if bval is not None and not isinstance(bval, bool):
                errors.append(f"{path}.{bkey} 必须为布尔值（true/false）。")

    def _validate_alignment(self, path: str, align_val: Any, errors: List[str]) -> None:
        if align_val is None:
            return
        if isinstance(align_val, str):
            if align_val.upper() not in VALID_ALIGNMENTS:
                errors.append(f"{path} 存在无效对齐方式：{align_val}")
        elif isinstance(align_val, list):
            if not align_val:
                errors.append(f"{path} 允许的对齐方式列表不能为空。")
            for item in align_val:
                if not isinstance(item, str) or item.upper() not in VALID_ALIGNMENTS:
                    errors.append(f"{path} 存在无效对齐方式：{item}")
        else:
            errors.append(f"{path} 必须为字符串或字符串列表。")

    def _validate_non_negative_num(self, path: str, val: Any, errors: List[str]) -> None:
        if val is None:
            return
        if not isinstance(val, (int, float)) or val < 0:
            errors.append(f"{path} 必须为非负数值，当前为：{val}")
