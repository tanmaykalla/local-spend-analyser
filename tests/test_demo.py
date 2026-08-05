from pathlib import Path

from spend_tracker.service import analyze_statement_bytes
from spend_tracker.webapp import statement_payload


FIXTURE = Path(__file__).parent / "fixtures" / "axis_atlas_synthetic.txt"


def test_in_memory_demo_payload_contains_results_without_storage():
    statement, issues = analyze_statement_bytes(
        FIXTURE.read_bytes(), FIXTURE.name, "demo-axis"
    )
    payload = statement_payload(statement, issues)

    assert payload["parser_name"] == "axis_atlas"
    assert payload["due_date"] == "2026-08-07"
    assert len(payload["transactions"]) == 4
    assert payload["issues"] == []
    assert any(item["category"] == "Fees & Taxes" for item in payload["categories"])
