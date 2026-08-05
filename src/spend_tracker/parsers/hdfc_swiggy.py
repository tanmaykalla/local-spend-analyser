from __future__ import annotations

import re
from typing import List

from ..models import Statement, Transaction
from .bank_common import CURRENCY_GLYPH, MONEY, minor, page_for_offset, parse_bank_date
from .base import StatementParser


class HdfcSwiggyParser(StatementParser):
    name = "hdfc-swiggy"
    version = "1"

    ROW = re.compile(
        rf"^(?P<date>\d{{2}}/\d{{2}}/\d{{4}})\|\s*(?P<time>\d{{2}}:\d{{2}})\s+"
        rf"(?P<description>.+?)\s+(?P<credit>\+\s+)?{CURRENCY_GLYPH}\s*"
        rf"(?P<amount>{MONEY})(?:\s+[l•])?\s*$",
        flags=re.I | re.M,
    )

    @classmethod
    def can_parse(cls, text: str) -> bool:
        upper = text.upper()
        return "SWIGGY HDFC BANK CREDIT CARD STATEMENT" in upper and "DOMESTIC TRANSACTIONS" in upper

    @staticmethod
    def _label_money(text: str, label: str):
        match = re.search(
            rf"{label}\s*\n\s*{CURRENCY_GLYPH}\s*(?P<amount>{MONEY})",
            text,
            flags=re.I,
        )
        return minor(match.group("amount")) if match else None

    def parse(self, text: str, source_name: str, account_alias: str) -> Statement:
        billing = re.search(
            r"Billing Period\s*\n?.*?(\d{1,2} [A-Za-z]{3},? \d{4})\s*-\s*"
            r"(\d{1,2} [A-Za-z]{3},? \d{4})",
            text,
            flags=re.I | re.S,
        )
        period_start = parse_bank_date(billing.group(1)) if billing else None
        period_end = parse_bank_date(billing.group(2)) if billing else None
        due = re.search(r"DUE DATE\s*\n\s*(\d{1,2} [A-Za-z]{3},? \d{4})", text, flags=re.I)

        transactions: List[Transaction] = []
        for row_number, match in enumerate(self.ROW.finditer(text), start=1):
            description = " ".join(match.group("description").split())
            transactions.append(
                Transaction(
                    posted_date=parse_bank_date(match.group("date")),
                    raw_description=description,
                    amount_minor=minor(match.group("amount")),
                    direction="credit" if match.group("credit") else "debit",
                    source_page=page_for_offset(text, match.start()),
                    source_row=row_number,
                )
            )

        cashback = re.search(
            rf"Cash Back Summary.*?\bTotal\s+{CURRENCY_GLYPH}\s*(?P<amount>{MONEY})",
            text,
            flags=re.I | re.S,
        )

        return Statement(
            issuer="HDFC Bank",
            account_alias=account_alias,
            period_start=period_start,
            period_end=period_end,
            due_date=parse_bank_date(due.group(1)) if due else None,
            total_due_minor=self._label_money(text, "TOTAL AMOUNT DUE"),
            minimum_due_minor=self._label_money(text, "MINIMUM DUE"),
            cashback_earned_minor=minor(cashback.group("amount")) if cashback else None,
            transactions=transactions,
            parser_name=self.name,
            parser_version=self.version,
            source_name=source_name,
        )
