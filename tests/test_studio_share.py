"""Synthetic static Studio share transport tests, not native Blender acceptance."""
from __future__ import annotations
import copy
import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
import zipfile
import zlib
from bible3d.fixture import glb_bytes
from bible3d.io import Error,load
from bible3d.studio_share import (inspect_studio_vessel_share,
    PILOT_RECIPE,PILOT_CONSTRUCTION,SHARE_FILES)
from bible3d.build import ROOT


def png():
    def chunk(t,p):return struct.pack('>I',len(p))+t+p+struct.pack('>I',zlib.crc32(t+p)&0xffffffff)
    width,height=2,2
    header=struct.pack('>IIBBBBB',width,height,8,6,0,0,0)
    pixels=(b'\0'+bytes([77,122,88,255]*width))*height
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',header)+chunk(b'IDAT',zlib.compress(pixels))+chunk(b'IEND',b'')


def glb():
    src=glb_bytes(load(ROOT/'recipes/synthetic-vessel.json'))
    n=struct.unpack_from('<I',src,12)[0]
    d=json.loads(src[20:20+n]);binary=src[28+n:]
    for node in d['nodes']:
        node['extras']['bas_part_id']=node['extras'].pop('bible3d_part_id')
        node['extras'].pop('bible3d_label',None)
    b=json.dumps(d,separators=(',',':')).encode()
    b+=b' '*((-len(b))%4)
    return (struct.pack('<4sII',b'glTF',2,28+len(b)+len(binary))+
            struct.pack('<II',len(b),0x4e4f534a)+b+
            struct.pack('<II',len(binary),0x004e4942)+binary), sorted(node['extras']['bas_part_id'] for node in d['nodes'])


