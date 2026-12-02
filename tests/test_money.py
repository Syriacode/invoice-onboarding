import pytest

from invoices.money import format_cents, parse_amount


@pytest.mark.parametrize(
    ("raw", "cents"),
    [
        ("$1,234.50", 123450),  # strip $ and commas
        (" $19.99 ", 1999),  # strip surrounding spaces
        ("$58.9", 5890),  # one decimal digit is padded: .9 means 90 cents
        ("(145.00)", -14500),  # accounting style: brackets mean negative
        ("$1,240", 124000),  # no cents part at all
    ],
)
def test_parse_amount(raw: str, cents: int) -> None:
    assert parse_amount(raw) == cents


@pytest.mark.parametrize(
    "raw",
    [
        "EUR 210.00",  # letters left after stripping the $
        "",  # nothing to parse
        "12.345",  # three decimals: not a cent amount
        "1.2.3",  # two dots
        "abc",
    ],
)
def test_parse_amount_refuses(raw: str) -> None:
    with pytest.raises(ValueError):
        parse_amount(raw)


def test_float_loses_a_cent() -> None:
    # Why money is never a float: 19.99 * 100 is 1998.9999999999998, and int() cuts it to 1998.
    assert int(float("19.99") * 100) == 1998


@pytest.mark.parametrize(
    ("cents", "text"),
    [
        (123450, "$1,234.50"),
        (-14500, "-$145.00"),
    ],
)
def test_format_cents(cents: int, text: str) -> None:
    assert format_cents(cents) == text
