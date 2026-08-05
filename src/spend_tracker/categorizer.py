from __future__ import annotations

import json
import re
import urllib.request
from typing import Dict, Optional, Tuple


CATEGORY_RULES = {
    "Payments": ("BBPS PAYMENT RECEIVED", "PAYMENT RECEIVED", "AUTOPAY PAYMENT"),
    "Food Delivery": ("SWIGGY", "ZOMATO", "BUNDL TECHNOLOGIES"),
    "Groceries": ("BLINKIT", "BIGBASKET", "ZEPTO", "DMART"),
    "Transport": ("UBER", "OLA", "RAPIDO", "METRO"),
    "Subscriptions": ("NETFLIX", "SPOTIFY", "YOUTUBE", "APPLE.COM/BILL", "ANTHROPIC"),
    "Travel": ("MAKEMYTRIP", "GOIBIBO", "AIR INDIA", "INDIGO"),
    "Utilities": ("ELECTRICITY", "BROADBAND", "AIRTEL", "JIO"),
    "Fees & Taxes": ("FOREIGN CURRENCY TRANSACTION FEE", "GST", "ANNUAL FEE", "LATE FEE"),
}


def normalize_merchant(description: str) -> str:
    value = re.sub(r"\b(?:WWW|POS|ECOM|UPI|INR)\b", " ", description.upper())
    value = re.sub(r"[^A-Z0-9& ]+", " ", value)
    return " ".join(value.split())


def rule_category(description: str) -> Optional[str]:
    normalized = normalize_merchant(description)
    for category, markers in CATEGORY_RULES.items():
        if any(marker in normalized for marker in markers):
            return category
    return None


def ollama_category(description: str, model: str) -> Tuple[str, float]:
    """Ask a loopback-only Ollama server for a category suggestion."""
    allowed = list(CATEGORY_RULES) + ["Shopping", "Healthcare", "Entertainment", "Other"]
    prompt = (
        "Categorize this merchant description. Return only JSON with keys category and "
        f"confidence. category must be one of {allowed}. Merchant: {description!r}"
    )
    body = json.dumps(
        {"model": model, "prompt": prompt, "stream": False, "format": "json"}
    ).encode("utf-8")
    request = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        outer = json.loads(response.read().decode("utf-8"))
    result = json.loads(outer["response"])
    category = result.get("category", "Other")
    if category not in allowed:
        category = "Other"
    confidence = max(0.0, min(1.0, float(result.get("confidence", 0.0))))
    return category, confidence


def categorize(description: str, ollama_model: Optional[str] = None) -> Tuple[str, str, float]:
    category = rule_category(description)
    if category:
        return category, "rule", 1.0
    if ollama_model:
        suggested, confidence = ollama_category(description, ollama_model)
        if confidence >= 0.75:
            return suggested, "ollama", confidence
        return "Uncategorized", "ollama_review", confidence
    return "Uncategorized", "none", 0.0
