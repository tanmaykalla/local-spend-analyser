# Adding a bank or card

Bank support has two independent layers: Gmail discovery and document parsing. Do not loosen an existing profile to make an unrelated layout pass.

## 1. Capture the public email envelope

Record only the issuer/product, official sender, subject structure, and attachment filename structure. Replace dates, card suffixes, and identifiers with anchored patterns. Never record a real card/account number, name, address, amount, OAuth token, password, or password convention.

Add a `BankProfile` in `src/spend_tracker/bank_profiles.py`. Its expressions are used with `re.fullmatch`. The Gmail query is only a discovery optimization; `BankProfile.matches` is the local acceptance boundary.

Add positive and negative cases to `tests/test_bank_profiles.py`, including wrong sender, near-match subject, and malformed filename tests.

## 2. Create a private structural fixture

After storing the password in Keychain:

```bash
.venv/bin/spend-tracker make-fixture <profile-id>
```

Review the fixture locally for unusual issuer-specific PII. Never commit `.private-spend-auditor/fixtures/`. Create a fully synthetic fixture under `tests/fixtures/` that reproduces the layout without copying real merchants, amounts, identifiers, or personal data.

## 3. Implement a fail-closed parser

Add the adapter under `src/spend_tracker/parsers/` and register it in `parsers/__init__.py`. Require issuer-specific anchors. Return validation errors instead of guessing when totals, dates, or row layouts are ambiguous.

Test statement totals, due dates, debit/credit direction, transactions, rewards/fees where available, malformed layouts, validation rejection, and duplicate handling.

## 4. Configure its password

Once the profile ID is in `BANK_PROFILES`, `spend-tracker set-password <profile-id>` stores its value under a separate Keychain account. Never add the password or its construction formula to the profile.

## 5. Add UPI support

For a new UPI issuer, add an exact `UpiEmailProfile` in `src/spend_tracker/upi.py` and a dedicated branch in `parse_upi_spend`. Accept only an explicit debit phrase. Reject received payments, credits, refunds, reversals, ATM/IMPS alerts, promotions, and unfamiliar layouts.

Add synthetic tests and verify raw payee/amount data does not appear in SQLite.

## 6. Validate

```bash
PYTHONWARNINGS=ignore .venv/bin/pytest -q
.venv/bin/spend-tracker gmail-sync --profile <profile-id> --dry-run
```

Use live import only after the full mailbox sample validates.
