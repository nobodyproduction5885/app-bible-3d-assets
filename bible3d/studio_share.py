"""Read-only, first-pilot inspection of Blender Asset Studio share ZIP bytes.

No file extraction, program execution, import, approved art/rights/Scripture,
or rewriting old Bible3D build/catalog records. A producer status is not trust.
This is a narrow Bible vessel pilot, not a general Studio consumer profile.
"""
from __future__ import annotations
import hashlib
import io
import json
import math
from pathlib import Path
import re
import stat
import struct
import zipfile
import zlib
from .io import Error, _pairs, _constant, ordinary

SCHEMA = 'nw.blender.share/1'
PILOT_ASSET = 'bible-vessel'
PILOT_PROJECT = 'app-bible-3d-assets'
PILOT_RECIPE = '91d70d40b775c222dff7d859aa2fecf91106f5802c1be8c7e306ddc492a749ea'
PILOT_CONSTRUCTION = '32060acf4181ee6156bcd6c748140f21e606957e8f926d30d84875eccbc6d5b1'
SHARE_FILES = ('asset.glb', 'renders/front.png', 'renders/side.png',
               'renders/three-quarter.png', 'renders/top.png')
SHARE_MEMBERS = set(SHARE_FILES) | {'share-manifest.json'}
SHA256 = re.compile('[a-f0-9]{64}\\Z')
PART_ID = re.compile('[a-z][A-Za-z0-9._-]{0,95}\\Z')
MAX_ZIP = 64_000_000
MAX_UNPACKED = 64_000_000
MAX_GLB = 48_000_000
MAX_PNG = 8_000_000
MAX_MANIFEST = 128_000
PUBLIC_FIELDS = {
    'schema','disposition','asset_id','project','producer_source_sha256',
    'recipe_sha256','construction_sha256','private_manifest_sha256',
    'blender_version','blender_executable_sha256','coordinate_frame',
    'bounds_m','semantic_parts','material_names','files',
    'consumer_acceptance','art_review','historical_review','rights_review',
    'provenance_note','limitations',
}


def _fail(message):
    raise Error('Studio share candidate: ' + message)


def _hash(value):
    if not isinstance(value, str) or not SHA256.fullmatch(value):
        _fail('invalid SHA-256 identity')
    return value


def _record(raw, limit):
    if len(raw) > limit: _fail('oversized JSON record')
    try:
        return json.loads(raw.decode('utf-8'),object_pairs_hook=_pairs,parse_constant=_constant)
    except (UnicodeError, json.JSONDecodeError, RecursionError, OverflowError) as exc:
        raise Error('Studio share candidate: malformed JSON') from exc


def _bounded_manifest(m):
    if not isinstance(m, dict) or set(m) != PUBLIC_FIELDS:
        _fail('unsupported public manifest fields')
    if (m['schema'],m['disposition'],m['asset_id'],m['project']) != (SCHEMA,'UNREVIEWED_NATIVE_CANDIDATE',PILOT_ASSET,PILOT_PROJECT):
        _fail('unsupported share pilot or disposition')
    if m['recipe_sha256'] != PILOT_RECIPE or m['construction_sha256'] != PILOT_CONSTRUCTION:
        _fail('Studio pilot source recipe/construction identity changed')
    for field in ('producer_source_sha256','recipe_sha256','construction_sha256','private_manifest_sha256','blender_executable_sha256'):
        _hash(m[field])
    if not isinstance(m['blender_version'],str) or not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+',m['blender_version']):
        _fail('unknown Blender version')
    if m['coordinate_frame'] != 'RH_Z_UP_FRONT_MINUS_Y_METERS':
        _fail('unknown Studio source coordinate frame')
    if any(m[k] != 'NOT_RUN' for k in ('consumer_acceptance','art_review','historical_review','rights_review')):
        _fail('untrusted attempt to promote Studio reviews')
    if not isinstance(m['provenance_note'],str) or not 1 <= len(m['provenance_note']) <= 1000:
        _fail('invalid provenance note')
    if not isinstance(m['limitations'],list) or not 1 <= len(m['limitations']) <= 20 or any(not isinstance(n,str) or not 1<=len(n)<=1000 for n in m['limitations']):
        _fail('invalid limitations')
    bounds = m['bounds_m']
    if not isinstance(bounds,dict) or set(bounds) != {'min','max'}:
        _fail('invalid source bounds')
    lo,hi=bounds['min'],bounds['max']
    if any(not isinstance(v,list) or len(v)!=3 for v in (lo,hi)):
        _fail('invalid source bounds coordinates')
    if any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>10000 for v in lo+hi) or any(a>b for a,b in zip(lo,hi)):
        _fail('invalid physical bounds')
    for field,max_count in [('semantic_parts',128),('material_names',64)]:
        values=m[field]
        if not isinstance(values,list) or not values or len(values)>max_count or len(values)!=len(set(values)) or values!=sorted(values):
            _fail('invalid/duplicate '+field)
        if any(not isinstance(v,str) or not PART_ID.fullmatch(v) for v in values):
            _fail('invalid '+field+' name')
    if len(m['semantic_parts']) != 3:
        _fail('first Studio vessel pilot expects three parts')
    rows=m['files']
    if not isinstance(rows,list) or len(rows)!=len(SHARE_FILES):
        _fail('unexpected file inventory size')
    names=[]
    for row in rows:
        if not isinstance(row,dict) or set(row)!={'path','bytes','sha256'}:
            _fail('unknown file record')
        name=row['path']
        if name not in SHARE_FILES or type(row['bytes']) is not int or not 1<=row['bytes']<=(MAX_GLB if name=='asset.glb' else MAX_PNG):
            _fail('invalid declared Studio share file')
        _hash(row['sha256']); names.append(name)
    if names != sorted(SHARE_FILES):
        _fail('duplicate/missing/unsorted share members')
    if sum(row['bytes'] for row in rows)>MAX_UNPACKED:
        _fail('unpacked resource budget exceeded')
    return rows


