from __future__ import annotations

import csv
import hashlib
import html
import io
import logging
import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Optional, Tuple

from ..models import Statement


class UnsupportedDocument(RuntimeError):
    pass


def read_document(path: Path, password: Optional[str] = None) -> Tuple[str, str]:
    """Return extracted text and a SHA-256 hash of the original bytes."""
    content = path.read_bytes()
    return read_document_bytes(content, path.name, password=password)


def read_document_bytes(
    content: bytes, source_name: str, password: Optional[str] = None
) -> Tuple[str, str]:
    """Extract a document held in memory without creating decrypted temp files."""
    source_hash = hashlib.sha256(content).hexdigest()
    suffix = Path(source_name).suffix.lower()

    if suffix in {".txt", ".csv"}:
        return content.decode("utf-8-sig"), source_hash

    if suffix in {".html", ".htm"}:
        text = content.decode("utf-8-sig")
        text = re.sub(r"<script\b[^>]*>.*?</script>", " ", text, flags=re.I | re.S)
        text = re.sub(r"<style\b[^>]*>.*?</style>", " ", text, flags=re.I | re.S)
        text = re.sub(r"<[^>]+>", "\n", text)
        return html.unescape(text), source_hash

    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError as exc:
            raise UnsupportedDocument(
                "PDF support requires pypdf. Install the project dependencies first."
            ) from exc

        logging.getLogger("pypdf").setLevel(logging.ERROR)
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            if not password:
                raise UnsupportedDocument("This PDF is encrypted; provide --password")
            if not reader.decrypt(password):
                raise UnsupportedDocument("The PDF password was rejected")
        pages = []
        for page_number, page in enumerate(reader.pages, start=1):
            page_text = page.extract_text() or ""
            pages.append(f"\n[[PAGE {page_number}]]\n{page_text}")
        return "".join(pages), source_hash

    raise UnsupportedDocument(f"Unsupported document type: {suffix or '(none)'}")


class StatementParser(ABC):
    name = "base"
    version = "1"

    @classmethod
    def can_parse(cls, text: str) -> bool:
        return False

    @abstractmethod
    def parse(self, text: str, source_name: str, account_alias: str) -> Statement:
        raise NotImplementedError
