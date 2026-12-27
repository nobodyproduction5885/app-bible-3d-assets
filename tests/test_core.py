from __future__ import annotations
import copy
import http.client
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
import zipfile

ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from bible3d.io import Error,load,digest,write_json,write_bytes,fresh_dir,relative_name,file_hash,record_files,verify_files
from bible3d.contracts import validate_recipe,validate_patch,validate_feedback,GENERATORS
from bible3d.geometry import compile_geometry,validate_geometry
from bible3d.fixture import create,glb_bytes
from bible3d.glb import inspect,read_glb
from bible3d.build import verify_run,compare,pack,plan,build,png_info
from bible3d.feedback import import_feedback,text_feedback
from bible3d.server import ReviewServer

VESSEL=load(ROOT/'recipes/synthetic-vessel.json');ALTAR=load(ROOT/'recipes/bronze-altar.json')

def proposal(recipe,key,value):
    return {'schema':'bible3d.patch/1','base_recipe_sha256':digest(recipe),'reason':'Synthetic test change','changes':[{'path':'/parameters/'+key,'old':recipe['parameters'][key],'value':value}]}

def feedback_for(run):
    r=load(run/'result.json')
    return {'schema':'bible3d.feedback/1','build_id':r['build_id'],'recipe_sha256':r['recipe_sha256'],'model_sha256':file_hash(run/'exports/model.glb'),'asset_id':r['asset_id'],
            'annotations':[{'id':'A01','part_id':'vessel.body','comment':'Keep the height; widen the neck slightly.','point':None,'camera':{'yaw':.65,'pitch':.32,'distance':1.5,'target':[0,.25,0]},'view_mode':'solid'}]}

def mutate_glb(path,fn):
    doc,blob=read_glb(path);fn(doc,blob)
    js=json.dumps(doc,separators=(',',':'),allow_nan=False).encode();js+=b' '*((-len(js))%4)
    path.write_bytes(struct.pack('<4sII',b'glTF',2,28+len(js)+len(blob))+struct.pack('<II',len(js),0x4e4f534a)+js+struct.pack('<II',len(blob),0x004e4942)+blob)

class Recipes(unittest.TestCase):
    def test_examples_valid(self):
        for r in (VESSEL,ALTAR):self.assertEqual(validate_recipe(r),r)
    def test_input_is_not_mutated(self):
        r=copy.deepcopy(VESSEL);x=validate_recipe(r);x['parameters']['height_m']=.6;self.assertEqual(r,VESSEL)
    def test_unknown_generator_rejected(self):
        r=copy.deepcopy(VESSEL);r['generator']='angel.v1'
        with self.assertRaises(Error):validate_recipe(r)
    def test_no_arbitrary_script_field(self):
        r=copy.deepcopy(VESSEL);r['python']='print(1)'
        with self.assertRaises(Error):validate_recipe(r)
    def test_recipe_cannot_approve_itself(self):
        r=copy.deepcopy(VESSEL);r['interpretation']['status']='approved'
        with self.assertRaises(Error):validate_recipe(r)
    def test_source_cannot_claim_verification(self):
        r=copy.deepcopy(ALTAR);r['source_references'][0]['status']='verified'
        with self.assertRaises(Error):validate_recipe(r)
    def test_handles_single_not_supported(self):
        r=copy.deepcopy(VESSEL);r['parameters']['handles']=1
        with self.assertRaises(Error):validate_recipe(r)
    def test_thick_wall_rejected(self):
        r=copy.deepcopy(VESSEL);r['parameters'].update(radius_m=.07,neck_ratio=.25,wall_m=.05,height_m=.25)
        with self.assertRaises(Error):validate_recipe(r)
    def test_original_dimensions_not_silently_changed(self):
        r=copy.deepcopy(ALTAR);r['parameters']['width_cubits']=6
        with self.assertRaises(Error):validate_recipe(r)
    def test_plan_no_output_writes(self):
        p=plan(ROOT/'recipes/bronze-altar.json',render=False);self.assertEqual(p['part_count'],15);self.assertFalse(p['writes_performed']);self.assertNotIn('render',p['stages'])
    def test_unsupported_profile_rejected(self):
        with self.assertRaises(Error):plan(ROOT/'recipes/bronze-altar.json','aaa')
    def test_unsupported_camera_rejected(self):
        with self.assertRaises(Error):plan(ROOT/'recipes/bronze-altar.json',views=['secret-path'])

