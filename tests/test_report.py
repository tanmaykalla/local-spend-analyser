import json

from spend_tracker.report import render_insights_file, render_insights_html


PAYLOAD = {
    "metrics": {
        "window": {"from": "2026-01-01", "to": "2026-08-05"},
        "total_spend": 12345.67,
        "transaction_count": 42,
        "monthly": [{"month": "2026-07", "spend": 12345.67, "change_from_previous_percent": 5.0}],
        "cards": [{"name": "synthetic-card", "spend": 12345.67}],
        "categories": [{"name": "Travel", "spend": 8000}],
        "top_merchants": [{"name": "Example Merchant", "spend": 5000}],
        "forex": {"fee_total": 100, "fees_by_card": []},
        "rewards": {
            "known_points_earned": 250,
            "points_by_card": [{"name": "synthetic-card", "points": 250}],
            "cashback_earned": 50,
            "cashback_by_card": [],
        },
        "transactions": [
            {
                "date": "2026-07-01",
                "card": "synthetic-card",
                "merchant": "Example Merchant",
                "description": "Example Merchant Bangalore",
                "category": "Travel",
                "amount": 5000,
                "currency": "INR",
                "reward_points": 25,
            }
        ],
        "limitations": ["Synthetic data only"],
    },
    "analysis": {
        "summary": "Synthetic summary",
        "findings": [{"title": "Finding", "evidence": "Evidence", "significance": "Meaning"}],
        "actions": [{"action": "Review", "evidence": "Evidence", "caveat": "Verify"}],
        "caveats": ["Check terms"],
    },
}


def test_report_contains_readable_sections_and_escapes_model_text():
    payload = dict(PAYLOAD)
    payload["analysis"] = dict(PAYLOAD["analysis"], summary="<script>alert(1)</script>")
    value = render_insights_html(payload)
    assert "Monthly trajectory" in value
    assert "What stands out" in value
    assert "Suggested next moves" in value
    assert "Transaction explorer" in value
    assert "Rewards earned" in value
    assert "const transactions=" in value
    assert "₹12,345.67" in value
    assert "<script>alert(1)</script>" not in value
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in value


def test_report_file_is_owner_only(tmp_path):
    source = tmp_path / "insights.json"
    output = tmp_path / "insights.html"
    source.write_text(json.dumps(PAYLOAD), encoding="utf-8")
    render_insights_file(source, output)
    assert output.exists()
    assert output.stat().st_mode & 0o777 == 0o600
