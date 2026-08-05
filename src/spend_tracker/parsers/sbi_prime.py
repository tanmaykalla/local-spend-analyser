from __future__ import annotations

import re
from typing import List

from ..models import Statement, Transaction
from .bank_common import MONEY, minor, page_for_offset, parse_bank_date
from .base import StatementParser


class SbiPrimeParser(StatementParser):
    name = "sbi-prime"
    version = "1"

    ROW = re.compile(
        rf"^(?P<date>\d{{1,2}} [A-Za-z]{{3}} \d{{2}})\s+"
        rf"(?P<description>.+?)\s+(?P<amount>{MONEY})\s+(?P<direction>[CDT])\s*$",
        flags=re.I | re.M,
    )

    @classmethod
    def can_parse(cls, text: str) -> bool:
        upper = text.upper()
        return "SBI CARD" in upper and "SHOP & SMILE SUMMARY" in upper and "ACCOUNT SUMMARY" in upper

    def parse(self, text: str, source_name: str, account_alias: str) -> Statement:
        period = re.search(
            r"Statement Period\s*:\s*(\d{1,2} [A-Za-z]{3} \d{2})\s+to\s+"
            r"(\d{1,2} [A-Za-z]{3} \d{2})",
            text,
            flags=re.I,
        )
        period_start = parse_bank_date(period.group(1)) if period else None
        period_end = parse_bank_date(period.group(2)) if period else None

        page_one = text.split("[[PAGE 2]]", 1)[0]
        full_dates = [
            parse_bank_date(match.group(0))
            for match in re.finditer(r"\b\d{1,2} [A-Za-z]{3} 20\d{2}\b", page_one)
        ]
        due_date = next(
            (item for item in full_dates if period_end and period_end < item), None
        )

        summary_start = page_one.find("STMT No.")
        summary_end = page_one.find("TRANSACTIONS FOR")
        summary_text = page_one[summary_start:summary_end] if summary_start >= 0 else ""
        amounts = [minor(match.group(0)) for match in re.finditer(MONEY, summary_text)]
        total_due = amounts[0] if len(amounts) >= 1 else None
        minimum_due = amounts[1] if len(amounts) >= 2 else None

        transaction_end = page_one.rfind("SHOP & SMILE SUMMARY")
        transaction_text = page_one[:transaction_end] if transaction_end >= 0 else page_one
        transactions: List[Transaction] = []
        for row_number, match in enumerate(self.ROW.finditer(transaction_text), start=1):
            direction_code = match.group("direction").upper()
            transactions.append(
                Transaction(
                    posted_date=parse_bank_date(match.group("date")),
                    raw_description=" ".join(match.group("description").split()),
                    amount_minor=minor(match.group("amount")),
                    direction="credit" if direction_code in {"C", "T"} else "debit",
                    source_page=page_for_offset(text, match.start()),
                    source_row=row_number,
                )
            )

        row_matches = list(self.ROW.finditer(transaction_text))
        reward_start = row_matches[-1].end() if row_matches else 0
        rewards_section = (
            page_one[reward_start:transaction_end] if transaction_end >= reward_start else ""
        )
        reward_values = [
            int(match.group(1).replace(",", ""))
            for match in re.finditer(r"^\s*([\d,]+)\s*$", rewards_section, flags=re.M)
        ]
        reward_earned = reward_values[1] if len(reward_values) >= 4 else None
        reward_redeemed = reward_values[2] if len(reward_values) >= 4 else None
        reward_closing = reward_values[3] if len(reward_values) >= 4 else None

        return Statement(
            issuer="SBI Card",
            account_alias=account_alias,
            period_start=period_start,
            period_end=period_end,
            due_date=due_date,
            total_due_minor=total_due,
            minimum_due_minor=minimum_due,
            reward_points_earned=reward_earned,
            reward_points_redeemed=reward_redeemed,
            reward_points_closing=reward_closing,
            transactions=transactions,
            parser_name=self.name,
            parser_version=self.version,
            source_name=source_name,
        )
