import csv
from pathlib import Path

import pytest

from invoices.clean import clean, parse_date, read_clean, vendor_key, write_outputs

HEADER = "Invoice #,Line,Vendor,Invoice Date,Description,Amount,Status\n"
CUSTOMER_FILE = Path(__file__).parent.parent / "customer" / "invoices.csv"


def write_csv(tmp_path: Path, *rows: str) -> Path:
    """A tiny customer file, with the BOM Excel adds (so every test also checks utf-8-sig)."""
    path = tmp_path / "invoices.csv"
    path.write_text(HEADER + "".join(row + "\n" for row in rows), encoding="utf-8-sig")
    return path


def test_exact_duplicate_is_dropped(tmp_path: Path) -> None:
    row = "INV-1,1,Henry Schein,11/02/2026,Gloves,$10.00,Approved"
    result = clean(write_csv(tmp_path, row, row))
    assert len(result.lines) == 1
    assert result.rejects == []
    assert [(d.row, d.first_row) for d in result.duplicates] == [(3, 2)]


def test_one_bad_line_holds_the_whole_invoice(tmp_path: Path) -> None:
    result = clean(
        write_csv(
            tmp_path,
            "INV-1,1,Henry Schein,11/02/2026,Gloves,$10.00,Approved",
            "INV-1,2,Henry Schein,11/02/2026,Paste,EUR 5.00,Approved",
        )
    )
    assert result.lines == []
    reasons = {reject.row: reject.reason for reject in result.rejects}
    assert reasons[2].startswith("another line of this invoice is held")
    assert reasons[3] == "not a US dollar amount: 'EUR 5.00'"


def test_other_invoices_are_not_held(tmp_path: Path) -> None:
    result = clean(
        write_csv(
            tmp_path,
            "INV-1,1,Henry Schein,11/02/2026,Gloves,EUR 10.00,Approved",
            "INV-2,1,Staples,11/03/2026,Paper,$58.90,Approved",
        )
    )
    assert [line.invoice for line in result.lines] == ["INV-2"]
    assert result.lines[0].amount_cents == 5890
    assert result.lines[0].date == "2026-11-03"


@pytest.mark.parametrize(
    ("name", "key"),
    [
        ("STAPLES INC.", "staples"),
        ("Desert Sky Properties LLC", "desert-sky-properties"),
        ("Henry Schein Inc", "henry-schein"),
        ("Dentrix (Henry Schein One)", "dentrix-henry-schein-one"),
    ],
)
def test_vendor_key(name: str, key: str) -> None:
    assert vendor_key(name) == key


@pytest.mark.parametrize("text", ["11/02/2026", "2026-11-02", "Nov 2, 2026"])
def test_parse_date_formats(text: str) -> None:
    assert parse_date(text).isoformat() == "2026-11-02"


def test_parse_date_refuses_a_day_that_does_not_exist() -> None:
    with pytest.raises(ValueError):
        parse_date("2026-11-31")


def test_write_outputs(tmp_path: Path) -> None:
    result = clean(write_csv(tmp_path, "INV-1,1,Henry Schein,11/02/2026,Gloves,$10.00,Void"))
    write_outputs(result, tmp_path / "out")
    with open(tmp_path / "out" / "rejects.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert rows == [
        {"row": "2", "invoice": "INV-1", "line": "1", "reason": "void: skipped on purpose"}
    ]
    header = (tmp_path / "out" / "clean.csv").read_text(encoding="utf-8").splitlines()[0]
    assert header == "invoice,line,vendor_key,date,description,amount_cents"


def test_read_clean_gives_back_what_write_outputs_wrote(tmp_path: Path) -> None:
    result = clean(CUSTOMER_FILE)
    write_outputs(result, tmp_path / "out")
    assert read_clean(tmp_path / "out" / "clean.csv") == result.lines


def test_real_customer_file() -> None:
    result = clean(CUSTOMER_FILE)
    assert len(result.lines) == 17
    assert [reject.row for reject in result.rejects] == [14, 16, 17, 18, 19, 20, 25, 26]
    assert len(result.duplicates) == 1
    assert len({line.invoice for line in result.lines}) == 13
    assert sum(line.amount_cents for line in result.lines) == 1478110
