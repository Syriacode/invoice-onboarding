"""Command line: py -m invoices clean | load | categorize | eval"""

import argparse
from collections.abc import Sequence

import httpx

from invoices.categorize import (
    NEEDS_REVIEW,
    categorize_lines,
    evaluate,
    format_report,
    write_categorized,
)
from invoices.clean import clean, read_clean, write_outputs
from invoices.llm import LLMError, make_client
from invoices.load import LoadError, load
from invoices.money import format_cents


def _add_model_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--provider", choices=["ollama", "fake"], default="ollama")
    parser.add_argument("--model", default="qwen2.5:3b", help="the Ollama model to use")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="invoices")
    commands = parser.add_subparsers(dest="command", required=True)

    clean_cmd = commands.add_parser("clean", help="clean the customer's invoice export")
    clean_cmd.add_argument(
        "path", nargs="?", default="customer/invoices.csv", help="the customer's CSV"
    )
    clean_cmd.add_argument("--out", default="out", help="folder for clean.csv and rejects.csv")

    load_cmd = commands.add_parser("load", help="pay the clean invoices through the ledger")
    load_cmd.add_argument("--ledger", default="http://localhost:8080", help="ledger base URL")
    load_cmd.add_argument("--clean", default="out/clean.csv", help="the cleaned lines to pay")
    load_cmd.add_argument(
        "--accounts", default="out/accounts.json", help="where account name -> id is kept"
    )

    cat_cmd = commands.add_parser("categorize", help="suggest a category for each clean line")
    _add_model_args(cat_cmd)
    cat_cmd.add_argument("--clean", default="out/clean.csv", help="the cleaned lines")
    cat_cmd.add_argument("--out", default="out/categorized.csv", help="where to write the result")

    eval_cmd = commands.add_parser("eval", help="score the model on the bookkeeper's labels")
    _add_model_args(eval_cmd)
    eval_cmd.add_argument(
        "labeled", nargs="?", default="customer/october_labeled.csv", help="lines already labeled"
    )
    return parser


def run_clean(path: str, out: str) -> int:
    result = clean(path)
    write_outputs(result, out)
    total = sum(line.amount_cents for line in result.lines)
    invoices = {line.invoice for line in result.lines}
    print(
        f"{len(result.lines)} clean lines in {len(invoices)} invoices ({format_cents(total)}), "
        f"{len(result.rejects)} rejected, {len(result.duplicates)} exact duplicates dropped"
    )
    for dup in result.duplicates:
        where = f"row {dup.row} {dup.invoice} line {dup.line}"
        print(f"  {where}: dropped, exact duplicate of row {dup.first_row}")
    for reject in result.rejects:
        print(f"  row {reject.row} {reject.invoice} line {reject.line}: {reject.reason}")
    return 0


def run_load(ledger: str, clean_path: str, accounts_path: str) -> int:
    try:
        lines = read_clean(clean_path)
    except FileNotFoundError:
        print(f"stopped: {clean_path} not found; run 'py -m invoices clean' first")
        return 1
    try:
        with httpx.Client(base_url=ledger, timeout=10) as http:
            results = load(lines, http, accounts_path)
    except (LoadError, httpx.HTTPError) as err:
        print(f"stopped: {err}")
        return 1

    for r in results:
        detail = (
            f"{r.http_status}: {r.error}" if r.status == "failed" else f"transfer {r.transfer_id}"
        )
        amount = format_cents(r.amount_cents)
        print(f"{r.invoice:<16} {r.to:<32} {amount:>12}  {r.status:<9} {detail}")
    counts = {s: sum(r.status == s for r in results) for s in ("paid", "replayed", "failed")}
    print(
        f"{len(results)} transfers: {counts['paid']} paid, "
        f"{counts['replayed']} replayed, {counts['failed']} failed"
    )
    return 1 if counts["failed"] else 0


def run_categorize(provider: str, model: str, clean_path: str, out_path: str) -> int:
    try:
        lines = read_clean(clean_path)
    except FileNotFoundError:
        print(f"stopped: {clean_path} not found; run 'py -m invoices clean' first")
        return 1
    try:
        rows = categorize_lines(make_client(provider, model), lines)
    except LLMError as err:
        print(f"stopped: {err}")
        return 1
    write_categorized(rows, out_path)
    for line, category in rows:
        print(f"{line.invoice:<10} line {line.line}  {category:<18} {line.description[:50]}")
    review = sum(category == NEEDS_REVIEW for _, category in rows)
    print(f"{len(rows)} lines categorized, {review} need review")
    return 0


def run_eval(provider: str, model: str, labeled_path: str) -> int:
    try:
        result = evaluate(make_client(provider, model), labeled_path)
    except FileNotFoundError:
        print(f"stopped: {labeled_path} not found")
        return 1
    except LLMError as err:
        print(f"stopped: {err}")
        return 1
    print(format_report(result))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "load":
        return run_load(args.ledger, args.clean, args.accounts)
    if args.command == "categorize":
        return run_categorize(args.provider, args.model, args.clean, args.out)
    if args.command == "eval":
        return run_eval(args.provider, args.model, args.labeled)
    return run_clean(args.path, args.out)
