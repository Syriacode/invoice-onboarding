"""Command line: py -m invoices clean customer/invoices.csv"""

import argparse
from collections.abc import Sequence

from invoices.clean import clean, write_outputs
from invoices.money import format_cents


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="invoices")
    commands = parser.add_subparsers(dest="command", required=True)
    clean_cmd = commands.add_parser("clean", help="clean the customer's invoice export")
    clean_cmd.add_argument(
        "path", nargs="?", default="customer/invoices.csv", help="the customer's CSV"
    )
    clean_cmd.add_argument("--out", default="out", help="folder for clean.csv and rejects.csv")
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


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return run_clean(args.path, args.out)
