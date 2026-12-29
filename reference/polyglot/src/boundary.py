"""Untyped request text becomes cart input here; everything past this point is proved."""
import json
from typing import List, Optional

from cart import amount_due

MAX_PRICE_CENTS = 100_000_000
MAX_ITEMS = 1_000


def _parse_json(raw: str) -> object:
    try:
        return json.loads(raw)
    except (ValueError, RecursionError):
        return None


def _whole(value: object, maximum: int) -> Optional[int]:
    """JSON has one number type, so 1.0 is a whole number here, as it is in the TypeScript client."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if isinstance(value, float):
        if not value.is_integer():
            return None
        value = int(value)
    return value if 0 <= value <= maximum else None


# TRUSTED: JSON parsing and type checks run outside the proof, which assumes a list of whole numbers
# TRUSTED-TEST: tests/test_cart.py::test_boundary_accepts_only_whole_prices_in_range
def parse_prices(raw: str) -> Optional[List[int]]:
    value = _parse_json(raw)
    if not isinstance(value, list) or len(value) > MAX_ITEMS:
        return None
    prices = [_whole(p, MAX_PRICE_CENTS) for p in value]
    return None if None in prices else prices  # type: ignore[return-value]


# TRUSTED: the coupon percent is checked here, outside the proof, which assumes a whole number from 0 to 100
# TRUSTED-TEST: tests/test_cart.py::test_boundary_accepts_only_whole_percents
def parse_percent(raw: str) -> Optional[int]:
    return _whole(_parse_json(raw), 100)


def checkout(raw_prices: str, raw_percent: str) -> Optional[int]:
    """The amount to pay for request text, or None when any part of it is refused."""
    prices, percent = parse_prices(raw_prices), parse_percent(raw_percent)
    return None if prices is None or percent is None else amount_due(prices, percent)
