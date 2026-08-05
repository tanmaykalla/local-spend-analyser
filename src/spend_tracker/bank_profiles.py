from __future__ import annotations

import re
from dataclasses import dataclass
from email.utils import parseaddr
from typing import Optional, Tuple


@dataclass(frozen=True)
class BankProfile:
    profile_id: str
    bank: str
    variant: str
    sender: str
    subject_pattern: str
    filename_pattern: str
    gmail_subject_terms: str

    def matches(self, sender_header: str, subject: str, filename: str) -> bool:
        sender_address = parseaddr(sender_header)[1].strip().lower()
        return (
            sender_address == self.sender.lower()
            and re.fullmatch(self.subject_pattern, subject.strip(), flags=re.I) is not None
            and re.fullmatch(self.filename_pattern, filename.strip(), flags=re.I) is not None
        )

    @property
    def gmail_query(self) -> str:
        return (
            f"from:{self.sender} has:attachment filename:pdf "
            f'subject:"{self.gmail_subject_terms}"'
        )


BANK_PROFILES: Tuple[BankProfile, ...] = (
    BankProfile(
        profile_id="sbi-prime",
        bank="SBI Card",
        variant="Prime",
        sender="PRIME.card@sbicard.com",
        subject_pattern=(
            r"Your SBI Card PRIME Monthly Statement\s*(?::|-)\s*"
            r"[A-Za-z]{3,9}(?:-|\s)\d{4}"
        ),
        filename_pattern=r"\d{16}_\d{8}\.pdf",
        gmail_subject_terms="SBI Card PRIME Monthly Statement",
    ),
    BankProfile(
        profile_id="hdfc-swiggy",
        bank="HDFC Bank",
        variant="Swiggy",
        sender="Emailstatements.cards@hdfcbank.bank.in",
        subject_pattern=r"Your HDFC Bank - Swiggy HDFC Bank Credit Card Statement - [A-Za-z]{3,9}-\d{4}",
        filename_pattern=r"\d{4}X+\d{2}_\d{2}-\d{2}-\d{4}_\d+\.pdf",
        gmail_subject_terms="Swiggy HDFC Bank Credit Card Statement",
    ),
    BankProfile(
        profile_id="axis-atlas",
        bank="Axis Bank",
        variant="Atlas",
        sender="cc.statements@axis.bank.in",
        subject_pattern=r"Your Axis Bank Atlas Credit Card ending XX\d{2} - [A-Za-z]{3,9} \d{4}",
        filename_pattern=r"Credit Card Statement\.pdf",
        gmail_subject_terms="Axis Bank Atlas Credit Card",
    ),
    BankProfile(
        profile_id="icici-amazon-pay",
        bank="ICICI Bank",
        variant="Amazon Pay",
        sender="credit_cards@icici.bank.in",
        subject_pattern=(
            r"Amazon Pay ICICI Bank Credit Card Statement for the period "
            r"[A-Za-z]{3,9} \d{1,2}, \d{4} to [A-Za-z]{3,9} \d{1,2}, \d{4}"
        ),
        filename_pattern=r"\d{4}X+\d{4}_\d+_Retail_Amazon_NORM\.pdf",
        gmail_subject_terms="Amazon Pay ICICI Bank Credit Card Statement",
    ),
    BankProfile(
        profile_id="icici-coral",
        bank="ICICI Bank",
        variant="Coral",
        sender="credit_cards@icici.bank.in",
        subject_pattern=(
            r"(?:Your )?ICICI Bank Credit Card Statement for the period.+"
        ),
        filename_pattern=r"\d{4}X+\d{4}_\d+_Retail_Coral_NORM\.pdf",
        gmail_subject_terms="ICICI Bank Credit Card Statement for the period",
    ),
)


def get_profile(profile_id: str) -> Optional[BankProfile]:
    return next((profile for profile in BANK_PROFILES if profile.profile_id == profile_id), None)
