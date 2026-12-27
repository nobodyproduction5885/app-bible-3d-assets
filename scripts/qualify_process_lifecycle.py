"""Qualified Windows Blender worker process-lifecycle probe (owner-only fixtures).

Tests actual run_worker with Blender and a bounded test-owned child process.
Never kills by process name, PID, or global enumeration. Only its private Job
Object can terminate the processes it successfully attached.
"""
from __future__ import annotations
import argparse
import ctypes
from ctypes import wintypes
from datetime import datetime, timezone
import _thread
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time
import uuid

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bible3d.io import Error, fresh_dir, load, ordinary, write_json
from bible3d.process import Cancelled, probe, run_worker
from scripts.qualify_windows import preflight

STATUS_SCHEMA = 'bible3d.process-lifecycle/1'
CASE_SCHEMA = 'bible3d.process-case/1'

# These are qualification budgets, not production worker defaults. The prior
# 12-second monitor/15-second timeout could expire before cold Blender startup
# and descendant readiness; that observed case did not test process cleanup.
READY_LIMIT_SECONDS = 35
CASE_WORKER_TIMEOUT_SECONDS = 45
CASE_SUPERVISOR_TIMEOUT_SECONDS = 75


def fixture_readiness(root: Path) -> dict[str, bool]:
    """Inspectable stage markers, never evidence of cleanup by themselves."""
    return {
        'blender_script_started': (root / 'blender-started.json').is_file(),
        'descendant_ready': (root / 'descendant-ready.json').is_file(),
        'worker_ready': (root / 'worker-ready.json').is_file(),
    }



def evaluate_case(receipt: dict, scenario: str, nonce: str) -> None:
    if not isinstance(receipt, dict) or receipt.get('schema') != CASE_SCHEMA:
        raise Error('Missing or invalid process-case receipt')
    if receipt.get('scenario') != scenario or receipt.get('nonce') != nonce:
        raise Error('Process-case baseline mismatch')
    if receipt.get('status') != 'PASS' or receipt.get('parent_exited') is not True or receipt.get('descendant_exited') is not True:
        raise Error('Process case did not establish both owned exits')
    if receipt.get('observed_outcome') != ('TIMEOUT' if scenario == 'timeout' else 'SIMULATED_KEYBOARD_INTERRUPT'):
        raise Error('Unexpected process-lifecycle outcome')


class WindowsProcessHandles:
    """Read-only handles captured while processes are live; no PID-based kill."""
    def __init__(self):
        if os.name != 'nt':
            raise Error('Windows process handle inspection requires Windows')
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        self.kernel.OpenProcess.restype = wintypes.HANDLE
        self.kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self.kernel.WaitForSingleObject.restype = wintypes.DWORD
        self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        self.kernel.CloseHandle.restype = wintypes.BOOL
        self.handles = {}

    def capture(self, label: str, pid: int) -> None:
        if type(pid) is not int or not 1 <= pid <= 0xFFFFFFFF or label in self.handles:
            raise Error('Invalid fixture PID/label')
        # SYNCHRONIZE only. Do not acquire PROCESS_TERMINATE or mutate other processes.
        handle = self.kernel.OpenProcess(0x00100000, False, pid)
        if not handle:
            raise Error(f'Cannot capture live test-owned {label} handle')
        self.handles[label] = handle
        if self.kernel.WaitForSingleObject(handle, 0) != 0x00000102:
            raise Error(f'Fixture {label} already exited before cancellation probe')

    def assert_exited(self, label: str) -> None:
        if label not in self.handles:
            raise Error(f'No live handle observed for {label}')
        if self.kernel.WaitForSingleObject(self.handles[label], 5000) != 0:
            raise Error(f'Owned {label} did not terminate within five seconds')

    def close(self) -> None:
        for handle in self.handles.values():
            self.kernel.CloseHandle(handle)
        self.handles.clear()



