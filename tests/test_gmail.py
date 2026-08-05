import base64

import spend_tracker.gmail as gmail_module
from spend_tracker.bank_profiles import get_profile
from spend_tracker.cli import _count_new_cc_statements, build_parser
from spend_tracker.gmail import GmailAttachment, GmailCollector, sync_gmail
from spend_tracker.models import Statement, ValidationIssue


class Request:
    def __init__(self, value):
        self.value = value

    def execute(self):
        return self.value


class Attachments:
    def get(self, **kwargs):
        raise AssertionError("Inline test attachment should not call attachments.get")


class Messages:
    def __init__(self, message):
        self.message = message

    def list(self, **kwargs):
        return Request({"messages": [{"id": "message-1"}]})

    def get(self, **kwargs):
        return Request(self.message)

    def attachments(self):
        return Attachments()


class Users:
    def __init__(self, message):
        self.messages_api = Messages(message)

    def messages(self):
        return self.messages_api


class Service:
    def __init__(self, message):
        self.users_api = Users(message)

    def users(self):
        return self.users_api


def test_scheduled_status_does_not_count_already_imported():
    output = (
        "axis-atlas: already_imported | statements=12\n"
        "hdfc-swiggy: imported | statements=1 | transactions=8\n"
        "icici-coral: refreshed | statements=2 | transactions=20\n"
    )
    assert _count_new_cc_statements(output) == 3


def test_collector_requires_sender_subject_and_filename_match():
    content = b"synthetic-pdf"
    encoded = base64.urlsafe_b64encode(content).decode("ascii").rstrip("=")
    message = {
        "payload": {
            "headers": [
                {"name": "From", "value": "SBI Card <PRIME.card@sbicard.com>"},
                {"name": "Subject", "value": "Your SBI Card PRIME Monthly Statement : Aug-2026"},
            ],
            "parts": [
                {
                    "filename": "0000000000000000_03082026.pdf",
                    "body": {"data": encoded},
                }
            ],
        }
    }
    profile = get_profile("sbi-prime")
    collector = GmailCollector(Service(message), profiles=[profile])

    results = collector.collect()

    assert len(results) == 1
    assert results[0].content == content
    assert results[0].profile.profile_id == "sbi-prime"


def test_gmail_sync_accepts_axis_only_profile_filter():
    args = build_parser().parse_args(
        ["gmail-sync", "--profile", "axis-atlas", "--dry-run", "--max-messages", "100"]
    )
    assert args.profile == ["axis-atlas"]
    assert args.dry_run is True
    assert args.max_messages == 100


def test_live_sync_does_not_save_a_statement_that_fails_validation(monkeypatch):
    profile = get_profile("axis-atlas")
    attachment = GmailAttachment(profile, "message-1", "Credit Card Statement.pdf", b"pdf")
    monkeypatch.setattr(GmailCollector, "collect", lambda self, **kwargs: [attachment])
    statement = Statement(
        issuer="Axis Bank",
        account_alias="axis-atlas",
        period_start=None,
        period_end=None,
        due_date=None,
        total_due_minor=None,
        minimum_due_minor=None,
        transactions=[],
    )
    monkeypatch.setattr(
        gmail_module,
        "analyze_statement_bytes",
        lambda *args, **kwargs: (
            statement,
            [ValidationIssue("no_transactions", "No rows", "error")],
        ),
    )

    class Repo:
        def has_source_hash(self, value):
            return False

        def save_import(self, *args, **kwargs):
            raise AssertionError("Invalid statements must never be persisted")

    class Secrets:
        def get(self, account):
            return "synthetic-password"

    results = sync_gmail(Repo(), object(), Secrets(), profile_ids=["axis-atlas"])
    assert results[0].status == "needs_parser_or_review"
