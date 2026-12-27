"""Negative contract tests. Mocked production records are NOT Blender evidence."""
from pathlib import Path
import contextlib
import copy
import hashlib
import json
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib

from bible3d import build as engine
from bible3d.contracts import PROFILES
from bible3d.fixture import create, glb_bytes
from bible3d.geometry import compile_geometry
from bible3d.glb import inspect, read_glb
from bible3d.io import Error, digest, file_hash, load, ordinary, record_files, write_bytes, write_json
from bible3d.png import png_info
from bible3d.source import bundle, source_snapshot

ROOT = Path(__file__).resolve().parents[1]


def png(width=2, height=2, *, pixel_data=None, compressed=None, filter_byte=0):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
    scanlines = pixel_data if pixel_data is not None else (bytes([filter_byte]) + bytes(width*4)) * height
    encoded = compressed if compressed is not None else zlib.compress(scanlines)
    return b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0)) + chunk(b'IDAT', encoded) + chunk(b'IEND', b'')


class BoundedReads(unittest.TestCase):
    def test_numeric_overflow_is_not_finite_json(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'bad.json'; path.write_text('{"value": 1e400}')
            with self.assertRaises(Error): load(path)

    def test_python_311_reparse_flag_is_rejected(self):
        import stat
        from types import SimpleNamespace
        with patch.object(Path, 'lstat', return_value=SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=0x400)):
            with self.assertRaisesRegex(Error, 'reparse'): ordinary(Path('/synthetic'))

    def test_empty_view_selection_is_not_defaulted(self):
        with self.assertRaises(Error): engine.plan(ROOT/'recipes/synthetic-vessel.json', views=[])

    def test_timeout_refused_before_output_or_tool(self):
        with patch('bible3d.build.probe', side_effect=AssertionError('must not probe')):
            for timeout in (True, 0, 1e20, '900'):
                with self.subTest(timeout=timeout), self.assertRaises(Error):
                    engine.build(ROOT/'recipes/synthetic-vessel.json', Path('never-created'), timeout=timeout)


class PNGChecks(unittest.TestCase):
    def check_image(self, raw):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)/'image.png'; path.write_bytes(raw)
            return png_info(path)

    def test_decodable_png(self): self.assertEqual(self.check_image(png()), {'width':2,'height':2})
    def test_invalid_compressed_stream_with_valid_crc(self):
        with self.assertRaises(Error): self.check_image(png(compressed=b'not a zlib stream'))
    def test_truncated_scanlines(self):
        with self.assertRaises(Error): self.check_image(png(pixel_data=b'\0'))
    def test_extra_decoded_pixels(self):
        with self.assertRaises(Error): self.check_image(png(pixel_data=b'\0'*100))
    def test_invalid_filter(self):
        with self.assertRaises(Error): self.check_image(png(filter_byte=5))
    def test_second_zlib_stream(self):
        with self.assertRaises(Error): self.check_image(png(compressed=zlib.compress(bytes(18))+zlib.compress(b'extra')))
    def test_bad_crc(self):
        data=bytearray(png());data[-1]^=1
        with self.assertRaises(Error):self.check_image(data)


class GLBReferences(unittest.TestCase):
    def test_negative_or_boolean_references(self):
        with tempfile.TemporaryDirectory() as temp:
            run=Path(temp)/'run';create(run);path=run/'exports/model.glb'
            doc,blob=read_glb(path)
            for target in ('mesh','bufferView'):
                for value in (-1, True, 99999):
                    with self.subTest(target=target,value=value):
                        changed=copy.deepcopy(doc)
                        if target=='mesh':changed['nodes'][0]['mesh']=value
                        else:changed['accessors'][0]['bufferView']=value
                        data=json.dumps(changed,separators=(',',':')).encode();data+=b' '*((-len(data))%4)
                        path.write_bytes(struct.pack('<4sII',b'glTF',2,28+len(data)+len(blob))+struct.pack('<II',len(data),0x4e4f534a)+data+struct.pack('<II',len(blob),0x004e4942)+blob)
                        with self.assertRaises(Error):inspect(path)


