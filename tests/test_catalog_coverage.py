"""Catalog phase coverage: exact planning counts, never production approval."""
from __future__ import annotations
import copy
import unittest
from bible3d.catalog_coverage import summarize_planning_coverage
from bible3d.io import Error, load
from bible3d.build import ROOT
from bible3d.library import catalog_snapshot, candidate_bindings


class PlanningCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog, _ = catalog_snapshot()
        cls.bindings = candidate_bindings(cls.catalog)

    def test_all_original_planning_phases_reconcile(self):
        result = summarize_planning_coverage(self.catalog, self.bindings)
        self.assertEqual(result['status'], 'PASS')
        self.assertEqual(result['total_planning_records'], 1359)
        self.assertEqual(result['category_count'], 33)
        self.assertEqual({x['phase']: x['planning_records'] for x in result['phases']},
                         {'M2': 17, 'M3': 139, 'M4': 323, 'M5': 117, 'M6': 701, 'M7': 62})
        self.assertEqual(result['bound_candidate_records'], 1)

    def test_all_backlog_remains_backlog(self):
        result = summarize_planning_coverage(self.catalog, self.bindings)
        for row in result['phases']:
            self.assertEqual(row['status_counts'], {'Backlog': row['planning_records']})
        self.assertEqual(result['produced_assets'], 'NOT_SCANNED_OR_INFERRED')
        self.assertEqual(result['editorial_approvals'], 'NOT_INFERRED')
        self.assertEqual(result['rights_approvals'], 'NOT_INFERRED')
        self.assertFalse(result['writes_performed'])

    def test_candidate_is_explicit_and_only_one_phase(self):
        result = summarize_planning_coverage(self.catalog, self.bindings)
        self.assertEqual([(r['phase'], r['candidate_bindings']) for r in result['phases']
                          if r['candidate_bindings']], [('M2', 1)])

    def test_book_coverage_is_explicitly_unaudited(self):
        result = summarize_planning_coverage(self.catalog, self.bindings)
        self.assertEqual(result['book_register']['entries'], 66)
        self.assertEqual(result['book_register']['coverage_audit'], 'NOT_ESTABLISHED')

    def test_does_not_mutate_catalog_or_candidate_bindings(self):
        a = copy.deepcopy(self.catalog); b = copy.deepcopy(self.bindings)
        summarize_planning_coverage(a, b)
        self.assertEqual(a, self.catalog)
        self.assertEqual(b, self.bindings)

    def test_invalid_phase_status_or_duplicate_id_rejected(self):
        for key, value in [('phase', 'M9'), ('status', 'Approved'), ('id', self.catalog['assets'][1]['id'])]:
            changed = copy.deepcopy(self.catalog)
            changed['assets'][0][key] = value
            with self.subTest(key=key), self.assertRaises(Error):
                summarize_planning_coverage(changed, self.bindings)

    def test_forged_binding_cannot_promote(self):
        changed = copy.deepcopy(self.bindings)
        first = next(iter(changed))
        changed[first]['disposition'] = 'APPROVED'
        with self.assertRaises(Error):
            summarize_planning_coverage(self.catalog, changed)

    def test_unknown_binding_rejected(self):
        changed = dict(self.bindings)
        changed['B3D-NOT-999'] = {'catalog_id':'B3D-NOT-999',
                                 'disposition':'CANDIDATE_UNREVIEWED'}
        with self.assertRaises(Error):
            summarize_planning_coverage(self.catalog, changed)

    def test_cli_coverage_read_only(self):
        from bible3d.cli import main
        import contextlib
        import io
        import json
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            exit_code = main(['catalog', 'coverage'])
        self.assertEqual(exit_code, 0)
        summary = json.loads(output.getvalue())
        self.assertEqual(summary['schema'], 'bible3d.planning-coverage/1')
        self.assertEqual(summary['total_planning_records'], 1359)
        self.assertFalse(summary['writes_performed'])

    def test_missing_binding_set_rejected(self):
        with self.assertRaises(Error):
            summarize_planning_coverage(self.catalog)

    def test_no_asset_files_or_user_paths_in_coverage(self):
        result = summarize_planning_coverage(self.catalog, self.bindings)
        self.assertNotIn('run_directory', str(result))
        self.assertNotIn('C:\\Users', str(result))
        self.assertNotIn('source_references', str(result))


if __name__ == '__main__':
    unittest.main()
