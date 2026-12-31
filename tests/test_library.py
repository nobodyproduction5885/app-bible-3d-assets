"""Read-only catalog and explicit local-run discovery contracts."""
from __future__ import annotations
import copy
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from bible3d import library
from bible3d.io import Error, load, digest
from bible3d.fixture import create


class CatalogQueries(unittest.TestCase):
    def test_catalog_counts_and_candidate_scope(self):
        r = library.validate()
        self.assertEqual((r['assets'],r['categories'],r['book_coverage'],r['candidate_bindings']), (69,2,0,1))
        self.assertFalse(r['writes_performed'])
        self.assertEqual(r['local_runs'],'NOT_SCANNED')
    def test_find_bronze_altar_planning_records(self):
        v = library.search(query='Bronze Altar',phase='M2',limit=3)
        self.assertEqual(v['matched'],12)
        self.assertEqual(v['returned'],3)
        self.assertEqual([a['id'] for a in v['assets']],['B3D-TAB-001','B3D-DEMO-001','B3D-DEMO-002'])
        self.assertFalse(v['writes_performed'])
    def test_complete_id_excludes_records_that_only_reference_it(self):
        catalog, _ = library.catalog_snapshot()
        references = [row['id'] for row in catalog['assets']
                      if 'B3D-TAB-001' in row.get('research_locator_seed', '')
                      and row['id'] != 'B3D-TAB-001']
        self.assertEqual(references, [f'B3D-DEMO-{n:03}' for n in range(12, 17)])
        for query in ('B3D-TAB-001', ' b3d-tab-001 '):
            with self.subTest(query=query):
                result = library.search(query=query, limit=24)
                self.assertEqual((result['matched'], result['returned'], result['next_offset']), (1, 1, None))
                self.assertEqual([row['id'] for row in result['assets']], ['B3D-TAB-001'])
                self.assertEqual(result['assets'][0]['status'], 'Backlog')
                self.assertFalse(result['writes_performed'])

    def test_unknown_complete_id_does_not_fall_back_to_references(self):
        catalog, codes = library.catalog_snapshot()
        catalog['assets'][0]['research_locator_seed'] = 'See B3D-TAB-9999'
        with patch('bible3d.library.catalog_snapshot', return_value=(catalog, codes)):
            self.assertEqual(library.search(query='B3D-TAB-9999')['assets'], [])

    def test_partial_id_remains_text_search_and_exact_id_respects_filters(self):
        partial = library.search(query='B3D-TAB-00', limit=2000)
        self.assertIn('B3D-DEMO-012', [row['id'] for row in partial['assets']])
        self.assertEqual(library.search(query='B3D-TAB-001', phase='M6')['matched'], 0)
        self.assertEqual(library.search(query='B3D-TAB-001', offset=1)['returned'], 0)

    def test_category_full_name_matches_category_code(self):
        a=library.search(category='TAB',query='Altar',limit=10)
        b=library.search(category='Tabernacle furniture components and assemblies',query='Altar',limit=10)
        self.assertEqual(a,b)
    def test_paged_catalog_preserves_stable_order_and_never_promotes_backlog(self):
        first=library.search(phase='M6',limit=24,offset=0)
        second=library.search(phase='M6',limit=24,offset=first['next_offset'])
        all_rows=library.search(phase='M6',limit=2000)
        self.assertEqual((first['matched'],first['returned'],first['offset'],first['next_offset']),
                         (53,24,0,24))
        self.assertEqual((second['matched'],second['returned'],second['offset'],second['next_offset']),
                         (53,24,24,48))
        self.assertEqual(first['assets']+second['assets'],all_rows['assets'][:48])
        self.assertEqual(len({a['id'] for a in first['assets']+second['assets']}),48)
        self.assertTrue(all(a['status']=='Backlog' for a in first['assets']+second['assets']))
        self.assertFalse(first['writes_performed'])
        self.assertFalse(second['writes_performed'])
    def test_catalog_offset_last_and_empty_pages(self):
        tail=library.search(phase='M6',limit=24,offset=48)
        self.assertEqual((tail['matched'],tail['returned'],tail['offset'],tail['next_offset']),
                         (53,5,48,None))
        past=library.search(phase='M6',limit=24,offset=53)
        self.assertEqual((past['returned'],past['next_offset'],past['assets']),(0,None,[]))
        self.assertEqual(library.search(query='Bronze Altar',phase='M2',category='TAB',
                                        limit=24,offset=12)['next_offset'],None)
    def test_invalid_catalog_offsets_refused(self):
        for value in (-1,2001,True,False,1.5,'24',None):
            with self.subTest(offset=value),self.assertRaises(Error):
                library.search(limit=24,offset=value)
    def test_planning_record_exact_and_unpromoted(self):
        a=library.detail('B3D-TAB-001')
        self.assertEqual(a['asset']['status'],'Backlog')
        self.assertEqual(a['asset']['technical_gate'],'NOT RUN')
        self.assertEqual(a['authority'],'PLANNING_ONLY')
        self.assertEqual(a['candidate_binding']['disposition'],'CANDIDATE_UNREVIEWED')
        self.assertEqual(a['existing_runs'],'NOT_DISCOVERED')
    def test_unbound_planning_records_remain_unknown(self):
        r=library.detail('B3D-DEMO-001')
        self.assertIsNone(r['candidate_binding'])
    def test_unknown_and_case_changed_id_rejected(self):
        for value in ('B3D-TAB-9999','b3d-tab-001','../B3D-TAB-001'):
            with self.subTest(value=value),self.assertRaises(Error):library.detail(value)
    def test_unknown_category_status_phase_limit_rejected(self):
        for opts in ({'category':'missing'}, {'status':'approved'}, {'phase':'M8'}, {'limit':0}, {'limit':2001}, {'query':'x'*201}):
            with self.subTest(opts=opts),self.assertRaises(Error):library.search(**opts)
    def test_public_catalog_refuses_claimed_production(self):
        for key, value in [('status','Ready'),('technical_gate','PASS')]:
            c=load(library.CATALOG_FILE)
            c['assets'][0][key]=value
            with patch('bible3d.library.load',return_value=c), self.assertRaises(Error):
                library.catalog_snapshot()

    def test_duplicate_id_rejected_without_mutation(self):
        c=load(library.CATALOG_FILE,max_bytes=5_000_000)
        c['assets'].append(copy.deepcopy(c['assets'][0]))
        with patch('bible3d.library.load',return_value=c), self.assertRaises(Error):library.catalog_snapshot()
    def test_category_count_mismatch_rejected(self):
        c=load(library.CATALOG_FILE,max_bytes=5_000_000)
        c['categories'][0]['count']+=1
        with patch('bible3d.library.load',return_value=c), self.assertRaises(Error):library.catalog_snapshot()
    def test_stale_recipe_binding_rejected(self):
        c,_=library.catalog_snapshot()
        recipe=load(library.ROOT/'recipes/bronze-altar.json')
        recipe['parameters']['cubit_m']=.46
        with patch('bible3d.library.load_recipe',return_value=recipe),self.assertRaises(Error):library.candidate_bindings(c)
    def test_approved_binding_flag_rejected(self):
        c,_=library.catalog_snapshot()
        binding=load(library.BINDINGS_FILE)
        binding['entries'][0]['disposition']='ACCEPTED'
        with patch('bible3d.library.load',return_value=binding),self.assertRaises(Error):library.candidate_bindings(c)


