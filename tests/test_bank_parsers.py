from pathlib import Path

import pytest

from spend_tracker.parsers import (
    HdfcSwiggyParser,
    IciciAmazonPayParser,
    IciciCoralParser,
    SbiPrimeParser,
    select_parser,
)
from spend_tracker.validation import validate_statement


FIXTURES = Path(__file__).parent / "fixtures"


@pytest.mark.parametrize(
    "filename,parser_type,count,total,due",
    [
        ("sbi_prime_synthetic.txt", SbiPrimeParser, 3, 1_200_000, "2026-08-23"),
        ("hdfc_swiggy_synthetic.txt", HdfcSwiggyParser, 3, 150_000, "2026-08-10"),
        ("icici_amazon_synthetic.txt", IciciAmazonPayParser, 3, 500_000, "2026-07-30"),
        ("icici_coral_synthetic.txt", IciciCoralParser, 1, 0, "2026-06-29"),
    ],
)
def test_bank_parser_extracts_core_statement_fields(filename, parser_type, count, total, due):
    text = (FIXTURES / filename).read_text(encoding="utf-8")
    parser = select_parser(text)
    assert isinstance(parser, parser_type)

    statement = parser.parse(text, filename, parser.name)

    assert len(statement.transactions) == count
    assert statement.total_due_minor == total
    assert statement.due_date.isoformat() == due
    assert not [issue for issue in validate_statement(statement) if issue.severity == "error"]


def test_hdfc_plus_marker_is_credit():
    text = (FIXTURES / "hdfc_swiggy_synthetic.txt").read_text(encoding="utf-8")
    statement = HdfcSwiggyParser().parse(text, "hdfc.txt", "hdfc-swiggy")
    assert [item.direction for item in statement.transactions] == ["debit", "credit", "debit"]


def test_sbi_statement_reward_summary_is_preserved():
    text = (FIXTURES / "sbi_prime_synthetic.txt").read_text(encoding="utf-8")
    statement = SbiPrimeParser().parse(text, "sbi.txt", "sbi-prime")
    assert statement.reward_points_earned == 250
    assert statement.reward_points_redeemed == 50
    assert statement.reward_points_closing == 1200


def test_icici_foreign_amount_and_currency_are_preserved():
    text = (FIXTURES / "icici_coral_synthetic.txt").read_text(encoding="utf-8")
    transaction = IciciCoralParser().parse(text, "coral.txt", "icici-coral").transactions[0]
    assert transaction.amount_minor == 61_852
    assert transaction.original_amount_minor == 612
    assert transaction.original_currency == "USD"
    assert transaction.reward_points == 11
