import tempfile
import unittest

from proverlib.cache import Cache
from proverlib.checker import cache_key, check_functions
from proverlib.py_frontend import parse_source

CALLEE_SRC = """
@requires("x >= 0")
@ensures("result == 5")
def callee(x: int) -> int:
    return 5


@requires("x >= 0")
@ensures("result == 5")
def caller(x: int) -> int:
    return callee(x)


@ensures("result == x")
def unrelated(x: int) -> int:
    return x
"""


def parse(src):
    return parse_source(src, "t.py")


class CacheTests(unittest.TestCase):
    def test_second_run_hits_cache(self):
        functions, diags = parse(CALLEE_SRC)
        with tempfile.TemporaryDirectory() as tmp:
            r1, d1 = check_functions(functions, diags, cache_dir=tmp, use_cache=True)
            self.assertEqual(d1, [])
            self.assertTrue(all(r["status"] == "proved" for r in r1), r1)
            self.assertTrue(all(r["cache"] == "miss" for r in r1), r1)
            r2, d2 = check_functions(functions, diags, cache_dir=tmp, use_cache=True)
            self.assertEqual(d2, [])
            self.assertTrue(all(r["status"] == "proved" for r in r2), r2)
            self.assertTrue(all(r["cache"] == "hit" for r in r2), r2)
            by_name = {r["name"]: r for r in r2}
            self.assertEqual(by_name["caller"]["hash"], function_hash(functions, "caller"))

    def test_unrelated_change_keeps_cache_and_body_change_respects_opacity(self):
        functions, diags = parse(CALLEE_SRC)
        with tempfile.TemporaryDirectory() as tmp:
            check_functions(functions, diags, cache_dir=tmp, use_cache=True)
            by_name = {f["name"]: f for f in functions}
            # Move callee body to another contract-satisfying body: opaque caller key unchanged.
            changed = dict(by_name["callee"])
            changed["body"] = {"kind": "bin", "op": "+", "left": {"kind": "int", "value": 2}, "right": {"kind": "int", "value": 3}}
            functions_changed = [changed, by_name["caller"], by_name["unrelated"]]
            fns2 = {f["name"]: f for f in functions_changed}
            key_before = cache_key(by_name["caller"], {f["name"]: f for f in functions}, set())
            key_after = cache_key(by_name["caller"], fns2, set())
            self.assertEqual(key_before, key_after)
            # With unfold, body change invalidates the caller key.
            key_unfold_before = cache_key(by_name["caller"], {f["name"]: f for f in functions}, {"callee"})
            key_unfold_after = cache_key(by_name["caller"], fns2, {"callee"})
            self.assertNotEqual(key_unfold_before, key_unfold_after)
            # Contract change invalidates caller key both opaque and unfolded.
            changed_contract = dict(by_name["callee"])
            changed_contract["ensures"] = [
                {"kind": "bin", "op": "==", "left": {"kind": "var", "name": "result"}, "right": {"kind": "int", "value": 5}}
            ]
            # same ensure -> same hash; make a genuinely different contract:
            changed_contract["ensures"] = [
                {"kind": "bin", "op": ">=", "left": {"kind": "var", "name": "result"}, "right": {"kind": "int", "value": 5}}
            ]
            fns3 = {"callee": changed_contract, "caller": by_name["caller"], "unrelated": by_name["unrelated"]}
            self.assertNotEqual(key_before, cache_key(by_name["caller"], fns3, set()))
            self.assertNotEqual(
                cache_key(by_name["caller"], {f["name"]: f for f in functions}, {"callee"}),
                cache_key(by_name["caller"], fns3, {"callee"}),
            )
            # Changed function itself misses and re-proves; unrelated remains hit.
            r2, _ = check_functions(functions_changed, [], cache_dir=tmp, use_cache=True)
            by_name_r2 = {r["name"]: r for r in r2}
            self.assertEqual(by_name_r2["caller"]["cache"], "hit")
            self.assertEqual(by_name_r2["callee"]["cache"], "miss")
            self.assertEqual(by_name_r2["unrelated"]["cache"], "hit")

    def test_unrelated_change_keeps_unrelated_cache(self):
        functions, diags = parse(CALLEE_SRC)
        with tempfile.TemporaryDirectory() as tmp:
            check_functions(functions, diags, cache_dir=tmp, use_cache=True)
            by_name = {f["name"]: f for f in functions}
            changed = dict(by_name["unrelated"])
            changed["body"] = {
                "kind": "bin",
                "op": "+",
                "left": {"kind": "var", "name": "x"},
                "right": {"kind": "int", "value": 0},
            }
            fns_changed = [by_name["callee"], by_name["caller"], changed]
            r2, _ = check_functions(fns_changed, [], cache_dir=tmp, use_cache=True)
            by_name_r2 = {r["name"]: r for r in r2}
            self.assertEqual(by_name_r2["caller"]["cache"], "hit")
            self.assertEqual(by_name_r2["unrelated"]["cache"], "miss")
            self.assertEqual(by_name_r2["unrelated"]["status"], "proved")

    def test_counterexamples_are_not_cached(self):
        source = """
@requires("total >= 0")
@ensures("result == (0 if total >= 5000 else 500)")
def shipping_fee(total: int) -> int:
    return 0 if total > 5000 else 500
"""
        functions, diags = parse(source)
        with tempfile.TemporaryDirectory() as tmp:
            r1, _ = check_functions(functions, diags, cache_dir=tmp, use_cache=True)
            self.assertEqual(r1[0]["status"], "counterexample")
            self.assertEqual(r1[0]["cache"], "miss")
            r2, _ = check_functions(functions, diags, cache_dir=tmp, use_cache=True)
            self.assertEqual(r2[0]["status"], "counterexample")
            self.assertEqual(r2[0]["cache"], "miss")

    def test_cache_round_trip_and_corrupt_entry(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Cache(tmp)
            self.assertIsNone(cache.get("missing"))
            cache.put("abc", {"status": "proved"})
            self.assertEqual(cache.get("abc"), {"key": "abc", "record": {"status": "proved"}})
            with open(f"{tmp}/abc.json", "w") as handle:
                handle.write("not json")
            self.assertIsNone(cache.get("abc"))


def function_hash(functions, name):
    from proverlib.ir import function_decl_hash

    return function_decl_hash({f["name"]: f for f in functions}[name])


if __name__ == "__main__":
    unittest.main()
