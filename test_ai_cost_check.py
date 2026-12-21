"""Black-box checks with synthetic inputs only."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent
PRICE = {"model": "m", "rate": 2}
ROW = {"id": "a", "model": "m", "units": 3, "cost": 6}
FREE = {"model": "m", "rate": 0, "free": True}
ZERO = dict(ROW, cost=0)


class Check(unittest.TestCase):
    def run_cli(self, code, *args, timeout=10):
        run = subprocess.run(
            [sys.executable, "-I", "-B", ROOT / "ai_cost_check.py", *args],
            capture_output=True, timeout=timeout, text=True, encoding="utf-8"
        )
        self.assertNotIn("Traceback", run.stdout + run.stderr)
        self.assertNotIn("canary", (run.stdout + run.stderr).lower())
        self.assertEqual(run.returncode, code)
        if code == 2:
            self.assertEqual(run.stdout, "")
        self.assertEqual(bool(run.stderr), code != 0)
        return run.stdout, run.stderr

    def raw(self, data, code=2):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "canary.json"
            path.write_bytes(data if isinstance(data, bytes) else data.encode())
            return self.run_cli(code, path)

    def check(self, prices=(PRICE,), usage=(ROW,), code=1):
        return self.raw(json.dumps({"prices": prices, "usage": usage}), code)

    def test_examples(self):
        out, _ = self.run_cli(0, ROOT / "examples/pass.json")
        self.assertEqual(out, "PASS rows=3 covered=3 free=1 affected=0\n"
                              "total recorded=0.465 calculated=0.465\n")
        out, err = self.run_cli(1, ROOT / "examples/fail.json")
        self.assertEqual(out, "PARTIAL rows=5 covered=1 free=0 affected=4\n"
                              "subtotal recorded=0.25 calculated=0.25\n")
        for field in ("prices[2].rate", "usage[2].cost", "usage[3].model",
                      "usage[4].model", "usage[5].cost"):
            self.assertIn(field, err)

    def test_documented_model_alias(self):
        alias = "northstar-orbit-v1"
        price = {"model": alias, "rate": 0.125}
        row = {"id": "u1", "model": alias, "units": 3, "cost": 0.375}
        for model, diagnostic in (
            ("northstar/orbit.v1", "supply a valid label"),
            ("northstar-orbit-v2", "unknown or invalid price, supply one valid rate"),
        ):
            with self.subTest(model=model):
                out, err = self.check([price], [dict(row, model=model)], code=1)
                self.assertEqual(out, "PARTIAL rows=1 covered=0 free=0 affected=1\n"
                                      "subtotal recorded=0 calculated=0\n")
                self.assertEqual(err, f"usage[1].model {diagnostic}\n")

        out, err = self.check([price], [row], code=0)
        self.assertEqual(out, "PASS rows=1 covered=1 free=0 affected=0\n"
                              "total recorded=0.375 calculated=0.375\n")
        self.assertEqual(err, "")

    def test_readme_language_links(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        english_link = "[English · Quickstart](#quickstart)"
        german_link = "[Deutsch · Kurzstart](#kurzstart)"
        for heading in ("## Quickstart", "## Kurzstart"):
            self.assertEqual(readme.splitlines().count(heading), 1)
        navigation, _, body = readme.partition("\n## Quickstart\n")
        self.assertIn(english_link, navigation)
        self.assertIn(german_link, navigation)
        _, _, german = body.partition("\n## Kurzstart\n")
        self.assertIn(english_link, german)

    def test_cost_required_even_if_free(self):
        for price in (PRICE, FREE):
            for value in (None, False, -1, "0", "NaN", [], {}):
                out, err = self.check([price], [dict(ROW, cost=value)])
                self.assertIn("covered=0 free=0 affected=1", out)
                self.assertIn("usage[1].cost", err)
            self.check([price], [{"id": "a", "model": "m", "units": 3}])

    def test_explicit_free(self):
        out, _ = self.check([FREE], [ZERO], 0)
        self.assertIn("covered=1 free=1 affected=0", out)
        self.check([FREE], [ROW])
        self.check([PRICE], [ZERO])
        for price in (dict(PRICE, free=True), dict(PRICE, rate=0),
                      dict(FREE, free=False), dict(FREE, free=1),
                      dict(FREE, free="true"), {"model": "m", "free": True}):
            self.check([price], [ZERO])

    def test_bad_rates(self):
        for value in (None, "2", True, -2, [], {}, 10**12):
            out, err = self.check([dict(PRICE, rate=value)])
            self.assertIn("covered=0", out)
            self.assertIn("prices[1].rate", err)

    def test_no_silent_fallback(self):
        for value in ("-0", "0e1", "1e-999999", "0.0000000000000", "9" * 5000):
            for field in ("rate", "cost"):
                doc = json.dumps({"prices": [FREE], "usage": [ZERO]})
                out, err = self.raw(doc.replace(f'"{field}": 0', f'"{field}": {value}'), 1)
                self.assertIn("covered=0 free=0", out)
                self.assertIn("." + field, err)

    def test_nonfinite(self):
        for token in ("NaN", "Infinity", "-Infinity"):
            for field in ("rate", "cost"):
                doc = json.dumps({"prices": [FREE], "usage": [ZERO]})
                _, err = self.raw(doc.replace(f'"{field}": 0', f'"{field}": {token}'))
                self.assertIn("nonfinite", err)

    def test_units_and_labels(self):
        for units in (None, 0, -1, True, 1.5, 3.0, 10**9, "3"):
            self.check(usage=[dict(ROW, units=units)])
        for field in ("id", "model", "units"):
            self.check(usage=[{k: v for k, v in ROW.items() if k != field}])
        for label in ([], "", "a ", "a" * 49, 1, None):
            self.check(usage=[dict(ROW, id=label)])
            self.check([dict(PRICE, model=label)], [dict(ROW, model=label)])

    def test_unknown_and_mismatch(self):
        out, err = self.check(usage=[dict(ROW, model="canary"),
                                     dict(ROW, id="b", cost=5), dict(ROW, id="c")])
        self.assertIn("covered=1 free=0 affected=2", out)
        self.assertIn("subtotal recorded=6 calculated=6", out)
        self.assertIn("usage[1].model", err)
        self.assertIn("usage[2].cost", err)

    def test_unused_invalid_price(self):
        out, _ = self.check([PRICE, {"model": "other"}])
        self.assertIn("PARTIAL rows=1 covered=1 free=0 affected=0", out)
        self.assertIn("subtotal", out)

    def test_duplicate_ids(self):
        for other in (ROW, ZERO, {"id": "a"}):
            out, err = self.check(usage=[ROW, other, dict(ROW, id="b")])
            self.assertIn("covered=1 free=0 affected=2", out)
            self.assertIn("recorded=6 calculated=6", out)
            self.assertEqual(err.count("duplicate"), 2)

    def test_duplicate_prices(self):
        for other in (PRICE, FREE, {"model": "m"}):
            out, err = self.check([PRICE, other])
            self.assertIn("covered=0 free=0 affected=1", out)
            self.assertEqual(err.count("duplicate"), 2)

    def test_duplicate_keys(self):
        for doc in ('{"canary":1,"canary":2}',
                    r'{"prices":[{"rate":0,"r\u0061te":1}],"usage":[]}',
                    '{"usage":[{"cost":0,"cost":2}]}'):
            _, err = self.raw(doc)
            self.assertIn("duplicate JSON key", err)

    def test_document_limits(self):
        for doc in ("{}", "[]", "null", "{canary", b"\xff", "[" * 5000 + "]" * 5000,
                    " " * 1048577, '{"usage":[],"prices":[],"canary":false}'):
            self.raw(doc)
        for bad in (None, [], {}, "canary", [0] * 5001):
            self.check(prices=bad, code=2)
            self.check(usage=bad, code=2)

    @unittest.skipUnless(hasattr(os, "mkfifo"), "requires os.mkfifo to create a POSIX FIFO")
    def test_fifo_without_writer(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "canary.pipe"
            os.mkfifo(path)
            _, err = self.run_cli(2, path, timeout=3)
            self.assertIn("regular file", err)

    def test_directory_input(self):
        with tempfile.TemporaryDirectory() as temp:
            _, err = self.run_cli(2, temp)
            self.assertIn("regular file", err)

    def test_sanitized_errors(self):
        self.run_cli(2)
        self.run_cli(2, "--canary")
        self.run_cli(2, "canary", "canary")
        with tempfile.TemporaryDirectory() as temp:
            self.run_cli(2, Path(temp) / "canary.json")
        out, err = self.check([dict(PRICE, canary="canary"), None],
                              [dict(ROW, canary="canary", cost="canary\n"), []])
        self.assertIn("affected=2", out)
        self.assertIn("remove unexpected fields", err)
        self.assertIn("usage[2]", err)

    def test_exact_precision_and_upper_bound(self):
        base = '{"prices":[{"model":"m","rate":999999999999.999999999999}],"usage":['
        row = ('{"id":"uN","model":"m","units":999999999,'
               '"cost":999999998999999999999.999000000001}')
        data = base + ",".join(row.replace("N", str(i)) for i in range(5000)) + "]}"
        out, _ = self.raw(data, 0)
        self.assertEqual(out.count("4999999994999999999999995.000000005"), 2)
        out, _ = self.raw(base + row.replace("000001}", "000002}") + "]}", 1)
        self.assertIn("covered=0", out)
        self.raw(base + row.replace("999999998999", "9999999998999") + "]}", 1)


if __name__ == "__main__":
    unittest.main()