class CatalogCli(unittest.TestCase):
    def invoke(self, args):
        from bible3d.cli import main
        import contextlib,io,json
        buffer=io.StringIO()
        with contextlib.redirect_stdout(buffer):rc=main(['catalog',*args])
        return rc,json.loads(buffer.getvalue())

    def test_cli_catalog_validate(self):
        rc,record=self.invoke(['validate'])
        self.assertEqual(rc,0)
        self.assertEqual(record['candidate_bindings'],1)

    def test_cli_catalog_list_filters(self):
        rc,record=self.invoke(['list','--query','bronze altar','--phase','M2','--limit','2'])
        self.assertEqual(rc,0)
        self.assertEqual(record['matched'],12)
        self.assertEqual(record['returned'],2)

    def test_cli_catalog_detail(self):
        rc,record=self.invoke(['detail','--id','B3D-TAB-001'])
        self.assertEqual(rc,0)
        self.assertEqual(record['candidate_binding']['disposition'],'CANDIDATE_UNREVIEWED')

    def test_cli_catalog_runs_require_explicit_paths(self):
        rc,record=self.invoke(['runs'])
        self.assertEqual(rc,2)
        self.assertEqual(record['status'],'FAIL')



class ExplicitLocalRuns(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.run_dir=Path(self.temp.name)/'fixture'
        create(self.run_dir)
    def tearDown(self):self.temp.cleanup()
    def test_fixture_stays_fixture_and_does_not_write(self):
        paths_before={p.relative_to(self.run_dir).as_posix():p.read_bytes() for p in self.run_dir.rglob('*') if p.is_file()}
        out=library.runs([self.run_dir.absolute()])
        self.assertEqual(out['status'],'PASS')
        self.assertEqual(out['inspected'],1)
        self.assertEqual(out['runs'][0]['technical_status'],'PASS: VERIFIED_SYNTHETIC_FIXTURE_ONLY')
        self.assertIsNone(out['runs'][0]['catalog_binding'])
        self.assertEqual(out['runs'][0]['publication'],'NOT_PERFORMED')
        self.assertFalse(out['writes_performed'])
        self.assertEqual(paths_before,{p.relative_to(self.run_dir).as_posix():p.read_bytes() for p in self.run_dir.rglob('*') if p.is_file()})
    def test_fixture_cannot_promote_to_altar(self):
        with self.assertRaisesRegex(Error,'STALE_OR_UNMAPPED'):
            library.runs([self.run_dir.absolute()],catalog_id='B3D-TAB-001')
    def test_unbound_planning_record_rejected(self):
        with self.assertRaises(Error):library.runs([self.run_dir.absolute()],catalog_id='B3D-DEMO-001')
    def test_duplicates_rejected(self):
        with self.assertRaises(Error):library.runs([self.run_dir.absolute(),self.run_dir.absolute()])
    def test_relative_and_unbounded_run_list_rejected(self):
        with self.assertRaises(Error):library.runs([Path('relative/run')])
        with self.assertRaises(Error):library.runs([])
        with self.assertRaises(Error):library.runs([self.run_dir.absolute()]*17)
    def test_corrupted_run_fails_not_indexed(self):
        (self.run_dir/'exports/model.glb').write_bytes(b'corrupt')
        with self.assertRaises(Error):library.runs([self.run_dir.absolute()])
    def test_missing_run_fails(self):
        with self.assertRaises((Error,OSError)):library.runs([Path(self.temp.name)/'does-not-exist'])

if __name__=='__main__':unittest.main()
