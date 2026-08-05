from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from .crypto import Cipher
from .models import Statement, Transaction, UpiTransaction, ValidationIssue


class DuplicateImport(RuntimeError):
    pass


SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS statements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_hash TEXT NOT NULL UNIQUE,
    nonce BLOB NOT NULL,
    payload BLOB NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    statement_id INTEGER NOT NULL REFERENCES statements(id) ON DELETE CASCADE,
    fingerprint TEXT NOT NULL,
    nonce BLOB NOT NULL,
    payload BLOB NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_transactions_statement
ON transactions(statement_id);

CREATE INDEX IF NOT EXISTS idx_transactions_fingerprint
ON transactions(fingerprint);

CREATE TABLE IF NOT EXISTS validation_issues (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    statement_id INTEGER NOT NULL REFERENCES statements(id) ON DELETE CASCADE,
    nonce BLOB NOT NULL,
    payload BLOB NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS job_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_name TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    detail TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_job_runs_name_started
ON job_runs(job_name, started_at DESC);

CREATE TABLE IF NOT EXISTS upi_transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gmail_message_id TEXT NOT NULL UNIQUE,
    fingerprint TEXT NOT NULL,
    nonce BLOB NOT NULL,
    payload BLOB NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_upi_transactions_fingerprint
ON upi_transactions(fingerprint);

CREATE TABLE IF NOT EXISTS upi_sync_state (
    profile_id TEXT PRIMARY KEY,
    last_internal_ms INTEGER NOT NULL,
    updated_at TEXT NOT NULL
);
"""


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def transaction_fingerprint(statement: Statement, transaction: Transaction) -> str:
    values = [
        statement.account_alias,
        statement.period_start.isoformat() if statement.period_start else "",
        statement.period_end.isoformat() if statement.period_end else "",
        transaction.posted_date.isoformat(),
        transaction.transaction_date.isoformat() if transaction.transaction_date else "",
        " ".join(transaction.raw_description.upper().split()),
        str(transaction.amount_minor),
        transaction.currency,
        str(transaction.original_amount_minor or ""),
        transaction.original_currency or "",
        transaction.direction,
        transaction.bank_reference or "",
    ]
    return hashlib.sha256("\x1f".join(values).encode("utf-8")).hexdigest()


class Repository:
    def __init__(self, path: Path, cipher: Cipher):
        self.path = path
        self.cipher = cipher
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(str(path))
        os.chmod(self.path, 0o600)
        self.connection.row_factory = sqlite3.Row
        self.connection.executescript(SCHEMA)

    def close(self) -> None:
        self.connection.close()

    def start_job(self, job_name: str) -> int:
        with self.connection:
            cursor = self.connection.execute(
                "INSERT INTO job_runs(job_name, status, started_at) VALUES (?, 'running', ?)",
                (job_name, utc_now()),
            )
        return int(cursor.lastrowid)

    def finish_job(self, job_id: int, status: str, detail: str = "") -> None:
        if status not in {"completed", "partial", "failed"}:
            raise ValueError("Invalid terminal job status")
        with self.connection:
            self.connection.execute(
                "UPDATE job_runs SET status = ?, finished_at = ?, detail = ? WHERE id = ?",
                (status, utc_now(), detail[:500], job_id),
            )

    def recent_jobs(self, limit: int = 20) -> List[sqlite3.Row]:
        return self.connection.execute(
            "SELECT id, job_name, status, started_at, finished_at, detail "
            "FROM job_runs ORDER BY id DESC LIMIT ?",
            (max(1, min(limit, 200)),),
        ).fetchall()

    def has_source_hash(self, source_hash: str) -> bool:
        return (
            self.connection.execute(
                "SELECT 1 FROM statements WHERE source_hash = ?", (source_hash,)
            ).fetchone()
            is not None
        )

    def has_upi_message(self, gmail_message_id: str) -> bool:
        return self.connection.execute(
            "SELECT 1 FROM upi_transactions WHERE gmail_message_id = ?",
            (gmail_message_id,),
        ).fetchone() is not None

    def save_upi_transaction(
        self, gmail_message_id: str, transaction: UpiTransaction
    ) -> int:
        fingerprint = hashlib.sha256(
            "\x1f".join(
                [
                    transaction.profile_id,
                    transaction.occurred_at.isoformat(),
                    " ".join(transaction.payee.upper().split()),
                    str(transaction.amount_minor),
                    transaction.reference or "",
                ]
            ).encode("utf-8")
        ).hexdigest()
        nonce, payload = self._encrypt_json(transaction.to_dict(), "upi_transaction")
        with self.connection:
            cursor = self.connection.execute(
                "INSERT INTO upi_transactions(gmail_message_id, fingerprint, nonce, payload, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (gmail_message_id, fingerprint, nonce, payload, utc_now()),
            )
        return int(cursor.lastrowid)

    def list_upi_transactions(self) -> List[UpiTransaction]:
        rows = self.connection.execute(
            "SELECT nonce, payload FROM upi_transactions ORDER BY id"
        ).fetchall()
        return [
            UpiTransaction.from_dict(
                self._decrypt_json(row["nonce"], row["payload"], "upi_transaction")
            )
            for row in rows
        ]

    def get_upi_sync_state(self, profile_id: str) -> Optional[int]:
        row = self.connection.execute(
            "SELECT last_internal_ms FROM upi_sync_state WHERE profile_id = ?",
            (profile_id,),
        ).fetchone()
        return int(row["last_internal_ms"]) if row else None

    def set_upi_sync_state(self, profile_id: str, last_internal_ms: int) -> None:
        with self.connection:
            self.connection.execute(
                "INSERT INTO upi_sync_state(profile_id, last_internal_ms, updated_at) "
                "VALUES (?, ?, ?) ON CONFLICT(profile_id) DO UPDATE SET "
                "last_internal_ms = MAX(last_internal_ms, excluded.last_internal_ms), "
                "updated_at = excluded.updated_at",
                (profile_id, int(last_internal_ms), utc_now()),
            )

    def _encrypt_json(self, value: Dict, context: str) -> Tuple[bytes, bytes]:
        encoded = json.dumps(value, separators=(",", ":")).encode("utf-8")
        return self.cipher.encrypt(encoded, context.encode("utf-8"))

    def _decrypt_json(self, nonce: bytes, payload: bytes, context: str) -> Dict:
        decoded = self.cipher.decrypt(nonce, payload, context.encode("utf-8"))
        return json.loads(decoded.decode("utf-8"))

    def save_import(
        self,
        statement: Statement,
        source_hash: str,
        issues: Iterable[ValidationIssue],
    ) -> int:
        existing = self.connection.execute(
            "SELECT id FROM statements WHERE source_hash = ?", (source_hash,)
        ).fetchone()
        if existing:
            raise DuplicateImport(f"Source was already imported as statement {existing['id']}")

        statement_metadata = statement.to_dict()
        statement_metadata["transactions"] = []
        nonce, payload = self._encrypt_json(statement_metadata, "statement")

        with self.connection:
            cursor = self.connection.execute(
                "INSERT INTO statements(source_hash, nonce, payload, created_at) VALUES (?, ?, ?, ?)",
                (source_hash, nonce, payload, utc_now()),
            )
            statement_id = int(cursor.lastrowid)

            for transaction in statement.transactions:
                tx_nonce, tx_payload = self._encrypt_json(transaction.to_dict(), "transaction")
                self.connection.execute(
                    """INSERT INTO transactions(
                           statement_id, fingerprint, nonce, payload, created_at
                       ) VALUES (?, ?, ?, ?, ?)""",
                    (
                        statement_id,
                        transaction_fingerprint(statement, transaction),
                        tx_nonce,
                        tx_payload,
                        utc_now(),
                    ),
                )

            for issue in issues:
                issue_nonce, issue_payload = self._encrypt_json(issue.to_dict(), "issue")
                self.connection.execute(
                    "INSERT INTO validation_issues(statement_id, nonce, payload, created_at) VALUES (?, ?, ?, ?)",
                    (statement_id, issue_nonce, issue_payload, utc_now()),
                )

        return statement_id

    def replace_import(
        self,
        statement: Statement,
        source_hash: str,
        issues: Iterable[ValidationIssue],
    ) -> int:
        existing = self.connection.execute(
            "SELECT id FROM statements WHERE source_hash = ?", (source_hash,)
        ).fetchone()
        if not existing:
            return self.save_import(statement, source_hash, issues)
        statement_id = int(existing["id"])
        metadata = statement.to_dict()
        metadata["transactions"] = []
        nonce, payload = self._encrypt_json(metadata, "statement")
        with self.connection:
            self.connection.execute(
                "UPDATE statements SET nonce = ?, payload = ?, created_at = ? WHERE id = ?",
                (nonce, payload, utc_now(), statement_id),
            )
            self.connection.execute(
                "DELETE FROM validation_issues WHERE statement_id = ?", (statement_id,)
            )
            self.connection.execute(
                "DELETE FROM transactions WHERE statement_id = ?", (statement_id,)
            )
            for transaction in statement.transactions:
                tx_nonce, tx_payload = self._encrypt_json(transaction.to_dict(), "transaction")
                self.connection.execute(
                    "INSERT INTO transactions(statement_id, fingerprint, nonce, payload, created_at) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (
                        statement_id,
                        transaction_fingerprint(statement, transaction),
                        tx_nonce,
                        tx_payload,
                        utc_now(),
                    ),
                )
            for issue in issues:
                issue_nonce, issue_payload = self._encrypt_json(issue.to_dict(), "issue")
                self.connection.execute(
                    "INSERT INTO validation_issues(statement_id, nonce, payload, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (statement_id, issue_nonce, issue_payload, utc_now()),
                )
        return statement_id

    def list_statements(self) -> List[Tuple[int, Statement, int]]:
        rows = self.connection.execute(
            "SELECT id, nonce, payload FROM statements ORDER BY id DESC"
        ).fetchall()
        results: List[Tuple[int, Statement, int]] = []
        for row in rows:
            value = self._decrypt_json(row["nonce"], row["payload"], "statement")
            tx_rows = self.connection.execute(
                "SELECT nonce, payload FROM transactions WHERE statement_id = ? ORDER BY id",
                (row["id"],),
            ).fetchall()
            value["transactions"] = [
                self._decrypt_json(tx["nonce"], tx["payload"], "transaction")
                for tx in tx_rows
            ]
            issue_count = self.connection.execute(
                "SELECT COUNT(*) FROM validation_issues WHERE statement_id = ?",
                (row["id"],),
            ).fetchone()[0]
            results.append((row["id"], Statement.from_dict(value), int(issue_count)))
        return results

    def duplicate_fingerprints(self, statement_id: int) -> List[str]:
        rows = self.connection.execute(
            """SELECT fingerprint FROM transactions
               WHERE statement_id = ?
               GROUP BY fingerprint HAVING COUNT(*) > 1""",
            (statement_id,),
        ).fetchall()
        return [row["fingerprint"] for row in rows]