class SourceChecks(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)/'source';self.root.mkdir()
        write_bytes(self.root/'README.md',b'delivery\n')
        write_json(self.root/'SOURCE-MANIFEST.json',{'schema':'bible3d.source-manifest/1','files':record_files(self.root,['README.md'])})
    def tearDown(self):self.temp.cleanup()
    def test_delivery_inventory_verifies(self):self.assertEqual(source_snapshot(self.root)[0]['source_mode'],'delivery')
    def test_delivery_drift_rejected(self):
        (self.root/'README.md').write_text('changed')
        with self.assertRaises(Error):source_snapshot(self.root)
    def test_delivery_bundle_excludes_untracked_files(self):
        write_bytes(self.root/'secret.env',b'private-test-value')
        recipe=load(ROOT/'recipes/synthetic-vessel.json');out=self.root.parent/'portable.zip'
        bundle(self.root,recipe,out)
        import zipfile
        with zipfile.ZipFile(out) as archive:
            self.assertFalse(any('secret' in name for name in archive.namelist()))
            self.assertIn('Bible3D-Portable/recipes/selected.json',archive.namelist())
        with self.assertRaises(Error):bundle(self.root,recipe,out)
    def test_output_inside_source_refused(self):
        with self.assertRaises(Error):bundle(self.root,load(ROOT/'recipes/synthetic-vessel.json'),self.root/'bad.zip')
    def _git(self, root, *args):
        data=b'committed\n';sha=hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()
        if args==('rev-parse','--show-toplevel'):return (str(root)+'\n').encode()
        if args==('rev-parse','HEAD'):return b'1'*40+b'\n'
        if args==('rev-parse','HEAD^{tree}'):return b'2'*40+b'\n'
        if args==('ls-tree','-rz','--full-tree','HEAD'):return ('100644 blob '+sha+'\tREADME.md\0').encode()
        raise AssertionError(args)
    def test_git_mode_ignores_historical_manifest(self):
        (self.root/'.git').mkdir();(self.root/'README.md').write_bytes(b'committed\n')
        with patch('bible3d.source._git',side_effect=self._git):
            report,files=source_snapshot(self.root)
        self.assertEqual(report['source_mode'],'git');self.assertEqual(set(files),{'README.md'})
    def test_git_mode_reports_lf_normalization(self):
        (self.root/'.git').mkdir();(self.root/'README.md').write_bytes(b'committed\r\n')
        with patch('bible3d.source._git',side_effect=self._git):
            report,_=source_snapshot(self.root)
        self.assertEqual(report['lf_normalized_paths'],['README.md'])
    def test_git_drift_does_not_fall_back_to_delivery(self):
        (self.root/'.git').mkdir()
        with patch('bible3d.source._git',side_effect=self._git),self.assertRaises(Error):source_snapshot(self.root)


