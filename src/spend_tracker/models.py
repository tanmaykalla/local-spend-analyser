from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Dict, List, Optional


def money_to_minor_units(value: str) -> int:
    """Convert a decimal money string to paise/cents without float rounding."""
    cleaned = value.replace(",", "").replace("₹", "").strip()
    amount = Decimal(cleaned).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return int(amount * 100)


@dataclass
class Transaction:
    posted_date: date
    raw_description: str
    amount_minor: int
    direction: str
    currency: str = "INR"
    original_currency: Optional[str] = None
    original_amount_minor: Optional[int] = None
    reward_points: Optional[int] = None
    transaction_date: Optional[date] = None
    normalized_merchant: Optional[str] = None
    bank_reference: Optional[str] = None
    category: str = "Uncategorized"
    category_source: str = "none"
    confidence: float = 1.0
    source_page: Optional[int] = None
    source_row: Optional[int] = None

    def __post_init__(self) -> None:
        if self.amount_minor < 0:
            raise ValueError("amount_minor must be non-negative; use direction")
        if self.original_amount_minor is not None and self.original_amount_minor < 0:
            raise ValueError("original_amount_minor must be non-negative")
        if self.direction not in {"debit", "credit"}:
            raise ValueError("direction must be 'debit' or 'credit'")
        if not 0 <= self.confidence <= 1:
            raise ValueError("confidence must be between 0 and 1")

    def to_dict(self) -> Dict[str, Any]:
        result = asdict(self)
        result["posted_date"] = self.posted_date.isoformat()
        result["transaction_date"] = (
            self.transaction_date.isoformat() if self.transaction_date else None
        )
        return result

    @classmethod
    def from_dict(cls, value: Dict[str, Any]) -> "Transaction":
        value = dict(value)
        value["posted_date"] = date.fromisoformat(value["posted_date"])
        if value.get("transaction_date"):
            value["transaction_date"] = date.fromisoformat(value["transaction_date"])
        return cls(**value)


@dataclass
class UpiTransaction:
    bank: str
    profile_id: str
    occurred_at: datetime
    amount_minor: int
    payee: str
    description: str
    reference: Optional[str] = None
    category: str = "Uncategorized"
    category_source: str = "none"
    confidence: float = 0.0
    currency: str = "INR"

    def __post_init__(self) -> None:
        if self.amount_minor <= 0:
            raise ValueError("UPI spend amount must be positive")
        if not self.payee.strip():
            raise ValueError("UPI payee must not be empty")
        if not 0 <= self.confidence <= 1:
            raise ValueError("confidence must be between 0 and 1")

    def to_dict(self) -> Dict[str, Any]:
        result = asdict(self)
        result["occurred_at"] = self.occurred_at.isoformat()
        return result

    @classmethod
    def from_dict(cls, value: Dict[str, Any]) -> "UpiTransaction":
        value = dict(value)
        value["occurred_at"] = datetime.fromisoformat(value["occurred_at"])
        return cls(**value)


@dataclass
class Statement:
    issuer: str
    account_alias: str
    period_start: Optional[date]
    period_end: Optional[date]
    due_date: Optional[date]
    total_due_minor: Optional[int]
    minimum_due_minor: Optional[int]
    previous_balance_minor: Optional[int] = None
    payments_minor: Optional[int] = None
    credits_minor: Optional[int] = None
    purchases_minor: Optional[int] = None
    cash_advances_minor: Optional[int] = None
    other_charges_minor: Optional[int] = None
    reward_points_earned: Optional[int] = None
    reward_points_redeemed: Optional[int] = None
    reward_points_closing: Optional[int] = None
    cashback_earned_minor: Optional[int] = None
    transactions: List[Transaction] = field(default_factory=list)
    currency: str = "INR"
    parser_name: str = "generic"
    parser_version: str = "1"
    source_name: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "issuer": self.issuer,
            "account_alias": self.account_alias,
            "period_start": self.period_start.isoformat() if self.period_start else None,
            "period_end": self.period_end.isoformat() if self.period_end else None,
            "due_date": self.due_date.isoformat() if self.due_date else None,
            "total_due_minor": self.total_due_minor,
            "minimum_due_minor": self.minimum_due_minor,
            "previous_balance_minor": self.previous_balance_minor,
            "payments_minor": self.payments_minor,
            "credits_minor": self.credits_minor,
            "purchases_minor": self.purchases_minor,
            "cash_advances_minor": self.cash_advances_minor,
            "other_charges_minor": self.other_charges_minor,
            "reward_points_earned": self.reward_points_earned,
            "reward_points_redeemed": self.reward_points_redeemed,
            "reward_points_closing": self.reward_points_closing,
            "cashback_earned_minor": self.cashback_earned_minor,
            "transactions": [item.to_dict() for item in self.transactions],
            "currency": self.currency,
            "parser_name": self.parser_name,
            "parser_version": self.parser_version,
            "source_name": self.source_name,
        }

    @classmethod
    def from_dict(cls, value: Dict[str, Any]) -> "Statement":
        return cls(
            issuer=value["issuer"],
            account_alias=value["account_alias"],
            period_start=date.fromisoformat(value["period_start"])
            if value.get("period_start")
            else None,
            period_end=date.fromisoformat(value["period_end"])
            if value.get("period_end")
            else None,
            due_date=date.fromisoformat(value["due_date"])
            if value.get("due_date")
            else None,
            total_due_minor=value.get("total_due_minor"),
            minimum_due_minor=value.get("minimum_due_minor"),
            previous_balance_minor=value.get("previous_balance_minor"),
            payments_minor=value.get("payments_minor"),
            credits_minor=value.get("credits_minor"),
            purchases_minor=value.get("purchases_minor"),
            cash_advances_minor=value.get("cash_advances_minor"),
            other_charges_minor=value.get("other_charges_minor"),
            reward_points_earned=value.get("reward_points_earned"),
            reward_points_redeemed=value.get("reward_points_redeemed"),
            reward_points_closing=value.get("reward_points_closing"),
            cashback_earned_minor=value.get("cashback_earned_minor"),
            transactions=[Transaction.from_dict(item) for item in value["transactions"]],
            currency=value.get("currency", "INR"),
            parser_name=value.get("parser_name", "generic"),
            parser_version=value.get("parser_version", "1"),
            source_name=value.get("source_name", ""),
        )


@dataclass
class ValidationIssue:
    code: str
    message: str
    severity: str
    transaction_index: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
