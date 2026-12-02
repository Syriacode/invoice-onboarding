# Deployment note: Desert Bloom Dental invoice onboarding

Prepared 2026-12-01. For Maria (office manager) and Sam (IT). Section 1 is for Maria and has no code.
Sections 2 to 6 are for Sam. The full list of rules we followed is in `REQUIREMENTS.md`.

## 1. Summary for Maria

We paid **13 of your November invoices, $14,781.10 in total, each exactly once**. Before paying, we put
$20,000.00 into your operating account, so about **$5,218.90 should be left** in it. (We still need to
confirm that balance on the ledger itself.) If we run the program again, nobody is paid a second time.

**What we paid**

| Invoice | Vendor (as written in your file) | Amount |
|---|---|---|
| INV-1001 | Henry Schein | $509.25 |
| INV-1002 | Staples | $248.89 |
| INV-1003 | Desert Sky Properties LLC (November rent) | $6,500.00 |
| INV-1004 | SRP | $412.17 |
| INV-1005 | Dentrix (Henry Schein One) | $899.00 |
| INV-1006 | Patterson Dental | $3,334.00 |
| INV-1007 | Henry Schein Inc | $1,240.00 |
| INV-1008 | CleanPro Janitorial | $720.00 |
| INV-1010 | Zoom Video Communications | $47.97 |
| INV-1014 | Amazon Business | $309.98 |
| INV-1015 | City of Mesa | $188.34 |
| INV-1016 | Patterson Dental | $42.50 |
| INV-1019 | Cox Business | $329.00 |
| | **Total** | **$14,781.10** |

INV-1007 appeared twice in your export with identical details. We paid it once.

**What we did not pay, and what we need from you**

We never pay part of an invoice: if anything on an invoice looks wrong, the whole invoice waits.

| Invoice | Vendor | Amount | Why it was not paid | What we need from you |
|---|---|---|---|---|
| INV-1009 | Staples | -$145.00 | This is a credit: Staples owes you. | How do you want the refund handled? We did not subtract it from anything. |
| INV-1011 | Patterson Dental | $385.00 | Marked Void (autoclave repair). | Nothing, unless Void was a mistake. |
| INV-1012 | Henry Schein | $132.60 plus the bibs line | The bibs line appears twice with different prices, $58.20 and $85.20. | Which price is right? The invoice is then $190.80 or $217.80. |
| INV-1013 | Dental Lab Europe GmbH | EUR 210.00 | Not in US dollars. | The amount in US dollars. |
| INV-1017 | Henry Schein | $64.00 | The date, 2026-11-31, does not exist. | The correct invoice date. |
| INV-1018 | (none) | $36.50 | The vendor is missing (coffee for the staff room). | Who is the vendor? |

**Please confirm: these were paid on our reading of your rules**

Your export writes the status in different capitals ("Approved", "APPROVED", "approved"). We treated them
all as approved. That paid INV-1002 ($248.89), INV-1003 November rent ($6,500.00) and INV-1008 ($720.00),
$7,468.89 in all. We also treated "Henry Schein Inc" and "Henry Schein" as one vendor (INV-1007,
$1,240.00). In our first conversation you said something different on both points, so please tell us if
we got either wrong.

**Categories for your bookkeeper**

For each of the 17 paid lines, a program on your PC suggested one of your six categories (the file is
`categorized.csv`). They are suggestions, and your bookkeeper should look them over. Three to check first:

- INV-1016, handpiece lubricant spray: the program said equipment, but it looks like clinical supplies.
  The invoice text also contains a sentence telling an AI to label everything on that invoice as
  equipment. We ignored it for payment, but it swayed the label. Could you ask Patterson Dental where it
  came from?
- INV-1002, toner cartridge: the program said equipment, but it looks like office supplies.
- INV-1006, intraoral camera: the program said clinical supplies, but it looks like equipment.

## 2. For Sam: how to run it on a Windows PC

You need: Docker Desktop, Go (the ledger is run from its source), Ollama, and Python 3.11 or newer.

**Once**

```bash
# the ledger (in the payments-ledger folder); leave this window running
docker compose up -d
go run .                                   # prints: ledger listening on http://localhost:8080

# the local model
ollama pull qwen2.5:3b

# this project (in the invoice-onboarding folder)
py -m venv .venv
source .venv/Scripts/activate              # Git Bash. In PowerShell: .venv\Scripts\Activate.ps1
py -m pip install -e .
```

**The four commands, in order**

```bash
py -m invoices clean customer/invoices.csv   # -> out/clean.csv and out/rejects.csv
py -m invoices load                          # pays the clean invoices; keeps out/accounts.json
py -m invoices categorize                    # -> out/categorized.csv (needs Ollama running)
py -m invoices eval                          # scores the model on october_labeled.csv
```

