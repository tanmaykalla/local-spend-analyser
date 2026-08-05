from datetime import date

from spend_tracker.models import Statement
from spend_tracker.reminders import collect_due_reminders


def make_statement(alias, due, total):
    return Statement(
        issuer="Synthetic Bank",
        account_alias=alias,
        period_start=date(2026, 7, 1),
        period_end=date(2026, 7, 31),
        due_date=due,
        total_due_minor=total,
        minimum_due_minor=100,
        transactions=[],
    )


def test_due_reminders_include_upcoming_positive_balances_only_and_dedupe():
    today = date(2026, 8, 5)
    upcoming = make_statement("axis-atlas", date(2026, 8, 10), 50_000)
    reminders = collect_due_reminders(
        [
            upcoming,
            upcoming,
            make_statement("paid-card", date(2026, 8, 9), 0),
            make_statement("later-card", date(2026, 8, 20), 10_000),
            make_statement("old-card", date(2026, 8, 1), 10_000),
        ],
        within_days=7,
        today=today,
    )
    assert len(reminders) == 1
    assert reminders[0].account_alias == "axis-atlas"
    assert reminders[0].days_remaining == 5