class StudioShareInspect(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        g,parts=glb()
        files={name: (g if name=='asset.glb' else png()) for name in SHARE_FILES}
        self.parts=parts
        self.files=files
        self.manifest={
            'schema':'nw.blender.share/1',
            'disposition':'UNREVIEWED_NATIVE_CANDIDATE',
            'asset_id':'bible-vessel','project':'app-bible-3d-assets',
            'producer_source_sha256':'a'*64,'recipe_sha256':PILOT_RECIPE,
            'construction_sha256':PILOT_CONSTRUCTION,
            'private_manifest_sha256':'b'*64,'blender_version':'5.2.2',
            'blender_executable_sha256':'c'*64,
            'coordinate_frame':'RH_Z_UP_FRONT_MINUS_Y_METERS',
            'bounds_m':{'min':[-.3,-.3,0],'max':[.3,.3,.8]},
            'semantic_parts':parts,'material_names':['clay'],
            'files':[{'path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
                     for name,raw in sorted(files.items())],
            'consumer_acceptance':'NOT_RUN','art_review':'NOT_RUN',
            'historical_review':'NOT_RUN','rights_review':'NOT_RUN',
            'provenance_note':'Unreviewed native illustrative candidate.',
            'limitations':['Synthetic test package; NOT a native Blender run.'],
        }
    def package(self,manifest=None,files=None,extra=None,mutate=None):
        p=self.root/('fixture-'+str(len(list(self.root.glob('fixture-*.zip'))))+'.zip')
        manifest=copy.deepcopy(self.manifest if manifest is None else manifest)
        rows=self.files if files is None else files
        with zipfile.ZipFile(p,'x',compression=zipfile.ZIP_DEFLATED) as z:
            for name,raw in rows.items():
                if mutate and name==mutate[0]:raw=mutate[1](raw)
                z.writestr(name,raw)
            z.writestr('share-manifest.json',json.dumps(manifest).encode())
            if extra:z.writestr(extra[0],extra[1])
        return p,hashlib.sha256(p.read_bytes()).hexdigest()
    def test_synthetic_structure_pass_but_no_promotion(self):
        p,h=self.package()
        r=inspect_studio_vessel_share(p,h)
        self.assertEqual(r['status'],'PASS')
        self.assertEqual(r['glb']['semantic_parts'],3)
        self.assertEqual(r['consumer_acceptance'],'NOT_RUN')
        self.assertEqual(r['bible3d_library_import'],'NOT_IMPLEMENTED')
        self.assertFalse(r['writes_performed'])
        self.assertEqual(len(r['images']),4)
    def test_cli_reads_only_candidate_and_keeps_reviews_not_run(self):
        from bible3d.cli import main
        import contextlib
        import io
        p,h=self.package()
        output=io.StringIO()
        with contextlib.redirect_stdout(output):
            result=main(['catalog','studio-share','--file',str(p),'--expected-sha256',h])
        self.assertEqual(result,0)
        data=json.loads(output.getvalue())
        self.assertEqual(data['consumer_acceptance'],'NOT_RUN')
        self.assertEqual(data['bible3d_library_import'],'NOT_IMPLEMENTED')
        self.assertFalse(data['writes_performed'])

    def test_expected_archive_sha_mandatory_and_correct(self):
        p,h=self.package()
        with self.assertRaises(Error):inspect_studio_vessel_share(p,'0'*64)
        with self.assertRaises(Error):inspect_studio_vessel_share(p,'not-sha')
    def test_wrong_producer_recipe_or_construction_rejected(self):
        for key in ('recipe_sha256','construction_sha256'):
            m=copy.deepcopy(self.manifest);m[key]='9'*64
            p,h=self.package(m)
            with self.assertRaises(Error):inspect_studio_vessel_share(p,h)
    def test_forged_producer_or_review_status_rejected(self):
        for key,value in (('disposition','ACCEPTED'),('consumer_acceptance','PASS'),('rights_review','PASS'),('historical_review','APPROVED')):
            m=copy.deepcopy(self.manifest);m[key]=value
            p,h=self.package(m)
            with self.assertRaises(Error):inspect_studio_vessel_share(p,h)
    def test_unknown_manifest_field_rejected(self):
        m=copy.deepcopy(self.manifest);m['private_path']='C:/private'
        p,h=self.package(m)
        with self.assertRaises(Error):inspect_studio_vessel_share(p,h)
    def test_wrong_project_or_asset_rejected(self):
        for key in ('project','asset_id'):
            m=copy.deepcopy(self.manifest);m[key]='not-supported'
            p,h=self.package(m)
            with self.assertRaises(Error):inspect_studio_vessel_share(p,h)
    def test_extra_private_payload_rejected(self):
        p,h=self.package(extra=('source/script.py',b'print(1)'))
        with self.assertRaises(Error):inspect_studio_vessel_share(p,h)
    def test_missing_view_rejected(self):
        files=dict(self.files);files.pop('renders/front.png')
        p,h=self.package(files=files)
        with self.assertRaises(Error):inspect_studio_vessel_share(p,h)
    def test_file_hash_tamper_rejected(self):
        p,h=self.package(mutate=('renders/front.png',lambda raw:raw[:-3]+b'bad'))
        with self.assertRaises(Error):inspect_studio_vessel_share(p,h)
    def test_png_crc_corrupted_refused_even_when_manifest_hash_matches(self):
        files=dict(self.files);pixels=bytearray(files['renders/front.png']);pixels[30]^=8
        files['renders/front.png']=bytes(pixels)
        m=copy.deepcopy(self.manifest)
        for row in m['files']:
            if row['path']=='renders/front.png':row['sha256']=hashlib.sha256(files[row['path']]).hexdigest()
        p,h=self.package(manifest=m,files=files)
        with self.assertRaisesRegex(Error,'PNG CRC'):inspect_studio_vessel_share(p,h)
    def test_glb_part_mismatch_rejected(self):
        m=copy.deepcopy(self.manifest);m['semantic_parts'][0]='vessel.fake'
        p,h=self.package(m)
        with self.assertRaises(Error):inspect_studio_vessel_share(p,h)
    def test_glb_header_corruption_rejected_even_with_updated_digest(self):
        files=dict(self.files);files['asset.glb']=b'NOTA'+files['asset.glb'][4:]
        m=copy.deepcopy(self.manifest)
        for row in m['files']:
            if row['path']=='asset.glb':row['sha256']=hashlib.sha256(files[row['path']]).hexdigest()
        p,h=self.package(m,files)
        with self.assertRaises(Error):inspect_studio_vessel_share(p,h)
    def test_symlink_zip_rejected(self):
        p,h=self.package(); link=self.root/'alias.zip'
        try:link.symlink_to(p)
        except OSError:self.skipTest('Symlink permissions unavailable')
        with self.assertRaises(Error):inspect_studio_vessel_share(link,h)
    def test_duplicate_manifest_names_rejected(self):
        p=self.root/'evil.zip'
        with zipfile.ZipFile(p,'w') as z:
            z.writestr('share-manifest.json',json.dumps(self.manifest))
            z.writestr('share-manifest.json',json.dumps(self.manifest))
        h=hashlib.sha256(p.read_bytes()).hexdigest()
        with self.assertRaises(Error):inspect_studio_vessel_share(p,h)
    def test_manifest_duplicate_json_field_rejected(self):
        p=self.root/'duplicate-keys.zip'
        with zipfile.ZipFile(p,'w') as z:
            for n,d in self.files.items():z.writestr(n,d)
            manifest=json.dumps(self.manifest)
            manifest=manifest.replace('"asset_id": "bible-vessel"','"asset_id": "bible-vessel", "asset_id": "different"')
            z.writestr('share-manifest.json',manifest)
        h=hashlib.sha256(p.read_bytes()).hexdigest()
        with self.assertRaises(Error):inspect_studio_vessel_share(p,h)
    def test_relative_or_missing_zip_rejected(self):
        with self.assertRaises(Error):inspect_studio_vessel_share(Path('relative.zip'),'a'*64)
        with self.assertRaises((Error,OSError)):inspect_studio_vessel_share(self.root/'missing.zip','a'*64)

if __name__=='__main__':unittest.main()
