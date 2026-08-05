from __future__ import annotations

from pathlib import Path
import hashlib
from typing import Optional, Tuple

from .categorizer import categorize, normalize_merchant
from .models import Statement, ValidationIssue
from .parsers.base import read_document, read_document_bytes
from .parsers import select_parser
from .storage import Repository
from .validation import validate_statement


def import_statement(
    repository: Repository,
    path: Path,
    account_alias: str,
    password: Optional[str] = None,
    ollama_model: Optional[str] = None,
) -> Tuple[int, Statement, list[ValidationIssue]]:
    text, source_hash = read_document(path, password=password)
    parser = select_parser(text)
    statement = parser.parse(text, source_name=path.name, account_alias=account_alias)

    for transaction in statement.transactions:
        transaction.normalized_merchant = normalize_merchant(transaction.raw_description)
        category, source, confidence = categorize(
            transaction.raw_description, ollama_model=ollama_model
        )
        transaction.category = category
        transaction.category_source = source
        transaction.confidence = confidence

    issues = validate_statement(statement)
    statement_id = repository.save_import(statement, source_hash, issues)
    return statement_id, statement, issues


def analyze_statement_bytes(
    content: bytes,
    source_name: str,
    account_alias: str,
    password: Optional[str] = None,
    ollama_model: Optional[str] = None,
) -> Tuple[Statement, list[ValidationIssue]]:
    """Analyze one in-memory document without persisting its data."""
    text, _ = read_document_bytes(content, source_name, password=password)
    parser = select_parser(text)
    statement = parser.parse(text, source_name=source_name, account_alias=account_alias)
    for transaction in statement.transactions:
        transaction.normalized_merchant = normalize_merchant(transaction.raw_description)
        category, source, confidence = categorize(
            transaction.raw_description, ollama_model=ollama_model
        )
        transaction.category = category
        transaction.category_source = source
        transaction.confidence = confidence
    return statement, validate_statement(statement)


def import_statement_bytes(
    repository: Repository,
    content: bytes,
    source_name: str,
    account_alias: str,
    password: Optional[str] = None,
    ollama_model: Optional[str] = None,
) -> Tuple[int, Statement, list[ValidationIssue]]:
    """Analyze and persist one in-memory document without creating a raw copy."""
    statement, issues = analyze_statement_bytes(
        content,
        source_name=source_name,
        account_alias=account_alias,
        password=password,
        ollama_model=ollama_model,
    )
    source_hash = hashlib.sha256(content).hexdigest()
    statement_id = repository.save_import(statement, source_hash, issues)
    return statement_id, statement, issues
