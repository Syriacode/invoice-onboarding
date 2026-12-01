# Payments API: integration notes

(From the sales kickoff deck. Ask your engineer for details.)

Base URL: http://localhost:8080

## Accounts

POST /accounts with {"name": "..."} creates an account and returns its id.
Account 1 is "external": money that comes from outside the ledger.

## Payments

POST /transfers with {"from": <account id>, "to": <account id>, "amount": <payment amount, e.g. 125.50>}
moves money from one account to another.

GET /accounts/<id>/balance returns the balance.

If something goes wrong, the API returns an error message.
