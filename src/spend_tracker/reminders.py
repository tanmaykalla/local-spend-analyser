from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass
from datetime import date
from typing import Iterable, List, Optional

from .models import Statement


@dataclass(frozen=True)
class DueReminder:
    account_alias: str
    due_date: date
    amount_minor: int
    days_remaining: int


def collect_due_reminders(
    statements: Iterable[Statement], within_days: int = 7, today: Optional[date] = None
) -> List[DueReminder]:
    if within_days < 0 or within_days > 60:
        raise ValueError("within_days must be between 0 and 60")
    current = today or date.today()
    by_key = {}
    for statement in statements:
        if not statement.due_date or not statement.total_due_minor or statement.total_due_minor <= 0:
            continue
        remaining = (statement.due_date - current).days
        if 0 <= remaining <= within_days:
            key = (statement.account_alias, statement.due_date)
            by_key[key] = DueReminder(
                statement.account_alias,
                statement.due_date,
                statement.total_due_minor,
                remaining,
            )
    return sorted(by_key.values(), key=lambda item: (item.due_date, item.account_alias))


def send_local_notifications(reminders: Iterable[DueReminder]) -> int:
    items = list(reminders)
    if not items:
        return 0
    if sys.platform != "darwin":
        raise RuntimeError("Local notification delivery is currently implemented for macOS")
    for reminder in items:
        when = "today" if reminder.days_remaining == 0 else f"in {reminder.days_remaining} days"
        # Notification text intentionally excludes bank/card alias, amount, and account data.
        script = (
            'display notification "Credit card payment due '
            + when
            + '" with title "Private Spend Auditor"'
        )
        subprocess.run(["osascript", "-e", script], check=True, capture_output=True, text=True)
    return len(items)
