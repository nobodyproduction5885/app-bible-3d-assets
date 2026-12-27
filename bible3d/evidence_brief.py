"""Bounded M2 feature/evidence brief; observations never confer historical approval."""
from __future__ import annotations
import hashlib
from copy import deepcopy
import re
from pathlib import Path
from .contracts import ident, obj, sha, text, validate_recipe
from .geometry import compile_geometry
from .io import Error, digest, load

STATES = frozenset({'modeled', 'partial', 'not_modeled', 'candidate_not_evaluated'})
SOURCE_STATUS = 'observed_repository_text_not_reader_binding'
REVIEW_STATUS = 'NOT_REVIEWED'


def _target(target: object) -> None:
    obj(target, {'schema_version','target_type','target_id','translation_id',
                 'edition_id','testament','reference'}, 'Reader target')
    if (target['schema_version'], target['target_type'], target['translation_id'],
        target['edition_id'], target['testament']) != (2, 'verse_range','bsb','bsb','old'):
        raise Error('Pilot only supports the inspected BSB Old Testament verse-range contract')
    ref = obj(target['reference'], {'book_id','chapter','verse_start','verse_end'}, 'Passage reference')
    if ref != {'book_id':'exodus','chapter':27,'verse_start':1,'verse_end':8}:
        raise Error('Pilot passage scope differs from inspected Exodus reference')
    if target['target_id'] != 'target:verse_range:bsb:old:exodus:27:1:8':
        raise Error('Invalid canonical Reader passage ID')


