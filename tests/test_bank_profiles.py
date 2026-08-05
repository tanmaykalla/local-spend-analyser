from spend_tracker.bank_profiles import BANK_PROFILES, get_profile


def test_all_profiles_match_generalized_examples():
    examples = {
        "sbi-prime": (
            "SBI Prime Card Statement <PRIME.card@sbicard.com>",
            "Your SBI Card PRIME Monthly Statement : Aug-2026",
            "0000000000000000_03082026.pdf",
        ),
        "hdfc-swiggy": (
            "HDFC Bank Cards <Emailstatements.cards@hdfcbank.bank.in>",
            "Your HDFC Bank - Swiggy HDFC Bank Credit Card Statement - July-2026",
            "0000XXXXXXXXXX00_21-07-2026_103.pdf",
        ),
        "axis-atlas": (
            "Axis Statements <cc.statements@axis.bank.in>",
            "Your Axis Bank Atlas Credit Card ending XX00 - July 2026",
            "Credit Card Statement.pdf",
        ),
        "icici-amazon-pay": (
            "ICICI Cards <credit_cards@icici.bank.in>",
            "Amazon Pay ICICI Bank Credit Card Statement for the period June 13, 2026 to July 12, 2026",
            "0000XXXXXXXX0000_1000000_Retail_Amazon_NORM.pdf",
        ),
        "icici-coral": (
            "ICICI Cards <credit_cards@icici.bank.in>",
            "ICICI Bank Credit Card Statement for the period April 12 2026 to June 11 2026",
            "0000XXXXXXXX0000_100000_Retail_Coral_NORM.pdf",
        ),
    }
    assert len(BANK_PROFILES) == len(examples)
    for profile_id, values in examples.items():
        profile = get_profile(profile_id)
        assert profile is not None
        assert profile.matches(*values)


def test_profiles_reject_wrong_sender():
    profile = get_profile("axis-atlas")
    assert profile is not None
    assert not profile.matches(
        "attacker@example.com",
        "Your Axis Bank Atlas Credit Card ending XX00 - July 2026",
        "Credit Card Statement.pdf",
    )


def test_known_subject_punctuation_variants_are_supported():
    sbi = get_profile("sbi-prime")
    coral = get_profile("icici-coral")
    assert sbi.matches(
        "PRIME.card@sbicard.com",
        "Your SBI Card PRIME Monthly Statement - August 2026",
        "0000000000000000_03082026.pdf",
    )
    assert coral.matches(
        "credit_cards@icici.bank.in",
        "Your ICICI Bank Credit Card Statement for the period April 12 2026 to June 11 2026",
        "0000XXXXXXXX0000_100000_Retail_Coral_NORM.pdf",
    )
