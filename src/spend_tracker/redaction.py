from __future__ import annotations

import os
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple


PLACEHOLDER_RE = re.compile(r"<[A-Z_]+>")
CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
EMAIL_RE = re.compile(r"\b[^\s@]+@[^\s@]+\b", flags=re.I)
URL_RE = re.compile(r"https?://\S+|www\.\S+", flags=re.I)
PHONE_RE = re.compile(
    r"(?<!\d)(?:\+91[ .-]?[6-9](?:[ .-]?\d){9}|[6-9]\d{4}[ .-]\d{5})(?!\d)"
)
AADHAAR_RE = re.compile(r"(?<!\d)\d{4}[\s-]?\d{4}[\s-]?\d{4}(?!\d)")
PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b", flags=re.I)
CARD_RE = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
MASKED_ID_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:\d{2,6}[ -]?)?[Xx*]{4,}(?:[ -]?\d{2,6})?(?![A-Za-z0-9])"
)
CONTEXT_ID_RE = re.compile(
    r"\b(?:CARD|ACCOUNT)\s+(?:ENDING(?:\s+IN)?|LAST\s+(?:FOUR|4)(?:\s+DIGITS)?)"
    r"\s*[:#-]?\s*(?:[Xx*]{0,8})?\d{2,6}\b",
    flags=re.I,
)
HONORIFIC_NAME_RE = re.compile(
    r"\b(?:DEAR|MR|MRS|MS|MISS|DR)\.?[ \t]+[A-Z][A-Z .'-]{2,}", flags=re.I
)
SENSITIVE_LABEL_RE = re.compile(
    r"(?P<label>^\s*(?:CUSTOMER\s+NAME|CARDHOLDER\s+NAME|NAME|MAILING\s+ADDRESS|"
    r"RESIDENTIAL\s+ADDRESS|COMMUNICATION\s+ADDRESS|ADDRESS|MOBILE(?:\s+NUMBER)?|"
    r"PHONE(?:\s+NUMBER)?|EMAIL(?:\s+ADDRESS)?|E-MAIL|ACCOUNT(?:\s+NUMBER|\s+NO\.?)|"
    r"CUSTOMER\s+ID|CUST(?:OMER)?\s+ID|CIF|CARD(?:\s+NUMBER|\s+NO\.?)|CREDIT\s+CARD\s+NUMBER|"
    r"PAN|DATE\s+OF\s+BIRTH|DOB)\b\s*[:#-]?\s*)(?P<value>.*)$",
    flags=re.I,
)
FINANCIAL_HEADING_RE = re.compile(
    r"\b(?:STATEMENT|PAYMENT|CREDIT|TRANSACTION|SUMMARY|DATE|AMOUNT|BALANCE|LIMIT|"
    r"REWARD|TOTAL|MINIMUM|DUE|PURCHASE|DEBIT)\b",
    flags=re.I,
)


@dataclass(frozen=True)
class FixtureAudit:
    passed: bool
    line_count: int
    character_count: int
    placeholder_counts: Dict[str, int]
    failures: Tuple[str, ...]


class FixtureAuditError(RuntimeError):
    pass


def _replace_obvious_pii(value: str) -> str:
    value = EMAIL_RE.sub("<EMAIL_REDACTED>", value)
    value = URL_RE.sub("<URL_REDACTED>", value)
    value = PHONE_RE.sub("<PHONE_REDACTED>", value)
    value = AADHAAR_RE.sub("<AADHAAR_REDACTED>", value)
    value = PAN_RE.sub("<PAN_REDACTED>", value)
    value = CARD_RE.sub("<CARD_REDACTED>", value)
    value = MASKED_ID_RE.sub("<CARD_REDACTED>", value)
    value = CONTEXT_ID_RE.sub("<CARD_REDACTED>", value)
    value = HONORIFIC_NAME_RE.sub("<NAME_REDACTED>", value)
    return value


