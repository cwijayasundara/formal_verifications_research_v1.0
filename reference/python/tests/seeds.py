"""Seeds for the randomized tests.

Pull requests use the fixed defaults. The nightly job sets PROP_SEED, FUZZ_SEED
and DST_START so that each night explores new inputs; setting the same values
locally replays that night.
"""

import os

from hypothesis import seed, settings


def prop_seed() -> int:
    return int(os.environ.get("PROP_SEED", "42"))


def fuzz_seed() -> int:
    return int(os.environ.get("FUZZ_SEED", "1"))


def dst_start() -> int:
    return int(os.environ.get("DST_START", "0"))


def announce(name: str, value: int) -> int:
    """Print the seed a test is about to use, so that a failure can be replayed."""
    print(f"{name}={value}", flush=True)
    return value


def fixed(test):
    """Run a Hypothesis property from PROP_SEED, with no saved examples."""
    bounded = settings(database=None, max_examples=200)(test)
    return seed(announce("PROP_SEED", prop_seed()))(bounded)
