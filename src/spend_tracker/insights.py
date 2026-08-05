from __future__ import annotations

import json
import re
import socket
import urllib.request
from urllib.error import HTTPError, URLError
from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Dict, Iterable, List, Optional

from .categorizer import normalize_merchant
from .models import Statement, Transaction, UpiTransaction


FOREX_FEE_MARKERS = (
    "FOREIGN CURRENCY TRANSACTION FEE",
    "FOREX MARKUP",
    "FOREIGN CURRENCY MARKUP",
    "CROSS CURRENCY MARKUP",
    "DCC MARKUP",
)


class InsightError(RuntimeError):
    pass


INSIGHT_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "evidence": {"type": "string"},
                    "significance": {"type": "string"},
                },
                "required": ["title", "evidence", "significance"],
            },
        },
        "actions": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "action": {"type": "string"},
                    "evidence": {"type": "string"},
                    "caveat": {"type": "string"},
                },
                "required": ["action", "evidence", "caveat"],
            },
        },
        "caveats": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["summary", "findings", "actions", "caveats"],
}


def parse_insight_json(value: str, done_reason: str = "") -> Dict[str, Any]:
    cleaned = value.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError as exc:
        first = cleaned.find("{")
        last = cleaned.rfind("}")
        if first >= 0 and last > first:
            try:
                return json.loads(cleaned[first : last + 1])
            except json.JSONDecodeError:
                pass
        if done_reason == "length":
            raise InsightError(
                "Local Ollama JSON was truncated at the configured token limit; increase --ollama-max-tokens"
            ) from exc
        raise InsightError("Local Ollama returned invalid JSON") from exc


def normalize_insight_result(result: Any) -> Dict[str, Any]:
    if not isinstance(result, dict):
        raise InsightError("Local Ollama returned a non-object insight response")
    summary = result.get("summary", "")
    if isinstance(summary, list):
        summary = " ".join(str(item) for item in summary if item)
    elif not isinstance(summary, str):
        summary = str(summary) if summary is not None else ""

    normalized: Dict[str, Any] = {"summary": summary}
    for key in ("findings", "actions", "caveats"):
        value = result.get(key, [])
        if value is None:
            value = []
        elif isinstance(value, dict):
            value = [value]
        elif not isinstance(value, list):
            value = [str(value)]
        normalized[key] = value
    return normalized


