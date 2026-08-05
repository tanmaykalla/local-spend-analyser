from __future__ import annotations

import subprocess
import sys
from typing import Callable, Optional


KEYCHAIN_SERVICE = "private-spend-auditor"
GMAIL_TOKEN_ACCOUNT = "gmail-oauth-token"


class SecretUnavailable(RuntimeError):
    pass


class KeychainSecretStore:
    """Minimal macOS Keychain wrapper that never prints secret values."""

    def __init__(self, runner: Callable = subprocess.run):
        self.runner = runner

    def _require_macos(self) -> None:
        if sys.platform != "darwin":
            raise SecretUnavailable(
                "OS Keychain storage is currently implemented for macOS only"
            )

    def set(self, account: str, value: str) -> None:
        self._require_macos()
        if not value:
            raise ValueError("Secret cannot be empty")
        result = self.runner(
            [
                "/usr/bin/security",
                "add-generic-password",
                "-U",
                "-s",
                KEYCHAIN_SERVICE,
                "-a",
                account,
                "-w",
                value,
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise SecretUnavailable(f"Could not store Keychain entry for {account}")

    def get(self, account: str) -> Optional[str]:
        self._require_macos()
        result = self.runner(
            [
                "/usr/bin/security",
                "find-generic-password",
                "-s",
                KEYCHAIN_SERVICE,
                "-a",
                account,
                "-w",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        return result.stdout.strip() if result.returncode == 0 else None


def statement_password_account(profile_id: str) -> str:
    return f"statement-password:{profile_id}"