def _glb_semantics(raw,expected):
    if len(raw)<28 or raw[:4]!=b'glTF' or struct.unpack_from('<II',raw,4)!=(2,len(raw)):
        _fail('invalid GLB header/length')
    at=12; chunks=[]
    while at<len(raw):
        if at+8>len(raw):_fail('truncated GLB chunk')
        size,kind=struct.unpack_from('<II',raw,at);at+=8
        if size%4 or at+size>len(raw):_fail('invalid GLB chunk length')
        chunks.append((kind,raw[at:at+size]));at+=size
    if len(chunks)!=2 or [v[0] for v in chunks]!=[0x4E4F534A,0x004E4942]:
        _fail('GLB requires internal JSON and BIN only')
    doc=_record(chunks[0][1],4_000_000)
    if not isinstance(doc,dict) or not isinstance(doc.get('asset'),dict) or doc['asset'].get('version')!='2.0':
        _fail('not glTF 2.0')
    if any(doc.get(key) for key in ('skins','animations','extensionsRequired')):
        _fail('unsupported glTF runtime capabilities')
    buffers=doc.get('buffers')
    if not isinstance(buffers,list) or len(buffers)!=1 or not isinstance(buffers[0],dict) or 'uri' in buffers[0]:
        _fail('external/ambiguous GLB buffer')
    size=buffers[0].get('byteLength')
    if type(size)is not int or not 0<=len(chunks[1][1])-size<=3:
        _fail('GLB internal buffer length mismatch')
    if not isinstance(doc.get('nodes'),list) or not isinstance(doc.get('meshes'),list) or len(doc['nodes'])>512 or len(doc['meshes'])>512:
        _fail('invalid GLB node/mesh inventory')
    ids=[]
    for node in doc['nodes']:
        if not isinstance(node,dict):_fail('invalid GLB node')
        if 'mesh' not in node:continue
        index=node['mesh']
        if type(index)is not int or not 0<=index<len(doc['meshes']):_fail('invalid GLB mesh index')
        extras=node.get('extras')
        if not isinstance(extras,dict) or not isinstance(extras.get('bas_part_id'),str):
            _fail('Studio semantic ID missing in GLB')
        ids.append(extras['bas_part_id'])
    if sorted(ids)!=expected or len(ids)!=len(set(ids)):
        _fail('GLB semantic parts do not match Studio manifest')
    for image in doc.get('images',[]):
        if not isinstance(image,dict) or 'uri' in image or image.get('mimeType') not in ('image/png','image/jpeg'):
            _fail('GLB contains external/unsupported image')
    return {'semantic_parts':len(ids),'glb_validation':'HEADER_EMBEDDED_BUFFER_AND_STUDIO_IDS_ONLY'}


def _png_dimensions(raw):
    if len(raw)<57 or raw[:8]!=b'\x89PNG\r\n\x1a\n':
        _fail('invalid PNG header')
    at=8;header=None;data=False;end=False;count=0
    while at<len(raw):
        if at+12>len(raw):_fail('truncated PNG chunk')
        n=int.from_bytes(raw[at:at+4],'big');finish=at+n+12
        if n>MAX_PNG or finish>len(raw):_fail('invalid PNG chunk length')
        kind=raw[at+4:at+8]
        if zlib.crc32(raw[at+4:finish-4])&0xffffffff!=int.from_bytes(raw[finish-4:finish],'big'):
            _fail('invalid PNG CRC')
        count+=1
        if count==1:
            if kind!=b'IHDR' or n!=13:_fail('invalid PNG IHDR')
            width,height,depth,color,compression,filtering,interlace=struct.unpack('>IIBBBBB',raw[at+8:at+21])
            if not 1<=width<=4096 or not 1<=height<=4096 or depth!=8 or color not in (2,6) or (compression,filtering,interlace)!=(0,0,0):
                _fail('unsupported PNG dimensions/encoding')
            header={'width':width,'height':height}
        elif kind==b'IDAT':data=True
        elif kind==b'IEND':
            if n or finish!=len(raw) or not data:_fail('invalid PNG IEND')
            end=True
        elif kind and kind[0]<97 and kind!=b'PLTE':
            _fail('unknown PNG critical chunk')
        at=finish
    if not header or not end:_fail('incomplete PNG')
    return header


