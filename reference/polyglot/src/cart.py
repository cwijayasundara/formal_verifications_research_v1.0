"""Cart totals in whole cents. Contracts are read by Nagini and do nothing at run time."""
from typing import List

from nagini_contracts.contracts import *
from nagini_contracts.obligations import MustTerminate

FREE_SHIPPING_CENTS = 5000
SHIPPING_CENTS = 500


@Pure
def sum_of(prices: PSeq[int]) -> int:
    """Specification only: the sum of a sequence of prices."""
    Decreases(len(prices))
    return 0 if len(prices) == 0 else sum_of(prices.take(len(prices) - 1)) + prices[len(prices) - 1]


def subtotal(prices: List[int]) -> int:
    Requires(Acc(list_pred(prices), 1 / 4))
    Requires(MustTerminate(len(prices) + 2))
    Requires(Forall(int, lambda i: (Implies(0 <= i and i < len(prices), prices[i] >= 0), [[prices[i]]])))
    Ensures(Acc(list_pred(prices), 1 / 4))
    Ensures(Result() == sum_of(ToSeq(prices)))
    Ensures(Result() >= 0)
    total = 0
    i = 0
    while i < len(prices):
        Invariant(Acc(list_pred(prices), 1 / 4))
        Invariant(MustTerminate(len(prices) - i + 1))
        Invariant(0 <= i and i <= len(prices))
        Invariant(Forall(int, lambda k: (Implies(0 <= k and k < len(prices), prices[k] >= 0), [[prices[k]]])))
        Invariant(total == sum_of(ToSeq(prices).take(i)))
        Invariant(total >= 0)
        Assert(ToSeq(prices).take(i + 1).take(i) == ToSeq(prices).take(i))
        total += prices[i]
        i += 1
    Assert(ToSeq(prices).take(len(prices)) == ToSeq(prices))
    return total


def apply_coupon(subtotal_cents: int, percent: int) -> int:
    Requires(MustTerminate(1))
    Requires(subtotal_cents >= 0)
    Requires(0 <= percent and percent <= 100)
    Ensures(Result() == subtotal_cents * (100 - percent) // 100)
    Ensures(0 <= Result() and Result() <= subtotal_cents)
    return subtotal_cents * (100 - percent) // 100


def shipping_fee(total_cents: int) -> int:
    Requires(MustTerminate(1))
    Requires(total_cents >= 0)
    Ensures(Implies(total_cents >= 5000, Result() == 0))
    Ensures(Implies(total_cents < 5000, Result() == 500))
    return 0 if total_cents >= FREE_SHIPPING_CENTS else SHIPPING_CENTS


def amount_due(prices: List[int], percent: int) -> int:
    Requires(Acc(list_pred(prices), 1 / 2))
    Requires(MustTerminate(len(prices) + 3))
    Requires(Forall(int, lambda i: (Implies(0 <= i and i < len(prices), prices[i] >= 0), [[prices[i]]])))
    Requires(0 <= percent and percent <= 100)
    Ensures(Acc(list_pred(prices), 1 / 2))
    Ensures(Implies(len(prices) == 0, Result() == 0))
    Ensures(Implies(len(prices) > 0 and sum_of(ToSeq(prices)) * (100 - percent) // 100 >= 5000,
                    Result() == sum_of(ToSeq(prices)) * (100 - percent) // 100))
    Ensures(Implies(len(prices) > 0 and sum_of(ToSeq(prices)) * (100 - percent) // 100 < 5000,
                    Result() == sum_of(ToSeq(prices)) * (100 - percent) // 100 + 500))
    if len(prices) == 0:
        return 0
    discounted = apply_coupon(subtotal(prices), percent)
    return discounted + shipping_fee(discounted)