def internal_case_command(scenario: str, blender: Path, output: Path,
                          nonce: str, expected_head: str) -> list[str]:
    """Construct one exact CLI invocation; never shell-dispatch the fixture."""
    if scenario not in ('timeout', 'interrupt'):
        raise Error('Unsupported internal case')
    if not re.fullmatch(r'[a-f0-9]{32}', nonce):
        raise Error('Invalid internal case token')
    if not re.fullmatch(r'[a-f0-9]{40}', expected_head):
        raise Error('Invalid exact source revision')
    if not blender.is_absolute() or not output.is_absolute():
        raise Error('Internal case paths must be absolute')
    return [sys.executable, '-B', str(Path(__file__).resolve()),
            '--expected-head', expected_head,
            '--internal-case', scenario, '--blender', str(blender),
            '--out', str(output), '--nonce', nonce]


def internal_case(scenario: str, output: Path, blender: Path,
                  nonce: str, expected_head: str) -> int:
    if os.name != 'nt' or scenario not in ('timeout', 'interrupt'):
        raise Error('Unsupported internal Windows probe')
    # Child invocation must independently attest the exact clean source before
    # it creates an evidence directory or executes the disposable Blender code.
    preflight(expected_head, ordinary(output))
    out = fresh_dir(output)
    receipt = {'schema': CASE_SCHEMA, 'status': 'FAIL', 'scenario': scenario, 'nonce': nonce,
               'parent_exited': False, 'descendant_exited': False,
               'scope': 'actual Blender run_worker; post-attachment child only; no physical Ctrl+C'}
    handles = WindowsProcessHandles()
    seen = threading.Event()
    errors = []
    cancelled = threading.Event()
    fixture = ROOT / 'scripts/fixtures/lifecycle_probe.py'
    write_json(out / 'probe-job.json', {'host_python': str(Path(sys.executable).resolve()),
                                       'evidence_root': str(out), 'nonce': nonce})

    def monitor():
        deadline = time.monotonic() + READY_LIMIT_SECONDS
        try:
            while not (out / 'worker-ready.json').is_file():
                if cancelled.is_set() or time.monotonic() >= deadline:
                    raise Error(
                        'Fixture readiness not established before deadline: '
                        + str(fixture_readiness(out))
                        + '; review retained Blender/descendant startup logs'
                    )
                time.sleep(.05)
            data = load(out / 'worker-ready.json')
            child = load(out / 'descendant-ready.json')
            if data.get('nonce') != nonce or data.get('descendant_pid') != child.get('pid') or data.get('worker_pid') == child.get('pid'):
                raise Error('Fixture identity mismatch')
            handles.capture('blender', data['worker_pid'])
            handles.capture('descendant', data['descendant_pid'])
            seen.set()
            if scenario == 'interrupt' and not cancelled.wait(.4):
                # Only this disposable case runner receives the synthetic interrupt.
                _thread.interrupt_main()
        except Exception as exc:
            errors.append(f'{type(exc).__name__}: {str(exc)[:500]}')
            seen.set()

    thread = threading.Thread(target=monitor, daemon=True)
    thread.start()
    try:
        try:
            run_worker(blender, fixture, out / 'probe-job.json', out,
                       timeout=CASE_WORKER_TIMEOUT_SECONDS)
            raise Error('Blender fixture unexpectedly completed before its deadline')
        except Cancelled:
            if scenario != 'interrupt':
                raise
            receipt['observed_outcome'] = 'SIMULATED_KEYBOARD_INTERRUPT'
        except Error as exc:
            if scenario != 'timeout' or 'Blender timeout' not in str(exc):
                raise
            receipt['observed_outcome'] = 'TIMEOUT'
        cancelled.set()
        thread.join(timeout=3)
        if thread.is_alive() or errors or not seen.is_set():
            raise Error('Fixture monitor incomplete: ' + str(errors[:1])
                        + '; readiness=' + str(fixture_readiness(out)))
        handles.assert_exited('blender')
        receipt['parent_exited'] = True
        handles.assert_exited('descendant')
        receipt['descendant_exited'] = True
        receipt['status'] = 'PASS'
    except (Exception, KeyboardInterrupt) as exc:
        receipt['error'] = f'{type(exc).__name__}: {str(exc)[:1000]}'
    finally:
        cancelled.set()
        thread.join(timeout=3)
        receipt['fixture_readiness'] = fixture_readiness(out)
        receipt['retained_logs'] = [
            'logs/blender.stdout.log', 'logs/blender.stderr.log',
            'descendant.stderr.log',
        ]
        handles.close()
        write_json(out / 'case.json', receipt)
        print(json.dumps({'scenario': scenario, 'status': receipt['status'],
                          'observed_outcome': receipt.get('observed_outcome'),
                          'error': receipt.get('error')}, indent=2))
    return 0 if receipt['status'] == 'PASS' else 1


