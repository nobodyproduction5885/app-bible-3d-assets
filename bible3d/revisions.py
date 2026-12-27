"""Inert, read-only revision grouping and exact saved-run comparison.

All source runs must already have passed Bible3D deep validation. Versions
are grouped by exact asset and hypothesis; supplied order is NOT chronology.
Studio transport candidates and synthetic fixtures are never model revisions.
"""
from __future__ import annotations
from pathlib import Path
from .build import compare
from .io import Error

MAX_SELECTED = 8


def _parts(value, name):
    if not isinstance(value, list) or any(not isinstance(x, str) or not x or len(x) > 96 for x in value):
        raise Error('Invalid compared semantic part inventory: ' + name)
    if len(value) > 512 or len(set(value)) != len(value):
        raise Error('Invalid or duplicate compared semantic parts: ' + name)
    return value


def summarize_revisions(cards: list[dict], paths: list[Path]) -> dict:
    """Return a bounded client-safe summary; never return private file paths.

    Only compare adjacent explicitly selected, already validated *real* runs
    from the same asset and hypothesis group. No implicit date sorting, no
    declared parent unless the exact build ID is in the selected evidence.
    """
    if not isinstance(cards, list) or not isinstance(paths, list) or len(cards) != len(paths) or len(cards) > MAX_SELECTED:
        raise Error('Version inspection requires at most eight matched selected runs')
    groups = {}
    seen_builds = set()
    for index, card in enumerate(cards):
        if not isinstance(card, dict) or card.get('index') != index or card.get('mode') not in ('fixture','build','render','reproduce'):
            raise Error('Version inspection requires validated run cards')
        if card['mode'] == 'fixture':
            if card.get('classification') != 'SYNTHETIC_FIXTURE_ONLY':
                raise Error('Synthetic run cannot be promoted to a real revision')
            continue
        if card.get('classification') != 'VALIDATED_SAVED_BUILD':
            raise Error('Unqualified real model cannot enter revision grouping')
        if card.get('review_url') != f'runs/{index}/' or (card.get('preview_url') is not None and card.get('preview_url') != f'runs/{index}/renders/perspective.png'):
            raise Error('Unsupported exact reviewer/preview URL in selected run card')
        asset, hypothesis, build_id = (card.get(k) for k in ('asset_id','hypothesis_id','build_id'))
        if any(not isinstance(v, str) or not v or len(v) > 128 for v in (asset,hypothesis,build_id)):
            raise Error('Missing saved-run revision identity')
        if build_id in seen_builds:
            raise Error('Duplicate saved build ID across selected run folders')
        seen_builds.add(build_id)
        group = groups.setdefault((asset,hypothesis), {'asset_id':asset,'hypothesis_id':hypothesis,
            'classification':'VALIDATED_REAL_RUN_GROUP_UNREVIEWED', 'runs':[], 'comparisons':[]})
        group['runs'].append({'index':index,'build_id':build_id,
                              'model_sha256':card['model_sha256'],
                              'review_url':card['review_url'],
                              'preview_url':card['preview_url'],
                              'parent_build_id':card.get('parent_build_id')})
    total_comparisons = 0
    for group in groups.values():
        ordered = group['runs']
        for left,right in zip(ordered,ordered[1:]):
            a,b=left['index'],right['index']
            comparison = compare(paths[a],paths[b])
            if (not isinstance(comparison,dict) or comparison.get('schema')!='bible3d.comparison/1' or
                    comparison.get('left')!=left['build_id'] or comparison.get('right')!=right['build_id'] or
                    comparison.get('same_asset') is not True or
                    type(comparison.get('same_recipe')) is not bool or
                    type(comparison.get('same_model_bytes')) is not bool):
                raise Error('Saved-run comparison identity mismatch')
            arrays={k:_parts(comparison.get(k),k) for k in ('added_parts','removed_parts','geometry_changed','geometry_unchanged')}
            if set(arrays['geometry_changed']) & set(arrays['geometry_unchanged']):
                raise Error('Contradictory geometry comparison')
            parent = 'NOT_ESTABLISHED'
            if right.get('parent_build_id') == left['build_id']:
                parent = 'RIGHT_RECORDS_LEFT_AS_PARENT'
            elif left.get('parent_build_id') == right['build_id']:
                parent = 'LEFT_RECORDS_RIGHT_AS_PARENT'
            group['comparisons'].append({
                'left_index':a,'right_index':b,
                'left_build_id':left['build_id'],'right_build_id':right['build_id'],
                'same_recipe':comparison['same_recipe'],
                'same_model_bytes':comparison['same_model_bytes'],
                **arrays,'recorded_parent_relationship':parent,
                'visual_comparison':'NOT_RUN',
                'source_evidence':'EXACT_RUN_GEOMETRY_HASHES_AND_EXPORTED_MODEL_BYTES_ONLY',
                'review_acceptance':'NOT_ESTABLISHED',
            })
            total_comparisons+=1
    return {'schema':'bible3d.revision-browser/1','groups':list(groups.values()),
            'real_runs':len(seen_builds),'comparisons':total_comparisons,
            'order':'EXPLICIT_SELECTION_ORDER_NOT_CHRONOLOGY',
            'studio_transport':'EXCLUDED_NOT_IMPORTED',
            'fixture_comparison':'DISALLOWED',
            'writes_performed':False}
