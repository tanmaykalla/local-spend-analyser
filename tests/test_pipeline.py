from pathlib import Path

import pytest

from spend_tracker.crypto import Cipher
from spend_tracker.models import money_to_minor_units
from spend_tracker.service import import_statement
from spend_tracker.storage import DuplicateImport, Repository
from spend_tracker.parsers import select_parser


FIXTURE = Path(__file__).parent / "fixtures" / "sample_statement.txt"


def test_money_conversion_is_exact():
    assert money_to_minor_units("5,374.00") == 537400
    assert money_to_minor_units("0.10") == 10


def test_import_encrypts_and_summarizes_statement(tmp_path):
    database = tmp_path / "tracker.db"
    repository = Repository(database, Cipher(b"t" * 32))

    statement_id, statement, issues = import_statement(
        repository, FIXTURE, account_alias="demo-card"
    )

    assert statement_id == 1
    assert len(statement.transactions) == 6
    assert statement.total_due_minor == 537400
    assert statement.due_date.isoformat() == "2026-08-18"
    assert statement.transactions[0].category == "Food Delivery"
    assert not [issue for issue in issues if issue.severity == "error"]

    loaded = repository.list_statements()
    assert loaded[0][1].transactions[1].category == "Transport"
    repository.close()

    raw_database = database.read_bytes()
    assert b"SWIGGY" not in raw_database
    assert b"Example Bank" not in raw_database


def test_same_source_file_cannot_be_imported_twice(tmp_path):
    repository = Repository(tmp_path / "tracker.db", Cipher(b"x" * 32))
    import_statement(repository, FIXTURE, account_alias="demo-card")
    with pytest.raises(DuplicateImport):
        import_statement(repository, FIXTURE, account_alias="demo-card")
    repository.close()


def test_replace_import_updates_rows_without_duplicating_statement(tmp_path):
    repository = Repository(tmp_path / "tracker.db", Cipher(b"r" * 32))
    statement_id, statement, issues = import_statement(
        repository, FIXTURE, account_alias="demo-card"
    )
    statement.transactions[0].reward_points = 42
    source_hash = __import__("hashlib").sha256(FIXTURE.read_bytes()).hexdigest()
    replaced_id = repository.replace_import(statement, source_hash, issues)
    loaded = repository.list_statements()
    assert replaced_id == statement_id
    assert len(loaded) == 1
    assert loaded[0][1].transactions[0].reward_points == 42
    repository.close()


def test_unknown_statement_fails_closed():
    with pytest.raises(ValueError, match="No parser supports"):
        select_parser("UNRECOGNIZED BANK STATEMENT\n01/01/2026 purchase 10.00")


def test_job_run_ledger_records_terminal_status(tmp_path):
    repository = Repository(tmp_path / "tracker.db", Cipher(b"j" * 32))
    job_id = repository.start_job("gmail-sync")
    repository.finish_job(job_id, "completed", "sync_exit=0")
    rows = repository.recent_jobs()
    assert rows[0]["status"] == "completed"
    assert rows[0]["finished_at"]
    assert rows[0]["detail"] == "sync_exit=0"
    repository.close()