def parse_cli(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expected-head', required=True)
    parser.add_argument('--blender', type=Path, required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--internal-case', choices=('timeout', 'interrupt'), help=argparse.SUPPRESS)
    parser.add_argument('--nonce', help=argparse.SUPPRESS)
    return parser.parse_args(argv)


def main():
    args = parse_cli()
    if args.internal_case:
        if not re.fullmatch(r'[a-f0-9]{32}', args.nonce or ''):
            raise SystemExit('Invalid case correlation token')
        return internal_case(args.internal_case, ordinary(args.out),
                             ordinary(args.blender), args.nonce,
                             args.expected_head)
    if not args.out.is_absolute() or not args.blender.is_absolute():
        raise SystemExit('Supply absolute existing Blender and new Downloads evidence paths')
    try:
        source = preflight(args.expected_head, ordinary(args.out))
        blender = probe(str(args.blender))
        dest = fresh_dir(args.out)
    except (Error, OSError) as exc:
        print(json.dumps({'status': 'BLOCKED', 'reason': str(exc)[:1000]}))
        return 2
    report = {'schema': STATUS_SCHEMA, 'status': 'FAIL', 'head': args.expected_head,
              'source': source, 'blender': {'version': blender['version'],
                                           'executable_sha256': blender['executable_sha256']},
              'created_utc': datetime.now(timezone.utc).isoformat(),
              'cases': [], 'scope': 'Windows Blender private Job Object owned timeout and simulated KeyboardInterrupt',
              'physical_ctrl_c': 'NOT_RUN', 'pre_assignment_launch_race': 'NOT_QUALIFIED',
              'unrelated_processes': 'NOT_OBSERVED_OR_TOUCHED',
              'asset_generation': 'NOT_RUN: already accepted at prior exact source'}
    try:
        for scenario in ('timeout', 'interrupt'):
            nonce = uuid.uuid4().hex
            case_dir = dest / scenario
            with (dest / (scenario + '.log')).open('xb') as log:
                try:
                    proc = subprocess.run(internal_case_command(
                        scenario, args.blender, case_dir, nonce, args.expected_head),
                                          cwd=str(ROOT), env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'},
                                          stdout=log, stderr=subprocess.STDOUT,
                                          timeout=CASE_SUPERVISOR_TIMEOUT_SECONDS, check=False)
                    if proc.returncode not in (0, 1):
                        raise Error(f'Internal {scenario} case exited with code {proc.returncode}; inspect {scenario}.log')
                    record = load(case_dir / 'case.json')
                    evaluate_case(record, scenario, nonce)
                    if proc.returncode != 0:
                        raise Error('Case reported PASS but subprocess failed')
                    report['cases'].append({'scenario': scenario, 'status': 'PASS',
                                            'receipt': scenario + '/case.json', 'log': scenario + '.log'})
                except (Error, OSError, subprocess.TimeoutExpired) as exc:
                    report['cases'].append({'scenario': scenario, 'status': 'FAIL',
                                            'error': f'{type(exc).__name__}: {str(exc)[:600]}',
                                            'log': scenario + '.log'})
                    break
        after = preflight(args.expected_head, ordinary(args.out))
        if after != source:
            raise Error('Tracked source drift during lifecycle qualification')
        report['status'] = 'PASS' if len(report['cases']) == 2 and all(x['status'] == 'PASS' for x in report['cases']) else 'FAIL'
    except (Exception, KeyboardInterrupt) as exc:
        report['status'] = 'FAIL'
        report['error'] = f'{type(exc).__name__}: {str(exc)[:1000]}'
    finally:
        write_json(dest / 'qualification.json', report)
        print(json.dumps({'status': report['status'], 'cases': report['cases'],
                          'evidence': str(dest / 'qualification.json'),
                          'physical_ctrl_c': report['physical_ctrl_c'],
                          'pre_assignment_launch_race': report['pre_assignment_launch_race']}, indent=2))
    return 0 if report['status'] == 'PASS' else 1


if __name__ == '__main__':
    raise SystemExit(main())
