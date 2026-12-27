"""Offline negative tests for the standalone Windows lifecycle receipt gate."""
import unittest
from bible3d.io import Error
from scripts.qualify_process_lifecycle import evaluate_case, CASE_SCHEMA

class LifecycleGateTests(unittest.TestCase):
    def setUp(self):
        self.token='a'*32
        self.base={'schema':CASE_SCHEMA, 'scenario':'timeout', 'nonce':self.token,
                   'status':'PASS', 'parent_exited':True, 'descendant_exited':True,
                   'observed_outcome':'TIMEOUT'}

    def test_valid_two_exit_timeout_record(self):
        evaluate_case(self.base,'timeout',self.token)

    def test_valid_two_exit_cancellation_record(self):
        row={**self.base,'scenario':'interrupt','observed_outcome':'SIMULATED_KEYBOARD_INTERRUPT'}
        evaluate_case(row,'interrupt',self.token)

    def test_false_parent_exit_refused(self):
        with self.assertRaises(Error):evaluate_case({**self.base,'parent_exited':False},'timeout',self.token)

    def test_false_descendant_exit_refused(self):
        with self.assertRaises(Error):evaluate_case({**self.base,'descendant_exited':False},'timeout',self.token)

    def test_changed_nonce_refused(self):
        with self.assertRaises(Error):evaluate_case({**self.base,'nonce':'b'*32},'timeout',self.token)

    def test_changed_case_refused(self):
        with self.assertRaises(Error):evaluate_case({**self.base,'scenario':'interrupt'},'timeout',self.token)

    def test_wrong_outcome_refused(self):
        with self.assertRaises(Error):evaluate_case({**self.base,'observed_outcome':'SUCCESS'},'timeout',self.token)

    def test_unqualified_status_refused(self):
        with self.assertRaises(Error):evaluate_case({**self.base,'status':'BLOCKED'},'timeout',self.token)

    def test_missing_receipt_refused(self):
        with self.assertRaises(Error):evaluate_case({},'timeout',self.token)


class InternalCommandTests(unittest.TestCase):
    def test_required_head_propagated_to_same_cli_parser(self):
        from pathlib import Path
        from scripts.qualify_process_lifecycle import internal_case_command, parse_cli
        head = 'a' * 40
        nonce = 'b' * 32
        path = Path.cwd().resolve()
        for kind in ('timeout', 'interrupt'):
            with self.subTest(kind=kind):
                argv = internal_case_command(kind, path / 'blender.exe',
                                             path / 'probe-output', nonce, head)
                self.assertEqual(argv[1], '-B')
                parsed = parse_cli(argv[3:])
                self.assertEqual(parsed.expected_head, head)
                self.assertEqual(parsed.internal_case, kind)
                self.assertEqual(parsed.nonce, nonce)
                self.assertTrue(parsed.out.is_absolute())

    def test_inner_parser_still_requires_head(self):
        import contextlib
        import io
        from pathlib import Path
        from scripts.qualify_process_lifecycle import parse_cli
        path = Path.cwd().resolve()
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit) as ctx:
                parse_cli(['--internal-case','timeout', '--nonce','b'*32,
                           '--blender',str(path / 'blender.exe'),
                           '--out',str(path / 'probe-output')])
        self.assertEqual(ctx.exception.code, 2)

    def test_internal_command_refuses_wrong_nonce_and_head(self):
        from pathlib import Path
        from scripts.qualify_process_lifecycle import internal_case_command
        path = Path.cwd().resolve()
        base = ('timeout', path / 'blender.exe', path / 'probe-output')
        for nonce, head in [('BAD', 'a'*40), ('b'*32, 'BAD')]:
            with self.subTest(nonce=nonce, head=head), self.assertRaises(Error):
                internal_case_command(*base, nonce, head)


class FixtureReadinessTests(unittest.TestCase):
    def test_no_marker_is_not_ready(self):
        import tempfile
        from pathlib import Path
        from scripts.qualify_process_lifecycle import fixture_readiness
        with tempfile.TemporaryDirectory() as temp:
            self.assertEqual(fixture_readiness(Path(temp)), {
                'blender_script_started': False, 'descendant_ready': False,
                'worker_ready': False,
            })

    def test_partial_startup_never_claims_worker_ready(self):
        import tempfile
        from pathlib import Path
        from scripts.qualify_process_lifecycle import fixture_readiness
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / 'blender-started.json').write_text('{}')
            state = fixture_readiness(root)
            self.assertTrue(state['blender_script_started'])
            self.assertFalse(state['descendant_ready'])
            self.assertFalse(state['worker_ready'])

    def test_bounded_lifecycle_budgets_allow_startup_before_timeout(self):
        from scripts.qualify_process_lifecycle import (
            READY_LIMIT_SECONDS, CASE_WORKER_TIMEOUT_SECONDS,
            CASE_SUPERVISOR_TIMEOUT_SECONDS,
        )
        self.assertGreater(CASE_WORKER_TIMEOUT_SECONDS, READY_LIMIT_SECONDS)
        self.assertGreater(CASE_SUPERVISOR_TIMEOUT_SECONDS, CASE_WORKER_TIMEOUT_SECONDS)


if __name__=='__main__':unittest.main()
