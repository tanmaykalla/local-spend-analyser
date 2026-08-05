from datetime import date, datetime

import pytest

from spend_tracker.activity_report import render_activity_html
from spend_tracker.cli import _validate_hermes_insights
from spend_tracker.crypto import Cipher
from spend_tracker.insights import build_combined_snapshot, build_upi_snapshot
from spend_tracker.models import Statement, Transaction, UpiTransaction
from spend_tracker.storage import Repository
from spend_tracker.upi import UPI_EMAIL_PROFILES, parse_upi_spend


def profile(profile_id):
    return next(item for item in UPI_EMAIL_PROFILES if item.profile_id == profile_id)


def test_parse_hdfc_debit_and_reject_credit():
    tx = parse_upi_spend(
        profile("hdfc-upi"),
        "Rs.1,234.50 is debited from your account towards VPA shop@upi (Corner Shop) "
        "on 27-07-26. UPI transaction reference no.: 123456789012.",
    )
    assert tx.amount_minor == 123450
    assert tx.payee == "CORNER SHOP"
    assert tx.occurred_at.date() == date(2026, 7, 27)
    with pytest.raises(ValueError):
        parse_upi_spend(profile("hdfc-upi"), "Rs.500 is credited to your account")


def test_parse_canara_debit():
    tx = parse_upi_spend(
        profile("canara-upi"),
        "An amount of INR 1,000.00 has been DEBITED on 04/08/26 from your account "
        "XXXX to AKSHAYAKALPA with UPI Ref No.:123456789012. Total Available Balance INR 20.00.",
    )
    assert tx.amount_minor == 100000
    assert tx.payee == "AKSHAYAKALPA"
    assert tx.reference == "123456789012"


def test_upi_storage_encrypts_financial_payload(tmp_path):
    database = tmp_path / "tracker.db"
    repository = Repository(database, Cipher(b"u" * 32))
    tx = UpiTransaction(
        bank="HDFC Bank",
        profile_id="hdfc-upi",
        occurred_at=datetime(2026, 8, 4),
        amount_minor=99900,
        payee="PRIVATE MERCHANT",
        description="UPI payment to PRIVATE MERCHANT",
    )
    repository.save_upi_transaction("gmail-opaque-id", tx)
    repository.set_upi_sync_state("hdfc-upi", 12345)
    assert repository.list_upi_transactions()[0].payee == "PRIVATE MERCHANT"
    assert repository.has_upi_message("gmail-opaque-id")
    assert repository.get_upi_sync_state("hdfc-upi") == 12345
    repository.close()
    raw = database.read_bytes()
    assert b"PRIVATE MERCHANT" not in raw
    assert b"99900" not in raw


def test_upi_and_combined_snapshots_and_dashboard():
    upi = UpiTransaction(
        bank="Canara Bank",
        profile_id="canara-upi",
        occurred_at=datetime(2026, 8, 4),
        amount_minor=100000,
        payee="DAIRY",
        description="UPI payment to DAIRY",
    )
    statement = Statement(
        issuer="Axis",
        account_alias="axis-atlas",
        period_start=date(2026, 8, 1),
        period_end=date(2026, 8, 31),
        due_date=None,
        total_due_minor=None,
        minimum_due_minor=None,
        transactions=[
            Transaction(date(2026, 8, 3), "AIRLINE", 200000, "debit")
        ],
    )
    upi_metrics = build_upi_snapshot([upi], months=1, as_of=date(2026, 8, 5))
    combined = build_combined_snapshot(
        [statement], [upi], months=1, as_of=date(2026, 8, 5)
    )
    assert upi_metrics["total_spend"] == 1000.0
    assert combined["total_spend"] == 3000.0
    assert {row["source"] for row in combined["transactions"]} == {"Credit card", "UPI"}
    page = render_activity_html({"metrics": upi_metrics})
    assert "UPI spending" in page
    assert "data-type=\"account\"" in page
    assert "DAIRY" in page


def test_hermes_insight_schema_and_dashboard_section():
    analysis = {
        "summary": "UPI rose this week.",
        "findings": [{"title": "Higher UPI", "evidence": "Up 20%."}],
        "actions": [{"action": "Review payees", "reason": "Three dominate spend."}],
    }
    value = {
        "views": {
            kind: {period: analysis for period in ("week", "month", "ytd")}
            for kind in ("cc", "upi", "combined")
        }
    }
    _validate_hermes_insights(value)
    page = render_activity_html(
        {
            "metrics": {
                "report_kind": "upi",
                "window": {"period": "week", "from": "2026-07-30", "to": "2026-08-05"},
                "transactions": [],
            },
            "analysis": analysis,
        }
    )
    assert "Hermes insight" in page
    assert "UPI rose this week" in page
