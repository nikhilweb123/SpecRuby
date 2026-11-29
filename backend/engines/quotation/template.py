"""Quotation template text with a fixed set of placeholders, e.g. "Dear {{contact_name}},".

This is plain substitution, deliberately not a template language: a placeholder is only ever replaced by a
value from the fixed list below, so template text can never run code or read other data. Substituted values
are not re-scanned.
"""

import re

PLACEHOLDERS = (
    "customer_name",
    "contact_name",
    "customer_city",
    "company_name",
    "quote_number",
    "revision",
    "rfq_number",
    "part_name",
    "part_number",
    "part_revision",
    "quote_date",
    "valid_until",
)
_TOKEN = re.compile(r"\{\{([^{}]*)\}\}")


def unknown_placeholders(text: str) -> list[str]:
    return sorted({name.strip() for name in _TOKEN.findall(text)} - set(PLACEHOLDERS))


def fill(text: str, values: dict[str, str]) -> str:
    unknown = unknown_placeholders(text)
    if unknown:
        raise ValueError(f"Unknown placeholder(s): {', '.join(unknown)}")
    return _TOKEN.sub(lambda m: values.get(m.group(1).strip(), ""), text)