def inspect_studio_vessel_share(path: Path, expected_sha256: str) -> dict:
    """Verify a single exact Studio vessel ZIP in memory; never import it.

    All source/rights/consumer decisions stay NOT_RUN after successful byte checks.
    """
    _hash(expected_sha256)
    path=Path(path)
    if not path.is_absolute():_fail('expected absolute ZIP path')
    path=ordinary(path)
    if not path.is_file() or not 1<=path.stat().st_size<=MAX_ZIP:
        _fail('missing or oversized ZIP')
    with path.open('rb') as stream:
        raw=stream.read(MAX_ZIP+1)
    if len(raw)>MAX_ZIP:_fail('ZIP grew beyond bounded read')
    actual=hashlib.sha256(raw).hexdigest()
    if actual!=expected_sha256:_fail('Studio ZIP bytes do not match exact expected SHA-256')
    try:
        with zipfile.ZipFile(io.BytesIO(raw),'r') as archive:
            members=archive.infolist()
            if len(members)!=len(SHARE_MEMBERS) or {m.filename for m in members}!=SHARE_MEMBERS:
                _fail('unexpected Studio share member set')
            if len({m.filename.casefold() for m in members})!=len(members):
                _fail('case-colliding Studio share entry')
            for member in members:
                if member.is_dir() or member.flag_bits & 1 or member.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED):
                    _fail('unsafe ZIP member or compression')
                if stat.S_IFMT(member.external_attr >> 16)==stat.S_IFLNK:
                    _fail('ZIP symlink is not an asset')
                cap=MAX_MANIFEST if member.filename=='share-manifest.json' else MAX_GLB if member.filename=='asset.glb' else MAX_PNG
                if not 1<=member.file_size<=cap or member.compress_size>cap or member.file_size>max(500_000,member.compress_size*500):
                    _fail('oversized/expanding ZIP member')
            def checked(member):
                info=archive.getinfo(member)
                cap=MAX_MANIFEST if member=='share-manifest.json' else MAX_GLB if member=='asset.glb' else MAX_PNG
                with archive.open(info,'r') as stream:
                    data=stream.read(cap+1)
                if len(data)!=info.file_size:_fail('ZIP member size/CRC mismatch')
                return data
            manifest_bytes=checked('share-manifest.json')
            manifest=_record(manifest_bytes,MAX_MANIFEST)
            rows=_bounded_manifest(manifest)
            declared={r['path']:r for r in rows}
            images=[];glb_result=None
            for member in SHARE_FILES:
                data=checked(member)
                row=declared[member]
                if len(data)!=row['bytes'] or hashlib.sha256(data).hexdigest()!=row['sha256']:
                    _fail('Studio share final file bytes differ from inventory')
                if member=='asset.glb':glb_result=_glb_semantics(data,manifest['semantic_parts'])
                else:images.append({'path':member,'sha256':row['sha256'],**_png_dimensions(data)})
    except (OSError,zipfile.BadZipFile,zipfile.LargeZipFile,RuntimeError,EOFError) as exc:
        raise Error('Studio share candidate: unreadable or changed ZIP') from exc
    return {'status':'PASS','scope':'EXACT_STUDIO_SHARE_BYTES_AND_SEMANTIC_TRANSPORT_ONLY',
            'asset_id':PILOT_ASSET,'project':PILOT_PROJECT,
            'zip_sha256':actual,'share_manifest_sha256':hashlib.sha256(manifest_bytes).hexdigest(),
            'producer_source_sha256':manifest['producer_source_sha256'],
            'recipe_sha256':manifest['recipe_sha256'],'construction_sha256':manifest['construction_sha256'],
            'coordinate_frame':manifest['coordinate_frame'],
            'bounds_m':manifest['bounds_m'],
            'semantic_parts':manifest['semantic_parts'],'materials':manifest['material_names'],
            'glb':{'sha256':declared['asset.glb']['sha256'],**glb_result},
            'images':images,'art_review':'NOT_RUN','historical_review':'NOT_RUN',
            'rights_review':'NOT_RUN','consumer_acceptance':'NOT_RUN',
            'bible3d_library_import':'NOT_IMPLEMENTED','writes_performed':False,
            'limitations':['ZIP hash and declared final bytes do not authenticate a producer or source license.',
                           'GLB coordinate/scale/material fidelity and actual web viewer acceptance are NOT_RUN.',
                           'Generic illustrative vessel is not Scripture-linked or archaeologically reviewed.']}
