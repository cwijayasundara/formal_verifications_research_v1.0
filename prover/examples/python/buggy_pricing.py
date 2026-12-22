from proverlib.contracts import ensures, requires


# Seeded defect: free-shipping cutoff is exclusive instead of inclusive.
@requires("total >= 0")
@ensures("result == (0 if total >= 5000 else 500)")
def shipping_fee_exclusive(total: int) -> int:
    return 0 if total > 5000 else 500


# Seeded defect: coupon factor is 101 - percent instead of 100 - percent.
@requires("subtotal >= 0 and percent >= 0 and percent <= 100")
@ensures("result == (subtotal * (100 - percent)) // 100")
def apply_coupon_factor(subtotal: int, percent: int) -> int:
    return (subtotal * (101 - percent)) // 100


# Seeded defect: rounds half up instead of floor.
@requires("subtotal >= 0 and percent >= 0 and percent <= 100")
@ensures("result == (subtotal * (100 - percent)) // 100")
def apply_coupon_round_up(subtotal: int, percent: int) -> int:
    return (subtotal * (100 - percent) + 99) // 100
