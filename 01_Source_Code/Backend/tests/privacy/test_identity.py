import hashlib

from app.privacy.identity import hmac_identity, new_case_token


def test_hmac_stable_and_normalised():
    assert hmac_identity("+91 98765-43210", "s1") == hmac_identity("9876543210", "s1")


def test_hmac_secret_dependent():
    assert hmac_identity("9876543210", "s1") != hmac_identity("9876543210", "s2")


def test_hmac_is_not_plain_hash():
    assert hmac_identity("9876543210", "s1") != hashlib.sha256(b"9876543210").hexdigest()


def test_case_token_hash_matches():
    token, digest = new_case_token()
    assert len(token) >= 20
    assert hashlib.sha256(token.encode()).hexdigest() == digest


def test_trunk_prefix_same_identity():
    assert hmac_identity("09876543210", "s1") == hmac_identity("9876543210", "s1")
