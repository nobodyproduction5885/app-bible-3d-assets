"""Feature brief and static transport guards; mocked assets are not Blender QA."""
from pathlib import Path
import copy
import hashlib
import json
import struct
import tempfile
import unittest
from unittest.mock import patch
import zipfile
import zlib

from bible3d.io import Error,load,write_bytes,write_json,digest
from bible3d.evidence_brief import validate_brief,inspect_brief
from bible3d.study_preview import create_preview,verify_preview
from bible3d import cli

ROOT=Path(__file__).resolve().parents[1]
RECIPE=load(ROOT/'recipes/bronze-altar.json')
BRIEF=load(ROOT/'research/bronze-altar/hypothesis-a.json')


def png():
    def chunk(kind,data):
        return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)
    image= b'\0'+bytes(2*4)
    data=image*2
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',2,2,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(data))+chunk(b'IEND',b'')


class FeatureDossierTests(unittest.TestCase):
    def test_verified_structure_but_not_historical_approval(self):
        result=inspect_brief(ROOT/'research/bronze-altar/hypothesis-a.json',ROOT/'recipes/bronze-altar.json')
        self.assertEqual(result['features'],8)
        self.assertEqual(result['source_status'],'observed_repository_text_not_reader_binding')
        self.assertTrue(all(status=='NOT_REVIEWED' for status in result['review'].values()))
    def test_exact_recipe_change_is_stale(self):
        changed=copy.deepcopy(RECIPE);changed['parameters']['cubit_m']=.46
        with self.assertRaisesRegex(Error,'STALE_BASELINE'):validate_brief(BRIEF,changed)
    def test_forged_review_cannot_self_approve(self):
        changed=copy.deepcopy(BRIEF);changed['review']['rights']='ACCEPTED'
        with self.assertRaises(Error):validate_brief(changed,RECIPE)
    def test_forged_reader_target_rejected(self):
        changed=copy.deepcopy(BRIEF);changed['source']['target']['target_id']='target:verse_range:bsb:old:exodus:27:2:8'
        with self.assertRaises(Error):validate_brief(changed,RECIPE)
    def test_forged_rights_or_text_rejected(self):
        changed=copy.deepcopy(BRIEF);changed['source']['quotes_included']=True
        with self.assertRaises(Error):validate_brief(changed,RECIPE)
    def test_unknown_part_or_unsupported_verse_rejected(self):
        for part,verse in [('altar.horn.fake',None),(None,'exodus:27:99')]:
            changed=copy.deepcopy(BRIEF)
            if part:changed['features'][0]['part_ids'].append(part)
            else:changed['features'][0]['verses'].append(verse)
            with self.assertRaises(Error):validate_brief(changed,RECIPE)
    def test_wrong_reader_source_snapshot_rejected(self):
        changed=copy.deepcopy(BRIEF);changed['source']['verse_file_git_blob_sha1']='0'*40
        with self.assertRaises(Error):validate_brief(changed,RECIPE)
    def test_duplicate_feature_rejected(self):
        changed=copy.deepcopy(BRIEF);changed['features'].append(changed['features'][0])
        with self.assertRaises(Error):validate_brief(changed,RECIPE)
    def test_cli_evidence_brief(self):
        from contextlib import redirect_stdout
        import io
        out=io.StringIO()
        with redirect_stdout(out):code=cli.main(['evidence','brief','--recipe','bronze-altar','--file',str(ROOT/'research/bronze-altar/hypothesis-a.json')])
        self.assertEqual(code,0);self.assertEqual(json.loads(out.getvalue())['source_status'],'observed_repository_text_not_reader_binding')


class PreviewTransportTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.root=Path(self.folder.name)
        self.run=self.root/'run';self.run.mkdir()
        write_json(self.run/'inputs/recipe.json',RECIPE)
        write_bytes(self.run/'renders/perspective.png',png())
        self.info={'status':'PASS','mode':'build','requested_views':['perspective'],
                   'recipe_sha256':digest(RECIPE),'build_id':'run-synthetic-mocked-no-blender',
                   'artifacts':[{'path':'exports/model.glb','sha256':'a'*64}]}
    def tearDown(self):self.folder.cleanup()
    def produce(self):
        with patch('bible3d.study_preview.verify_run',return_value=self.info):
            return create_preview(self.run,ROOT/'research/bronze-altar/hypothesis-a.json',self.root/'preview.zip')
    def test_mocked_preview_is_only_transport_not_reader_acceptance(self):
        result=self.produce();self.assertEqual(result['status'],'PASS')
        self.assertEqual(result['reader_import'],'NOT_IMPLEMENTED')
        with zipfile.ZipFile(self.root/'preview.zip') as arc:
            self.assertEqual(set(arc.namelist()),{'manifest.json','preview.png'})
            manifest=json.loads(arc.read('manifest.json'))
        self.assertEqual(manifest['status'],'PREVIEW_ONLY_NOT_READER_ACCEPTED')
        self.assertIs(manifest['scripts_included'],False)
        self.assertIs(manifest['quote_text_included'],False)
        self.assertEqual(manifest['reviews']['rights'],'NOT_REVIEWED')
    def test_real_synthetic_fixture_classification_blocked(self):
        with patch('bible3d.study_preview.verify_run',return_value={**self.info,'mode':'fixture'}):
            with self.assertRaises(Error):create_preview(self.run,ROOT/'research/bronze-altar/hypothesis-a.json',self.root/'blocked.zip')
        self.assertFalse((self.root/'blocked.zip').exists())
    def test_extra_script_entry_rejected(self):
        self.produce()
        with zipfile.ZipFile(self.root/'preview.zip','a') as arc:arc.writestr('malicious.py','print(1)')
        with self.assertRaises(Error):verify_preview(self.root/'preview.zip')
    def test_modified_png_identity_rejected_even_with_valid_zip(self):
        self.produce()
        with zipfile.ZipFile(self.root/'preview.zip') as arc:
            manifest=arc.read('manifest.json');image=arc.read('preview.png')
        (self.root/'preview.zip').unlink() # Only disposable test data under temporary root.
        with zipfile.ZipFile(self.root/'preview.zip','x') as arc:
            arc.writestr('manifest.json',manifest)
            arc.writestr('preview.png',image[:-1]+bytes([image[-1]^1]))
        with self.assertRaises(Error):verify_preview(self.root/'preview.zip')
    def test_cannot_overwrite_preview(self):
        self.produce()
        with patch('bible3d.study_preview.verify_run',return_value=self.info):
            with self.assertRaises(Error):create_preview(self.run,ROOT/'research/bronze-altar/hypothesis-a.json',self.root/'preview.zip')

    def test_library_selects_only_exact_unapproved_preview_zip(self):
        from bible3d.library_server import LibraryServer
        result=self.produce()
        server=LibraryServer([],0,study_preview_file=self.root/'preview.zip',
                             expected_study_preview_sha256=result['sha256'])
        try:
            view=server.catalog_summary
            candidate=view['study_preview_candidate']
            self.assertEqual(candidate['asset_id'],'bronze-altar')
            self.assertEqual(candidate['classification'],'PREVIEW_ONLY_NOT_READER_ACCEPTED')
            self.assertEqual(candidate['reader_binding'],'UNRESOLVED')
            for name in ('editorial','visual','rights','consumer'):
                self.assertEqual(candidate[name],'NOT_REVIEWED')
            self.assertEqual(candidate['publication'],'NOT_AUTHORIZED')
            self.assertEqual(candidate['library_import'],'NOT_IMPLEMENTED')
            self.assertEqual(view['validated_saved_builds'],0)
            self.assertFalse(view['writes_performed'])
            self.assertNotIn(str(self.root),json.dumps(view))
        finally:server.server_close()

    def test_library_refuses_missing_bad_or_changed_preview_hash(self):
        from bible3d.library_server import LibraryServer
        result=self.produce()
        kwargs={'study_preview_file':self.root/'preview.zip',
                'expected_study_preview_sha256':result['sha256']}
        for wrong in ('0'*64, 'not-a-sha', result['sha256'].upper()):
            with self.subTest(wrong=wrong),self.assertRaises(Error):
                LibraryServer([],0,study_preview_file=kwargs['study_preview_file'],
                              expected_study_preview_sha256=wrong)
        with self.assertRaises(Error):
            LibraryServer([],0,study_preview_file=kwargs['study_preview_file'])
        with self.assertRaises(Error):
            LibraryServer([],0,expected_study_preview_sha256=result['sha256'])
        (self.root/'preview.zip').write_bytes((self.root/'preview.zip').read_bytes()+b'tamper')
        with self.assertRaises(Error):LibraryServer([],0,**kwargs)

    def test_library_refuses_forged_approval_inside_exact_sha_zip(self):
        from bible3d.library_server import LibraryServer
        from bible3d.io import file_hash
        self.produce()
        with zipfile.ZipFile(self.root/'preview.zip') as archive:
            manifest=json.loads(archive.read('manifest.json'))
            image=archive.read('preview.png')
        manifest['reviews']['rights']='ACCEPTED'
        replacement=self.root/'forged.zip'
        with zipfile.ZipFile(replacement,'x') as archive:
            archive.writestr('manifest.json',json.dumps(manifest))
            archive.writestr('preview.png',image)
        with self.assertRaises(Error):
            LibraryServer([],0,study_preview_file=replacement,
                          expected_study_preview_sha256=file_hash(replacement))

    def test_library_preview_drift_returns_http_409(self):
        from bible3d.library_server import LibraryServer
        import http.client
        import threading
        report=self.produce()
        archive=self.root/'preview.zip'
        server=LibraryServer([],0,study_preview_file=archive,
                             expected_study_preview_sha256=report['sha256'])
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            def request():
                conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=5)
                conn.request('GET',server.prefix+'api/library',headers={'Host':server.allowed_host})
                response=conn.getresponse()
                status=response.status
                data=response.read()
                conn.close()
                return status,data
            self.assertEqual(request()[0],200)
            archive.write_bytes(archive.read_bytes()+b'changed')
            status,body=request()
            self.assertEqual(status,409)
            self.assertNotIn(str(self.root).encode(),body)
        finally:
            server.shutdown()
            thread.join(timeout=4)
            server.server_close()


if __name__=='__main__':unittest.main()
