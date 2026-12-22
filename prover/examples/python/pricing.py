from proverlib.contracts import ensures, requires


@requires("subtotal >= 0 and percent >= 0 and percent <= 100")
@ensures("result == (subtotal * (100 - percent)) // 100")
def apply_coupon(subtotal: int, percent: int) -> int:
    return (subtotal * (100 - percent)) // 100


@requires("total >= 0")
@ensures("result == (0 if total >= 5000 else 500)")
def shipping_fee(total: int) -> int:
    return 0 if total >= 5000 else 500


@requires("subtotal >= 0 and percent >= 0 and percent <= 100")
@ensures("result == apply_coupon(subtotal, percent) + shipping_fee(apply_coupon(subtotal, percent))")
def order_total(subtotal: int, percent: int) -> int:
    discounted = apply_coupon(subtotal, percent)
    fee = shipping_fee(discounted)
    return discounted + fee