class Geometry(unittest.TestCase):
    def test_deterministic_geometry(self):
        for r in (VESSEL,ALTAR):self.assertEqual([p.metadata() for p in compile_geometry(r)],[p.metadata() for p in compile_geometry(r)])
    def test_meshes_finite_and_bounded(self):
        for r in (VESSEL,ALTAR):validate_geometry(compile_geometry(r))
    def test_unique_semantic_ids(self):
        for r in (VESSEL,ALTAR):
            parts=compile_geometry(r);self.assertEqual(len({p.id for p in parts}),len(parts))
    def test_box_dimensions_match_explicit_conversion(self):
        p=next(p for p in compile_geometry(ALTAR) if p.id=='altar.body.front');bb=p.metadata()['bounds_m']
        self.assertAlmostEqual(bb['max'][0]-bb['min'][0],5*.4572,7);self.assertAlmostEqual(bb['max'][2],3*.4572,7)
    def test_horn_change_preserves_other_components(self):
        r=copy.deepcopy(ALTAR);r['parameters']['horn_height_m']=.24
        before={p.id:p.metadata()['geometry_sha256'] for p in compile_geometry(ALTAR)};after={p.id:p.metadata()['geometry_sha256'] for p in compile_geometry(r)}
        self.assertEqual([k for k in before if before[k]!=after[k]],['altar.horn.front_left','altar.horn.front_right','altar.horn.back_left','altar.horn.back_right'])
    def test_material_change_preserves_geometry(self):
        r=copy.deepcopy(VESSEL);r['material']['roughness']=.4
        self.assertEqual([p.metadata()['geometry_sha256'] for p in compile_geometry(r)],[p.metadata()['geometry_sha256'] for p in compile_geometry(VESSEL)])
    def test_no_handles_variant(self):
        r=copy.deepcopy(VESSEL);r['parameters']['handles']=0;self.assertEqual(len(compile_geometry(r)),1)
    def test_boundary_altar_parameters(self):
        for key,(lo,hi,_) in GENERATORS['altar.v1'].items():
            for value in (lo,hi):
                r=copy.deepcopy(ALTAR);r['parameters'][key]=value;validate_geometry(compile_geometry(r))
    def test_seed_is_recorded_not_fake_variation(self):
        r=copy.deepcopy(VESSEL);r['seed']+=1
        self.assertNotEqual(digest(r),digest(VESSEL));self.assertEqual([p.metadata() for p in compile_geometry(r)],[p.metadata() for p in compile_geometry(VESSEL)])

class FileSafety(unittest.TestCase):
    def setUp(self):self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()
    def test_duplicate_json_key_rejected(self):
        p=self.root/'bad.json';p.write_text('{"a":1,"a":2}')
        with self.assertRaises(Error):load(p)
    def test_nonfinite_json_rejected(self):
        p=self.root/'bad.json';p.write_text('{"a":NaN}')
        with self.assertRaises(Error):load(p)
    def test_json_size_limit(self):
        p=self.root/'bad.json';p.write_text('{}')
        with self.assertRaises(Error):load(p,max_bytes=1)
    def test_output_no_clobber(self):
        p=self.root/'record.json';write_json(p,{'a':1})
        with self.assertRaises(Error):write_json(p,{'a':2})
        self.assertEqual(load(p),{'a':1})
    def test_output_directory_collision(self):
        fresh_dir(self.root/'run')
        with self.assertRaises(Error):fresh_dir(self.root/'run')
    def test_symlink_input_rejected(self):
        p=self.root/'a.json';p.write_text('{}')
        try:(self.root/'link.json').symlink_to(p)
        except OSError:self.skipTest('Host lacks symlink capability')
        with self.assertRaises(Error):load(self.root/'link.json')
    def test_manifest_tamper(self):
        p=self.root/'a.json';p.write_text('{}');inv=record_files(self.root,['a.json']);verify_files(self.root,inv);p.write_text('{"x":1}')
        with self.assertRaises(Error):verify_files(self.root,inv)
    def test_manifest_case_collision(self):
        (self.root/'a').write_text('x');inv=record_files(self.root,['a']);inv.append(dict(inv[0]))
        with self.assertRaises(Error):verify_files(self.root,inv)

