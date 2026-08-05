from datetime import date

from spend_tracker.insights import (
    InsightError,
    build_spend_snapshot,
    normalize_insight_result,
    parse_insight_json,
)
from spend_tracker.models import Statement, Transaction


def statement(account, transactions):
    return Statement(
        issuer="Example",
        account_alias=account,
        period_start=date(2026, 6, 1),
        period_end=date(2026, 7, 31),
        due_date=None,
        total_due_minor=None,
        minimum_due_minor=None,
        transactions=transactions,
    )


def debit(day, description, amount, category="Uncategorized", original_currency=None):
    return Transaction(
        posted_date=day,
        raw_description=description,
        amount_minor=amount,
        direction="debit",
        category=category,
        original_currency=original_currency,
        original_amount_minor=12000 if original_currency else None,
        reward_points=25 if original_currency else None,
    )


def test_snapshot_combines_cards_months_dedupes_and_grounds_forex_switches():
    repeated = debit(date(2026, 7, 2), "CAFE EXAMPLE", 10000, "Food Delivery")
    statements = [
        statement(
            "axis-atlas",
            [
                debit(date(2026, 6, 2), "HOTEL EXAMPLE", 20000, "Travel"),
                repeated,
                debit(date(2026, 7, 3), "FOREX MARKUP", 3500, "Fees & Taxes"),
            ],
        ),
        statement("axis-atlas", [repeated]),
        statement(
            "hdfc-swiggy",
            [debit(date(2026, 7, 4), "OVERSEAS SHOP", 12000, "Shopping", "USD")],
        ),
    ]
    policy = {
        "cards": {
            "axis-atlas": {
                "verified": True,
                "forex_markup_percent": 3.5,
                "foreign_reward_percent": 1.0,
            },
            "hdfc-swiggy": {
                "verified": True,
                "forex_markup_percent": 2.0,
                "foreign_reward_percent": 1.0,
            },
        }
    }

    snapshot = build_spend_snapshot(
        statements, months=2, as_of=date(2026, 7, 31), card_policy=policy
    )

    assert snapshot["transaction_count"] == 4
    assert snapshot["total_spend"] == 455.0
    assert snapshot["forex"]["fee_total"] == 35.0
    assert snapshot["rewards"]["known_points_earned"] == 25
    assert snapshot["transactions"][0]["amount"] == 200.0
    assert snapshot["transactions"][0]["card"] == "axis-atlas"
    assert snapshot["forex"]["foreign_spend_by_card"] == [
        {"name": "hdfc-swiggy", "spend": 120.0}
    ]
    opportunity = snapshot["forex"]["policy_opportunities"][0]
    assert opportunity["source_card"] == "axis-atlas"
    assert opportunity["better_configured_cards"][0]["card"] == "hdfc-swiggy"


def test_unverified_policy_never_produces_card_switch_recommendation():
    statements = [
        statement(
            "axis-atlas",
            [debit(date(2026, 7, 3), "FOREIGN CURRENCY TRANSACTION FEE", 500)],
        )
    ]
    snapshot = build_spend_snapshot(
        statements,
        months=1,
        as_of=date(2026, 7, 31),
        card_policy={
            "cards": {
                "axis-atlas": {"verified": False},
                "unknown-card": {
                    "verified": False,
                    "forex_markup_percent": 0,
                    "foreign_reward_percent": 10,
                },
            }
        },
    )
    assert snapshot["forex"]["policy_opportunities"][0]["better_configured_cards"] == []


def test_gemma_style_summary_list_is_normalized():
    result = normalize_insight_result(
        {"summary": ["One", "two"], "findings": {}, "actions": None, "caveats": "Check terms"}
    )
    assert result == {
        "summary": "One two",
        "findings": [{}],
        "actions": [],
        "caveats": ["Check terms"],
    }


def test_markdown_wrapped_json_is_extracted():
    assert parse_insight_json('```json\n{"summary":"ok"}\n```') == {"summary": "ok"}


def test_truncated_json_reports_token_limit():
    import pytest

    with pytest.raises(InsightError, match="token limit"):
        parse_insight_json('{"summary":"unfinished', done_reason="length")
