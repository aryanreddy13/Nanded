import hashlib
from pathlib import Path

from app.core.policy.shield import apply_shield
from app.domain.loader import load_domain

ROOT = Path(__file__).resolve().parents[4]
DOMAIN = load_domain("district", ROOT)


def test_shield_active_for_every_csv_sensitive_category():
    for cat in (c for c in DOMAIN.categories.values() if c.sensitive):
        r = apply_shield("someone threatens us, call 9876543210", cat, DOMAIN)
        assert r.active and r.lock_human and r.contact_tier == "Critical"
        assert r.department_id == cat.responsible_department_id


def test_shield_redacts_before_return():
    cat = next(c for c in DOMAIN.categories.values() if c.sensitive)
    r = apply_shield("My name is Sunita Rao, call 9876543210", cat, DOMAIN)
    assert "9876543210" not in r.redacted_text and "Sunita" not in r.redacted_text


def test_token_returned_once_and_only_hash_kept():
    cat = next(c for c in DOMAIN.categories.values() if c.sensitive)
    r = apply_shield("help", cat, DOMAIN)
    assert r.token and r.token_hash == hashlib.sha256(r.token.encode()).hexdigest()
    assert r.token not in r.model_dump(exclude={"token"}).values()


def test_identity_hiding_only_shields_without_human_lock():
    plain = next(c for c in DOMAIN.categories.values() if not c.sensitive)
    hiding = plain.model_copy(update={"identity_hiding": True})
    r = apply_shield("text", hiding, DOMAIN)
    assert r.active and not r.lock_human and r.contact_tier != "Critical" and r.hide_identity


def test_shield_inactive_for_plain_category():
    plain = next(c for c in DOMAIN.categories.values() if not c.sensitive and not c.identity_hiding)
    r = apply_shield("pothole on road", plain, DOMAIN)
    assert not r.active and r.token is None and r.token_hash is None and not r.lock_human