def _month_floor(day: date, months_back: int) -> date:
    index = day.year * 12 + day.month - 1 - months_back
    return date(index // 12, index % 12 + 1, 1)


def _money(amount_minor: int) -> float:
    return round(amount_minor / 100, 2)


def _is_forex_fee(transaction: Transaction) -> bool:
    description = normalize_merchant(transaction.raw_description)
    return any(marker in description for marker in FOREX_FEE_MARKERS)


def _deduplicated_transactions(statements: Iterable[Statement]) -> List[tuple[str, Transaction]]:
    seen = set()
    results: List[tuple[str, Transaction]] = []
    for statement in statements:
        for transaction in statement.transactions:
            key = (
                statement.account_alias,
                transaction.posted_date.isoformat(),
                normalize_merchant(transaction.raw_description),
                transaction.amount_minor,
                transaction.currency,
                transaction.original_amount_minor,
                transaction.original_currency,
                transaction.direction,
            )
            if key in seen:
                continue
            seen.add(key)
            results.append((statement.account_alias, transaction))
    return results


def build_spend_snapshot(
    statements: Iterable[Statement],
    months: int = 6,
    as_of: Optional[date] = None,
    card_policy: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    if months < 1 or months > 36:
        raise ValueError("months must be between 1 and 36")
    statement_list = list(statements)
    end = as_of or date.today()
    start = _month_floor(end, months - 1)
    window_transactions = [
        item
        for item in _deduplicated_transactions(statement_list)
        if start <= item[1].posted_date <= end
    ]
    transactions = [item for item in window_transactions if item[1].direction == "debit"]

    by_month: Dict[str, int] = defaultdict(int)
    by_card: Dict[str, int] = defaultdict(int)
    by_category: Dict[str, int] = defaultdict(int)
    by_merchant: Dict[str, int] = defaultdict(int)
    forex_fees: Dict[str, int] = defaultdict(int)
    foreign_spend: Dict[str, int] = defaultdict(int)
    points_by_card: Dict[str, int] = defaultdict(int)
    cashback_by_card: Dict[str, int] = defaultdict(int)
    for account, transaction in window_transactions:
        if transaction.reward_points is not None:
            points_by_card[account] += transaction.reward_points
        if (
            transaction.direction == "credit"
            and "CASHBACK" in normalize_merchant(transaction.raw_description)
        ):
            cashback_by_card[account] += transaction.amount_minor
    for account, transaction in transactions:
        month = transaction.posted_date.strftime("%Y-%m")
        merchant = normalize_merchant(transaction.raw_description) or "UNKNOWN"
        by_month[month] += transaction.amount_minor
        by_card[account] += transaction.amount_minor
        by_category[transaction.category] += transaction.amount_minor
        by_merchant[merchant] += transaction.amount_minor
        if _is_forex_fee(transaction):
            forex_fees[account] += transaction.amount_minor
        elif transaction.original_currency and transaction.original_currency.upper() != "INR":
            foreign_spend[account] += transaction.amount_minor

    for statement in statement_list:
        if not statement.period_end or not start <= statement.period_end <= end:
            continue
        if statement.reward_points_earned is not None and statement.account_alias not in points_by_card:
            points_by_card[statement.account_alias] += statement.reward_points_earned
        if statement.cashback_earned_minor is not None and statement.account_alias not in cashback_by_card:
            cashback_by_card[statement.account_alias] += statement.cashback_earned_minor

    month_rows: List[Dict[str, Any]] = []
    previous: Optional[int] = None
    for month, amount in sorted(by_month.items()):
        change = None
        if previous:
            change = round((amount - previous) / previous * 100, 1)
        month_rows.append(
            {"month": month, "spend": _money(amount), "change_from_previous_percent": change}
        )
        previous = amount

    policy_cards = (card_policy or {}).get("cards", {})
    forex_opportunities: List[Dict[str, Any]] = []
    for source_card, fee_minor in sorted(forex_fees.items(), key=lambda item: item[1], reverse=True):
        source = policy_cards.get(source_card, {})
        source_verified = source.get("verified") is True
        source_cost = (
            float(source.get("forex_markup_percent", 0))
            - float(source.get("foreign_reward_percent", 0))
            if source_verified
            else None
        )
        alternatives = []
        for candidate, policy in policy_cards.items():
            if candidate == source_card or policy.get("verified") is not True or source_cost is None:
                continue
            effective_cost = float(policy.get("forex_markup_percent", 0)) - float(
                policy.get("foreign_reward_percent", 0)
            )
            if effective_cost < source_cost:
                alternatives.append(
                    {
                        "card": candidate,
                        "effective_cost_percent": round(effective_cost, 2),
                        "policy_note": str(policy.get("notes", ""))[:160],
                    }
                )
        forex_opportunities.append(
            {
                "source_card": source_card,
                "observed_fees": _money(fee_minor),
                "source_effective_cost_percent": round(source_cost, 2) if source_cost is not None else None,
                "better_configured_cards": sorted(
                    alternatives, key=lambda item: item["effective_cost_percent"]
                ),
            }
        )

    def ranked(values: Dict[str, int], limit: int = 10) -> List[Dict[str, Any]]:
        return [
            {"name": name, "spend": _money(amount)}
            for name, amount in sorted(values.items(), key=lambda item: item[1], reverse=True)[:limit]
        ]

    return {
        "window": {"from": start.isoformat(), "to": end.isoformat(), "months": months},
        "currency": "INR",
        "transaction_count": len(transactions),
        "total_spend": _money(sum(transaction.amount_minor for _, transaction in transactions)),
        "monthly": month_rows,
        "cards": ranked(by_card),
        "categories": ranked(by_category),
        "top_merchants": ranked(by_merchant),
        "rewards": {
            "known_points_earned": sum(points_by_card.values()),
            "points_by_card": [
                {"name": name, "points": points}
                for name, points in sorted(
                    points_by_card.items(), key=lambda item: item[1], reverse=True
                )
            ],
            "cashback_earned": _money(sum(cashback_by_card.values())),
            "cashback_by_card": ranked(cashback_by_card),
            "coverage_note": (
                "Points are included only where the issuer statement exposes parseable reward values."
            ),
        },
        "transactions": [
            {
                "date": transaction.posted_date.isoformat(),
                "card": account,
                "merchant": normalize_merchant(transaction.raw_description) or "UNKNOWN",
                "description": transaction.raw_description,
                "category": transaction.category,
                "amount": _money(transaction.amount_minor),
                "currency": transaction.currency,
                "reward_points": transaction.reward_points,
                "original_amount": _money(transaction.original_amount_minor)
                if transaction.original_amount_minor is not None
                else None,
                "original_currency": transaction.original_currency,
            }
            for account, transaction in sorted(
                transactions, key=lambda item: item[1].amount_minor, reverse=True
            )
        ],
        "forex": {
            "fee_total": _money(sum(forex_fees.values())),
            "fees_by_card": ranked(forex_fees),
            "foreign_spend_by_card": ranked(foreign_spend),
            "policy_opportunities": forex_opportunities,
        },
        "limitations": [
            "Only imported, parsed debit transactions are included.",
            "Card switching is suggested only from user-maintained policy values.",
            "Reward caps, exclusions, taxes, and conversion rates require manual verification.",
        ],
    }


def _activity_snapshot(
    rows: List[Dict[str, Any]], months: int, end: date, report_kind: str,
    start: Optional[date] = None, period: str = "custom"
) -> Dict[str, Any]:
    start = start or _month_floor(end, months - 1)
    selected = [dict(row) for row in rows if start <= date.fromisoformat(row["date"]) <= end]
    by_month: Dict[str, int] = defaultdict(int)
    by_account: Dict[str, int] = defaultdict(int)
    by_source: Dict[str, int] = defaultdict(int)
    by_category: Dict[str, int] = defaultdict(int)
    by_merchant: Dict[str, int] = defaultdict(int)
    for row in selected:
        amount = int(row.pop("_amount_minor"))
        row["amount"] = _money(amount)
        by_month[row["date"][:7]] += amount
        by_account[row["account"]] += amount
        by_source[row["source"]] += amount
        by_category[row["category"]] += amount
        by_merchant[row["merchant"]] += amount

    def ranked(values: Dict[str, int], limit: int = 12) -> List[Dict[str, Any]]:
        return [
            {"name": name, "spend": _money(amount)}
            for name, amount in sorted(values.items(), key=lambda item: item[1], reverse=True)[:limit]
        ]

    monthly = []
    previous: Optional[int] = None
    for month, amount in sorted(by_month.items()):
        change = round((amount - previous) / previous * 100, 1) if previous else None
        monthly.append(
            {"month": month, "spend": _money(amount), "change_from_previous_percent": change}
        )
        previous = amount
    return {
        "report_kind": report_kind,
        "window": {
            "from": start.isoformat(), "to": end.isoformat(), "months": months,
            "period": period,
        },
        "currency": "INR",
        "transaction_count": len(selected),
        "total_spend": _money(sum(by_month.values())),
        "monthly": monthly,
        "accounts": ranked(by_account),
        "sources": ranked(by_source),
        "categories": ranked(by_category),
        "top_merchants": ranked(by_merchant),
        "transactions": sorted(selected, key=lambda row: row["amount"], reverse=True),
        "limitations": [
            "Only locally imported, successfully parsed debit transactions are included.",
            "UPI alerts without an exact debit phrase are rejected rather than guessed.",
        ],
    }


def _period_start(end: date, period: Optional[str], months: int) -> date:
    if period == "week":
        return end - timedelta(days=6)
    if period == "month":
        return end.replace(day=1)
    if period == "ytd":
        return end.replace(month=1, day=1)
    return _month_floor(end, months - 1)


def build_upi_snapshot(
    transactions: Iterable[UpiTransaction],
    months: int = 6,
    as_of: Optional[date] = None,
    period: Optional[str] = None,
) -> Dict[str, Any]:
    if months < 1 or months > 36:
        raise ValueError("months must be between 1 and 36")
    rows = [
        {
            "date": tx.occurred_at.date().isoformat(),
            "account": tx.bank,
            "source": "UPI",
            "merchant": tx.payee,
            "description": tx.description,
            "category": tx.category,
            "currency": tx.currency,
            "_amount_minor": tx.amount_minor,
        }
        for tx in transactions
    ]
    end = as_of or date.today()
    return _activity_snapshot(
        rows, months, end, "upi", _period_start(end, period, months), period or "custom"
    )


def build_cc_activity_snapshot(
    statements: Iterable[Statement], months: int = 6, as_of: Optional[date] = None,
    period: Optional[str] = None,
) -> Dict[str, Any]:
    if months < 1 or months > 36:
        raise ValueError("months must be between 1 and 36")
    rows: List[Dict[str, Any]] = []
    for account, tx in _deduplicated_transactions(statements):
        if tx.direction != "debit":
            continue
        rows.append({
            "date": tx.posted_date.isoformat(), "account": account,
            "source": "Credit card",
            "merchant": normalize_merchant(tx.raw_description) or "UNKNOWN",
            "description": tx.raw_description, "category": tx.category,
            "currency": tx.currency, "_amount_minor": tx.amount_minor,
        })
    end = as_of or date.today()
    return _activity_snapshot(
        rows, months, end, "cc", _period_start(end, period, months), period or "custom"
    )


def build_combined_snapshot(
    statements: Iterable[Statement],
    upi_transactions: Iterable[UpiTransaction],
    months: int = 6,
    as_of: Optional[date] = None,
    period: Optional[str] = None,
) -> Dict[str, Any]:
    if months < 1 or months > 36:
        raise ValueError("months must be between 1 and 36")
    rows: List[Dict[str, Any]] = []
    for account, tx in _deduplicated_transactions(statements):
        if tx.direction != "debit":
            continue
        rows.append(
            {
                "date": tx.posted_date.isoformat(),
                "account": account,
                "source": "Credit card",
                "merchant": normalize_merchant(tx.raw_description) or "UNKNOWN",
                "description": tx.raw_description,
                "category": tx.category,
                "currency": tx.currency,
                "_amount_minor": tx.amount_minor,
            }
        )
    for tx in upi_transactions:
        rows.append(
            {
                "date": tx.occurred_at.date().isoformat(),
                "account": tx.bank,
                "source": "UPI",
                "merchant": tx.payee,
                "description": tx.description,
                "category": tx.category,
                "currency": tx.currency,
                "_amount_minor": tx.amount_minor,
            }
        )
    end = as_of or date.today()
    return _activity_snapshot(
        rows, months, end, "combined", _period_start(end, period, months), period or "custom"
    )


def ollama_spend_insights(
    snapshot: Dict[str, Any],
    model: str,
    timeout_seconds: int = 600,
    max_output_tokens: int = 768,
) -> Dict[str, Any]:
    model_snapshot = dict(snapshot)
    # Drilldown rows stay in the local report and are intentionally excluded from
    # the model prompt; the LLM receives only deterministic aggregates.
    model_snapshot.pop("transactions", None)
    prompt = (
        "You are a cautious personal spend analyst. Use only the supplied aggregate JSON. "
        "Do not invent card benefits, reward rates, causes, or missing transactions. "
        "A card-switch suggestion is allowed only when forex.policy_opportunities contains "
        "a better_configured_cards entry. Return JSON with: summary (string), findings "
        "(array of objects with title, evidence, significance), actions (array of objects "
        "with action, evidence, caveat), and caveats (array of strings). Return at most five "
        "findings and five actions. Keep amounts in INR.\n"
        "DATA:\n" + json.dumps(model_snapshot, separators=(",", ":"), ensure_ascii=True)
    )
    body = json.dumps(
        {
            "model": model,
            "prompt": prompt,
            "stream": False,
            "format": INSIGHT_SCHEMA,
            "think": False,
            "options": {"num_predict": max_output_tokens, "temperature": 0},
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            outer = json.loads(response.read().decode("utf-8"))
        result = parse_insight_json(
            outer["response"], done_reason=str(outer.get("done_reason", ""))
        )
    except HTTPError as exc:
        raise InsightError(f"Local Ollama returned HTTP {exc.code}") from exc
    except (TimeoutError, socket.timeout) as exc:
        raise InsightError(f"Local Ollama timed out after {timeout_seconds} seconds") from exc
    except URLError as exc:
        raise InsightError("Could not connect to local Ollama at 127.0.0.1:11434") from exc
    except KeyError as exc:
        raise InsightError("Local Ollama returned invalid JSON") from exc
    return normalize_insight_result(result)


def load_card_policy(path: Optional[str]) -> Dict[str, Any]:
    if not path:
        return {"cards": {}}
    with open(path, "r", encoding="utf-8") as stream:
        value = json.load(stream)
    if not isinstance(value, dict) or not isinstance(value.get("cards", {}), dict):
        raise ValueError("Card policy must be a JSON object containing a cards object")
    return value
