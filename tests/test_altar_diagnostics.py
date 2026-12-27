"""Read-only Bronze Altar geometry audit; tests never constitute editorial review."""
from __future__ import annotations
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from bible3d.altar_diagnostics import audit_geometry, inspect_geometry
from bible3d.geometry import compile_geometry
from bible3d.io import Error, load

ROOT = Path(__file__).resolve().parents[1]
RECIPE = load(ROOT / 'recipes/bronze-altar.json')


class AltarGeometryAuditTests(unittest.TestCase):
    def test_original_geometry_is_measured_and_unreviewed(self):
        r = audit_geometry(RECIPE)
        self.assertEqual(r['schema'], 'bible3d.altar-geometry-audit/1')
        self.assertEqual(r['status'], 'PASS')
        self.assertEqual(r['recipe_sha256'], '4dc1b5971f2705b0440c2c89d249591b7843af82c2f8888a8d7b58e55ab816cf')
        self.assertEqual(r['body']['dimensions_m'], [2.286, 2.286, 1.3716])
        self.assertEqual(r['horns']['max_source_z_m'], 1.5616)
        self.assertEqual(r['horns']['rise_above_body_m'], 0.19)
        self.assertEqual(r['parts']['count'], 15)
        self.assertFalse(r['writes_performed'])
        self.assertEqual(r['saved_real_run']['status'], 'NOT_RUN')
        self.assertEqual(r['source_observation']['status'], 'NOT_CHECKED')
        for scope in ('editorial_review','visual_review','rights_review','consumer_acceptance'):
            self.assertEqual(r[scope], 'NOT_ESTABLISHED')
    def test_mesh_grate_bounds_come_from_real_compiled_part(self):
        r = audit_geometry(RECIPE)
        self.assertEqual(r['grating']['nominal_z_m'], .6858)
        self.assertEqual(r['grating']['actual_bounds_z_m'], [.6778,.7098])
        self.assertIs(r['grating']['separate_ledge_part'],False)
    def test_ring_to_pole_source_centerline_not_a_mechanical_claim(self):
        c=audit_geometry(RECIPE)['carrying']
        self.assertEqual(c['pole_y_length_m'],3.586)
        self.assertEqual(c['derived_ring_tube_radius_m'],.012)
        self.assertEqual(c['nominal_ring_pole_clearance_m'],.028)
        self.assertEqual(len(c['source_axis_alignment']),4)
        self.assertTrue(all(row['centerline_xz_offset_m']==0 for row in c['source_axis_alignment']))
        self.assertEqual(c['mechanical_fit'],'NOT_ESTABLISHED')
    def test_height_alternative_is_only_conditional_math(self):
        c=audit_geometry(RECIPE)
        scenario=c['conditional_height_scenario']
        self.assertEqual(scenario['status'],'NOT_MODELED')
        self.assertEqual(scenario['if_total_3_cubits_includes_same_horn_rise_body_height_m'],1.1816)
        self.assertEqual(scenario['historical_basis'],'NOT_ESTABLISHED')
    def test_part_geometry_hashes_come_from_compiler(self):
        r=audit_geometry(RECIPE)
        original={part.id:part.metadata()['geometry_sha256'] for part in compile_geometry(RECIPE)}
        self.assertEqual(r['parts']['source_geometry_sha256'],original)
        self.assertEqual(r['parts']['ids'],sorted(original))
        self.assertNotIn('altar.ledge',r['parts']['ids'])
        self.assertNotIn('altar.wood_core',r['parts']['ids'])
    def test_changed_valid_scale_is_measured_not_assumed_to_stay_original(self):
        changed=copy.deepcopy(RECIPE)
        changed['parameters']['cubit_m']=.46
        result=audit_geometry(changed)
        self.assertEqual(result['body']['dimensions_m'],[2.3,2.3,1.38])
        self.assertNotEqual(result['recipe_sha256'],audit_geometry(RECIPE)['recipe_sha256'])
        self.assertEqual(result['editorial_review'],'NOT_ESTABLISHED')
    def test_invalid_altar_parameter_is_rejected(self):
        changed=copy.deepcopy(RECIPE);changed['parameters']['horn_height_m']=7.0
        with self.assertRaises(Error):audit_geometry(changed)
    def test_synthetic_fixture_recipe_is_rejected(self):
        other=load(ROOT/'recipes/synthetic-vessel.json')
        with self.assertRaises(Error):audit_geometry(other)
    def test_alternate_or_unknown_generator_inventory_is_not_assumed_compatible(self):
        with patch('bible3d.altar_diagnostics.compile_geometry',return_value=compile_geometry(RECIPE)[:14]):
            with self.assertRaisesRegex(Error,'inventory'):audit_geometry(RECIPE)
    def test_fake_bronze_altar_status_rejected(self):
        changed=copy.deepcopy(RECIPE);changed['interpretation']['status']='synthetic'
        with self.assertRaises(Error):audit_geometry(changed)
    def test_with_supplied_brief_requires_exact_unreviewed_source_validation(self):
        validated={'source': {'status':'observed_repository_text_not_reader_binding'},
                   'features':[{}]*8,'assumptions':[{}]*4,'alternatives':[{}]*2,
                   'review':{'editorial':'NOT_REVIEWED','visual':'NOT_REVIEWED',
                             'rights':'NOT_REVIEWED','consumer':'NOT_REVIEWED'}}
        # This is a unit-only source-validation stub. Actual brief verification
        # is independently tested in tests/test_evidence_and_study_preview.py.
        import types,sys
        dummy=types.ModuleType('bible3d.evidence_brief')
        dummy.validate_brief=lambda brief,recipe:validated
        with patch.dict(sys.modules,{'bible3d.evidence_brief':dummy}):
            r=audit_geometry(RECIPE,{'unreviewed_test_case':True})
        self.assertEqual(r['source_observation']['feature_count'],8)
        self.assertEqual(r['source_observation']['status'],'observed_repository_text_not_reader_binding')
        self.assertEqual(r['source_observation']['review']['editorial'],'NOT_REVIEWED')
    def test_stale_brief_validation_error_propagates(self):
        import types,sys
        dummy=types.ModuleType('bible3d.evidence_brief')
        def invalid(brief,recipe):raise Error('STALE_BASELINE: mismatch')
        dummy.validate_brief=invalid
        with patch.dict(sys.modules,{'bible3d.evidence_brief':dummy}):
            with self.assertRaisesRegex(Error,'STALE_BASELINE'):
                audit_geometry(RECIPE,{'old':True})
    def test_saved_run_requires_absolute_path(self):
        with self.assertRaisesRegex(Error,'absolute'):
            audit_geometry(RECIPE, run=Path('relative/run'))
    def test_unrelated_or_fixture_run_rejected(self):
        fake={'status':'FIXTURE','mode':'fixture','recipe_sha256':'x','asset_id':'bronze-altar'}
        with patch('bible3d.build.verify_run',return_value=fake):
            with self.assertRaisesRegex(Error,'STALE_OR_FIXTURE'):
                audit_geometry(RECIPE, run=Path(tempfile.gettempdir()) / 'audit-foreign')
    def test_mocked_saved_run_is_not_native_qualification(self):
        from bible3d.io import digest
        fake={'status':'PASS','mode':'build','recipe_sha256':digest(RECIPE),
              'asset_id':'bronze-altar','build_id':'run-'+'0'*32}
        with patch('bible3d.build.verify_run',return_value=fake), patch('bible3d.altar_diagnostics.file_hash',return_value='1'*64):
            r=audit_geometry(RECIPE,run=Path(tempfile.gettempdir()) / 'mock-only')
        self.assertEqual(r['saved_real_run']['status'],'PASS_EXACT_SAVED_FILES_VERIFIED')
        self.assertEqual(r['saved_real_run']['glb_sha256'],'1'*64)
        self.assertFalse(r['writes_performed'])
    def test_read_only_paths_no_clobber(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'baseline.json'
            from bible3d.io import write_json
            write_json(path,RECIPE)
            initial=path.read_bytes()
            r=inspect_geometry(path)
            self.assertEqual(path.read_bytes(),initial)
            self.assertFalse(r['writes_performed'])
    def test_geometry_cli_requires_source_brief_file(self):
        from bible3d.cli import main
        from contextlib import redirect_stdout
        import io,json
        output=io.StringIO()
        with redirect_stdout(output):
            rc=main(['evidence','geometry','--recipe','bronze-altar'])
        self.assertEqual(rc,2)
        self.assertEqual(json.loads(output.getvalue())['status'],'FAIL')

    def test_cli_geometry_one_source_stub_is_read_only(self):
        from bible3d.cli import main
        from bible3d.io import write_json
        from contextlib import redirect_stdout
        import io,json,sys,types
        validated={'source':{'status':'observed_repository_text_not_reader_binding'},
                   'features':[{}]*8,'assumptions':[{}]*4,'alternatives':[{}]*2,
                   'review':{'editorial':'NOT_REVIEWED','visual':'NOT_REVIEWED',
                             'rights':'NOT_REVIEWED','consumer':'NOT_REVIEWED'}}
        dummy=types.ModuleType('bible3d.evidence_brief')
        dummy.validate_brief=lambda brief,recipe:validated
        with tempfile.TemporaryDirectory() as root:
            brief=Path(root)/'brief.json'
            write_json(brief,{'untrusted_test_only':True})
            original=brief.read_bytes()
            output=io.StringIO()
            with patch.dict(sys.modules,{'bible3d.evidence_brief':dummy}),redirect_stdout(output):
                exit_code=main(['evidence','geometry','--recipe','bronze-altar','--file',str(brief)])
            self.assertEqual(exit_code,0)
            report=json.loads(output.getvalue())
            self.assertEqual(report['parts']['count'],15)
            self.assertEqual(report['source_observation']['feature_count'],8)
            self.assertEqual(report['saved_real_run']['status'],'NOT_RUN')
            self.assertFalse(report['writes_performed'])
            self.assertEqual(brief.read_bytes(),original)

    def test_no_user_paths_source_text_or_scripture_in_report(self):
        r=audit_geometry(RECIPE)
        self.assertNotIn('C:\\Users',str(r))
        self.assertNotIn('run_directory',str(r))
        self.assertIs(r['scripture_text_included'],False)

if __name__=='__main__':unittest.main()
