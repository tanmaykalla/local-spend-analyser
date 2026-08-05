from spend_tracker.redaction import audit_fixture, redact_statement_text


RAW_SYNTHETIC = """
HDFC BANK CREDIT CARD STATEMENT
Customer Name: Example Person
Address: 77 Example Road
         Bengaluru 560001
Email: person@example.com
Mobile Number: +91 98765 43210
Card Number: 1234 5678 9012 3456
Card ending 9004
PAN: ABCDE1234F
Statement Period: 01/07/2026 - 31/07/2026
Payment Due Date: 18/08/2026
Total Amount Due: INR 12,345.67 Dr

DATE TRANSACTION DESCRIPTION AMOUNT
08/07/2026 PRIVATE MERCHANT BANGALORE USD 23.60 INR 2,256.58 Dr
10/07/2026 PAYMENT RECEIVED REFERENCE ABC1234567 INR 4,000.00 Cr
PDF\x07quirk
"""


def test_redaction_removes_identity_but_preserves_spend_and_layout():
    fixture = redact_statement_text(RAW_SYNTHETIC, ("HDFC", "SWIGGY"))
    audit = audit_fixture(fixture)

    assert audit.passed
    assert "Example Person" not in fixture
    assert "Example Road" not in fixture
    assert "Bengaluru" not in fixture
    assert "person@example.com" not in fixture
    assert "98765" not in fixture
    assert "1234 5678" not in fixture
    assert "ending 9004" not in fixture
    assert "ABCDE1234F" not in fixture
    assert "\x07" not in fixture
    assert "01/07/2026 - 31/07/2026" in fixture
    assert "12,345.67" in fixture
    assert "PRIVATE MERCHANT BANGALORE" in fixture
    assert "USD 23.60 INR 2,256.58 Dr" in fixture
    assert "ABC1234567" in fixture


def test_audit_rejects_common_unredacted_pii_patterns():
    value = (
        "PII-REDACTED PARSER FIXTURE\n"
        "Email: secret@example.com\n"
        "Mobile: +91 9876543210\n"
        "Card Number: 4111 1111 1111 1111\n"
    )
    audit = audit_fixture(value)
    assert not audit.passed
    assert "contains_email" in audit.failures
    assert "contains_phone" in audit.failures
    assert "contains_card_or_account_number" in audit.failures
    assert "contains_labeled_pii" in audit.failures


def test_known_bank_header_identity_blocks_are_removed():
    raw = """Pay Now
PRIVATE CARDHOLDER
XXXX XXXX XXXX 1234
STMT No.
SYNTHETIC
TRANSACTIONS FOR PRIVATE CARDHOLDER
HDFC Bank Credit Cards GSTIN: SYNTHETIC
PRIVATE CARDHOLDER
PRIVATE STREET
Credit Card No.
1234567890123456
State Code: 8
PRIVATE CARDHOLDER
PRIVATE ADDRESS
123/50000
CREDIT CARD STATEMENT
"""
    fixture = redact_statement_text(raw)
    assert "PRIVATE CARDHOLDER" not in fixture
    assert "PRIVATE STREET" not in fixture
    assert "PRIVATE ADDRESS" not in fixture
    assert "TRANSACTIONS FOR <NAME_REDACTED>" in fixture
    assert audit_fixture(fixture).passed