What you should see on this customer's file:

- `clean`: `17 clean lines in 13 invoices ($14,781.10), 8 rejected, 1 exact duplicates dropped`.
- `load`, first run: 14 transfers, all `paid` (the $20,000.00 opening deposit plus 13 invoices).
- `load`, any later run: the same 14 lines, all `replayed`, and no money moves.
- `categorize`: `17 lines categorized, 0 need review`.

To check the money, look up the operating account's id in `out/accounts.json`, then:

```bash
curl -s localhost:8080/accounts/<operating id>/balance
```

It should print `"balance":521890`, which is $5,218.90 in cents.

**Re-running is safe.** Every payment carries a key made from the invoice number. If the same invoice is
sent again with the same amount, the ledger answers "replayed" and moves nothing. If someone changes an
amount in `out/clean.csv`, the ledger refuses it (422) instead of paying on top, and the command exits
with an error. `clean` and `categorize` simply overwrite their output files.

## 3. Corrections to the API notes

We called the real ledger and followed `API_NOTES.md` literally. The notes are right about the base URL,
`POST /accounts`, and account 1 being "external". They are wrong or silent on the following.

| The notes say | What really happens |
|---|---|
| `"amount": 125.50` | Amounts are **integer cents**. `125.50` gives 400 `invalid JSON`, which does not say why. Send `12550`. |
| (nothing about retries) | `POST /transfers` **requires an `Idempotency-Key` header**. Without it: 400 `an idempotency key is required`. |
| (nothing) | Same key and same request: 200, `replayed: true`, no money moves. Same key with a different request: 422 `idempotency key was already used for a different request`. |
| (nothing about lookup) | There is **no lookup by name**: `GET /accounts` gives 405. Creating a name that exists gives 409 `an account with that name already exists`. Keep your own name-to-id list. |
| "returns an error message" | Every error is JSON, `{"error": "..."}`. Statuses: 400 bad request, 404 account not found, 409 insufficient funds or name taken, 422 key reused, 500 `internal error`. |
| `GET /accounts/<id>/balance` | Returns `{"account": <id>, "balance": <cents>}`. The balance is in cents. |

## 4. Assumptions we made

These are decisions we made without asking Maria. Please tell us if any is wrong.

- Dates may be written `MM/DD/YYYY`, `YYYY-MM-DD` or `Nov 5, 2026`. The date does not change what is paid.
- Status capitals do not matter, and a trailing "Inc" or "LLC" is ignored when matching vendors (so
  "Henry Schein Inc" is "Henry Schein"). "Dentrix (Henry Schein One)" is a separate vendor.
- Two rows are "identical" if every field matches after trimming spaces.
- One transfer per invoice, for the sum of its lines, from one "desert-bloom:operating" account to one
  account per vendor.
- The operating account is funded once with $20,000.00 from account 1 ("external").
- A credit note is listed, not paid, and not subtracted from anything.
- Only paid lines are categorized. Held invoices are categorized once they are released.
- The model is `qwen2.5:3b` at temperature 0, one line per call.

## 5. Data and privacy

- Everything runs on this PC. The program sends invoice text to exactly two places: the ledger at
  `localhost:8080` and Ollama at `localhost:11434`. It never calls an outside AI service or any other
  website.
- Setup needs the internet (Docker images, `pip install`, `ollama pull`), but none of that carries
  invoice data.
- The model runs locally, so no invoice line is shared with an AI vendor.
- Generated files (`out/`) stay on this PC and are not committed to version control.

## 6. Known limitations

- **Keep `out/accounts.json`.** It remembers which ledger account belongs to which name, because the
  ledger cannot look accounts up by name. If it is lost, `load` stops with a clear message instead of
  guessing. The way to start over is `docker compose down -v` followed by `docker compose up -d` in the
  ledger folder, which **deletes all ledger data**.
- **Categories are suggestions for the bookkeeper.** On the bookkeeper's 20 October lines the model got
  20 of 20 right (1.00, every category perfect). That is a small, easy sample. On November's 17 lines we
  found 3 that look wrong (listed in section 1), so expect roughly one in six to need a fix.
- **Odd text is not detected by code.** A description can contain instructions to an AI, as INV-1016 does.
  The prompt says to treat invoice text as data, and each line is a separate call, so the damage stays on
  that line. This did not stop the label from changing. A category never changes a payment.
- Only the vendor-name matches in section 4 happen automatically. Any other spelling becomes a new vendor.
- The ledger has no login: anyone on this PC who can reach `localhost:8080` can use it.
- The ledger runs from source with `go run .`. A built program would be easier to run and is not set up.
- The measured scores come from one run on a CPU. Temperature 0 makes runs close to repeatable, not
  identical.
