"""Static-only, preview-only Study illustration transport; NOT a Reader import.

A preview is data-only and does not carry permission to promote an artifact,
a source citation, or a Bible Language Study target. The Reader must resolve
its own canonical source and review permissions before showing any binding.
"""
from __future__ import annotations
from pathlib import Path
import hashlib
import json
import tempfile
import zipfile
from .build import verify_run
from .contracts import obj, sha
from .evidence_brief import validate_brief, _target
from .io import Error, canonical, digest, file_hash, load, ordinary
from .build import png_info

SCHEMA = 'bible3d.study-preview/1'
NAMES = {'manifest.json', 'preview.png'}
MAX_IMAGE = 32_000_000
MAX_MANIFEST = 128_000


def _manifest(brief: dict, result: dict, image: bytes, size: dict, image_sha: str) -> dict:
    model_sha = next((row['sha256'] for row in result['artifacts']
                     if row['path'] == 'exports/model.glb'), None)
    sha(model_sha)
    return {
        'schema': SCHEMA,
        'status': 'PREVIEW_ONLY_NOT_READER_ACCEPTED',
        'asset_id': brief['asset_id'],
        'hypothesis_id': brief['hypothesis_id'],
        'source_brief_sha256': digest(brief),
        'source': brief['source'],
        'producer': {'build_id':result['build_id'], 'recipe_sha256':result['recipe_sha256'],
                     'model_sha256':model_sha},
        'image': {'path':'preview.png', 'bytes':len(image), 'sha256':image_sha,
                  'width':size['width'], 'height':size['height'], 'media_type':'image/png'},
        'reviews': brief['review'],
        'reader_binding': 'UNRESOLVED_REQUIRES_READER_SOURCE_AND_RIGHTS_CHECK',
        'quote_text_included': False,
        'scripts_included': False,
        'disclaimer': 'Derived, unreviewed reconstruction preview; not a verified source illustration or approved Bible Reader import.'
    }


def create_preview(run: Path, brief_path: Path, out: Path) -> dict:
    """No-clobber preview of a real run, never an accepted Study/publication pack."""
    run=ordinary(run)
    result=verify_run(run)
    if result['mode']=='fixture' or result['status']!='PASS' or 'perspective' not in result.get('requested_views',[]):
        raise Error('Preview requires an actual completed Blender render including perspective')
    recipe=load(run/'inputs/recipe.json')
    brief=validate_brief(load(brief_path, max_bytes=1_000_000),recipe)
    if result['recipe_sha256'] != digest(recipe):raise Error('STALE_BASELINE: recipe changed')
    p=ordinary(run/'renders/perspective.png')
    size=png_info(p)
    if p.stat().st_size > MAX_IMAGE:raise Error('Preview PNG exceeds fixed resource ceiling')
    data=p.read_bytes()
    image_sha=hashlib.sha256(data).hexdigest()
    manifest=_manifest(brief,result,data,size,image_sha)
    out=ordinary(out)
    if out.is_relative_to(run):raise Error('Preview output must not be nested in a run')
    out.parent.mkdir(parents=True,exist_ok=True)
    try:
        with zipfile.ZipFile(out,'x',compression=zipfile.ZIP_DEFLATED) as archive:
            archive.writestr('manifest.json',json.dumps(manifest,indent=2,ensure_ascii=False,allow_nan=False)+'\n')
            archive.writestr('preview.png',data)
    except FileExistsError as exc:
        raise Error('Refusing to replace an existing preview ZIP') from exc
    try:
        verified=verify_preview(out)
    except BaseException:
        # Retain even an incomplete ZIP for analysis; never delete unrelated output.
        raise
    return {'status':'PASS','scope':'PREVIEW_TRANSPORT_ONLY','path':str(out),
            'sha256':file_hash(out),'manifest':verified,'reader_import':'NOT_IMPLEMENTED'}


