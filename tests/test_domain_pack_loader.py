"""Tests for domain pack loading, ADR-0003 copyright guard, and checklist generation."""

import pytest

from src.core.domain_pack_loader import (
    CopyrightPolicyError,
    generate_initial_checklist,
    load_domain_pack_from_yaml,
)


def test_loads_ckd_demo_domain_pack_and_generates_checklist(ckd_domain_pack_yaml: str) -> None:
    pack = load_domain_pack_from_yaml(ckd_domain_pack_yaml)
    assert pack.code == "DEMO-CKD-CERT"
    assert pack.text_policy == "summary"
    assert len(pack.chapters) == 4
    total_standards = sum(len(ch.standards) for ch in pack.chapters)
    assert total_standards == 12

    checklist = generate_initial_checklist(pack)
    assert len(checklist) == 24
    assert checklist[0].standard_code == "1.1"
    assert checklist[0].is_mandatory is True
    assert "P" in checklist[0].expected_pdca


@pytest.mark.parametrize("policy", ["summary", "structure_only"])
def test_blocks_body_text_when_policy_forbids_verbatim_text(policy: str) -> None:
    bad_yaml = f"""
framework:
  code: TEST-BAD
  name: Bad Pack
  kind: disease_certification
  text_policy: {policy}
  version_label: "1.0"
chapters:
  - code: "1"
    title: "Chapter 1"
    standards:
      - code: "1.1"
        title: "Standard 1.1"
        body_text: "受著作權保護之官方原文"
"""
    with pytest.raises(CopyrightPolicyError):
        load_domain_pack_from_yaml(bad_yaml)
