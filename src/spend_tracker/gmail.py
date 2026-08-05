from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from .bank_profiles import BANK_PROFILES, BankProfile
from .secrets import GMAIL_TOKEN_ACCOUNT, KeychainSecretStore, statement_password_account
from .service import analyze_statement_bytes
from .storage import DuplicateImport, Repository


GMAIL_READONLY_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"


class GmailIntegrationError(RuntimeError):
    pass


@dataclass(frozen=True)
class GmailAttachment:
    profile: BankProfile
    message_id: str
    filename: str
    content: bytes


@dataclass(frozen=True)
class SyncResult:
    profile_id: str
    status: str
    statement_id: Optional[int] = None
    transaction_count: Optional[int] = None
    issue_count: Optional[int] = None
    error: Optional[str] = None


def _decode_websafe(value: str) -> bytes:
    padding = "=" * (-len(value) % 4)
    return base64.urlsafe_b64decode((value + padding).encode("ascii"))


def _headers(payload: Dict[str, Any]) -> Dict[str, str]:
    return {
        str(header.get("name", "")).lower(): str(header.get("value", ""))
        for header in payload.get("headers", [])
    }


def _walk_parts(payload: Dict[str, Any]) -> Iterable[Dict[str, Any]]:
    yield payload
    for part in payload.get("parts", []) or []:
        yield from _walk_parts(part)


class GmailCollector:
    def __init__(self, service: Any, profiles: Sequence[BankProfile] = BANK_PROFILES):
        self.service = service
        self.profiles = profiles

    def _message_ids(self, profile: BankProfile, max_messages: int) -> List[str]:
        response = (
            self.service.users()
            .messages()
            .list(userId="me", q=profile.gmail_query, maxResults=max_messages)
            .execute()
        )
        return [item["id"] for item in response.get("messages", [])]

    def _attachment_bytes(self, message_id: str, part: Dict[str, Any]) -> bytes:
        body = part.get("body", {}) or {}
        if body.get("data"):
            return _decode_websafe(body["data"])
        attachment_id = body.get("attachmentId")
        if not attachment_id:
            return b""
        response = (
            self.service.users()
            .messages()
            .attachments()
            .get(userId="me", messageId=message_id, id=attachment_id)
            .execute()
        )
        return _decode_websafe(response.get("data", ""))

    def collect(self, max_messages_per_profile: int = 24) -> List[GmailAttachment]:
        attachments: List[GmailAttachment] = []
        seen_pairs = set()
        for profile in self.profiles:
            for message_id in self._message_ids(profile, max_messages_per_profile):
                pair = (profile.profile_id, message_id)
                if pair in seen_pairs:
                    continue
                seen_pairs.add(pair)
                message = (
                    self.service.users()
                    .messages()
                    .get(userId="me", id=message_id, format="full")
                    .execute()
                )
                payload = message.get("payload", {})
                headers = _headers(payload)
                sender = headers.get("from", "")
                subject = headers.get("subject", "")
                for part in _walk_parts(payload):
                    filename = str(part.get("filename", ""))
                    if not filename or not profile.matches(sender, subject, filename):
                        continue
                    content = self._attachment_bytes(message_id, part)
                    if content:
                        attachments.append(
                            GmailAttachment(profile, message_id, filename, content)
                        )
        return attachments

    def collect_first(
        self, profile: BankProfile, max_messages: int = 24
    ) -> Optional[GmailAttachment]:
        """Return the newest exact-matching attachment without downloading the rest."""
        for message_id in self._message_ids(profile, max_messages):
            message = (
                self.service.users()
                .messages()
                .get(userId="me", id=message_id, format="full")
                .execute()
            )
            payload = message.get("payload", {})
            headers = _headers(payload)
            sender = headers.get("from", "")
            subject = headers.get("subject", "")
            for part in _walk_parts(payload):
                filename = str(part.get("filename", ""))
                if filename and profile.matches(sender, subject, filename):
                    content = self._attachment_bytes(message_id, part)
                    if content:
                        return GmailAttachment(profile, message_id, filename, content)
        return None


