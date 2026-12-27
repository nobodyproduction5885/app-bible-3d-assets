"""Guard self-test's public stdout receipt without recursively launching the suite.

The injected miniature suite exercises stdout noise and failure evidence only.
It does not replace a full current-source Windows qualification.
"""
from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import sys
import unittest
from unittest.mock import patch

from bible3d import cli


class SelfTestJsonStdoutTests(unittest.TestCase):
    def _run_stubbed_self_test(self, case: unittest.TestCase) -> tuple[int, dict, str, str]:
        test_stdout = io.StringIO()
        test_stderr = io.StringIO()
        # Discovery is substituted ONLY for this CLI invocation. Do not run
        # the suite under test (which would recursively discover this test).
        with patch.object(unittest.defaultTestLoader, "discover",
                          return_value=unittest.TestSuite([case])):
            with redirect_stdout(test_stdout), redirect_stderr(test_stderr):
                exit_code = cli.main(["self-test"])
        raw_stdout = test_stdout.getvalue()
        return exit_code, json.loads(raw_stdout), raw_stdout, test_stderr.getvalue()

    def test_success_retains_test_prints_on_stderr_and_one_stdout_receipt(self):
        class NoisyPass(unittest.TestCase):
            def runTest(self):
                print('{"injected_test_json":true}')
                print("test emitted a diagnostic", file=sys.stderr)
                self.assertTrue(True)

        code, receipt, stdout, stderr = self._run_stubbed_self_test(NoisyPass())
        self.assertEqual(code, 0)
        self.assertEqual(
            receipt,
            {"status": "PASS", "tests": 1, "failures": 0, "errors": 0,
             "skipped": 0, "blender_execution": "NOT_PART_OF_THIS_SUITE"},
        )
        self.assertNotIn("injected_test_json", stdout)
        self.assertIn('{"injected_test_json":true}', stderr)
        self.assertIn("test emitted a diagnostic", stderr)
        self.assertRegex(stderr, r"Ran 1 test in ")
        self.assertIn("OK", stderr)

    def test_failure_retains_prints_and_nonzero_aggregate(self):
        class NoisyFail(unittest.TestCase):
            def runTest(self):
                print('{"injected_failure_json":true}')
                self.fail("intentional synthetic failure")

        code, receipt, stdout, stderr = self._run_stubbed_self_test(NoisyFail())
        self.assertEqual(code, 1)
        self.assertEqual(receipt["status"], "FAIL")
        self.assertEqual(receipt["tests"], 1)
        self.assertEqual(receipt["failures"], 1)
        self.assertEqual(receipt["errors"], 0)
        self.assertEqual(receipt["skipped"], 0)
        self.assertNotIn("injected_failure_json", stdout)
        self.assertIn('{"injected_failure_json":true}', stderr)
        self.assertIn("intentional synthetic failure", stderr)
        self.assertIn("FAILED", stderr)


if __name__ == "__main__":
    unittest.main()
