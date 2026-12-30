"""Read-only Bible3D planning catalog and explicit validated local-run discovery.

Catalog entries are planning records, not existing binaries. Source bindings are
candidate associations only and never grant reviews or publication authority.
"""
from __future__ import annotations
from pathlib import Path
import re
from .io import Error, load, digest, ordinary
from .build import ROOT, verify_run, load_recipe

CATALOG_FILE = ROOT / 'catalog' / 'asset-catalog.json'
BINDINGS_FILE = ROOT / 'catalog' / 'candidate-bindings.json'
ID_RE = re.compile(r'B3D-([A-Z0-9]+)-[0-9]{3,}$')
SHA_RE = re.compile(r'[0-9a-f]{64}')
ASSET_RE = re.compile(r'[a-z][a-z0-9-]{1,80}$')
MAX_RUNS = 16


def catalog_snapshot():
    catalog = load(CATALOG_FILE, max_bytes=5_000_000)
    if not isinstance(catalog, dict) or catalog.get('owner_repository') != 'nobodyproduction5885/app-bible-3d-assets' or catalog.get('catalog_version') != 'evaluation-1':
        raise Error('Unknown planning catalog identity')
    assets = catalog.get('assets')
    categories = catalog.get('categories')
    if not isinstance(assets, list) or not assets or not isinstance(categories, list) or not categories:
        raise Error('Missing planning assets or categories')
    codes = {}; counts = {}; seen_ids = set()
    for category in categories:
        if not isinstance(category, dict) or not isinstance(category.get('code'), str) or not isinstance(category.get('category'), str) or not category['code'] or not category['category']:
            raise Error('Invalid category descriptor')
        code, name = category['code'], category['category']
        if code in codes or name.casefold() in (n.casefold() for n in codes.values()):
            raise Error('Duplicate catalog category')
        codes[code] = name
        counts[name] = 0
    for item in assets:
        if not isinstance(item, dict) or not isinstance(item.get('id'), str):
            raise Error('Invalid planning record')
        match = ID_RE.fullmatch(item['id'])
        if not match or item['id'].casefold() in seen_ids:
            raise Error('Duplicate or malformed planning ID')
        seen_ids.add(item['id'].casefold())
        if match.group(1) not in codes or item.get('category') != codes[match.group(1)]:
            raise Error('Planning ID/category mismatch')
        if item.get('phase') not in {'M2','M3','M4','M5','M6','M7'} or not isinstance(item.get('title'), str):
            raise Error('Invalid planning title or phase')
        if (item.get('technical_gate') != 'NOT RUN' or item.get('status') != 'Backlog'
                or not isinstance(item.get('kind'), str)
                or not isinstance(item.get('research_locator_seed'), str)):
            raise Error('Evaluation planning records cannot assert production or acceptance')
        counts[item['category']] += 1
    if any(type(cat.get('count')) is not int or cat['count'] != counts[cat['category']] for cat in categories):
        raise Error('Planning category inventory does not reconcile')
    return catalog, codes


def candidate_bindings(catalog: dict):
    manifest = load(BINDINGS_FILE, max_bytes=100_000)
    if not isinstance(manifest, dict) or set(manifest) != {'schema', 'entries', 'disclaimer'} or manifest['schema'] != 'bible3d.candidate-bindings/1' or not isinstance(manifest['entries'], list):
        raise Error('Unsupported candidate binding manifest')
    if not isinstance(manifest['disclaimer'], str) or 'NOT' not in manifest['disclaimer']:
        raise Error('Candidate binding classification missing')
    planning_ids = {row['id'] for row in catalog['assets']}
    seen=set(); answer={}
    for binding in manifest['entries']:
        if not isinstance(binding, dict) or set(binding) != {'catalog_id','asset_id','hypothesis_id','recipe_sha256','disposition'}:
            raise Error('Invalid candidate binding record')
        bid=binding['catalog_id']
        if bid not in planning_ids or bid in seen or binding['disposition'] != 'CANDIDATE_UNREVIEWED':
            raise Error('Unknown, duplicate or promoted binding')
        seen.add(bid)
        if not isinstance(binding['asset_id'], str) or not isinstance(binding['hypothesis_id'], str) or not isinstance(binding['recipe_sha256'], str) or not SHA_RE.fullmatch(binding['recipe_sha256']):
            raise Error('Invalid asset identity in binding')
        if not ASSET_RE.fullmatch(binding['asset_id']):
            raise Error('Unsupported asset ID in candidate binding')
        # All explicitly maintained bindings are to tracked reviewed *recipes*;
        # one row does not imply that every related planning subcomponent is built.
        recipe_path = ROOT / 'recipes' / (binding['asset_id'] + '.json')
        recipe = load_recipe(recipe_path)
        if recipe['asset_id'] != binding['asset_id'] or recipe['interpretation']['id'] != binding['hypothesis_id'] or digest(recipe) != binding['recipe_sha256']:
            raise Error('STALE_BASELINE: candidate binding no longer matches tracked recipe')
        answer[bid] = binding
    return answer


def validate():
    c, _ = catalog_snapshot()
    bindings = candidate_bindings(c)
    return {'status':'PASS','assets':len(c['assets']),'categories':len(c['categories']),
            'book_coverage':len(c.get('book_coverage', [])),'candidate_bindings':len(bindings),
            'meaning':'Planning inventory only; candidate associations do not promote assets or Scripture coverage',
            'local_runs':'NOT_SCANNED','writes_performed':False}


