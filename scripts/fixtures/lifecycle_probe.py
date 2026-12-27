"""Owned process-lifecycle fixture: never an asset or user-imported worker.

Runs inside a disposable Blender process, then launches exactly one test-owned
Python child. Both processes self-expire even if their supervisor disappears. A durable
stage marker distinguishes Blender script startup from descendant startup.
"""
from __future__ import annotations
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time


def write_once(path: Path, record: dict) -> None:
    with path.open('x', encoding='utf-8') as stream:
        json.dump(record, stream, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--child', type=Path)
    parser.add_argument('--job', type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else None)
    if args.child is not None and args.job is None:
        write_once(args.child, {'pid': os.getpid(), 'kind': 'descendant'})
        time.sleep(90)  # Automatic self-expiry if Job Object cleanup fails.
        return
    if args.job is None or args.child is not None:
        raise ValueError('Fixture requires exactly one fixed --job file')
    with args.job.open('r', encoding='utf-8') as stream:
        job = json.load(stream)
    if set(job) != {'host_python', 'evidence_root', 'nonce'}:
        raise ValueError('Unsupported fixed test fixture job')
    out = Path(job['evidence_root'])
    write_once(out / 'blender-started.json', {
        'worker_pid': os.getpid(), 'nonce': job['nonce'], 'phase': 'script_entered',
    })
    script = Path(__file__).resolve()
    # Preserve child startup errors instead of discarding them to DEVNULL.
    with (out / 'descendant.stderr.log').open('xb') as err:
        descendant = subprocess.Popen([
            job['host_python'], '-B', str(script), '--child', str(out / 'descendant-ready.json')
        ], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err,
           close_fds=True)
    deadline = time.monotonic() + 15
    while not (out / 'descendant-ready.json').is_file():
        if descendant.poll() is not None or time.monotonic() > deadline:
            raise RuntimeError(
                'Fixture descendant did not become ready; exit=' + str(descendant.poll())
                + '; see descendant.stderr.log'
            )
        time.sleep(.05)
    write_once(out / 'worker-ready.json', {
        'worker_pid': os.getpid(), 'descendant_pid': descendant.pid,
        'nonce': job['nonce'],
    })
    time.sleep(90)  # Bounded safety self-expiry, not a permanent process.


if __name__ == '__main__':
    main()
