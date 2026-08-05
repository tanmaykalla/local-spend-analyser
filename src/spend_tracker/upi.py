from __future__ import annotations

import re
import base64
import html
from dataclasses import dataclass
from collections import Counter
from datetime import datetime, timezone
from email.utils import parseaddr
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .categorizer import categorize, normalize_merchant
from .models import UpiTransaction, money_to_minor_units
from .redaction import redact_statement_text, write_private_fixture
from .storage import Repository


def _headers(payload: Dict[str, Any]) -> Dict[str, str]:
    return {
        str(header.get("name", "")).lower(): str(header.get("value", ""))
        for header in payload.get("headers", [])
    }


def normalized_subject_template(subject: str) -> str:
    value = re.sub(r"\b[^\s@]+@[^\s@]+\b", "<ID>", subject)
    value = re.sub(r"\b[A-Z0-9]{8,}\b", "<ID>", value, flags=re.I)
    value = re.sub(r"\d[\d,.:/\-]*", "<N>", value)
    return " ".join(value.split())[:220]


def discover_upi_templates(
    service: Any, after: str = "2026/01/01", max_messages: int = 500
) -> List[Tuple[str, str, int]]:
    query = f"after:{after} UPI"
    message_ids: List[str] = []
    page_token = None
    while len(message_ids) < max_messages:
        response = (
            service.users()
            .messages()
            .list(
                userId="me",
                q=query,
                maxResults=min(500, max_messages - len(message_ids)),
                pageToken=page_token,
            )
            .execute()
        )
        message_ids.extend(item["id"] for item in response.get("messages", []))
        page_token = response.get("nextPageToken")
        if not page_token:
            break

    templates: Counter = Counter()
    for message_id in message_ids:
        message = (
            service.users()
            .messages()
            .get(
                userId="me",
                id=message_id,
                format="metadata",
                metadataHeaders=["From", "Subject"],
            )
            .execute()
        )
        headers = _headers(message.get("payload", {}))
        sender = parseaddr(headers.get("from", ""))[1].lower()
        subject = headers.get("subject", "")
        haystack = f"{sender} {subject}".lower()
        if "hdfc" not in haystack and "canara" not in haystack:
            continue
        templates[(sender, normalized_subject_template(subject))] += 1
    return [
        (sender, subject, count)
        for (sender, subject), count in templates.most_common()
    ]


@dataclass(frozen=True)
class UpiEmailProfile:
    profile_id: str
    bank: str
    senders: Tuple[str, ...]
    subject_pattern: str
    subject_query: str

    def matches(self, sender_header: str, subject: str) -> bool:
        sender = parseaddr(sender_header)[1].lower()
        return sender in self.senders and re.fullmatch(
            self.subject_pattern, subject.strip(), flags=re.I
        ) is not None

    def gmail_query(self, after: str) -> str:
        senders = " OR ".join(f"from:{sender}" for sender in self.senders)
        return f"({senders}) subject:\"{self.subject_query}\" after:{after}"


UPI_EMAIL_PROFILES: Tuple[UpiEmailProfile, ...] = (
    UpiEmailProfile(
        profile_id="hdfc-upi",
        bank="HDFC Bank",
        senders=("alerts@hdfcbank.bank.in", "alerts@hdfcbank.net"),
        subject_pattern=r"❗\s*You have done a UPI txn\. Check details!",
        subject_query="You have done a UPI txn. Check details!",
    ),
    UpiEmailProfile(
        profile_id="canara-upi",
        bank="Canara Bank",
        senders=("canarabank@canarabank.com",),
        subject_pattern=r"(?:ATM/IMPS/)?UPI Transaction Alert",
        subject_query="UPI Transaction Alert",
    ),
)


def _decode(value: str) -> bytes:
    return base64.urlsafe_b64decode((value + "=" * (-len(value) % 4)).encode("ascii"))


def _walk_parts(payload: Dict[str, Any]) -> Iterable[Dict[str, Any]]:
    yield payload
    for part in payload.get("parts", []) or []:
        yield from _walk_parts(part)


def extract_email_text(
    payload: Dict[str, Any], service: Any = None, message_id: str = ""
) -> str:
    plain: List[str] = []
    rich: List[str] = []
    for part in _walk_parts(payload):
        body = part.get("body") or {}
        data = body.get("data")
        if not data and body.get("attachmentId") and service is not None and message_id:
            response = service.users().messages().attachments().get(
                userId="me", messageId=message_id, id=body["attachmentId"]
            ).execute()
            data = response.get("data")
        if not data:
            continue
        decoded = _decode(data).decode("utf-8", errors="replace")
        mime = str(part.get("mimeType", "")).lower()
        if mime == "text/plain":
            plain.append(decoded)
        elif mime == "text/html":
            decoded = re.sub(r"<script\b[^>]*>.*?</script>", " ", decoded, flags=re.I | re.S)
            decoded = re.sub(r"<style\b[^>]*>.*?</style>", " ", decoded, flags=re.I | re.S)
            decoded = re.sub(r"<(?:br|/p|/div|/tr|/td|/li)\b[^>]*>", "\n", decoded, flags=re.I)
            decoded = re.sub(r"<[^>]+>", " ", decoded)
            rich.append(html.unescape(decoded))
    return "\n".join(plain or rich)


def _compact(value: str) -> str:
    return " ".join(html.unescape(value).split())