class Patches(unittest.TestCase):
    def test_valid_patch_detached_candidate(self):
        p=proposal(VESSEL,'neck_ratio',.55);c=validate_patch(p,VESSEL)
        self.assertEqual(c['parameters']['neck_ratio'],.55);self.assertEqual(VESSEL['parameters']['neck_ratio'],.48)
    def test_stale_baseline(self):
        p=proposal(VESSEL,'neck_ratio',.55);p['base_recipe_sha256']='0'*64
        with self.assertRaises(Error):validate_patch(p,VESSEL)
    def test_wrong_old_value(self):
        p=proposal(VESSEL,'neck_ratio',.55);p['changes'][0]['old']=.4
        with self.assertRaises(Error):validate_patch(p,VESSEL)
    def test_replaying_patch_rejected(self):
        p=proposal(VESSEL,'neck_ratio',.55);new=validate_patch(p,VESSEL)
        with self.assertRaises(Error):validate_patch(p,new)
    def test_execution_path_rejected(self):
        p=proposal(VESSEL,'neck_ratio',.55);p['changes'][0]['path']='/generator/python'
        with self.assertRaises(Error):validate_patch(p,VESSEL)
    def test_duplicate_change(self):
        p=proposal(VESSEL,'neck_ratio',.55);p['changes'].append(copy.deepcopy(p['changes'][0]))
        with self.assertRaises(Error):validate_patch(p,VESSEL)
    def test_noop_rejected(self):
        with self.assertRaises(Error):validate_patch(proposal(VESSEL,'neck_ratio',.48),VESSEL)
    def test_unsafe_output_value_rejected(self):
        with self.assertRaises(Error):validate_patch(proposal(VESSEL,'neck_ratio',99),VESSEL)
    def test_approval_fields_rejected(self):
        p=proposal(VESSEL,'neck_ratio',.55);p['approved']=True
        with self.assertRaises(Error):validate_patch(p,VESSEL)

class GLB(unittest.TestCase):
    def setUp(self):self.temp=tempfile.TemporaryDirectory();self.p=Path(self.temp.name)/'a.glb';self.p.write_bytes(glb_bytes(VESSEL))
    def tearDown(self):self.temp.cleanup()
    def test_fixture_final_bytes_valid(self):self.assertEqual(inspect(self.p)['status'],'PASS')
    def test_malformed_header(self):
        b=bytearray(self.p.read_bytes());b[0]=0;self.p.write_bytes(b)
        with self.assertRaises(Error):inspect(self.p)
    def test_trailing_bytes(self):
        self.p.write_bytes(self.p.read_bytes()+b'xxxx')
        with self.assertRaises(Error):inspect(self.p)
    def test_external_buffer(self):
        mutate_glb(self.p,lambda d,b:d['buffers'][0].update(uri='file:///private.bin'))
        with self.assertRaises(Error):inspect(self.p)
    def test_compressed_extension(self):
        mutate_glb(self.p,lambda d,b:d.update(extensionsUsed=['KHR_draco_mesh_compression']))
        with self.assertRaises(Error):inspect(self.p)
    def test_accessor_escapes_view(self):
        mutate_glb(self.p,lambda d,b:d['accessors'][0].update(count=1000000))
        with self.assertRaises(Error):inspect(self.p)
    def test_missing_semantic_id(self):
        mutate_glb(self.p,lambda d,b:d['nodes'][0].update(extras={}))
        with self.assertRaises(Error):inspect(self.p)
    def test_duplicate_semantic_id(self):
        mutate_glb(self.p,lambda d,b:d['nodes'][1]['extras'].update(bible3d_part_id='vessel.body'))
        with self.assertRaises(Error):inspect(self.p)
    def test_wrong_expected_ids(self):
        with self.assertRaises(Error):inspect(self.p,{'unknown'})
    def test_scene_cycle(self):
        mutate_glb(self.p,lambda d,b:d['nodes'][0].update(children=[0]))
        with self.assertRaises(Error):inspect(self.p)
    def test_nontriangle_mode(self):
        mutate_glb(self.p,lambda d,b:d['meshes'][0]['primitives'][0].update(mode=1))
        with self.assertRaises(Error):inspect(self.p)
    def test_sparse_accessor(self):
        mutate_glb(self.p,lambda d,b:d['accessors'][0].update(sparse={'count':1}))
        with self.assertRaises(Error):inspect(self.p)
    def test_texture_not_silently_ignored(self):
        mutate_glb(self.p,lambda d,b:d['materials'][0]['pbrMetallicRoughness'].update(baseColorTexture={'index':0}))
        with self.assertRaises(Error):inspect(self.p)
    def test_unsafe_material_scalar(self):
        mutate_glb(self.p,lambda d,b:d['materials'][0]['pbrMetallicRoughness'].update(metallicFactor=2))
        with self.assertRaises(Error):inspect(self.p)
    def test_nonfinite_position(self):
        raw=bytearray(self.p.read_bytes());n=struct.unpack_from('<I',raw,12)[0];struct.pack_into('<f',raw,28+n,float('nan'));self.p.write_bytes(raw)
        with self.assertRaises(Error):inspect(self.p)