def verify_preview(file: Path) -> dict:
    """Verify one bounded static image ZIP; no producer/reader authentication."""
    file=ordinary(file)
    if not file.is_file() or file.stat().st_size > MAX_IMAGE+MAX_MANIFEST+200_000:
        raise Error('Missing/oversized Study preview')
    try:
        with zipfile.ZipFile(file,'r') as archive:
            info=archive.infolist()
            if len(info)!=2 or {row.filename for row in info} != NAMES:
                raise Error('Unexpected preview archive entries')
            for member in info:
                max_len=MAX_MANIFEST if member.filename=='manifest.json' else MAX_IMAGE
                if member.file_size > max_len or member.file_size <= 0 or member.compress_size > MAX_IMAGE:
                    raise Error('Preview archive resource limit exceeded')
                if member.flag_bits & 0x1 or member.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                    raise Error('Unsupported archive encryption or compression')
            if archive.testzip() is not None:raise Error('Preview archive CRC mismatch')
            manifest=json.loads(archive.read('manifest.json').decode('utf-8'))
            image=archive.read('preview.png')
    except (zipfile.BadZipFile,UnicodeError,ValueError,RuntimeError,OverflowError) as exc:
        raise Error('Invalid preview archive') from exc
    obj(manifest, {'schema','status','asset_id','hypothesis_id','source_brief_sha256',
                   'source','producer','image','reviews','reader_binding','quote_text_included',
                   'scripts_included','disclaimer'}, 'Preview manifest')
    if manifest['schema']!=SCHEMA or manifest['status']!='PREVIEW_ONLY_NOT_READER_ACCEPTED' or manifest['reader_binding']!='UNRESOLVED_REQUIRES_READER_SOURCE_AND_RIGHTS_CHECK' or manifest['quote_text_included'] is not False or manifest['scripts_included'] is not False:
        raise Error('Preview cannot promote a Reader binding or source authority')
    sha(manifest['source_brief_sha256'])
    source=manifest['source']
    if (not isinstance(source,dict) or source.get('status')!='observed_repository_text_not_reader_binding' or
            source.get('quotes_included') is not False or source.get('repository')!='Nobodyworld/app-bible-language-study' or
            hashlib.sha256(str(source.get('repository_commit')).encode()).hexdigest() != "8ef683ea39154fc9a543e9379eb846dbc98122d0632c8ba81444fad01a7a1ba6" or
            hashlib.sha256(str(source.get('verse_file_git_blob_sha1')).encode()).hexdigest() != "ea7fadc735789fbc1bfb0d270f7d33dff9f63b31679af08e8598f674b61a87c4"):
        raise Error('Unrecognized preview source classification')
    _target(source['target'])
    producer=obj(manifest['producer'],{'build_id','recipe_sha256','model_sha256'},'Producer identity')
    if not isinstance(producer['build_id'],str) or not producer['build_id'].startswith('run-'):
        raise Error('Invalid producer build identity')
    sha(producer['recipe_sha256']);sha(producer['model_sha256'])
    if not isinstance(manifest['asset_id'],str) or not isinstance(manifest['hypothesis_id'],str):
        raise Error('Invalid asset hypothesis identity')
    im=obj(manifest['image'],{'path','bytes','sha256','width','height','media_type'},'Preview image')
    if im['path']!='preview.png' or im['media_type']!='image/png' or type(im['bytes']) is not int or im['bytes']!=len(image) or sha(im['sha256'])!=hashlib.sha256(image).hexdigest():
        raise Error('Preview PNG bytes do not match manifest')
    if not isinstance(im['width'],int) or type(im['width']) is not int or type(im['height']) is not int or not 1<=im['width']<=4096 or not 1<=im['height']<=4096:
        raise Error('Invalid preview dimensions')
    reviews=obj(manifest['reviews'],{'editorial','visual','rights','consumer'},'Preview decisions')
    if any(v!='NOT_REVIEWED' for v in reviews.values()):raise Error('Untrusted review approval in preview')
    with tempfile.TemporaryDirectory(prefix='bible3d-preview-') as tmp:
        from .io import write_bytes
        dest=Path(tmp)/'preview.png'
        write_bytes(dest,image)
        size=png_info(dest)
    if size!={'width':im['width'],'height':im['height']}:
        raise Error('Decoded PNG dimensions mismatch')
    canonical(manifest)
    return {'schema':SCHEMA,'status':'PASS','scope':'ARCHIVE_BYTES_AND_STRUCTURE_ONLY',
            'asset_id':manifest['asset_id'],'target_id':source['target']['target_id'],
            'image_sha256':im['sha256'],'reader_binding':'UNRESOLVED',
            'editorial_review':'NOT_REVIEWED'}
