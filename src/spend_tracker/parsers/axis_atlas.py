from __future__ import annotations

import re
from datetime import date, datetime
from typing import List, Optional, Tuple

from ..models import Statement, Transaction, money_to_minor_units
from .base import StatementParser


def axis_date(value: str) -> date:
    return datetime.strptime(value.strip(), "%d/%m/%Y").date()


def _summary_values(text: str) -> Optional[Tuple[int, int, int, int, int, int, int]]:
    pattern = re.compile(
        r"Previous Balance\s*-\s*Payments\s*-\s*Credits\s*\+\s*Purchase\s*\+\s*"
        r"Cash Advance\s*\+\s*Other Debit&Charges\s*=\s*Total Payment Due\s*"
        r"(?P<previous>[\d,]+\.\d{2})\s+Dr\s+"
        r"(?P<payments>[\d,]+\.\d{2})\s+"
        r"(?P<credits>[\d,]+\.\d{2})\s+"
        r"(?P<purchases>[\d,]+\.\d{2})\s+"
        r"(?P<cash>[\d,]+\.\d{2})\s+"
        r"(?P<charges>[\d,]+\.\d{2})\s+"
        r"(?P<total>[\d,]+\.\d{2})\s+Dr",
        flags=re.I | re.S,
    )
    match = pattern.search(text)
    if not match:
        return None
    return tuple(money_to_minor_units(match.group(name)) for name in (
        "previous", "payments", "credits", "purchases", "cash", "charges", "total"
    ))


class AxisAtlasParser(StatementParser):
    name = "axis_atlas"
    version = "1"

    TRANSACTION = re.compile(
        r"^(?P<date>\d{2}/\d{2}/\d{4})\s+"
        r"(?P<description>.+?)\s+"
        r"(?P<amount>[\d,]+\.\d{2})\s+(?P<direction>Cr|Dr)\s*$",
        flags=re.I | re.M,
    )

    @classmethod
    def can_parse(cls, text: str) -> bool:
        normalized = text.upper()
        return "AXIS BANK ATLAS CREDIT CARD" in normalized and "PAYMENT SUMMARY" in normalized

    def parse(self, text: str, source_name: str, account_alias: str) -> Statement:
        period_match = re.search(
            r"(\d{2}/\d{2}/\d{4})\s*-\s*(\d{2}/\d{2}/\d{4})\s+"
            r"(\d{2}/\d{2}/\d{4})",
            text,
        )
        payment_match = re.search(
            r"\d{2}/\d{2}/\d{4}\s*(?P<total>[\d,]+\.\d{2})\s+Dr\s+"
            r"(?P<minimum>[\d,]+\.\d{2})\s+Dr",
            text,
            flags=re.I,
        )

        transactions: List[Transaction] = []
        card_header = re.search(r"^\s*Card No:.*$", text, flags=re.I | re.M)
        end_marker = re.search(r"\*{4}\s*End of Statement\s*\*{4}", text, flags=re.I)
        transaction_text = text[
            card_header.end() if card_header else 0 : end_marker.start() if end_marker else len(text)
        ]
        for row_number, match in enumerate(self.TRANSACTION.finditer(transaction_text), start=1):
            description = " ".join(match.group("description").split())
            transactions.append(
                Transaction(
                    posted_date=axis_date(match.group("date")),
                    raw_description=description,
                    amount_minor=money_to_minor_units(match.group("amount")),
                    direction="credit" if match.group("direction").lower() == "cr" else "debit",
                    source_page=1,
                    source_row=row_number,
                )
            )

        summary = _summary_values(text)
        previous = payments = credits = purchases = cash = charges = summary_total = None
        if summary:
            previous, payments, credits, purchases, cash, charges, summary_total = summary

        return Statement(
            issuer="Axis Bank",
            account_alias=account_alias,
            period_start=axis_date(period_match.group(1)) if period_match else None,
            period_end=axis_date(period_match.group(2)) if period_match else None,
            due_date=axis_date(period_match.group(3)) if period_match else None,
            total_due_minor=money_to_minor_units(payment_match.group("total"))
            if payment_match
            else summary_total,
            minimum_due_minor=money_to_minor_units(payment_match.group("minimum"))
            if payment_match
            else None,
            previous_balance_minor=previous,
            payments_minor=payments,
            credits_minor=credits,
            purchases_minor=purchases,
            cash_advances_minor=cash,
            other_charges_minor=charges,
            transactions=transactions,
            currency="INR",
            parser_name=self.name,
            parser_version=self.version,
            source_name=source_name,
        )
