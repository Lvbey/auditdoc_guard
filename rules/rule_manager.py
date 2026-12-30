"""YAML 检查规范管理器（SRS 第十二章）。

支持：
- 预置参考规范列表与加载（明确标注为参考模板，受删除保护）
- 新建、复制、修改、删除自定义规范
- 导入与导出 YAML 规范文件
- 恢复默认参考规范
"""

from __future__ import annotations

import copy
import shutil
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from rules.rule_validator import RuleValidator

BUILTIN_PROFILES_DIR = Path(__file__).resolve().parent / "profiles"


class RuleProfileError(Exception):
    """规范加载、校验或管理错误。"""


class RuleManager:
    """检查规范管理器（同时支持内置参考模板目录与用户自定义目录）。"""

    def __init__(
        self,
        builtin_dir: Path = BUILTIN_PROFILES_DIR,
        custom_dir: Optional[Path] = None,
    ):
        self.builtin_dir = Path(builtin_dir)
        self.custom_dir = Path(custom_dir) if custom_dir else (self.builtin_dir / "custom")
        self.validator = RuleValidator()

    def list_profiles(self) -> List[Dict[str, Any]]:
        """列出所有可用的预置规范与自定义规范摘要。"""
        items: List[Dict[str, Any]] = []
        for is_builtin, folder in ((True, self.builtin_dir), (False, self.custom_dir)):
            if not folder.exists():
                continue
            for yml in sorted(folder.glob("*.yaml")):
                try:
                    data = self._read_yaml(yml)
                    meta = data.get("profile", {}) if isinstance(data, dict) else {}
                    items.append(
                        {
                            "id": yml.stem,
                            "name": meta.get("name", yml.stem),
                            "version": str(meta.get("version", "1.0")),
                            "is_reference_template": bool(meta.get("is_reference_template", is_builtin)),
                            "is_builtin": is_builtin,
                            "path": str(yml),
                            "description": meta.get("description", ""),
                        }
                    )
                except Exception:
                    continue
        return items

    def load_profile(self, profile_id_or_path: str | Path) -> Dict[str, Any]:
        """按规范 ID（文件名不含后缀）或文件路径加载并校验 YAML 规范。"""
        path = self._resolve_profile_path(profile_id_or_path)
        data = self._read_yaml(path)
        res = self.validator.validate(data)
        if not res.valid:
            raise RuleProfileError(f"规范校验失败（{path.name}）：" + "；".join(res.errors))
        return data

    def save_custom_profile(self, profile_id: str, config: Dict[str, Any]) -> Path:
        """保存或更新自定义规范（先执行合法性校验）。"""
        safe_id = self._sanitize_id(profile_id)
        res = self.validator.validate(config)
        if not res.valid:
            raise RuleProfileError("规范校验失败：" + "；".join(res.errors))
        self.custom_dir.mkdir(parents=True, exist_ok=True)
        out_path = self.custom_dir / f"{safe_id}.yaml"
        out_path.write_text(
            yaml.safe_dump(config, allow_unicode=True, sort_keys=False),
            encoding="utf-8",
        )
        return out_path

    def copy_profile(
        self, source_id_or_path: str | Path, new_profile_id: str, new_name: str
    ) -> Path:
        """复制已有规范为新的自定义规范（自动补齐 check_items 节，便于按子项编辑）。"""
        from rules.check_items import apply_enabled_map_to_config, extract_enabled_map

        cfg = copy.deepcopy(self.load_profile(source_id_or_path))
        cfg.setdefault("profile", {})
        cfg["profile"]["name"] = new_name
        cfg["profile"]["is_reference_template"] = False
        apply_enabled_map_to_config(cfg, extract_enabled_map(cfg))
        return self.save_custom_profile(new_profile_id, cfg)

    def delete_custom_profile(self, profile_id: str) -> None:
        """删除自定义规范（禁止删除预置参考模板）。"""
        safe_id = self._sanitize_id(profile_id)
        target = self.custom_dir / f"{safe_id}.yaml"
        if not target.exists():
            builtin_target = self.builtin_dir / f"{safe_id}.yaml"
            if builtin_target.exists():
                raise RuleProfileError("内置参考规范不允许删除，您可以复制后修改为自定义规范。")
            raise RuleProfileError(f"未找到自定义规范：{profile_id}")
        target.unlink()

    def import_profile(self, external_yaml_path: str | Path, new_profile_id: Optional[str] = None) -> Path:
        """导入外部 YAML 规范文件（校验通过后写入自定义规范目录）。"""
        ext_path = Path(external_yaml_path)
        if not ext_path.exists():
            raise RuleProfileError(f"导入文件不存在：{ext_path}")
        cfg = self.load_profile(ext_path)
        target_id = new_profile_id or ext_path.stem
        return self.save_custom_profile(target_id, cfg)

    def export_profile(self, profile_id_or_path: str | Path, dest_path: str | Path) -> Path:
        """导出指定规范到用户选定位置。"""
        src = self._resolve_profile_path(profile_id_or_path)
        dest = Path(dest_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dest)
        return dest

    def _resolve_profile_path(self, profile_id_or_path: str | Path) -> Path:
        candidate = Path(profile_id_or_path)
        if candidate.exists() and candidate.is_file():
            return candidate
        stem = str(profile_id_or_path).removesuffix(".yaml")
        for folder in (self.custom_dir, self.builtin_dir):
            p = folder / f"{stem}.yaml"
            if p.exists() and p.is_file():
                return p
        raise RuleProfileError(f"未找到指定的检查规范：{profile_id_or_path}")

    def _read_yaml(self, path: Path) -> Dict[str, Any]:
        try:
            content = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise RuleProfileError(f"YAML 语法错误（{path.name}）：{exc}") from exc
        if not isinstance(content, dict):
            raise RuleProfileError(f"规范文件内容为空或格式不正确（{path.name}）。")
        return content

    @staticmethod
    def _sanitize_id(profile_id: str) -> str:
        cleaned = "".join(c for c in profile_id.strip() if c.isalnum() or c in ("_", "-"))
        if not cleaned:
            raise RuleProfileError("规范 ID 不能为空且仅允许字母、数字、下划线或连字符。")
        return cleaned
