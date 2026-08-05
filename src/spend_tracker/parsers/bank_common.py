from __future__ import annotations

import re
from datetime import date, datetime
from typing import Optional

from ..models import money_to_minor_units


MONEY = r"[0-9][0-9,]*\.\d{2}"
CURRENCY_GLYPH = r"(?:INR|Rs\.?|₹|Á|C)"


def parse_bank_date(value: str, default_year: Optional[int] = None) -> date:
    cleaned = " ".join(value.replace(",", " ").split())
    for pattern in ("%d %b %Y", "%d %b %y", "%d/%m/%Y", "%d-%m-%Y", "%B %d %Y"):
        try:
            return datetime.strptime(cleaned, pattern).date()
        except ValueError:
            pass
    masked = re.fullmatch(r"(\d{1,2})/(\d{1,2})/<[A-Z_]+>", cleaned)
    if masked and default_year:
        return date(default_year, int(masked.group(2)), int(masked.group(1)))
    raise ValueError(f"Unsupported bank date: {value}")


def minor(value: str) -> int:
    return money_to_minor_units(value)


def page_for_offset(text: str, offset: int) -> Optional[int]:
    pages = list(re.finditer(r"\[\[PAGE (\d+)\]\]", text[:offset]))
    return int(pages[-1].group(1)) if pages else None