class RunsAndFeedback(unittest.TestCase):
    def setUp(self):self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.run=self.root/'run';create(self.run)
    def tearDown(self):self.temp.cleanup()
    def test_fixture_is_never_blender_pass(self):
        r=verify_run(self.run);self.assertEqual(r['mode'],'fixture');self.assertEqual(r['status'],'FIXTURE');self.assertIsNone(r['toolchain']['blender'])
    def test_tampered_result_recipe_hash(self):
        r=load(self.run/'result.json');r['recipe_sha256']='0'*64;(self.run/'result.json').write_text(json.dumps(r))
        with self.assertRaises(Error):verify_run(self.run)
    def test_tampered_model_detected(self):
        p=self.run/'exports/model.glb';p.write_bytes(p.read_bytes()+b'x')
        with self.assertRaises(Error):verify_run(self.run)
    def test_escaped_render_reference_rejected(self):
        r=load(self.run/'result.json');r['requested_views']=['../../outside'];(self.run/'result.json').write_text(json.dumps(r))
        with self.assertRaises(Error):verify_run(self.run)
    def test_feedback_validates_exact_baseline(self):
        f=feedback_for(self.run);self.assertEqual(validate_feedback(f,verify_run(self.run),{'vessel.body','vessel.handle.left','vessel.handle.right'}),f)
    def test_stale_feedback_rejected(self):
        f=feedback_for(self.run);f['build_id']='other'
        with self.assertRaises(Error):validate_feedback(f,verify_run(self.run),{'vessel.body'})
    def test_unknown_part_rejected(self):
        f=feedback_for(self.run);f['annotations'][0]['part_id']='vessel.missing'
        with self.assertRaises(Error):validate_feedback(f,verify_run(self.run),{'vessel.body'})
    def test_bad_camera_rejected(self):
        f=feedback_for(self.run);f['annotations'][0]['camera']['pitch']=4
        with self.assertRaises(Error):validate_feedback(f,verify_run(self.run),{'vessel.body'})
    def test_feedback_no_approval_injection(self):
        f=feedback_for(self.run);f['approved']=True
        with self.assertRaises(Error):validate_feedback(f,verify_run(self.run),{'vessel.body'})
    def test_feedback_roundtrip(self):
        f=feedback_for(self.run);p=self.root/'in.json';write_json(p,f)
        r=import_feedback(self.run,p,self.root/'retained.json');self.assertEqual(r['annotations'],1)
        text_feedback(self.run,p,self.root/'paste.txt');t=(self.root/'paste.txt').read_text();self.assertIn('vessel.body',t);self.assertIn('Complete recipe',t);self.assertIn(f['model_sha256'],t)
    def test_review_pack_data_only(self):
        pack(self.run,self.root/'review.zip')
        with zipfile.ZipFile(self.root/'review.zip') as z:
            self.assertNotIn('native/asset.blend',z.namelist());self.assertFalse(any(n.endswith(('.py','.js','.ps1')) for n in z.namelist()));self.assertEqual(json.loads(z.read('pack.json'))['status'],'SYNTHETIC_REVIEW_FIXTURE')
    def test_fixture_cannot_be_study_pack(self):
        with self.assertRaises(Error):pack(self.run,self.root/'bad.zip','study')
        self.assertFalse((self.root/'bad.zip').exists())
    def test_review_pack_no_clobber(self):
        p=self.root/'review.zip';pack(self.run,p);h=file_hash(p)
        with self.assertRaises(Error):pack(self.run,p)
        self.assertEqual(h,file_hash(p))
    def test_compare_retains_source(self):
        run2=self.root/'other';create(run2);before=file_hash(self.run/'result.json');r=compare(self.run,run2)
        self.assertTrue(r['same_model_bytes']);self.assertFalse(r['geometry_changed']);self.assertEqual(file_hash(self.run/'result.json'),before)
    def test_build_fails_before_write_if_blender_missing(self):
        with patch('bible3d.build.probe',side_effect=Error('missing')):
            with self.assertRaises(Error):build(ROOT/'recipes/synthetic-vessel.json',self.root/'out')
        self.assertFalse((self.root/'out').exists())
    def test_failed_worker_retains_failure_not_success(self):
        fake={'executable':str(Path(sys.executable)),'executable_sha256':file_hash(sys.executable),'version':'5.2.2'}
        with patch('bible3d.build.probe',return_value=fake),patch('bible3d.build.run_worker',return_value=1):
            with self.assertRaises(Error):build(ROOT/'recipes/synthetic-vessel.json',self.root/'failed',render=False)
        r=load(self.root/'failed/result.json');self.assertEqual(r['status'],'FAIL');self.assertTrue((self.root/'failed/inputs/runtime/worker/run_asset.py').exists())
    def test_zero_exit_missing_worker_result_is_not_pass(self):
        fake={'executable':str(Path(sys.executable)),'executable_sha256':file_hash(sys.executable),'version':'5.2.2'}
        with patch('bible3d.build.probe',return_value=fake),patch('bible3d.build.run_worker',return_value=0):
            with self.assertRaises(Error):build(ROOT/'recipes/synthetic-vessel.json',self.root/'missing-result',render=False)
        self.assertEqual(load(self.root/'missing-result/result.json')['status'],'FAIL')

