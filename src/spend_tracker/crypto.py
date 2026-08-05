from __future__ import annotations

import base64
import os
import subprocess
import sys
from dataclasses import dataclass
from typing import Optional, Tuple

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


SERVICE_NAME = "private-spend-auditor"
ACCOUNT_NAME = "database-encryption-key"
ENV_KEY = "SPEND_TRACKER_KEY"


class KeyUnavailable(RuntimeError):
    pass


def _decode_key(encoded: str) -> bytes:
    try:
        key = base64.urlsafe_b64decode(encoded.encode("ascii"))
    except Exception as exc:
        raise KeyUnavailable("Encryption key is not valid base64") from exc
    if len(key) != 32:
        raise KeyUnavailable("Encryption key must decode to 32 bytes")
    return key


def get_or_create_key(create: bool = False) -> bytes:
    """Load the database key from the environment or macOS Keychain."""
    environment_key = os.environ.get(ENV_KEY)
    if environment_key:
        return _decode_key(environment_key)

    if sys.platform != "darwin":
        raise KeyUnavailable(
            f"Set {ENV_KEY} to a urlsafe-base64 encoded 32-byte key on this platform"
        )

    lookup = subprocess.run(
        [
            "/usr/bin/security",
            "find-generic-password",
            "-s",
            SERVICE_NAME,
            "-a",
            ACCOUNT_NAME,
            "-w",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if lookup.returncode == 0:
        return _decode_key(lookup.stdout.strip())

    if not create:
        raise KeyUnavailable("No encryption key found. Run `spend-tracker init` first.")

    encoded = base64.urlsafe_b64encode(os.urandom(32)).decode("ascii")
    store = subprocess.run(
        [
            "/usr/bin/security",
            "add-generic-password",
            "-U",
            "-s",
            SERVICE_NAME,
            "-a",
            ACCOUNT_NAME,
            "-w",
            encoded,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if store.returncode != 0:
        raise KeyUnavailable("Could not store encryption key in macOS Keychain")
    return _decode_key(encoded)


@dataclass(frozen=True)
class Cipher:
    key: bytes

    def encrypt(self, plaintext: bytes, context: bytes) -> Tuple[bytes, bytes]:
        nonce = os.urandom(12)
        ciphertext = AESGCM(self.key).encrypt(nonce, plaintext, context)
        return nonce, ciphertext

    def decrypt(self, nonce: bytes, ciphertext: bytes, context: bytes) -> bytes:
        return AESGCM(self.key).decrypt(nonce, ciphertext, context)
