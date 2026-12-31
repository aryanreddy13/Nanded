import json
import logging
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from app.agents import i18n as agent_i18n
from app.agents.nodes.intake import _cat_label
from app.domain.loader import load_domain

ROOT = Path(__file__).resolve().parents[3]
URGENCY_KEYS = ("low", "medium", "high", "critical")
STATUS_KEYS = (
    "SUBMITTED",
    "ASSIGNED",
    "IN_PROGRESS",
    "PROVISIONALLY_CLOSED",
    "CLOSED",
    "REOPENED",
    "HUMAN_REVIEW",
)
MISSING_FIELD_KEYS = ("category", "taluka", "description")


@pytest.mark.parametrize("domain_name", ["district", "college"])
def test_domain_i18n_catalog_complete(domain_name: str):
    domain = load_domain(domain_name, ROOT)
    catalog_path = ROOT / "config" / domain_name / "i18n_catalog.yaml"
    assert catalog_path.exists(), f"Missing {catalog_path}"
    catalog = yaml.safe_load(catalog_path.read_text(encoding="utf-8")) or {}

    missing: list[str] = []

    cats = catalog.get("categories") or {}
    subcats = catalog.get("subcategories") or {}
    for cid in sorted(domain.categories):
        for lang in ("mr", "hi"):
            if not str((cats.get(cid) or {}).get(lang) or "").strip():
                missing.append(f"{domain_name}.categories.{cid}.{lang}")
            if not str((subcats.get(cid) or {}).get(lang) or "").strip():
                missing.append(f"{domain_name}.subcategories.{cid}.{lang}")

    depts = catalog.get("departments") or {}
    for did in sorted(domain.departments):
        for lang in ("mr", "hi"):
            if not str((depts.get(did) or {}).get(lang) or "").strip():
                missing.append(f"{domain_name}.departments.{did}.{lang}")

    for section, keys in (
        ("urgency", URGENCY_KEYS),
        ("statuses", STATUS_KEYS),
        ("missing_fields", MISSING_FIELD_KEYS),
    ):
        sec_map = catalog.get(section) or {}
        for k in keys:
            for lang in ("mr", "hi"):
                if not str((sec_map.get(k) or {}).get(lang) or "").strip():
                    missing.append(f"{domain_name}.{section}.{k}.{lang}")

    assert not missing, f"Missing i18n entries in {domain_name}: {missing}"


def test_ui_and_template_i18n_keys_complete():
    missing: list[str] = []

    templates = yaml.safe_load((ROOT / "config" / "i18n.yaml").read_text(encoding="utf-8")) or {}
    for key, entry in templates.items():
        for lang in ("mr", "hi", "en"):
            if not str((entry or {}).get(lang) or "").strip():
                missing.append(f"config/i18n.yaml:{key}.{lang}")

    en_ui = json.loads((ROOT / "frontend" / "src" / "i18n" / "en.json").read_text(encoding="utf-8"))
    hi_ui = json.loads((ROOT / "frontend" / "src" / "i18n" / "hi.json").read_text(encoding="utf-8"))
    mr_ui = json.loads((ROOT / "frontend" / "src" / "i18n" / "mr.json").read_text(encoding="utf-8"))

    for key in en_ui:
        if not str(hi_ui.get(key) or "").strip():
            missing.append(f"frontend/i18n/hi.json:{key}")
        if not str(mr_ui.get(key) or "").strip():
            missing.append(f"frontend/i18n/mr.json:{key}")

    assert not missing, f"Missing UI/template i18n entries: {missing}"


def test_missing_translation_logs_warning_and_falls_back_to_english(caplog):
    domain = load_domain("district", ROOT)
    unknown_cat = SimpleNamespace(
        category_id="C999",
        category="Public Health Services",
        subcategory="Unlisted medical concern",
    )
    with caplog.at_level(logging.WARNING):
        label = _cat_label(unknown_cat, domain, "hi")
    assert label == "Public Health Services / Unlisted medical concern"
    assert any("C999" in rec.message and "hi" in rec.message for rec in caplog.records)

    orig = agent_i18n.load_templates
    agent_i18n.load_templates = lambda: {"sample_key": {"en": "English fallback"}}
    try:
        caplog.clear()
        with caplog.at_level(logging.WARNING):
            res = agent_i18n.t("sample_key", "mr")
        assert res == "English fallback"
        assert any("sample_key" in rec.message and "mr" in rec.message for rec in caplog.records)
    finally:
        agent_i18n.load_templates = orig