def parse_upi_spend(
    profile: UpiEmailProfile, text: str, ollama_model: Optional[str] = None
) -> UpiTransaction:
    """Parse only an explicit debit alert; all other mail fails closed."""
    compact = _compact(text)
    if profile.profile_id == "hdfc-upi":
        match = re.search(
            r"Rs\.\s*([\d,]+(?:\.\d{1,2})?)\s+is\s+debited\b.*?"
            r"towards\s+VPA\s+([^\s(]+)(?:\s*\(([^)]+)\))?\s+on\s+"
            r"(\d{2}-\d{2}-\d{2,4})\b",
            compact,
            flags=re.I,
        )
        if not match:
            raise ValueError("HDFC email is not an exact parseable UPI debit alert")
        amount, vpa, display_name, date_value = match.groups()
        payee = _compact(display_name or vpa)
        reference_match = re.search(
            r"UPI\s+transaction\s+reference\s+no\.?\s*:\s*([A-Z0-9-]+)",
            compact,
            flags=re.I,
        )
        occurred = datetime.strptime(date_value, "%d-%m-%y" if len(date_value) == 8 else "%d-%m-%Y")
        reference = reference_match.group(1) if reference_match else None
    elif profile.profile_id == "canara-upi":
        match = re.search(
            r"amount\s+of\s+INR\s+([\d,]+(?:\.\d{1,2})?)\s+has\s+been\s+"
            r"DEBITED\s+on\s+(\d{2}/\d{2}/\d{2,4})\b.*?\s+to\s+(.+?)\s+"
            r"with\s+UPI\s+Ref\s+No\.?:\s*([A-Z0-9-]+)",
            compact,
            flags=re.I,
        )
        if not match:
            raise ValueError("Canara email is not an exact parseable UPI debit alert")
        amount, date_value, payee, reference = match.groups()
        payee = _compact(payee)
        occurred = datetime.strptime(date_value, "%d/%m/%y" if len(date_value) == 8 else "%d/%m/%Y")
    else:
        raise ValueError(f"Unsupported UPI email profile: {profile.profile_id}")

    category, source, confidence = categorize(payee, ollama_model=ollama_model)
    return UpiTransaction(
        bank=profile.bank,
        profile_id=profile.profile_id,
        occurred_at=occurred,
        amount_minor=money_to_minor_units(amount),
        payee=normalize_merchant(payee) or payee,
        description=f"UPI payment to {payee}",
        reference=reference,
        category=category,
        category_source=source,
        confidence=confidence,
    )


@dataclass(frozen=True)
class UpiSyncResult:
    profile_id: str
    imported: int = 0
    already_imported: int = 0
    rejected: int = 0
    failed: int = 0


def _message_ids(service: Any, query: str, max_messages: int) -> List[str]:
    results: List[str] = []
    page_token = None
    while len(results) < max_messages:
        response = service.users().messages().list(
            userId="me",
            q=query,
            maxResults=min(500, max_messages - len(results)),
            pageToken=page_token,
        ).execute()
        results.extend(item["id"] for item in response.get("messages", []))
        page_token = response.get("nextPageToken")
        if not page_token:
            break
    return results


def sync_upi(
    repository: Repository,
    service: Any,
    after: str = "2026/01/01",
    max_messages_per_profile: int = 1000,
    dry_run: bool = False,
    profile_ids: Optional[Iterable[str]] = None,
) -> List[UpiSyncResult]:
    selected = [
        profile
        for profile in UPI_EMAIL_PROFILES
        if not profile_ids or profile.profile_id in set(profile_ids)
    ]
    output: List[UpiSyncResult] = []
    for profile in selected:
        state = repository.get_upi_sync_state(profile.profile_id)
        # Re-read a 48-hour overlap; Gmail message-id uniqueness makes this safe.
        query_after = str(max(0, state // 1000 - 172800)) if state else after
        query = profile.gmail_query(query_after)
        imported = already = rejected = failed = 0
        newest_ms = state or 0
        for message_id in _message_ids(service, query, max_messages_per_profile):
            if repository.has_upi_message(message_id):
                already += 1
                continue
            try:
                message = service.users().messages().get(
                    userId="me", id=message_id, format="full"
                ).execute()
                internal_ms = int(message.get("internalDate") or 0)
                newest_ms = max(newest_ms, internal_ms)
                payload = message.get("payload", {})
                headers = _headers(payload)
                if not profile.matches(headers.get("from", ""), headers.get("subject", "")):
                    rejected += 1
                    continue
                text = extract_email_text(payload, service=service, message_id=message_id)
                transaction = parse_upi_spend(profile, text)
                if not dry_run:
                    repository.save_upi_transaction(message_id, transaction)
                imported += 1
            except ValueError:
                rejected += 1
            except Exception:
                failed += 1
        if not dry_run and newest_ms:
            repository.set_upi_sync_state(profile.profile_id, newest_ms)
        output.append(UpiSyncResult(profile.profile_id, imported, already, rejected, failed))
    return output


def create_upi_fixture(
    service: Any, profile: UpiEmailProfile, output_path, after: str = "2026/01/01"
):
    response = (
        service.users()
        .messages()
        .list(userId="me", q=profile.gmail_query(after), maxResults=10)
        .execute()
    )
    for item in response.get("messages", []):
        message = service.users().messages().get(userId="me", id=item["id"], format="full").execute()
        headers = _headers(message.get("payload", {}))
        if not profile.matches(headers.get("from", ""), headers.get("subject", "")):
            continue
        text = extract_email_text(message.get("payload", {}))
        redacted = redact_statement_text(text, (profile.bank, "UPI"))
        write_private_fixture(output_path, redacted)
        return output_path
    raise ValueError(f"No exact-matching {profile.bank} UPI email found")
