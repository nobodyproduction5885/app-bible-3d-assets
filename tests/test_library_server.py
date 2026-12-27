"""Read-only loopback library and exact reviewer routes; offline fixture only."""
from __future__ import annotations
import http.client
import json
from pathlib import Path
from unittest.mock import patch
import tempfile
import threading
import unittest
from bible3d.fixture import create
from bible3d.library_server import LibraryServer
from bible3d.io import Error

class LibraryWebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir=tempfile.TemporaryDirectory()
        cls.root=Path(cls.dir.name)
        cls.asset_run=cls.root/'fixture'
        create(cls.asset_run)
        cls.server=LibraryServer([cls.asset_run.absolute()],0)
        cls.worker=threading.Thread(target=cls.server.serve_forever,daemon=True)
        cls.worker.start()
    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown();cls.worker.join(timeout=4);cls.server.server_close();cls.dir.cleanup()
    def fetch(self,path,method='GET',headers=None):
        conn=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=8)
        conn.request(method, self.server.prefix+path,headers={'Host':self.server.allowed_host,**(headers or {})})
        r=conn.getresponse(); body=r.read(); status=r.status; d=dict(r.getheaders());conn.close()
        return status,body,d
    def test_catalog_module_is_not_shadowed_in_http_handler(self):
        """Regression: file-scope library is usable in both API branches.

        A local 'from . import library' later in _get makes this symbol
        local throughout _get and disconnects /api/library requests.
        """
        import inspect
        import symtable
        import textwrap
        from bible3d.library_server import LibraryHandler

        text = textwrap.dedent(inspect.getsource(LibraryHandler._get))
        module = symtable.symtable(text, '<library-handler>', 'exec')
        handler_scope = next(
            child for child in module.get_children() if child.get_name() == '_get'
        )
        reference = handler_scope.lookup('library')
        self.assertTrue(reference.is_global())
        self.assertFalse(reference.is_local())
        for method in ('GET', 'HEAD'):
            with self.subTest(method=method):
                status, body, _ = self.fetch('api/library', method=method)
                self.assertEqual(status, 200)
                if method == 'GET':
                    self.assertEqual(json.loads(body)['status'], 'PASS')
                else:
                    self.assertEqual(body, b'')

    def test_library_html_and_scripts_offline(self):
        status,data,headers=self.fetch('')
        self.assertEqual(status,200)
        self.assertIn(b'Local asset library',data)
        self.assertIn("default-src 'none'",headers['Content-Security-Policy'])
        self.assertIn('no-store',headers['Cache-Control'])
        for name in ['main.js','style.css']:
            with self.subTest(name=name):
                code,content,_=self.fetch(name)
                self.assertEqual(code,200);self.assertTrue(content)
    def test_library_and_reviewer_declare_self_contained_favicons(self):
        from html.parser import HTMLParser
        from urllib.parse import unquote
        from xml.etree import ElementTree

        class Icons(HTMLParser):
            def __init__(self):
                super().__init__()
                self.icons = []
            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == 'link' and attrs.get('rel') == 'icon':
                    self.icons.append(attrs['href'])

        for route in ('', 'runs/0/'):
            with self.subTest(route=route):
                status, body, headers = self.fetch(route)
                self.assertEqual(status, 200)
                parser = Icons()
                parser.feed(body.decode('utf-8'))
                self.assertEqual(len(parser.icons), 1)
                self.assertTrue(parser.icons[0].startswith('data:image/svg+xml,'))
                icon = ElementTree.fromstring(unquote(parser.icons[0].split(',', 1)[1]))
                self.assertEqual(icon.tag, '{http://www.w3.org/2000/svg}svg')
                self.assertIn('data:', headers['Content-Security-Policy'])

    def test_run_summary_hides_filesystem_paths(self):
        status,body,_=self.fetch('api/library')
        self.assertEqual(status,200)
        data=json.loads(body)
        self.assertEqual(data['planning_records'],1359)
        self.assertEqual(data['synthetic_fixtures'],1)
        self.assertEqual(data['validated_saved_builds'],0)
        self.assertEqual(data['runs'][0]['classification'],'SYNTHETIC_FIXTURE_ONLY')
        self.assertEqual(data['runs'][0]['review_url'],'runs/0/')
        self.assertIsNone(data['runs'][0]['preview_url'])
        self.assertIsNone(data['study_preview_candidate'])
        self.assertFalse(data['writes_performed'])
        self.assertNotIn(str(self.root).encode(),body)
    def test_fixture_remains_excluded_from_version_comparisons(self):
        status, body, _ = self.fetch('api/library')
        self.assertEqual(status, 200)
        data = json.loads(body)
        versions = data['revisions']
        self.assertEqual(versions['schema'], 'bible3d.revision-browser/1')
        self.assertEqual(versions['groups'], [])
        self.assertEqual(versions['real_runs'], 0)
        self.assertEqual(versions['comparisons'], 0)
        self.assertFalse(versions['writes_performed'])
        self.assertEqual(versions['fixture_comparison'], 'DISALLOWED')

    def test_planning_phase_coverage_is_not_production(self):
        code, body, _ = self.fetch('api/library')
        self.assertEqual(code, 200)
        summary = json.loads(body)
        coverage = summary['coverage']
        self.assertEqual(coverage['schema'], 'bible3d.planning-coverage/1')
        self.assertEqual(coverage['total_planning_records'], 1359)
        self.assertEqual(coverage['produced_assets'], 'NOT_SCANNED_OR_INFERRED')
        self.assertEqual(coverage['book_register']['coverage_audit'], 'NOT_ESTABLISHED')
        self.assertEqual({x['phase']:x['planning_records'] for x in coverage['phases']},
                         {'M2':17,'M3':139,'M4':323,'M5':117,'M6':701,'M7':62})
        self.assertFalse(coverage['writes_performed'])

    def test_synthetic_fixture_has_no_planning_build_binding(self):
        status, body, _ = self.fetch('api/library')
        self.assertEqual(status, 200)
        links = json.loads(body)['catalog_evidence']
        self.assertEqual(links['schema'], 'bible3d.selected-catalog-evidence/1')
        self.assertEqual(links['links'], [])
        self.assertEqual(links['linked_planning_records'], 0)
        self.assertFalse(links['writes_performed'])

    def test_changed_candidate_binding_file_rejects_stale_library(self):
        from bible3d import library
        from bible3d.io import file_hash as actual_hash
        def altered_binding_hash(path):
            if path == library.BINDINGS_FILE:
                return '0' * 64
            return actual_hash(path)
        with patch('bible3d.library_server.file_hash', side_effect=altered_binding_hash):
            self.assertEqual(self.fetch('api/library')[0], 409)
            self.assertEqual(self.fetch('api/catalog?limit=4')[0], 409)
            self.assertEqual(self.fetch('api/catalog?limit=24&offset=24')[0], 409)

    def test_catalog_filters_and_limit_are_read_only(self):
        status,body,_=self.fetch('api/catalog?limit=4&q=bronze%20altar&phase=M2&category=TAB')
        self.assertEqual(status,200)
        data=json.loads(body)
        self.assertEqual(data['returned'],4)
        self.assertTrue(all(row['phase']=='M2' for row in data['assets']))
        self.assertFalse(data['writes_performed'])
    def test_http_full_id_navigation_is_exact_despite_research_references(self):
        for query in ('B3D-TAB-001', 'b3d-tab-001'):
            with self.subTest(query=query):
                status, body, _ = self.fetch('api/catalog?limit=24&offset=0&q=' + query)
                self.assertEqual(status, 200)
                data = json.loads(body)
                self.assertEqual((data['matched'], data['returned'], data['next_offset']), (1, 1, None))
                self.assertEqual([row['id'] for row in data['assets']], ['B3D-TAB-001'])
                self.assertEqual(data['assets'][0]['status'], 'Backlog')
                self.assertFalse(data['writes_performed'])

    def test_http_paginated_planning_and_terminal_page(self):
        first=json.loads(self.fetch('api/catalog?phase=M6&limit=24&offset=0')[1])
        second=json.loads(self.fetch('api/catalog?phase=M6&limit=24&offset=24')[1])
        self.assertEqual((first['matched'],first['returned'],first['offset'],first['next_offset']),
                         (701,24,0,24))
        self.assertEqual((second['matched'],second['returned'],second['offset'],second['next_offset']),
                         (701,24,24,48))
        self.assertEqual(len({row['id'] for row in first['assets']+second['assets']}),48)
        self.assertTrue(all(row['status']=='Backlog' for row in second['assets']))
        self.assertFalse(second['writes_performed'])
        self.assertNotIn(str(self.root).encode(),self.fetch('api/catalog?phase=M6&limit=24&offset=24')[1])
        last=json.loads(self.fetch('api/catalog?phase=M6&limit=24&offset=696')[1])
        self.assertEqual((last['returned'],last['next_offset']),(5,None))
        empty=json.loads(self.fetch('api/catalog?phase=M6&limit=24&offset=701')[1])
        self.assertEqual((empty['returned'],empty['assets'],empty['next_offset']),(0,[],None))
    def test_exact_run_opens_existing_reviewer(self):
        status,body,_=self.fetch('runs/0/')
        self.assertEqual(status,200)
        self.assertIn(b'Asset review',body)
        status,body,_=self.fetch('runs/0/api/review')
        self.assertEqual(status,200)
        payload=json.loads(body)
        self.assertEqual(payload['result']['mode'],'fixture')
        self.assertEqual(payload['result']['asset_id'],'synthetic-vessel')
        self.assertNotIn('toolchain',payload['result'])
        self.assertNotIn(str(self.root).encode(),body)
        self.assertEqual(self.fetch('runs/0/main.js')[0],200)
        self.assertTrue(self.fetch('runs/0/exports/model.glb')[1].startswith(b'glTF'))
    def test_forbidden_routes_and_methods(self):
        for path in ['runs/8/', 'runs/0/inputs/recipe.json','runs/0/../exports/model.glb',
                     'runs/0/%2e%2e/exports/model.glb','runs/0/logs/stderr.log','wrong',
                     'runs/0/../../catalog/asset-catalog.json']:
            with self.subTest(path=path):self.assertEqual(self.fetch(path)[0],404)
        self.assertEqual(self.fetch('api/library',headers={'Host':'evil.invalid'})[0],403)
        self.assertEqual(self.fetch('api/library',headers={'Origin':'https://evil.invalid'})[0],403)
        self.assertEqual(self.fetch('api/library',headers={'Sec-Fetch-Site':'cross-site'})[0],403)
        self.assertEqual(self.fetch('api/library',method='POST')[0],405)
        self.assertEqual(self.fetch('api/library?x=1')[0],400)
        self.assertEqual(self.fetch('api/catalog?limit=100000')[0],400)
        self.assertEqual(self.fetch('api/catalog?q=aaa&q=bbb')[0],400)
        self.assertEqual(self.fetch('api/catalog?phase=M123')[0],400)
        for query in ('offset=-1','offset=2001','offset=1.5','offset=bad',
                      'offset=1&offset=2','offset=','limit=3&offset=%2B1'):
            with self.subTest(query=query):
                self.assertEqual(self.fetch('api/catalog?'+query)[0],400)
    def test_stale_planning_catalog_refused(self):
        with patch('bible3d.library_server.file_hash', return_value='0'*64):
            self.assertEqual(self.fetch('api/catalog?limit=3')[0],409)

    def test_stale_glb_read_refused(self):
        path=self.asset_run/'exports/model.glb'
        original=path.read_bytes()
        try:
            path.write_bytes(original+b'oops')
            self.assertEqual(self.fetch('runs/0/exports/model.glb')[0],409)
        finally:
            path.write_bytes(original)
        self.assertEqual(self.fetch('runs/0/exports/model.glb')[0],200)
    def test_head_and_no_file_leak(self):
        status,body,_=self.fetch('api/library',method='HEAD')
        self.assertEqual(status,200);self.assertEqual(body,b'')
    def test_wrong_studio_receipt_refused(self):
        with self.assertRaises(Error):LibraryServer([],0,studio_report={'status':'PASS','asset_id':'bible-vessel','consumer_acceptance':'APPROVED'})

    def test_studio_valid_transport_card_without_import(self):
        receipt={'status':'PASS','asset_id':'bible-vessel','consumer_acceptance':'NOT_RUN',
                 'bible3d_library_import':'NOT_IMPLEMENTED','writes_performed':False,
                 'semantic_parts':['a','b','c'],'images':[{}, {}, {}, {}]}
        server=LibraryServer([],0,studio_report=receipt)
        try:
            report=server.catalog_summary
            self.assertEqual(report['studio_candidate']['parts'],3)
            self.assertEqual(report['studio_candidate']['classification'],'TRANSPORT_VERIFIED_ONLY')
            self.assertEqual(report['validated_saved_builds'],0)
            self.assertNotIn('source_file',report)
        finally:server.server_close()

    def test_cli_browse_parser_and_optional_pair_validation(self):
        from bible3d.cli import parser
        from bible3d.library_server import serve_library
        args=parser().parse_args(['catalog','browse','--run',str(self.asset_run.absolute()),'--port','0'])
        self.assertEqual(args.action,'browse')
        self.assertEqual(args.run,[self.asset_run.absolute()])
        with self.assertRaises(Error):serve_library([],studio_file=Path('/tmp/missing.zip'))
        with self.assertRaises(Error):serve_library([],study_preview_file=Path('/tmp/missing-preview.zip'))
        with self.assertRaises(Error):serve_library([],expected_study_preview_sha256='a'*64)
        candidate=parser().parse_args(['catalog','browse','--study-preview',
                                       str(self.asset_run.absolute() / 'preview.zip'),
                                       '--expected-preview-sha256','a'*64])
        self.assertTrue(candidate.study_preview.is_absolute())
        self.assertEqual(candidate.expected_preview_sha256,'a'*64)


if __name__=='__main__': unittest.main()
