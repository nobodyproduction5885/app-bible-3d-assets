"""Read-only catalog references for explicitly supplied, verified real runs.

A matching whole-asset candidate is NOT a completed catalog record, content
review, proof of any subcomponent, or permission to publish/import an asset.
"""
from __future__ import annotations
import re
from .io import Error
from .library import catalog_snapshot, candidate_bindings

MAX_SELECTED = 8
RUN_ID = re.compile(r'run-[a-f0-9]{32}\Z')
SHA256 = re.compile(r'[a-f0-9]{64}\Z')


def selected_candidate_links(cards: list[dict]) -> dict:
    """Link verified selected runs only to exact tracked whole-asset candidates.

    The separate source catalog is never mutated. Runs are already verified
    deeply by the owning library server before this function sees their cards.
    """
    if not isinstance(cards, list) or len(cards) > MAX_SELECTED:
        raise Error('Candidate links require at most eight selected run cards')
    catalog, _ = catalog_snapshot()
    bindings = candidate_bindings(catalog)
    known = {r['id']: r for r in catalog['assets']}
    links_by_catalog = {}
    unique_builds = set()
    for index, card in enumerate(cards):
        if not isinstance(card, dict) or type(card.get('index')) is not int or card['index'] != index:
            raise Error('Candidate link supplied with invalid selected run index')
        if card.get('mode') == 'fixture':
            if card.get('classification') != 'SYNTHETIC_FIXTURE_ONLY':
                raise Error('Synthetic fixture may not be promoted to a real candidate')
            continue
        if card.get('mode') not in ('build', 'render') or card.get('classification') != 'VALIDATED_SAVED_BUILD':
            raise Error('Candidate link requires a validated real Bible3D run')
        if (not isinstance(card.get('build_id'), str) or not RUN_ID.fullmatch(card['build_id']) or
                card['build_id'] in unique_builds):
            raise Error('Invalid or repeated real build identity')
        unique_builds.add(card['build_id'])
        if card.get('review_url') != f'runs/{index}/':
            raise Error('Candidate reviewer URL must match its exact selected run')
        for key in ('asset_id', 'hypothesis_id'):
            if not isinstance(card.get(key), str) or not 1 <= len(card[key]) <= 100:
                raise Error('Candidate link has missing asset/hypothesis identity')
        for key in ('recipe_sha256', 'model_sha256'):
            if not isinstance(card.get(key), str) or not SHA256.fullmatch(card[key]):
                raise Error('Candidate link has invalid recipe/model SHA-256')
        matching = [b for b in bindings.values()
                    if b['asset_id'] == card['asset_id']
                    and b['hypothesis_id'] == card['hypothesis_id']
                    and b['recipe_sha256'] == card['recipe_sha256']]
        if len(matching) > 1:
            raise Error('Ambiguous whole-asset candidate; distinct component decisions required')
        if matching:
            binding = matching[0]
            catalog_id = binding['catalog_id']
            original = known[catalog_id]
            entry = links_by_catalog.setdefault(catalog_id, {
                'catalog_id': catalog_id,
                'catalog_status': original['status'],
                'disposition': 'CANDIDATE_UNREVIEWED',
                'selected_runs': [],
                'editorial_review': 'NOT_ESTABLISHED',
                'rights_review': 'NOT_ESTABLISHED',
                'publication': 'NOT_PERFORMED',
            })
            entry['selected_runs'].append({
                'index': index,
                'build_id': card['build_id'],
                'review_url': card['review_url'],
                'model_sha256': card['model_sha256'],
            })
    links = [links_by_catalog[k] for k in sorted(links_by_catalog)]
    return {
        'schema': 'bible3d.selected-catalog-evidence/1',
        'links': links,
        'linked_planning_records': len(links),
        'scope': 'EXPLICIT_REAL_BUILD_CANDIDATES_ONLY',
        'planning_statuses_unchanged': True,
        'fixture_or_studio_import': 'NEVER_INFERRED',
        'writes_performed': False,
    }
