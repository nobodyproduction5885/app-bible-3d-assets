"""Failures before the final assertion must remain attributable in Edge receipts."""
import ast
import inspect
import unittest

from bible3d.io import Error
from scripts.qualify_library import CHECK_NAMES, QualificationChecks, main, observe_page


class QualificationReportingTests(unittest.TestCase):
    def test_every_live_check_is_registered_exactly_once(self):
        # Inspect the actual browser flow so a newly added assertion cannot be
        # omitted from the receipt registry, even without Playwright installed.
        calls = [
            node for node in ast.walk(ast.parse(inspect.getsource(main)))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id in ("begin", "check")
        ]
        for method in ("begin", "check"):
            with self.subTest(method=method):
                names = []
                for call in calls:
                    if call.func.id == method:
                        self.assertIsInstance(call.args[0], ast.Constant)
                        self.assertIsInstance(call.args[0].value, str)
                        names.append(call.args[0].value)
                self.assertCountEqual(names, CHECK_NAMES)
                self.assertEqual(len(names), len(set(names)))

    def test_preview_results_use_default_registry_without_masking_failure(self):
        report = {}
        checks = QualificationChecks(report)
        missing = "Missing fixture render has an explicit preview status"
        decoded = "Asset card and revision preview show decoded identical saved PNG"
        checks.begin(missing)
        checks.check(missing, True)
        checks.begin(decoded)
        try:
            raise AssertionError("Revision preview did not decode")
        except AssertionError as exc:
            checks.fail("library UI", exc)
        checks.summarize()
        self.assertEqual(report["failed_check"], decoded)
        self.assertEqual(report["error_type"], "AssertionError")
        self.assertIn("Revision preview did not decode", report["traceback"])
        statuses = {row["check"]: row["status"] for row in report["checks"]}
        self.assertEqual(statuses[missing], "PASS")
        self.assertEqual(statuses[decoded], "FAIL")
        self.assertEqual((report["pass_count"], report["fail_count"], report["count"]), (1, 1, 2))
        self.assertEqual(report["not_run_count"], len(CHECK_NAMES) - 2)

    def test_failed_wait_retains_named_check_traceback_and_unrun_work(self):
        report = {}
        names = ('Clear filters', 'Exact planning navigation', 'Reviewer')
        checks = QualificationChecks(report, names)
        checks.begin(names[0])
        checks.check(names[0], True)
        checks.begin(names[1])
        private_url = 'http://127.0.0.1:1234/private-token/'
        message = 'Expected one record, got six at ' + private_url + ('x' * 1800) + ' END'
        try:
            # Simulate a web-first assertion raising before check(...) is reached.
            raise AssertionError(message)
        except AssertionError as exc:
            checks.fail('library UI', exc, private_url)
        checks.summarize()
        self.assertEqual(report['failed_check'], names[1])
        self.assertEqual(report['stage'], 'library UI')
        self.assertEqual(report['error_type'], 'AssertionError')
        self.assertEqual([row['status'] for row in report['checks']], ['PASS', 'FAIL', 'NOT_RUN'])
        self.assertEqual((report['count'], report['pass_count'], report['fail_count'], report['not_run_count']), (2, 1, 1, 1))
        self.assertIn('Expected one record, got six', report['traceback'])
        self.assertIn('test_failed_wait_retains_named_check_traceback_and_unrun_work', report['traceback'])
        self.assertTrue(report['error'].endswith(' END'))
        self.assertNotIn(private_url, report['error'] + report['traceback'])

    def test_boolean_failure_is_recorded_without_promoting_later_check(self):
        report = {}
        checks = QualificationChecks(report, ('Navigation', 'Review'))
        checks.begin('Navigation')
        try:
            checks.check('Navigation', False)
        except Error as exc:
            checks.fail('library UI', exc)
        checks.summarize()
        self.assertEqual(report['status'], 'FAIL')
        self.assertEqual(report['pass_count'], 0)
        self.assertEqual([row['status'] for row in report['checks']], ['FAIL', 'NOT_RUN'])

    def test_browser_launch_failure_keeps_ui_checks_unrun(self):
        report = {}
        checks = QualificationChecks(report, ('Navigation',))
        checks.fail('Edge navigation', RuntimeError('Browser unavailable'))
        checks.summarize()
        self.assertEqual(report['status'], 'BLOCKED')
        self.assertEqual(report['count'], 0)
        self.assertEqual(report['not_run_count'], 1)

    def test_library_and_popup_errors_share_redacted_console_evidence(self):
        class Page:
            def __init__(self, url):
                self.url = url
                self.handlers = {}

            def on(self, event, callback):
                self.handlers[event] = callback

        class Message:
            type = 'error'
            text = 'Failed request to http://127.0.0.1:1234/private-token/runs/1/'
            location = {'url': 'http://127.0.0.1:1234/private-token/favicon.ico',
                        'lineNumber': 7, 'columnNumber': 12}

        private_url = 'http://127.0.0.1:1234/private-token/'
        messages = []
        library = Page(private_url)
        popup = Page(private_url + 'runs/1/')
        for page in (library, popup):
            observe_page(page, messages, private_url)
        library.handlers['console'](Message())
        popup.handlers['pageerror'](RuntimeError('Reviewer exception'))
        self.assertEqual([message['type'] for message in messages], ['error', 'pageerror'])
        self.assertEqual(messages[0]['location'], {'url': '<private library URL>favicon.ico',
                                                 'lineNumber': 7, 'columnNumber': 12})
        self.assertEqual(messages[1]['page'], '<private library URL>runs/1/')
        self.assertNotIn(private_url, str(messages))


if __name__ == '__main__':
    unittest.main()
