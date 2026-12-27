"""Offline regression: real Edge library qualification must respect strict CSP.

The application forbids unsafe-eval. Waits must use Playwright's web-first
locator assertions, never JavaScript-string polling or evaluated DOM width.
"""
import ast
import inspect
import unittest

from bible3d.io import Error
from scripts import qualify_library


class LibraryCSPRegression(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = inspect.getsource(qualify_library)
        cls.calls = [
            node.func.attr
            for node in ast.walk(ast.parse(cls.source))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
        ]

    def test_no_eval_based_browser_polling(self):
        self.assertNotIn('wait_for_function', self.calls)
        self.assertNotIn('evaluate', self.calls)

    def test_status_waits_use_web_first_locator_assertions(self):
        self.assertGreaterEqual(self.calls.count('to_contain_text'), 2)

    def test_screenshot_width_reads_header_not_evaluated_script(self):
        for width in (1300, 390):
            with self.subTest(width=width):
                fake_header = (
                    bytes((137, 80, 78, 71, 13, 10, 26, 10))
                    + (13).to_bytes(4, 'big') + b'IHDR'
                    + width.to_bytes(4, 'big') + (880).to_bytes(4, 'big')
                )
                self.assertEqual(qualify_library.screenshot_width(fake_header), width)

    def test_invalid_screenshot_refused(self):
        with self.assertRaises(Error):
            qualify_library.screenshot_width(b'not a PNG')
        too_wide = (
            bytes((137, 80, 78, 71, 13, 10, 26, 10))
            + (13).to_bytes(4, 'big') + b'IHDR'
            + (20_000).to_bytes(4, 'big') + (880).to_bytes(4, 'big')
        )
        with self.assertRaises(Error):
            qualify_library.screenshot_width(too_wide)

    def test_strict_csp_gate_and_both_mobile_desktop_checks_remain(self):
        for text in ("default-src 'none'", "No desktop horizontal overflow",
                     "No mobile horizontal overflow", "12 planning records matched",
                     "Existing reviewer opens exact real run"):
            with self.subTest(text=text):
                self.assertIn(text, self.source)


if __name__ == '__main__':
    unittest.main()
