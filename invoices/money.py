"""Money as integer cents: parse the customer's amount text, format cents for people."""

import re

AMOUNT = re.compile(r"\d+(\.\d{1,2})?")  # digits, then optionally a dot and 1 or 2 digits


def parse_amount(raw: str) -> int:
    """Turn the customer's amount text into integer cents: "$1,234.50" -> 123450."""
    text = raw.strip()
    sign = 1
    # Accounting style: (45.00) means minus 45.00, a credit note.
    if text.startswith("(") and text.endswith(")"):
        sign = -1
        text = text[1:-1].strip()
    text = text.removeprefix("$").replace(",", "")
    # Anything left that isn't digits and one dot (EUR, a second dot) is refused.
    if not AMOUNT.fullmatch(text):
        raise ValueError(f"not a US dollar amount: {raw!r}")
    dollars, _, cents = text.partition(".")
    return sign * (int(dollars) * 100 + int(cents.ljust(2, "0")))


def format_cents(cents: int) -> str:
    """Format integer cents for people: 123450 -> "$1,234.50", -14500 -> "-$145.00"."""
    sign = "-" if cents < 0 else ""
    dollars, rest = divmod(abs(cents), 100)
    return f"{sign}${dollars:,}.{rest:02d}"
