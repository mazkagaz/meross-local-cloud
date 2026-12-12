"""Deterministic profile-catalog signatures for the test suite."""
from __future__ import annotations

import base64
import json

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    PublicFormat,
)

_KEY = Ed25519PrivateKey.generate()
PUBLIC_KEY_RESPONSE = {
    "public_key": _KEY.public_key().public_bytes(
        Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode("utf-8"),
    "fingerprint": "test-public-key",
}


def sign_catalog(catalog: dict) -> dict:
    body = {key: value for key, value in catalog.items()
            if key not in ("signature", "algorithm")}
    data = json.dumps(body, sort_keys=True, separators=(",", ":")).encode()
    signed = dict(catalog)
    signed["signature"] = base64.b64encode(_KEY.sign(data)).decode()
    signed["algorithm"] = "ed25519"
    return signed
