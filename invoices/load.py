"""Load the clean invoices into the payments ledger: one idempotent transfer per invoice.

Safe to re-run: every transfer carries an Idempotency-Key built from the invoice number, so the
ledger replays an earlier answer instead of moving money again (R12).
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

import httpx

from invoices.clean import Line

EXTERNAL_ID = 1  # the ledger's "external" account: where money from outside comes from
OPERATING = "desert-bloom:operating"
OPENING_KEY = "desert-bloom:opening-balance"
OPENING_BALANCE_CENTS = 2_000_000  # $20,000.00 (R11)


class LoadError(Exception):
    """The load cannot continue safely; the message says why in plain words."""


@dataclass(frozen=True)
class TransferResult:
    invoice: str  # the invoice number, or "opening balance"
    to: str  # the account name the money went to
    amount_cents: int
    status: str  # "paid" (201), "replayed" (200) or "failed"
    http_status: int
    transfer_id: int | None
    error: str


def _error_text(response: httpx.Response) -> str:
    """The ledger answers errors as {"error": "..."}; fall back to the raw text."""
    try:
        return str(response.json()["error"])
    except (ValueError, KeyError, TypeError):
        return response.text[:200] or response.reason_phrase


class Accounts:
    """name -> ledger id. The API cannot look an account up by name (A3), so we remember them."""

    def __init__(self, http: httpx.Client, path: Path | str) -> None:
        self.http = http
        self.path = Path(path)
        self.ids: dict[str, int] = {}
        if self.path.exists():
            self.ids = json.loads(self.path.read_text(encoding="utf-8"))

    def id_for(self, name: str) -> int:
        if name in self.ids:
            return self.ids[name]
        response = self.http.post("/accounts", json={"name": name})
        if response.status_code == 409:
            raise LoadError(f"account {name!r} exists in the ledger but not in {self.path}")
        if response.status_code != 201:
            detail = f"{response.status_code} {_error_text(response)}"
            raise LoadError(f"could not create account {name!r}: {detail}")
        self.ids[name] = int(response.json()["id"])
        self._save()  # save at once, so a crash never loses an id we were given
        return self.ids[name]

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(self.ids, indent=2, sort_keys=True)
        self.path.write_text(text + "\n", encoding="utf-8")


def _invoice_totals(lines: Sequence[Line]) -> dict[str, tuple[str, int]]:
    """invoice -> (vendor key, total cents), in file order (R12)."""
    vendors: dict[str, str] = {}
    totals: dict[str, int] = {}
    for line in lines:
        vendor = vendors.setdefault(line.invoice, line.vendor_key)
        if vendor != line.vendor_key:
            raise LoadError(
                f"invoice {line.invoice} has lines for two vendors ({vendor} and {line.vendor_key})"
            )
        totals[line.invoice] = totals.get(line.invoice, 0) + line.amount_cents
    return {invoice: (vendors[invoice], total) for invoice, total in totals.items()}


def _transfer(
    http: httpx.Client, key: str, from_id: int, to_id: int, cents: int, invoice: str, to: str
) -> TransferResult:
    response = http.post(
        "/transfers",
        json={"from": from_id, "to": to_id, "amount": cents},  # integer cents (A2)
        headers={"Idempotency-Key": key},  # required (A1)
    )
    if response.status_code in (200, 201):
        status = "paid" if response.status_code == 201 else "replayed"
        return TransferResult(
            invoice, to, cents, status, response.status_code, response.json()["id"], ""
        )
    return TransferResult(
        invoice, to, cents, "failed", response.status_code, None, _error_text(response)
    )


def load(
    lines: Sequence[Line], http: httpx.Client, accounts_file: Path | str
) -> list[TransferResult]:
    """Deposit the opening balance, then pay each invoice once. One result per transfer."""
    invoices = _invoice_totals(lines)
    accounts = Accounts(http, accounts_file)
    # Resolve every account first: a LoadError then happens before any money moves.
    operating_id = accounts.id_for(OPERATING)
    vendor_ids = {vendor: accounts.id_for(f"vendor:{vendor}") for vendor, _ in invoices.values()}

    results = [
        _transfer(
            http,
            OPENING_KEY,
            EXTERNAL_ID,
            operating_id,
            OPENING_BALANCE_CENTS,
            "opening balance",
            OPERATING,
        )
    ]
    for invoice, (vendor, cents) in invoices.items():
        results.append(
            _transfer(
                http,
                f"desert-bloom:{invoice}",
                operating_id,
                vendor_ids[vendor],
                cents,
                invoice,
                f"vendor:{vendor}",
            )
        )
    return results
