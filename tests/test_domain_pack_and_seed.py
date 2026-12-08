"""驗證 CKD 39 條領域套件與 SQL Seed 一致性及著作權防線（ADR-0003）。"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from src.core.domain_pack import load_domain_pack

ROOT = Path(__file__).resolve().parent.parent
YAML_PATH = ROOT / "domain_packs" / "healthcare" / "ckd-cert" / "framework.example.yaml"
SEED_PATH = ROOT / "db" / "seed" / "0002_ckd_cert_demo.sql"


def test_ckd_domain_pack_has_39_unique_standards_without_body_text() -> None:
    pack = load_domain_pack(YAML_PATH)
    assert pack.code == "DEMO-CKD-CERT"
    assert pack.text_policy == "summary"
    assert len(pack.standards) == 39
    codes = [s.code for s in pack.standards]
    assert len(set(codes)) == 39
    assert codes[0] == "1.1.1"
    assert codes[-1] == "3.3.5"
    assert all(s.criteria_guide.strip() for s in pack.standards)


def test_seed_sql_matches_all_39_domain_pack_codes() -> None:
    pack = load_domain_pack(YAML_PATH)
    seed_text = SEED_PATH.read_text(encoding="utf-8")
    seed_codes = set(re.findall(r"'(\d+\.\d+\.\d+)',\s*'standard'", seed_text))
    pack_codes = {s.code for s in pack.standards}
    assert seed_codes == pack_codes
    assert len(seed_codes) == 39


def test_domain_pack_blocks_body_text_on_summary_policy(tmp_path: Path) -> None:
    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text(
        """
framework:
  code: BAD-TEST
  name: Bad
  text_policy: summary
  version_label: "1"
chapters:
  - code: "1"
    title: "Ch1"
    sections:
      - code: "1.1"
        title: "Sec1"
        standards:
          - code: "1.1.1"
            title: "Std1"
            body_text: "Forbidden official text"
            criteria_guide: "Guide"
""",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="著作權防線違規"):
        load_domain_pack(bad_yaml)