def validate_brief(value: object, recipe: dict) -> dict:
    """Check a data-only hypothesis brief against one exact recipe and source snapshot.

    The pinned Reader Git identity is historical observation, not an importer
    trust grant or a current live-source endorsement.
    """
    recipe=validate_recipe(recipe)
    b=obj(value, {'schema','asset_id','hypothesis_id','recipe_sha256','source',
                  'features','assumptions','alternatives','review'}, 'Evidence brief')
    if b['schema'] != 'bible3d.feature-brief/1':
        raise Error('Unknown feature brief schema')
    if b['asset_id'] != recipe['asset_id'] or b['hypothesis_id'] != recipe['interpretation']['id'] or sha(b['recipe_sha256']) != digest(recipe):
        raise Error('STALE_BASELINE: brief does not identify the exact selected recipe')
    if recipe['interpretation']['status'] != 'unreviewed_reconstruction':
        raise Error('Brief expects an unreviewed reconstruction candidate')
    source=obj(b['source'], {'repository','repository_commit','verse_file','verse_file_git_blob_sha1',
                            'edition_metadata','rights_manifest','target','status','quotes_included'}, 'Source observation')
    if source['repository'] != 'Nobodyworld/app-bible-language-study' or source['verse_file'] != 'app/data/verses/bsb/exodus.json' or source['edition_metadata'] != 'app/data/text-editions.json' or source['rights_manifest'] != 'app/data/source-manifest.json':
        raise Error('Unrecognized source ownership or source paths')
    if not isinstance(source['repository_commit'],str) or not re.fullmatch('[0-9a-f]{40}',source['repository_commit']):
        raise Error('Invalid Reader repository revision')
    if not isinstance(source['verse_file_git_blob_sha1'],str) or not re.fullmatch('[0-9a-f]{40}',source['verse_file_git_blob_sha1']):
        raise Error('Invalid exact Reader source blob identity')
    if (hashlib.sha256(str(source['repository_commit']).encode()).hexdigest() != "8ef683ea39154fc9a543e9379eb846dbc98122d0632c8ba81444fad01a7a1ba6" or
            hashlib.sha256(str(source['verse_file_git_blob_sha1']).encode()).hexdigest() != "ea7fadc735789fbc1bfb0d270f7d33dff9f63b31679af08e8598f674b61a87c4"):
        raise Error('Unsupported exact Reader source snapshot: verify a new revision before rebinding')
    if source['status'] != SOURCE_STATUS or source['quotes_included'] is not False:
        raise Error('Observed source must not be relabeled as verified Reader content or carry quotes')
    _target(source['target'])
    feature_rows=b['features']
    if not isinstance(feature_rows,list) or not 1 <= len(feature_rows) <= 50:
        raise Error('Feature observations missing or oversized')
    available={p.id for p in compile_geometry(recipe)}
    seen=set()
    for feature in feature_rows:
        obj(feature, {'id','summary','verses','evidence_basis','representation','part_ids',
                      'parameter_paths','limits'}, 'Feature observation')
        ident(feature['id'],'feature ID'); text(feature['summary'],'source paraphrase',300)
        text(feature['limits'],'feature limitations',600)
        if feature['id'] in seen:raise Error('Duplicate feature identity')
        seen.add(feature['id'])
        if feature['evidence_basis'] != 'project_paraphrase_from_inspected_bsb' or feature['representation'] not in STATES:
            raise Error('Unsupported source/representation disposition')
        if not isinstance(feature['verses'],list) or not feature['verses'] or len(set(feature['verses'])) != len(feature['verses']):
            raise Error('Missing or duplicate verse evidence')
        for ref in feature['verses']:
            if (not isinstance(ref,str) or not re.fullmatch(r'exodus:(27|38):[1-8]',ref) or
                    (ref.startswith('exodus:38:') and int(ref.rsplit(':',1)[-1]) > 7)):
                raise Error('Unsupported evidence locator')
        if not isinstance(feature['part_ids'],list) or len(set(feature['part_ids']))!=len(feature['part_ids']) or not set(feature['part_ids'])<=available:
            raise Error('Feature refers to unknown part')
        if not isinstance(feature['parameter_paths'],list) or len(set(feature['parameter_paths']))!=len(feature['parameter_paths']):
            raise Error('Invalid parameter path list')
        for ptr in feature['parameter_paths']:
            if not isinstance(ptr,str) or not re.fullmatch(r'/parameters/[a-z_]+',ptr) or ptr.split('/')[-1] not in recipe['parameters']:
                raise Error('Unrecognized evidence-to-recipe mapping')
    assumptions=b['assumptions']; alternatives=b['alternatives']
    if not isinstance(assumptions,list) or not 1 <= len(assumptions) <= 30:
        raise Error('Assumptions missing or oversized')
    if not isinstance(alternatives,list) or not 1 <= len(alternatives) <= 12:
        raise Error('Alternative interpretations missing or oversized')
    for name,rows,status in [('assumption',assumptions,'proposed_unreviewed'),('alternative',alternatives,'unmodeled_candidate')]:
        ids=set()
        for row in rows:
            obj(row,{'id','description','status'},name)
            ident(row['id']);text(row['description'],name,650)
            if row['id'] in ids or row['status']!=status:raise Error('Duplicate or inappropriately promoted '+name)
            ids.add(row['id'])
    review=obj(b['review'],{'editorial','visual','rights','consumer'},'Review dispositions')
    if any(v != REVIEW_STATUS for v in review.values()):
        raise Error('Evidence brief cannot grant itself a review decision')
    return deepcopy(b)


def inspect_brief(path: Path, recipe_path: Path) -> dict:
    from .io import digest
    b=validate_brief(load(path, max_bytes=1_000_000),load(recipe_path))
    return {'status':'PASS','scope':'SOURCE_OBSERVATION_AND_STRUCTURE_ONLY',
            'asset_id':b['asset_id'],'hypothesis_id':b['hypothesis_id'],
            'source_status':b['source']['status'],'target_id':b['source']['target']['target_id'],
            'features':len(b['features']),'assumptions':len(b['assumptions']),
            'alternatives':len(b['alternatives']),'brief_sha256':digest(b),
            'review':b['review'],'study_reader_integration':'NOT_IMPLEMENTED'}
