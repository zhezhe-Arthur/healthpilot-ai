"""签发只使用临时 Python 测试密钥。"""
import hashlib
from uuid import UUID

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa

from app.infrastructure import service_jwt_issuer as issuer


@pytest.fixture
def signing_file(monkeypatch, tmp_path):
    path = tmp_path / "private.pem"
    monkeypatch.setattr(issuer.settings, "outbound_service_jwt_private_key_path", str(path))
    issuer.load_private_key.cache_clear()
    try:
        yield path
    finally:
        issuer.load_private_key.cache_clear()


def save(path, key):
    path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ))


def test_signed_service_claims_and_cache(signing_file):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    save(signing_file, key)
    cached = issuer.load_private_key()
    signing_file.unlink()
    assert issuer.load_private_key() is cached
    ids = set()
    for _ in range(2):
        token = issuer.issue_service_jwt("test.only.token")
        claims = jwt.decode(token, key.public_key(), algorithms=["RS256"],
                            issuer="healthpilot-agent", audience="healthpilot-java-internal")
        assert claims["sub"] == "healthpilot-agent"
        assert claims["token_type"] == "service"
        assert claims["exp"] - claims["iat"] == issuer.settings.outbound_service_jwt_expiration_seconds
        assert UUID(claims["jti"]).version == 4
        assert claims["delegation_sha256"] == hashlib.sha256(b"test.only.token").hexdigest()
        assert "delegation_token" not in claims
        ids.add(claims["jti"])
    assert len(ids) == 2


@pytest.mark.parametrize("bad", ["missing", "ec", "weak", "malformed"])
def test_reject_private_key(signing_file, bad, caplog):
    if bad == "ec":
        save(signing_file, ec.generate_private_key(ec.SECP256R1()))
    if bad == "weak":
        save(signing_file, rsa.generate_private_key(public_exponent=65537, key_size=1024))
    if bad == "malformed":
        signing_file.write_text("synthetic-private-material")
    with pytest.raises(issuer.ServiceJwtIssuerConfigurationError) as error:
        issuer.issue_service_jwt("test.only.token")
    for value in ("test.only.token", "synthetic-private-material", str(signing_file)):
        assert value not in str(error.value) + caplog.text


@pytest.mark.parametrize("token", [None, "", 4, "a b.c.d", "a.b", "a.b.c.d", "a.b.!", "x" * 8193])
def test_malformed_delegation_rejected_before_signing(signing_file, token):
    with pytest.raises(ValueError):
        issuer.issue_service_jwt(token)


def test_encode_error_has_no_credentials(monkeypatch, signing_file, caplog):
    save(signing_file, rsa.generate_private_key(public_exponent=65537, key_size=2048))

    def failed(*args, **kwargs):
        raise ValueError("synthetic-private-material")

    monkeypatch.setattr(jwt, "encode", failed)
    with pytest.raises(issuer.ServiceJwtIssuerConfigurationError) as error:
        issuer.issue_service_jwt("test.only.token")
    assert "synthetic-private-material" not in str(error.value) + caplog.text
