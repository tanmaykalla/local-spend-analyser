from pathlib import Path

from spend_tracker.parsers import AxisAtlasParser, select_parser
from spend_tracker.validation import validate_statement


FIXTURE = Path(__file__).parent / "fixtures" / "axis_atlas_synthetic.txt"


def test_axis_atlas_parser_extracts_and_reconciles_summary():
    text = FIXTURE.read_text(encoding="utf-8")
    parser = select_parser(text)
    assert isinstance(parser, AxisAtlasParser)

    statement = parser.parse(text, FIXTURE.name, "axis-atlas")

    assert statement.period_start.isoformat() == "2026-06-20"
    assert statement.period_end.isoformat() == "2026-07-18"
    assert statement.due_date.isoformat() == "2026-08-07"
    assert statement.total_due_minor == 110000
    assert statement.minimum_due_minor == 10000
    assert len(statement.transactions) == 4
    assert statement.transactions[0].direction == "credit"
    assert statement.transactions[-1].amount_minor == 8200
    assert not validate_statement(statement)