class SavedRunChecks(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.run=self.root/'run'
        self.tool={'executable':sys.executable,'executable_sha256':file_hash(sys.executable),'version':'5.2.2'}
        self.make_run(self.run)
    def tearDown(self):self.temp.cleanup()
    @staticmethod
    def mock_worker(exe, script, job_path, out, timeout):
        job=load(job_path);recipe=load(out/'inputs/recipe.json');parts=compile_geometry(recipe)
        write_bytes(out/'exports/model.glb',glb_bytes(recipe))
        write_json(out/'exports/parts.json',{'schema':'bible3d.parts/1','asset_id':recipe['asset_id'],'recipe_sha256':digest(recipe),'parts':[p.metadata() for p in parts]})
        write_bytes(out/'native/asset.blend',b'BLENDER-test-only-not-native'+bytes(64))
        bounds={end:[fn(p.metadata()['bounds_m'][end][i] for p in parts) for i in range(3)] for end,fn in (('min',min),('max',max))}
        views=[]
        if job['render']:
            for name in job['views']:
                size=PROFILES[job['profile']]['resolution'];write_bytes(out/f'renders/{name}.png',png(size,size))
                views.append({'name':name,'path':f'renders/{name}.png','camera_world_matrix':[[1,0,0,0],[0,1,0,0],[0,0,1,0],[0,0,0,1]],'ortho_scale':1})
        write_json(out/'reports/worker.json',{'schema':'bible3d.worker-result/1','status':'PASS',
            'build_id':job['build_id'],'recipe_sha256':job['recipe_sha256'],'runtime_sha256':job['runtime_sha256'],
            'blender_version':job['blender_version'],'profile':PROFILES[job['profile']],
            'render_engine':'CYCLES','device':'CPU','part_count':len(parts),'source_bounds_m':bounds,
            'render_status':'PASS' if job['render'] else 'NOT_RUN','views':views,'scope':'MOCK ONLY, NOT BLENDER'})
        return 0
    def make_run(self,run,render=False):
        with patch('bible3d.build.probe',return_value=self.tool),patch('bible3d.build.run_worker',side_effect=self.mock_worker):
            return engine.build(ROOT/'recipes/synthetic-vessel.json',run,render=render)
    def change(self, name, action, reseal=True):
        path=self.run/name;value=load(path);action(value);path.write_text(json.dumps(value))
        if reseal and name!='result.json':self.reseal()
    def reseal(self):
        path=self.run/'result.json';result=load(path)
        result['artifacts']=record_files(self.run,[row['path'] for row in result['artifacts']])
        path.write_text(json.dumps(result))
    def test_mock_record_contract_passes_not_blender_qualification(self):self.assertEqual(engine.verify_run(self.run)['status'],'PASS')
    def test_title_cannot_drift(self):
        self.change('result.json',lambda r:r.update(title='changed'))
        with self.assertRaises(Error):engine.verify_run(self.run)
    def test_render_status_cannot_drift(self):
        self.change('result.json',lambda r:r.update(render_status='PASS'))
        with self.assertRaises(Error):engine.verify_run(self.run)
    def test_changed_job_resealed_is_rejected(self):
        self.change('inputs/job.json',lambda r:r.update(build_id='other'))
        with self.assertRaises(Error):engine.verify_run(self.run)
    def test_changed_toolchain_resealed_is_rejected(self):
        self.change('inputs/toolchain.json',lambda r:r['blender'].update(version='5.2.9'))
        with self.assertRaises(Error):engine.verify_run(self.run)
    def test_failed_worker_resealed_is_rejected(self):
        self.change('reports/worker.json',lambda r:r.update(status='FAIL'))
        with self.assertRaises(Error):engine.verify_run(self.run)
    def test_wrong_content_key_rejected(self):
        self.change('result.json',lambda r:r.update(content_key='a'*64))
        with self.assertRaises(Error):engine.verify_run(self.run)
    def test_native_header_resealed_is_rejected(self):
        (self.run/'native/asset.blend').write_bytes(b'not-blender'+bytes(64));self.reseal()
        with self.assertRaises(Error):engine.verify_run(self.run)
    def test_extra_served_artifact_rejected(self):
        write_bytes(self.run/'renders/private.png',png())
        self.change('result.json',lambda r:r['artifacts'].extend(record_files(self.run,['renders/private.png'])))
        with self.assertRaises(Error):engine.verify_run(self.run)
    def test_mock_renders_check_decode_and_inventory(self):
        self.run=self.root/'rendered';self.make_run(self.run,render=True)
        self.assertEqual(engine.verify_run(self.run)['render_status'],'PASS')
        (self.run/'renders/top.png').write_bytes(png())
        self.reseal()
        with self.assertRaises(Error):engine.verify_run(self.run)
    def test_read_only_verification_never_authorizes_foreign_python(self):
        worker=self.run/'inputs/runtime/worker/run_asset.py';worker.write_bytes(worker.read_bytes()+b'\n# unrecognized source\n')
        manifest=load(self.run/'inputs/runtime-manifest.json');manifest['files']=record_files(self.run/'inputs/runtime',[row['path'] for row in manifest['files']]);runtime=digest(manifest['files'])
        (self.run/'inputs/runtime-manifest.json').write_text(json.dumps(manifest))
        for name in ('inputs/job.json','inputs/toolchain.json','reports/worker.json'):
            self.change(name,lambda r:r.update(runtime_sha256=runtime),reseal=False)
        result=load(self.run/'result.json');result['runtime_sha256']=runtime;result['toolchain']['runtime_sha256']=runtime
        result['content_key']=digest({'recipe':result['recipe_sha256'],'runtime':runtime,'blender':self.tool['executable_sha256'],'profile':result['profile'],'views':result['requested_views']})
        (self.run/'result.json').write_text(json.dumps(result));self.reseal()
        engine.verify_run(self.run) # Read-only consistency is not permission to execute.
        with patch('bible3d.build.probe',side_effect=AssertionError('must not run tool')):
            with self.assertRaisesRegex(Error,'Unrecognized frozen runtime'):
                engine.build(self.run/'inputs/recipe.json',self.root/'untrusted',reproduce_from=self.run)
        self.assertFalse((self.root/'untrusted').exists())
    def test_interior_vertex_drift_with_same_counts_and_bounds_is_rejected(self):
        path=self.run/'exports/model.glb';doc,blob=read_glb(path)
        accessor=doc['accessors'][doc['meshes'][0]['primitives'][0]['attributes']['POSITION']]
        view=doc['bufferViews'][accessor['bufferView']]
        offset=view.get('byteOffset',0)+accessor.get('byteOffset',0)
        data=bytearray(blob);value=struct.unpack_from('<f',data,offset)[0]
        struct.pack_into('<f',data,offset,value+0.0005)
        encoded=json.dumps(doc,separators=(',',':')).encode();encoded+=b' '*((-len(encoded))%4)
        path.write_bytes(struct.pack('<4sII',b'glTF',2,28+len(encoded)+len(data))+struct.pack('<II',len(encoded),0x4e4f534a)+encoded+struct.pack('<II',len(data),0x004e4942)+data)
        self.reseal()
        with self.assertRaisesRegex(Error,'vertex differs from source geometry'):engine.verify_run(self.run)
    def test_relocation_retains_original_job_path_without_following_it(self):
        moved=self.root/'moved';self.run.rename(moved)
        self.assertEqual(engine.verify_run(moved)['status'],'PASS')