class Server(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.run=Path(self.temp.name)/'run';create(self.run);self.server=ReviewServer(self.run,0)
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
    def tearDown(self):self.server.shutdown();self.server.server_close();self.thread.join();self.temp.cleanup()
    def request(self,path='',method='GET',headers=None):
        c=http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=3);c.request(method,self.server.prefix+path,headers=headers or {});r=c.getresponse();data=r.read();status=r.status;hdr=dict(r.getheaders());c.close();return status,hdr,data
    def test_model_read_success(self):self.assertEqual(self.request('exports/model.glb')[0],200)
    def test_api_no_local_execution_path(self):
        code,headers,raw=self.request('api/review');self.assertEqual(code,200);self.assertNotIn(str(self.run).encode(),raw)
    def test_no_native_file_route(self):self.assertEqual(self.request('native/asset.blend')[0],404)
    def test_no_job_file_route(self):self.assertEqual(self.request('inputs/job.json')[0],404)
    def test_no_post(self):self.assertEqual(self.request('api/review','POST')[0],405)
    def test_host_guard(self):self.assertEqual(self.request('api/review',headers={'Host':'evil.example'})[0],403)
    def test_origin_guard(self):self.assertEqual(self.request('api/review',headers={'Origin':'https://evil.example'})[0],403)
    def test_cross_site_guard(self):self.assertEqual(self.request('api/review',headers={'Sec-Fetch-Site':'cross-site'})[0],403)
    def test_traversal_guard(self):self.assertEqual(self.request('../result.json')[0],404)
    def test_encoded_traversal_guard(self):self.assertEqual(self.request('%2e%2e/result.json')[0],404)
    def test_security_headers(self):
        h=self.request()[1];self.assertEqual(h['Cache-Control'],'no-store');self.assertIn("frame-ancestors 'none'",h['Content-Security-Policy']);self.assertEqual(h['X-Content-Type-Options'],'nosniff')
    def test_later_model_drift_rejected(self):
        p=self.run/'exports/model.glb';p.write_bytes(p.read_bytes()+b'x');self.assertEqual(self.request('exports/model.glb')[0],409)
    def test_token_required(self):
        c=http.client.HTTPConnection('127.0.0.1',self.server.server_port);c.request('GET','/api/review');r=c.getresponse();self.assertEqual(r.status,404);r.read();c.close()