def search(query='', limit=30, phase=None, category=None, status=None, *, offset=0):
    c, codes = catalog_snapshot()
    if type(limit) is not int or not 1 <= limit <= 2000: raise Error('Catalog limit must be 1–2000')
    if type(offset) is not int or not 0 <= offset <= 2000: raise Error('Catalog offset must be 0–2000')
    if not isinstance(query, str) or len(query) > 200: raise Error('Invalid query')
    if phase is not None and phase not in {'M2','M3','M4','M5','M6','M7'}: raise Error('Unknown catalog phase')
    category_name = None
    if category:
        if not isinstance(category,str):raise Error('Invalid category')
        category_name = codes.get(category.upper()) or next((name for name in codes.values() if name.casefold()==category.casefold()),None)
        if category_name is None:raise Error('Unknown catalog category')
    if status is not None and status not in {'Backlog','Research','Specification','Build','Review','Ready','Blocked','Deferred','Retired'}:
        raise Error('Unknown planning status')
    q=query.casefold().strip()
    # A complete stable ID is an exact lookup, including for model-to-plan
    # navigation. Research references to that ID must not become nearby hits.
    exact_id = ID_RE.fullmatch(q.upper()) is not None
    matches = [row for row in c['assets'] if (not phase or row['phase']==phase)
               and (category_name is None or row['category']==category_name)
               and (status is None or row['status']==status)
               and (row['id'].casefold() == q if exact_id else
                    q in (' '.join(str(row.get(k,'')) for k in ('id','title','category','kind','research_locator_seed'))).casefold())]
    # Stable canonical catalog order. Slices are read-only and never imply builds.
    page = matches[offset:offset + limit]
    next_offset = offset + len(page) if offset + len(page) < len(matches) else None
    return {'matched':len(matches),'returned':len(page),'offset':offset,
            'next_offset':next_offset,'assets':page,
            'meaning':'PLANNING_ONLY: no available production runs inferred', 'writes_performed':False}


def detail(catalog_id):
    c, _ = catalog_snapshot()
    if not isinstance(catalog_id,str) or not ID_RE.fullmatch(catalog_id):raise Error('Invalid catalog ID')
    row=next((x for x in c['assets'] if x['id']==catalog_id),None)
    if row is None:raise Error('Unknown catalog ID')
    bindings=candidate_bindings(c)
    return {'status':'PASS','authority':'PLANNING_ONLY','asset':row,
            'candidate_binding':bindings.get(catalog_id),
            'existing_runs':'NOT_DISCOVERED','review_acceptance':'NOT_ESTABLISHED','writes_performed':False}


def runs(paths, catalog_id=None):
    """Inspect only exact user-named run directories; never scan or mutate roots."""
    if not isinstance(paths,list) or not 1 <= len(paths) <= MAX_RUNS:
        raise Error('Specify 1–16 explicit run directories')
    binding=None
    if catalog_id is not None:
        planning,_=catalog_snapshot()
        binding=candidate_bindings(planning).get(catalog_id)
        if binding is None:raise Error('No supported candidate binding for planning ID')
    seen=set(); rows=[]
    for value in paths:
        if not isinstance(value,Path) or not value.is_absolute():
            raise Error('Every run must have an absolute path')
        run=ordinary(value)
        key=str(run).casefold()
        if key in seen:raise Error('Duplicate run directory')
        seen.add(key)
        result=verify_run(run)
        recipe=load_recipe(run/'inputs/recipe.json')
        if binding:
            if (result['mode']=='fixture' or result['asset_id'] != binding['asset_id'] or result['recipe_sha256'] != binding['recipe_sha256'] or recipe['interpretation']['id'] != binding['hypothesis_id']):
                raise Error('STALE_OR_UNMAPPED: run does not match this exact planning candidate')
        art=next((a for a in result['artifacts'] if a['path']=='exports/model.glb'),None)
        if not art:raise Error('Verified run missing delivery GLB')
        rows.append({'run_directory':str(run),'asset_id':result['asset_id'],
                     'hypothesis_id':recipe['interpretation']['id'],
                     'build_id':result['build_id'],'parent_build_id':result.get('parent_build_id'),
                     'mode':result['mode'],'technical_status':'PASS: VERIFIED_SYNTHETIC_FIXTURE_ONLY' if result['mode']=='fixture' else 'PASS: VERIFIED_EXACT_FILES',
                     'recipe_sha256':result['recipe_sha256'],'model_sha256':art['sha256'],
                     'parts':len(load(run/'exports/parts.json')['parts']),
                     'created_utc':result.get('created_utc'),
                     'interpretation_status':recipe['interpretation']['status'],
                     'visual_status':result.get('visual_status','NOT_REVIEWED'),
                     'rights_status':result.get('rights_status','NOT_REVIEWED'),
                     'source_references':recipe['source_references'],
                     'catalog_binding':{'catalog_id':binding['catalog_id'],'disposition':'CANDIDATE_UNREVIEWED'} if binding else None,
                     'publication':'NOT_PERFORMED'})
    rows.sort(key=lambda row:(row['asset_id'],row['hypothesis_id'],str(row['created_utc']),row['build_id']))
    return {'status':'PASS','scope':'EXPLICIT_VALIDATED_LOCAL_RUNS_ONLY','inspected':len(rows),
            'runs':rows,'planning_catalog_unchanged':True,'writes_performed':False,
            'meaning':'Technical bytes validated; no source, editorial, rights, visual or consumer approval conferred'}