def _redact_layout_identity_blocks(lines: List[str]) -> List[str]:
    """Remove known cardholder header blocks while retaining section boundaries."""
    output: List[str] = []
    block_end: Optional[re.Pattern] = None
    for index, line in enumerate(lines):
        if block_end:
            if block_end.search(line):
                block_end = None
                output.append(line)
            else:
                output.append("<PII_REDACTED_LINE>" if line.strip() else "")
            continue

        output.append(line)
        if line.strip().upper() == "PAY NOW":
            block_end = re.compile(r"^\s*STMT\s+NO\.", flags=re.I)
        elif "HDFC BANK CREDIT CARDS GSTIN" in line.upper():
            lookahead = lines[index + 1 : index + 12]
            if any(re.match(r"^\s*CREDIT CARD NO\.", item, flags=re.I) for item in lookahead):
                block_end = re.compile(r"^\s*CREDIT CARD NO\.", flags=re.I)
        elif re.match(r"^\s*STATE CODE\s*:", line, flags=re.I):
            block_end = re.compile(r"^\s*(?:\d+\s*/\s*\d+|CREDIT CARD STATEMENT)\b", flags=re.I)
    return output


def redact_statement_text(text: str, profile_words: Iterable[str] = ()) -> str:
    """Preserve financial/layout data while removing common identity and account PII.

    This is deliberately deterministic. It is a review aid, not a promise that an
    arbitrary statement cannot contain an unlabelled name or address.
    """
    if len(text) > 2_000_000:
        raise FixtureAuditError("Extracted statement text exceeds the safe fixture limit")

    normalized = CONTROL_RE.sub(" ", text)
    source_lines = _redact_layout_identity_blocks(normalized.splitlines())
    output: List[str] = ["PII-REDACTED PARSER FIXTURE"]
    if profile_words:
        output.append("PROFILE " + " ".join(profile_words).upper())

    redact_address_continuation = 0
    for raw_line in source_lines:
        line = _replace_obvious_pii(raw_line)
        line = re.sub(
            r"^(\s*TRANSACTIONS\s+FOR)\s+.+$", r"\1 <NAME_REDACTED>", line, flags=re.I
        )
        line = re.sub(
            r"^.*?(\[\s*CKYC\s+ID\s*:.*)$", r"<NAME_REDACTED> \1", line, flags=re.I
        )
        label_match = SENSITIVE_LABEL_RE.search(line)
        if label_match:
            label = label_match.group("label")
            line = line[: label_match.start()] + label.rstrip() + " <PII_REDACTED>"
            if "ADDRESS" in label.upper():
                redact_address_continuation = 4
        elif redact_address_continuation:
            if line.strip() and not FINANCIAL_HEADING_RE.search(line):
                indentation = line[: len(line) - len(line.lstrip())]
                line = indentation + "<ADDRESS_REDACTED>"
                redact_address_continuation -= 1
            else:
                redact_address_continuation = 0
        output.append(line.rstrip())
        if len(output) > 4_000:
            raise FixtureAuditError("Redacted fixture exceeds the safe line limit")

    return "\n".join(output).strip() + "\n"


def audit_fixture(value: str) -> FixtureAudit:
    failures: List[str] = []
    if len(value) > 1_000_000:
        failures.append("fixture_too_large")
    if CONTROL_RE.search(value):
        failures.append("contains_control_character")
    if EMAIL_RE.search(value):
        failures.append("contains_email")
    if PHONE_RE.search(value):
        failures.append("contains_phone")
    if AADHAAR_RE.search(value):
        failures.append("contains_aadhaar")
    if PAN_RE.search(value):
        failures.append("contains_pan")
    if CARD_RE.search(value) or MASKED_ID_RE.search(value) or CONTEXT_ID_RE.search(value):
        failures.append("contains_card_or_account_number")
    if HONORIFIC_NAME_RE.search(value):
        failures.append("contains_honorific_name")

    for line in value.splitlines():
        match = SENSITIVE_LABEL_RE.search(line)
        if match and "<PII_REDACTED>" not in match.group("value"):
            failures.append("contains_labeled_pii")
            break

    placeholders = Counter(match.group(0) for match in PLACEHOLDER_RE.finditer(value))
    if not placeholders:
        failures.append("contains_no_redactions")
    return FixtureAudit(
        passed=not failures,
        line_count=len(value.splitlines()),
        character_count=len(value),
        placeholder_counts=dict(sorted(placeholders.items())),
        failures=tuple(dict.fromkeys(failures)),
    )


def write_private_fixture(path: Path, value: str) -> None:
    audit = audit_fixture(value)
    if not audit.passed:
        raise FixtureAuditError("Fixture audit failed: " + ", ".join(audit.failures))
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write(value)
    os.chmod(path, 0o600)
