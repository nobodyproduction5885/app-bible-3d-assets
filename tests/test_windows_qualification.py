"""Negative tests for the one-command Windows gate; no Blender/Edge execution."""
from pathlib import Path
from types import SimpleNamespace
import json
import tempfile
import unittest
from unittest.mock import patch

from scripts import qualify_windows as q
from bible3d.io import load, write_json


class ChildReceipt(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def execute(self, name, recorded_status, code):
        folder = self.root / name
        folder.mkdir()
        write_json(folder / ('review-qualification.json' if name == 'edge' else 'qualification.json'),
                   {'schema': 'bible3d.live-review/1' if name == 'edge' else 'bible3d.qualification/1',
                    'status': recorded_status})
        with patch('scripts.qualify_windows.subprocess.run', return_value=SimpleNamespace(returncode=code)):
            return q.run_stage(name, ['scripts/test-child.py'], self.root, 100)

    def test_receipt_and_process_success_agree(self):
        self.assertEqual(self.execute('source', 'PASS', 0)['status'], 'PASS')

    def test_browser_blocked_receipt_not_reported_as_pass(self):
        self.assertEqual(self.execute('edge', 'BLOCKED', 1)['status'], 'BLOCKED')

    def test_nonzero_with_false_pass_fails(self):
        self.assertEqual(self.execute('blender', 'PASS', 1)['status'], 'FAIL')

    def test_zero_with_false_failure_fails(self):
        self.assertEqual(self.execute('blender', 'FAIL', 0)['status'], 'FAIL')

    def test_missing_receipt_rejected(self):
        with patch('scripts.qualify_windows.subprocess.run', return_value=SimpleNamespace(returncode=0)):
            row=q.run_stage('edge', ['scripts/test-child.py'], self.root, 100)
        self.assertEqual(row['status'], 'FAIL')
        self.assertIn('RECEIPT_INVALID', row['reason'])

    def test_timeout_is_failure_not_child_cleanup_proof(self):
        import subprocess
        with patch('scripts.qualify_windows.subprocess.run', side_effect=subprocess.TimeoutExpired('test', 1)):
            row=q.run_stage('blender', ['scripts/test-child.py'], self.root, 100)
        self.assertEqual(row['status'], 'FAIL')
        self.assertEqual(row['process_cleanup'], 'subprocess timeout; descendant cleanup NOT_ESTABLISHED')


class Aggregation(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name)
        self.expected='a'*40
        self.source={'status':'PASS','head':self.expected,'source_mode':'git'}
        self.available={'blender':{'status':'AVAILABLE','version':'5.2.3','executable_sha256':'b'*64},
                        'playwright':{'status':'AVAILABLE'},'browser_executable':{'status':'AUTO_DISCOVER_EDGE'}}

    def tearDown(self):self.temp.cleanup()

    def perform(self, prerequisites, stage_statuses, source_after=None):
        dest=self.root/'evidence'
        names = ('source', 'blender', 'edge') if prerequisites['blender']['status'] == 'AVAILABLE' else ('source', 'edge')
        results=[{'name':name,'status':status} for name,status in zip(names, stage_statuses)]
        with patch('scripts.qualify_windows.preflight',side_effect=[self.source,source_after or self.source]),\
             patch('scripts.qualify_windows.check_prerequisite',return_value=prerequisites),\
             patch('scripts.qualify_windows.run_stage',side_effect=results) as worker:
            code=q.main(['--expected-head',self.expected,'--out',str(dest)])
        return code,load(dest/'qualification.json'),worker.call_count

    def test_all_three_pass_but_human_review_still_unrun(self):
        code,receipt,n=self.perform(self.available,['PASS','PASS','PASS'])
        self.assertEqual((code,receipt['status'],n),(0,'PASS',3))
        self.assertIn('NOT_RUN',receipt['human_visual_historical_rights'])
        self.assertEqual(receipt['publication'],'NOT_AUTHORIZED')

    def test_blocked_blender_is_independent_of_edge(self):
        needed=dict(self.available)
        needed['blender']={'status':'BLOCKED','reason':'Missing Blender'}
        code,receipt,n=self.perform(needed,['PASS','PASS'])
        self.assertEqual((code,receipt['status'],n),(1,'INCOMPLETE',2))
        self.assertEqual(receipt['stages'][1]['status'],'BLOCKED')
        self.assertEqual(receipt['stages'][2]['name'],'edge')

    def test_changed_source_blocks_acceptance(self):
        code,receipt,n=self.perform(self.available,['PASS','PASS','PASS'],{'head':'b'*40})
        self.assertEqual((code,receipt['status'],n),(1,'FAIL',3))
        self.assertEqual(receipt['stages'][-1]['name'],'postflight')

    def test_source_failure_blocks_child_execution(self):
        code,receipt,n=self.perform(self.available,['FAIL'])
        self.assertEqual((code,receipt['status'],n),(1,'FAIL',1))
        self.assertEqual([r['status'] for r in receipt['stages']],['FAIL','BLOCKED','BLOCKED'])

    def test_preflight_refusal_creates_no_evidence(self):
        dest=self.root/'refused'
        with patch('scripts.qualify_windows.preflight',side_effect=q.Error('DIRTY_WORKTREE')):
            code=q.main(['--expected-head',self.expected,'--out',str(dest)])
        self.assertEqual(code,2)
        self.assertFalse(dest.exists())


class BrowserPreflight(unittest.TestCase):
    def test_relative_explicit_browser_refused(self):
        with patch('scripts.qualify_windows.probe',return_value={'version':'5.2.3','executable_sha256':'c'*64}):
            report=q.check_prerequisite(None,'msedge.exe')
        self.assertEqual(report['browser_executable']['status'],'BLOCKED')

    def test_available_playwright_does_not_claim_missing_package(self):
        with patch('scripts.qualify_windows.probe',return_value={'version':'5.2.3','executable_sha256':'c'*64}), \
             patch('scripts.qualify_windows.importlib.util.find_spec',return_value=object()):
            report=q.check_prerequisite(None,None)
        self.assertEqual(report['playwright'],{'status':'AVAILABLE'})

if __name__=='__main__':unittest.main()
