#!/usr/bin/env python3
"""Check that Verus rejects the rejected reading of decision DC-PRICING-2 (a refuted twin).

The plan's rejected option says a coupon of 10% on 101 cents leaves 91 payable. The approved
specification says 90. This script appends a SPOT asserting 91 to a scratch copy of the crate and
runs `cargo verus verify`: the verifier must reject it. Exit 0 only when it does.
Reuses the scratch copy and Verus environment of mutate-spec.py.
"""
from __future__ import annotations

import importlib.util
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
REFERENCE = HERE.parent
SCRATCH_PARENT = REFERENCE / "evaluation" / "scratch" / "refute-spot"

REFUTED_FN = """pub fn refuted_coupon_101_at_10_percent_is_91() {
    let _discounted = apply_coupon(101, 10);
    assert(_discounted == 91);
}
"""
FAILURE_MESSAGE = "refutation FAILED: Verus accepted the wrong answer (or failed for another reason)"
SUCCESS = "refuted: 1/1 (verifier rejected apply_coupon(101, 10) == 91)"


def _mutate_spec():
    spec = importlib.util.spec_from_file_location("mutate_spec", HERE / "mutate-spec.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def inject(text: str, function: str) -> str:
    """Append `function` inside the file's verus! block, before its closing brace."""
    if "verus!" not in text:
        raise ValueError("no verus! block in the SPOT file")
    name = function.split("(")[0].replace("pub fn ", "").strip()
    if name in text:
        raise ValueError(f"{name} is already present; refusing to inject twice")
    end = text.rstrip()
    if not end.endswith("}"):
        raise ValueError("verus! block is not closed")
    return end[:-1].rstrip() + "\n\n" + function + "\n\n}\n"


SPOT_FILE = "pricing_spots.rs"


def verdict(returncode: int, output: str, name: str) -> str:
    """Success only when Verus failed on an assertion in the SPOT file (not on a compile or name error).

    Verus reports `error: assertion failed` with a location in the SPOT file; it does not print the
    enclosing function name, so the location is what ties the rejection to the injected twin.
    """
    if returncode != 0 and "assertion failed" in output and SPOT_FILE in output:
        return SUCCESS
    return FAILURE_MESSAGE


def main() -> int:
    ms = _mutate_spec()
    scratch = SCRATCH_PARENT / "refuted-coupon-91"
    ms.copy_crate(scratch)
    spots = scratch / "verification" / "spots" / "pricing_spots.rs"
    spots.write_text(inject(spots.read_text(), REFUTED_FN))
    try:
        proc = subprocess.run(["cargo", "verus", "verify"], cwd=scratch, env=ms.verus_env(),
                              capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        print(FAILURE_MESSAGE + ": timeout", flush=True)
        return 1
    output = (proc.stdout or "") + (proc.stderr or "")
    name = "refuted_coupon_101_at_10_percent_is_91"
    message = verdict(proc.returncode, output, name)
    print(message, flush=True)
    if message == FAILURE_MESSAGE:
        print(output[-3000:], file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