class DeliveryBoundary(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.run=self.root/'run';create(self.run)
    def tearDown(self):self.temp.cleanup()
    def test_scale_drift_rejected_even_with_refreshed_hash(self):
        mutate_glb(self.run/'exports/model.glb',lambda d,b:d['nodes'][0].update(scale=[2,2,2]))
        result=load(self.run/'result.json')
        for row in result['artifacts']:
            if row['path']=='exports/model.glb':row['sha256']=file_hash(self.run/row['path']);row['bytes']=(self.run/row['path']).stat().st_size
        (self.run/'result.json').write_text(json.dumps(result))
        with self.assertRaises(Error):verify_run(self.run)
    def test_claimed_geometry_count_rejected(self):
        result=load(self.run/'result.json');result['geometry']['vertices']=1
        (self.run/'result.json').write_text(json.dumps(result))
        with self.assertRaises(Error):verify_run(self.run)
    def test_server_omits_tool_paths_and_private_artifact_inventory(self):
        result=verify_run(self.run);result['toolchain']={'blender':{'executable':'C:/private/secret/blender.exe'}}
        with patch('bible3d.server.verify_run',return_value=result):server=ReviewServer(self.run,0)
        try:
            raw=json.dumps(server.payload);self.assertNotIn('secret',raw);self.assertNotIn('toolchain',server.payload['result'])
            self.assertEqual([r['path'] for r in server.payload['result']['artifacts']],['exports/model.glb'])
        finally:server.server_close()
    def test_schema_profile_reference_matches_authority(self):
        from bible3d.contracts import PROFILES
        self.assertEqual(load(ROOT/'profiles/profiles.json')['profiles'],PROFILES)
    def test_portable_bundle_has_integrity_and_selected_recipe(self):
        from bible3d.cli import main
        import contextlib,io
        out=self.root/'portable.zip'
        with contextlib.redirect_stdout(io.StringIO()):code=main(['bundle','--recipe','synthetic-vessel','--out',str(out)])
        self.assertEqual(code,0)
        with zipfile.ZipFile(out) as z:
            self.assertIsNone(z.testzip());names=z.namelist();self.assertIn('Bible3D-Portable/SOURCE-MANIFEST.json',names)
            self.assertIn('Bible3D-Portable/recipes/selected.json',names)
            for n in names:relative_name(n)

class CLI(unittest.TestCase):
    def command(self,*args):
        p=subprocess.run([sys.executable,'-m','bible3d',*args],cwd=ROOT,capture_output=True,text=True,timeout=20)
        return p,json.loads(p.stdout)
    def test_plan_cli(self):
        p,r=self.command('plan','--recipe','synthetic-vessel');self.assertEqual(p.returncode,0);self.assertEqual(r['part_count'],3)
    def test_validation_error_cli(self):
        p,r=self.command('validate','--recipe','missing-file.json');self.assertNotEqual(p.returncode,0);self.assertEqual(r['status'],'FAIL')
    def test_catalog_count(self):
        p,r=self.command('catalog','validate');self.assertEqual(r['assets'],1359);self.assertEqual(r['categories'],33)
    def test_evidence_no_false_verification(self):
        p,r=self.command('evidence','validate','--recipe','bronze-altar');self.assertEqual(r['source_verification'],'NOT_ESTABLISHED')

# Isolated negative cases have their own test names and fail independently.
for i,value in enumerate([float('nan'),float('inf'),-1,True,'0.55',None,{},[]]):
    def test(self,value=value):
        r=copy.deepcopy(VESSEL);r['parameters']['height_m']=value
        with self.assertRaises(Error):validate_recipe(r)
    setattr(Recipes,f'test_invalid_numeric_{i+1:02d}',test)
for i,value in enumerate(['../escape','/absolute','a\\b','C:evil','x/../y','x//y','%2f','x/NUL','con.txt','a.','a ','a\x00b']):
    def test(self,value=value):
        with self.assertRaises(Error):relative_name(value)
    setattr(FileSafety,f'test_unsafe_path_{i+1:02d}',test)

if __name__=='__main__':unittest.main(verbosity=2)
