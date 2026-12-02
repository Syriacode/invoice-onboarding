import json
from pathlib import Path

import httpx
import pytest

from invoices.clean import Line
from invoices.load import LoadError, load


class FakeLedger:
    """A small stand-in for the Go ledger that follows its real rules."""

    def __init__(self) -> None:
        self.accounts: dict[str, int] = {"external": 1}
        self.transfers: list[dict] = []
        self.requests_by_key: dict[str, tuple[tuple[int, int, int], dict]] = {}

    def handler(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if request.url.path == "/accounts":
            name = body["name"]
            if name in self.accounts:
                return httpx.Response(
                    409, json={"error": "an account with that name already exists"}
                )
            self.accounts[name] = len(self.accounts) + 1
            return httpx.Response(201, json={"id": self.accounts[name], "name": name})
        if request.url.path == "/transfers":
            key = request.headers.get("Idempotency-Key")
            if not key:
                return httpx.Response(400, json={"error": "an idempotency key is required"})
            if not isinstance(body["amount"], int):
                return httpx.Response(400, json={"error": "invalid JSON"})
            asked = (body["from"], body["to"], body["amount"])
            if key in self.requests_by_key:
                first, transfer = self.requests_by_key[key]
                if first != asked:
                    message = "idempotency key was already used for a different request"
                    return httpx.Response(422, json={"error": message})
                return httpx.Response(200, json={**transfer, "replayed": True})
            transfer = {"id": len(self.transfers) + 1, "from": asked[0], "to": asked[1]}
            transfer |= {"amount": asked[2], "replayed": False}
            self.transfers.append(transfer)
            self.requests_by_key[key] = (asked, transfer)
            return httpx.Response(201, json=transfer)
        return httpx.Response(404, json={"error": "not found"})

    def client(self) -> httpx.Client:
        # The client thinks it talks HTTP; the handler function answers instead.
        return httpx.Client(transport=httpx.MockTransport(self.handler), base_url="http://ledger")


def make_line(invoice: str, vendor: str, cents: int, number: int = 1) -> Line:
    return Line(
        invoice=invoice,
        line=number,
        vendor_key=vendor,
        date="2026-11-02",
        description="test",
        amount_cents=cents,
    )


LINES = [
    make_line("INV-1", "henry-schein", 41280, 1),
    make_line("INV-1", "henry-schein", 9645, 2),
    make_line("INV-2", "staples", 5890),
]


def test_one_transfer_per_invoice_in_cents(tmp_path: Path) -> None:
    ledger = FakeLedger()
    accounts_file = tmp_path / "accounts.json"
    results = load(LINES, ledger.client(), accounts_file)

    assert [r.status for r in results] == ["paid", "paid", "paid"]
    assert [t["amount"] for t in ledger.transfers] == [2_000_000, 50925, 5890]
    assert all(type(t["amount"]) is int for t in ledger.transfers)
    assert set(ledger.requests_by_key) == {
        "desert-bloom:opening-balance",
        "desert-bloom:INV-1",
        "desert-bloom:INV-2",
    }
    ids = json.loads(accounts_file.read_text(encoding="utf-8"))
    assert set(ids) == {"desert-bloom:operating", "vendor:henry-schein", "vendor:staples"}
    # The opening deposit comes from external (1); invoices are paid from the operating account.
    assert ledger.transfers[0]["from"] == 1
    assert [t["from"] for t in ledger.transfers[1:]] == [ids["desert-bloom:operating"]] * 2
    assert ledger.transfers[1]["to"] == ids["vendor:henry-schein"]


def test_running_twice_pays_once(tmp_path: Path) -> None:
    ledger = FakeLedger()
    accounts_file = tmp_path / "accounts.json"
    load(LINES, ledger.client(), accounts_file)
    after_first_run = len(ledger.transfers)

    second = load(LINES, ledger.client(), accounts_file)

    assert [r.status for r in second] == ["replayed", "replayed", "replayed"]
    assert len(ledger.transfers) == after_first_run


def test_a_changed_amount_comes_back_failed_with_422(tmp_path: Path) -> None:
    ledger = FakeLedger()
    accounts_file = tmp_path / "accounts.json"
    load(LINES, ledger.client(), accounts_file)
    changed = [make_line("INV-1", "henry-schein", 41290, 1), *LINES[1:]]

    results = load(changed, ledger.client(), accounts_file)

    by_invoice = {r.invoice: r for r in results}
    assert by_invoice["INV-1"].status == "failed"
    assert by_invoice["INV-1"].http_status == 422
    assert "already used" in by_invoice["INV-1"].error
    assert by_invoice["INV-2"].status == "replayed"
    assert len(ledger.transfers) == 3  # nothing new was paid


def test_an_account_missing_from_the_file_stops_the_load(tmp_path: Path) -> None:
    ledger = FakeLedger()
    accounts_file = tmp_path / "accounts.json"
    load(LINES, ledger.client(), accounts_file)
    accounts_file.unlink()  # the ledger still has the accounts, but we forgot their ids

    with pytest.raises(LoadError, match="exists in the ledger but not in"):
        load(LINES, ledger.client(), accounts_file)
    assert len(ledger.transfers) == 3