def authorize_gmail(client_secret_path: Path, secret_store: KeychainSecretStore) -> None:
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError as exc:
        raise GmailIntegrationError(
            "Install project dependencies to enable Gmail OAuth"
        ) from exc

    flow = InstalledAppFlow.from_client_secrets_file(
        str(client_secret_path), scopes=[GMAIL_READONLY_SCOPE]
    )
    credentials = flow.run_local_server(host="127.0.0.1", port=0, open_browser=True)
    secret_store.set(GMAIL_TOKEN_ACCOUNT, credentials.to_json())


def build_gmail_service(secret_store: KeychainSecretStore):
    token_json = secret_store.get(GMAIL_TOKEN_ACCOUNT)
    if not token_json:
        raise GmailIntegrationError("Gmail is not authorized. Run `spend-tracker gmail-auth`." )
    try:
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build
    except ImportError as exc:
        raise GmailIntegrationError(
            "Install project dependencies to enable Gmail synchronization"
        ) from exc

    credentials = Credentials.from_authorized_user_info(
        json.loads(token_json), scopes=[GMAIL_READONLY_SCOPE]
    )
    if credentials.expired and credentials.refresh_token:
        credentials.refresh(Request())
        secret_store.set(GMAIL_TOKEN_ACCOUNT, credentials.to_json())
    if not credentials.valid:
        raise GmailIntegrationError("Stored Gmail authorization is no longer valid")
    return build("gmail", "v1", credentials=credentials, cache_discovery=False)


def sync_gmail(
    repository: Repository,
    service: Any,
    secret_store: KeychainSecretStore,
    dry_run: bool = False,
    max_messages_per_profile: int = 24,
    profile_ids: Optional[Sequence[str]] = None,
    refresh_existing: bool = False,
) -> List[SyncResult]:
    selected_profiles = (
        tuple(profile for profile in BANK_PROFILES if profile.profile_id in profile_ids)
        if profile_ids
        else BANK_PROFILES
    )
    collector = GmailCollector(service, profiles=selected_profiles)
    results: List[SyncResult] = []
    for attachment in collector.collect(max_messages_per_profile=max_messages_per_profile):
        source_hash = hashlib.sha256(attachment.content).hexdigest()
        source_exists = repository.has_source_hash(source_hash)
        if source_exists and not refresh_existing:
            results.append(SyncResult(attachment.profile.profile_id, "already_imported"))
            continue
        password = secret_store.get(statement_password_account(attachment.profile.profile_id))
        if not password:
            results.append(
                SyncResult(attachment.profile.profile_id, "missing_password", error="Keychain password is not configured")
            )
            continue
        try:
            statement, issues = analyze_statement_bytes(
                attachment.content,
                source_name=f"{attachment.profile.profile_id}-statement.pdf",
                account_alias=attachment.profile.profile_id,
                password=password,
            )
            has_errors = any(issue.severity == "error" for issue in issues)
            if not statement.transactions or has_errors:
                results.append(
                    SyncResult(
                        attachment.profile.profile_id,
                        "needs_parser_or_review",
                        transaction_count=len(statement.transactions),
                        issue_count=len(issues),
                        error="Statement did not pass the import gate",
                    )
                )
                continue
            if dry_run:
                results.append(
                    SyncResult(
                        attachment.profile.profile_id,
                        "validated",
                        transaction_count=len(statement.transactions),
                        issue_count=len(issues),
                    )
                )
            else:
                statement_id = (
                    repository.replace_import(statement, source_hash, issues)
                    if source_exists
                    else repository.save_import(statement, source_hash, issues)
                )
                results.append(
                    SyncResult(
                        attachment.profile.profile_id,
                        "refreshed" if source_exists else "imported",
                        statement_id=statement_id,
                        transaction_count=len(statement.transactions),
                        issue_count=len(issues),
                    )
                )
        except DuplicateImport:
            results.append(SyncResult(attachment.profile.profile_id, "already_imported"))
        except Exception as exc:
            results.append(
                SyncResult(
                    attachment.profile.profile_id,
                    "needs_parser_or_review",
                    error=str(exc).splitlines()[0][:180],
                )
            )
    return results
