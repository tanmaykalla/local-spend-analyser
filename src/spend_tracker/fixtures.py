from __future__ import annotations

from pathlib import Path
from typing import Optional, Tuple

from .bank_profiles import BankProfile
from .gmail import GmailCollector
from .parsers.base import read_document_bytes
from .redaction import FixtureAudit, audit_fixture, redact_statement_text, write_private_fixture
from .secrets import KeychainSecretStore, statement_password_account


def create_gmail_fixture(
    service,
    secret_store: KeychainSecretStore,
    profile: BankProfile,
    output_path: Path,
    max_messages: int = 24,
) -> Tuple[Path, FixtureAudit]:
    attachment = GmailCollector(service, profiles=[profile]).collect_first(
        profile, max_messages=max_messages
    )
    if not attachment:
        raise ValueError(f"No exact-matching Gmail attachment found for {profile.profile_id}")
    password = secret_store.get(statement_password_account(profile.profile_id))
    if not password:
        raise ValueError(f"No Keychain statement password for {profile.profile_id}")

    extracted_text, _ = read_document_bytes(
        attachment.content, attachment.filename, password=password
    )
    profile_words = (profile.bank + " " + profile.variant).replace("-", " ").split()
    redacted = redact_statement_text(extracted_text, profile_words)
    audit = audit_fixture(redacted)
    if not audit.passed:
        raise ValueError(
            "Redacted fixture did not pass the leak audit: " + ", ".join(audit.failures)
        )
    write_private_fixture(output_path, redacted)

    del extracted_text
    del redacted
    return output_path, audit
