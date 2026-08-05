from __future__ import annotations

from collections import Counter
from typing import List

from .models import Statement, ValidationIssue
from .storage import transaction_fingerprint


def validate_statement(statement: Statement) -> List[ValidationIssue]:
    issues: List[ValidationIssue] = []

    if not statement.transactions:
        issues.append(ValidationIssue("no_transactions", "No transaction rows were parsed", "error"))
    if not statement.period_start or not statement.period_end:
        issues.append(ValidationIssue("missing_period", "Statement period was not found", "warning"))
    elif statement.period_start > statement.period_end:
        issues.append(ValidationIssue("invalid_period", "Statement start is after its end", "error"))
    if not statement.due_date:
        issues.append(ValidationIssue("missing_due_date", "Payment due date was not found", "warning"))
    if statement.total_due_minor is None:
        issues.append(ValidationIssue("missing_total_due", "Total amount due was not found", "warning"))

    reconciliation_values = (
        statement.previous_balance_minor,
        statement.payments_minor,
        statement.credits_minor,
        statement.purchases_minor,
        statement.cash_advances_minor,
        statement.other_charges_minor,
        statement.total_due_minor,
    )
    if all(value is not None for value in reconciliation_values):
        previous, payments, credits, purchases, cash, charges, total = reconciliation_values
        calculated = previous - payments - credits + purchases + cash + charges
        if calculated != total:
            issues.append(
                ValidationIssue(
                    "reconciliation_failed",
                    f"Payment summary differs by {calculated - total} minor units",
                    "error",
                )
            )

    fingerprints = [transaction_fingerprint(statement, tx) for tx in statement.transactions]
    duplicate_counts = Counter(fingerprints)
    for fingerprint, count in duplicate_counts.items():
        if count > 1:
            issues.append(
                ValidationIssue(
                    "possible_duplicate",
                    f"{count} rows share fingerprint {fingerprint[:12]}; review rather than deleting",
                    "warning",
                )
            )

    for index, transaction in enumerate(statement.transactions):
        if transaction.amount_minor == 0:
            issues.append(
                ValidationIssue("zero_amount", "Transaction amount is zero", "warning", index)
            )
        if statement.period_start and transaction.posted_date < statement.period_start:
            issues.append(
                ValidationIssue(
                    "date_outside_period",
                    "Transaction date precedes the statement period",
                    "warning",
                    index,
                )
            )
        if statement.period_end and transaction.posted_date > statement.period_end:
            issues.append(
                ValidationIssue(
                    "date_outside_period",
                    "Transaction date follows the statement period",
                    "warning",
                    index,
                )
            )

    return issues
