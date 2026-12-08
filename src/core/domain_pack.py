"""領域套件載入與著作權防線驗證（ADR-0003、ADR-0013）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class StandardItem:
    """單一認證基準項目（不含受著作權保護之官方原文）。"""

    code: str
    title: str
    chapter_code: str
    chapter_title: str
    section_code: str
    section_title: str
    is_mandatory: bool
    criteria_guide: str
    expected_pdca: list[str] = field(default_factory=list)
    care_settings: list[str] = field(default_factory=list)
    typical_evidence: list[str] = field(default_factory=list)
    cross_check_hints: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class DomainPack:
    """已驗證之疾病認證領域套件結構。"""

    code: str
    name: str
    publisher: str
    kind: str
    text_policy: str
    version_label: str
    standards: list[StandardItem]

    def get_standard(self, code: str) -> StandardItem | None:
        for item in self.standards:
            if item.code == code:
                return item
        return None


def _assert_no_body_text(node: Any, path: str = "root") -> None:
    """遞迴檢查 YAML 節點，禁止非 full 框架夾帶 body_text 原文。"""
    if isinstance(node, dict):
        if "body_text" in node and node["body_text"] is not None:
            raise ValueError(f"著作權防線違規：{path} 不得包含 body_text")
        for k, v in node.items():
            _assert_no_body_text(v, f"{path}.{k}")
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            _assert_no_body_text(item, f"{path}[{idx}]")


def load_domain_pack(yaml_path: str | Path) -> DomainPack:
    """讀取並驗證疾病認證領域套件 YAML。"""
    path = Path(yaml_path)
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or "framework" not in raw or "chapters" not in raw:
        raise ValueError(f"領域套件格式錯誤: {path}")

    fw = raw["framework"]
    text_policy = fw.get("text_policy", "structure_only")
    if text_policy in {"structure_only", "summary"}:
        _assert_no_body_text(raw)

    standards: list[StandardItem] = []
    seen_codes: set[str] = set()

    for ch in raw.get("chapters", []):
        ch_code = str(ch["code"])
        ch_title = str(ch["title"])
        for sec in ch.get("sections", []):
            sec_code = str(sec["code"])
            sec_title = str(sec["title"])
            for std in sec.get("standards", []):
                code = str(std["code"])
                if code in seen_codes:
                    raise ValueError(f"領域套件條款代碼重複: {code}")
                seen_codes.add(code)
                standards.append(
                    StandardItem(
                        code=code,
                        title=str(std["title"]),
                        chapter_code=ch_code,
                        chapter_title=ch_title,
                        section_code=sec_code,
                        section_title=sec_title,
                        is_mandatory=bool(std.get("is_mandatory", False)),
                        criteria_guide=str(std.get("criteria_guide", "")),
                        expected_pdca=list(std.get("expected_pdca", [])),
                        care_settings=list(std.get("care_settings", [])),
                        typical_evidence=list(std.get("typical_evidence", [])),
                        cross_check_hints=list(std.get("cross_check_hints", [])),
                    )
                )

    return DomainPack(
        code=str(fw["code"]),
        name=str(fw["name"]),
        publisher=str(fw.get("publisher", "")),
        kind=str(fw.get("kind", "disease_certification")),
        text_policy=text_policy,
        version_label=str(fw["version_label"]),
        standards=standards,
    )


class DomainPackRegistry:
    """多疾病認證領域套件登錄庫（CERT-03、ADR-0013）。"""

    def __init__(self, primary_pack: DomainPack, extra_packs: list[DomainPack] | None = None) -> None:
        self.default_pack = primary_pack
        self._by_key: dict[str, DomainPack] = {}
        self._packs: list[DomainPack] = []
        for p in [primary_pack, *(extra_packs or [])]:
            if any(existing.code == p.code for existing in self._packs):
                continue
            self._packs.append(p)
            for alias in {
                p.code.lower(),
                p.code.lower().removeprefix("demo-"),
                p.code.lower().removeprefix("demo-").removesuffix("-cert"),
            }:
                if alias:
                    self._by_key[alias] = p
        # 相容目錄別名
        for p in self._packs:
            if "ckd" in p.code.lower():
                self._by_key["ckd-cert"] = p
                self._by_key["ckd"] = p
            elif "hf" in p.code.lower():
                self._by_key["hf-cert"] = p
                self._by_key["hf"] = p

    def list_packs(self) -> list[DomainPack]:
        return list(self._packs)

    def resolve(self, disease_or_code: str | None) -> DomainPack:
        if not disease_or_code:
            return self.default_pack
        key = disease_or_code.strip().lower()
        if key in self._by_key:
            return self._by_key[key]
        for p in self._packs:
            if key in p.code.lower() or key in p.name.lower():
                return p
        return self.default_pack


def load_domain_pack_registry(primary_yaml_path: str | Path) -> DomainPackRegistry:
    """載入主領域套件並自動探索同層目錄下其餘認證套件（如 ckd-cert、hf-cert）。"""
    primary_path = Path(primary_yaml_path)
    primary_pack = load_domain_pack(primary_path)
    extra_packs: list[DomainPack] = []
    parent_root = primary_path.resolve().parent.parent
    if parent_root.exists():
        for yaml_file in sorted(parent_root.glob("*/framework.example.yaml")):
            if yaml_file.resolve() == primary_path.resolve():
                continue
            extra_packs.append(load_domain_pack(yaml_file))
    return DomainPackRegistry(primary_pack, extra_packs)
