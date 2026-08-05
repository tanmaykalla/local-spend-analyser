from __future__ import annotations

import re
from typing import List, Optional, Tuple

from ..models import Statement, Transaction
from .bank_common import CURRENCY_GLYPH, MONEY, minor, parse_bank_date
from .base import StatementParser


PERIOD_RE = re.compile(
    r"Statement period\s*:\s*([A-Za-z]+ \d{1,2},? \d{4})\s+to\s+"
    r"([A-Za-z]+ \d{1,2},? \d{4})",
    flags=re.I,
)
ROW_START_RE = re.compile(r"^(\d{2}/\d{2}/(?:\d{4}|<[A-Z_]+>))(.*)$")
ROW_END_RE = re.compile(
    rf"(?P<points>-?\d+)\s+"
    rf"(?:(?P<original>{MONEY})\s+(?P<original_currency>[A-Z]{{3}})\s+)?"
    rf"(?P<amount>{MONEY})\s*(?P<credit>CR)?\s*$",
    flags=re.I,
)


def _icici_summary_amounts(text: str) -> Tuple[Optional[int], Optional[int], bool]:
    start = text.find("Total Amount due")
    end = text.find("SPENDS OVERVIEW", start)
    section = text[start:end] if start >= 0 and end > start else ""
    values = list(
        re.finditer(
            rf"{CURRENCY_GLYPH}\s*(?P<amount>{MONEY})\s*(?P<credit>CR)?",
            section,
            flags=re.I,
        )
    )
    if len(values) < 2:
        return None, None, False
    minimum = minor(values[0].group("amount"))
    total_is_credit = bool(values[1].group("credit"))
    total = 0 if total_is_credit else minor(values[1].group("amount"))
    return total, minimum, total_is_credit


def _icici_rows(text: str, period_year: Optional[int]) -> List[Transaction]:
    lines = text.splitlines()
    in_table = False
    current: List[str] = []
    current_line = 0
    blocks: List[Tuple[int, str]] = []
    for line_number, line in enumerate(lines, start=1):
        if "Date SerNo. Transaction Details" in line:
            in_table = True
            continue
        if not in_table:
            continue
        if line.strip().startswith("# International Spends"):
            if current:
                blocks.append((current_line, " ".join(current)))
            break
        if ROW_START_RE.match(line.strip()):
            if current:
                blocks.append((current_line, " ".join(current)))
            current = [line.strip()]
            current_line = line_number
        elif current:
            current.append(line.strip())

    transactions: List[Transaction] = []
    for source_row, block in blocks:
        start_match = ROW_START_RE.match(block)
        if not start_match:
            continue
        date_value, remainder = start_match.groups()
        remainder = re.sub(r"^\s*(?:<[A-Z_]+>|\d{6,})\s*", "", remainder)
        end_match = ROW_END_RE.search(remainder)
        if not end_match:
            continue
        description = " ".join(remainder[: end_match.start()].split())
        if not description:
            continue
        original_currency = end_match.group("original_currency")
        transactions.append(
            Transaction(
                posted_date=parse_bank_date(date_value, default_year=period_year),
                raw_description=description,
                amount_minor=minor(end_match.group("amount")),
                direction="credit" if end_match.group("credit") else "debit",
                original_currency=original_currency.upper() if original_currency else None,
                original_amount_minor=minor(end_match.group("original"))
                if end_match.group("original")
                else None,
                reward_points=int(end_match.group("points")),
                source_page=1,
                source_row=source_row,
            )
        )
    return transactions


class _IciciParser(StatementParser):
    issuer = "ICICI Bank"

    def parse(self, text: str, source_name: str, account_alias: str) -> Statement:
        period = PERIOD_RE.search(text)
        period_start = parse_bank_date(period.group(1)) if period else None
        period_end = parse_bank_date(period.group(2)) if period else None
        total_due, minimum_due, _ = _icici_summary_amounts(text)
        textual_dates = [
            parse_bank_date(match.group(0))
            for match in re.finditer(r"\b[A-Za-z]+ \d{1,2}, 20\d{2}\b", text.split("[[PAGE 2]]", 1)[0])
        ]
        due_date = next(
            (item for item in textual_dates if period_end and item > period_end), None
        )
        transactions = _icici_rows(text, period_end.year if period_end else None)
        return Statement(
            issuer=self.issuer,
            account_alias=account_alias,
            period_start=period_start,
            period_end=period_end,
            due_date=due_date,
            total_due_minor=total_due,
            minimum_due_minor=minimum_due,
            transactions=transactions,
            parser_name=self.name,
            parser_version=self.version,
            source_name=source_name,
        )


class IciciAmazonPayParser(_IciciParser):
    name = "icici-amazon-pay"
    version = "1"

    @classmethod
    def can_parse(cls, text: str) -> bool:
        return "AMAZON PAY ICICI BANK CREDIT" in text.upper()


class IciciCoralParser(_IciciParser):
    name = "icici-coral"
    version = "1"

    @classmethod
    def can_parse(cls, text: str) -> bool:
        upper = text.upper()
        return (
            "ICICI BANK CREDIT CARD GST NUMBER" in upper
            and "AMAZON PAY ICICI BANK CREDIT" not in upper
            and "STATEMENT PERIOD" in upper
        )
