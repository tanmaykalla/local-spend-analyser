from __future__ import annotations

import csv
import io
import re
from datetime import date, datetime
from typing import Iterable, List, Optional, Sequence

from ..models import Statement, Transaction, money_to_minor_units
from .base import StatementParser


DATE_FORMATS = ("%d %b %Y", "%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d")


def parse_date(value: str) -> date:
    cleaned = " ".join(value.strip().replace(",", " ").split())
    for pattern in DATE_FORMATS:
        try:
            return datetime.strptime(cleaned, pattern).date()
        except ValueError:
            continue
    raise ValueError(f"Unsupported date: {value}")


def find_date(text: str, labels: Sequence[str]) -> Optional[date]:
    label_pattern = "|".join(re.escape(label) for label in labels)
    match = re.search(
        rf"(?:{label_pattern})\s*[:\-]?\s*(\d{{1,2}}[ /-][A-Za-z]{{3}}[ /-]\d{{4}}|\d{{1,2}}[/-]\d{{1,2}}[/-]\d{{4}}|\d{{4}}-\d{{2}}-\d{{2}})",
        text,
        flags=re.I,
    )
    if not match:
        return None
    try:
        return parse_date(match.group(1))
    except ValueError:
        return None


def find_money(text: str, labels: Sequence[str]) -> Optional[int]:
    label_pattern = "|".join(re.escape(label) for label in labels)
    match = re.search(
        rf"(?:{label_pattern})\s*[:\-]?\s*(?:INR|Rs\.?|₹)?\s*([0-9][0-9,]*\.\d{{2}})",
        text,
        flags=re.I,
    )
    return money_to_minor_units(match.group(1)) if match else None


def normalize_direction(value: str) -> str:
    normalized = value.strip().lower()
    return "credit" if normalized in {"cr", "credit", "c", "refund"} else "debit"


class GenericStatementParser(StatementParser):
    """Parser for a documented interchange format and simple pipe-delimited rows.

    Real banks should receive their own adapter. This generic parser is intentionally
    conservative: rows it cannot understand are not guessed into existence.
    """

    name = "generic"
    version = "1"

    @classmethod
    def can_parse(cls, text: str) -> bool:
        first_line = next((line for line in text.splitlines() if line.strip()), "")
        csv_headers = {part.strip().lower() for part in first_line.split(",")}
        looks_like_csv = {"date", "description", "amount"}.issubset(csv_headers)
        looks_like_interchange = (
            re.search(r"^Issuer\s*:", text, flags=re.I | re.M) is not None
            and any(cls.PIPE_ROW.match(line) for line in text.splitlines())
        )
        return looks_like_csv or looks_like_interchange

    PIPE_ROW = re.compile(
        r"^\s*(?P<date>\d{1,2}[ /-][A-Za-z]{3}[ /-]\d{4}|\d{1,2}[/-]\d{1,2}[/-]\d{4}|\d{4}-\d{2}-\d{2})\s*\|\s*"
        r"(?P<description>.+?)\s*\|\s*(?:INR|Rs\.?|₹)?\s*(?P<amount>[0-9][0-9,]*\.\d{2})\s*\|\s*"
        r"(?P<direction>DR|CR|DEBIT|CREDIT)\s*$",
        flags=re.I,
    )

    def parse(self, text: str, source_name: str, account_alias: str) -> Statement:
        transactions = self._parse_csv(text) if self._looks_like_csv(text) else self._parse_rows(text)
        period = re.search(
            r"Statement\s+Period\s*[:\-]?\s*(.+?)\s+(?:to|\-|–)\s+(.+?)\s*$",
            text,
            flags=re.I | re.M,
        )
        period_start = None
        period_end = None
        if period:
            try:
                period_start = parse_date(period.group(1))
                period_end = parse_date(period.group(2))
            except ValueError:
                pass

        issuer_match = re.search(r"^Issuer\s*:\s*(.+)$", text, flags=re.I | re.M)
        currency_match = re.search(r"^Currency\s*:\s*([A-Z]{3})\s*$", text, flags=re.I | re.M)
        currency = currency_match.group(1).upper() if currency_match else "INR"
        for transaction in transactions:
            transaction.currency = currency

        return Statement(
            issuer=issuer_match.group(1).strip() if issuer_match else "Unknown issuer",
            account_alias=account_alias,
            period_start=period_start,
            period_end=period_end,
            due_date=find_date(text, ("Payment Due Date", "Due Date")),
            total_due_minor=find_money(text, ("Total Amount Due", "Total Due")),
            minimum_due_minor=find_money(text, ("Minimum Amount Due", "Minimum Due")),
            transactions=transactions,
            currency=currency,
            parser_name=self.name,
            parser_version=self.version,
            source_name=source_name,
        )

    @staticmethod
    def _looks_like_csv(text: str) -> bool:
        first_line = next((line for line in text.splitlines() if line.strip()), "")
        headers = {part.strip().lower() for part in first_line.split(",")}
        return {"date", "description", "amount"}.issubset(headers)

    def _parse_csv(self, text: str) -> List[Transaction]:
        rows = csv.DictReader(io.StringIO(text))
        transactions: List[Transaction] = []
        for index, raw_row in enumerate(rows, start=2):
            row = {str(key).strip().lower(): (value or "").strip() for key, value in raw_row.items()}
            if not row.get("date") or not row.get("amount"):
                continue
            transactions.append(
                Transaction(
                    posted_date=parse_date(row["date"]),
                    raw_description=row["description"],
                    amount_minor=money_to_minor_units(row["amount"]),
                    direction=normalize_direction(row.get("direction", "debit")),
                    bank_reference=row.get("reference") or None,
                    source_row=index,
                )
            )
        return transactions

    def _parse_rows(self, text: str) -> List[Transaction]:
        transactions: List[Transaction] = []
        current_page: Optional[int] = None
        for row_number, line in enumerate(text.splitlines(), start=1):
            page_match = re.fullmatch(r"\[\[PAGE (\d+)\]\]", line.strip())
            if page_match:
                current_page = int(page_match.group(1))
                continue
            match = self.PIPE_ROW.match(line)
            if not match:
                continue
            transactions.append(
                Transaction(
                    posted_date=parse_date(match.group("date")),
                    raw_description=match.group("description").strip(),
                    amount_minor=money_to_minor_units(match.group("amount")),
                    direction=normalize_direction(match.group("direction")),
                    source_page=current_page,
                    source_row=row_number,
                )
            )
        return transactions
