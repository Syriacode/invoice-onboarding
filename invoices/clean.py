"""Clean the customer's invoice export: rules decide, and every row ends in exactly one place.

A row is either a clean Line (we will pay it), a Reject (with a reason a person can read), or a
dropped exact duplicate. The rules are in REQUIREMENTS.md (R1-R10).
"""

import csv
import re
from collections.abc import Iterable
from dataclasses import asdict, dataclass, fields
from datetime import date, datetime
from pathlib import Path

from invoices.money import parse_amount

COLUMNS = ("Invoice #", "Line", "Vendor", "Invoice Date", "Description", "Amount", "Status")
DATE_FORMATS = ("%m/%d/%Y", "%Y-%m-%d", "%b %d, %Y")
VENDOR_ENDINGS = {"inc", "llc"}
HELD_REASON = "another line of this invoice is held (we never pay part of an invoice)"


@dataclass(frozen=True)
class Line:
    """One invoice line we will pay."""

    invoice: str
    line: int
    vendor_key: str
    date: str  # ISO, like 2026-11-02
    description: str
    amount_cents: int


@dataclass(frozen=True)
class Reject:
    """One row we will not pay, and why."""

    row: int  # line number in the file, the header being row 1
    invoice: str
    line: str
    reason: str


@dataclass(frozen=True)
class Duplicate:
    """An exact copy of an earlier row, dropped (R3)."""

    row: int
    invoice: str
    line: str
    first_row: int


@dataclass(frozen=True)
class CleanResult:
    lines: list[Line]
    rejects: list[Reject]
    duplicates: list[Duplicate]


def vendor_key(name: str) -> str:
    """ "Desert Sky Properties LLC" -> "desert-sky-properties" (R10)."""
    words = re.sub(r"[^a-z0-9]+", " ", name.lower()).split()
    while words and words[-1] in VENDOR_ENDINGS:
        words.pop()
    return "-".join(words)


def parse_date(text: str) -> date:
    """Accept "11/02/2026", "2026-11-03" and "Nov 5, 2026"; refuse anything else (R8)."""
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    raise ValueError(f"not a date we know: {text!r}")


def _judge_row(values: dict[str, str]) -> Line | str:
    """Pass 1 for one row: a Line if it is fine, otherwise the reason it is held."""
    if not values["Invoice #"]:
        return "invoice number is missing"
    status = values["Status"].lower()
    if status == "void":
        return "void: skipped on purpose"
    if status != "approved":
        return f"status is not Approved: {values['Status']!r}"
    vendor = vendor_key(values["Vendor"])
    if not vendor:
        return "vendor is missing"
    try:
        cents = parse_amount(values["Amount"])
    except ValueError as err:
        return str(err)
    if cents <= 0:
        return f"credit note or zero amount: {values['Amount']!r}"
    try:
        day = parse_date(values["Invoice Date"])
    except ValueError as err:
        return str(err)
    try:
        line_number = int(values["Line"])
    except ValueError:
        return f"line number is not a number: {values['Line']!r}"
    return Line(
        invoice=values["Invoice #"],
        line=line_number,
        vendor_key=vendor,
        date=day.isoformat(),
        description=values["Description"],
        amount_cents=cents,
    )


def clean(path: Path | str) -> CleanResult:
    """Read the customer's CSV and split it into clean lines, rejects and dropped duplicates."""
    candidates: list[tuple[int, Line]] = []
    rejects: list[Reject] = []
    duplicates: list[Duplicate] = []
    seen: dict[tuple[str, str], tuple[int, tuple[str, ...]]] = {}

    # utf-8-sig removes the BOM Excel puts at the start; plain utf-8 would glue it to "Invoice #".
    with open(path, encoding="utf-8-sig", newline="") as f:
        # Pass 1: judge every row on its own.
        for row_number, raw in enumerate(csv.DictReader(f), start=2):
            values = {name: (raw.get(name) or "").strip() for name in COLUMNS}
            key = (values["Invoice #"], values["Line"])
            content = tuple(values[name] for name in COLUMNS)
            if key in seen:
                first_row, first_content = seen[key]
                if content == first_content:
                    duplicates.append(Duplicate(row_number, key[0], key[1], first_row))
                else:
                    reason = f"conflicting duplicate of row {first_row}"
                    rejects.append(Reject(row_number, key[0], key[1], reason))
                continue
            seen[key] = (row_number, content)
            judged = _judge_row(values)
            if isinstance(judged, Line):
                candidates.append((row_number, judged))
            else:
                rejects.append(Reject(row_number, key[0], key[1], judged))

    # Pass 2: never pay part of an invoice (R5), so hold every line of an invoice with a problem.
    held_invoices = {reject.invoice for reject in rejects}
    lines: list[Line] = []
    for row_number, line in candidates:
        if line.invoice in held_invoices:
            rejects.append(Reject(row_number, line.invoice, str(line.line), HELD_REASON))
        else:
            lines.append(line)
    rejects.sort(key=lambda reject: reject.row)
    return CleanResult(lines=lines, rejects=rejects, duplicates=duplicates)


def _write_csv(path: Path, cls: type, items: Iterable[object]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[field.name for field in fields(cls)])
        writer.writeheader()
        writer.writerows(asdict(item) for item in items)


def write_outputs(result: CleanResult, out_dir: Path | str = "out") -> None:
    """Write out/clean.csv (what we will pay) and out/rejects.csv (what we will not, and why)."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    _write_csv(out / "clean.csv", Line, result.lines)
    _write_csv(out / "rejects.csv", Reject, result.rejects)


def read_clean(path: Path | str) -> list[Line]:
    """Read out/clean.csv back into Lines (the inverse of write_outputs)."""
    with open(path, encoding="utf-8", newline="") as f:
        return [
            Line(
                invoice=row["invoice"],
                line=int(row["line"]),
                vendor_key=row["vendor_key"],
                date=row["date"],
                description=row["description"],
                amount_cents=int(row["amount_cents"]),
            )
            for row in csv.DictReader(f)
        ]
