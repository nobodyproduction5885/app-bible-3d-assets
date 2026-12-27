"""Bounded planning coverage derived from Bible3D's validated canonical catalog.

Never infer finished assets, book coverage or reviewed models from a backlog
row. Real run inspection remains separate and explicitly user-selected.
"""
from __future__ import annotations
from collections import Counter
from .io import Error

PHASES = ('M2', 'M3', 'M4', 'M5', 'M6', 'M7')
STATUSES = frozenset({'Backlog', 'Research', 'Specification', 'Build',
                      'Review', 'Ready', 'Blocked', 'Deferred', 'Retired'})


def summarize_planning_coverage(catalog: dict, bindings: dict | None = None) -> dict:
    """Summarize counts only; caller must first validate catalog and bindings."""
    if not isinstance(catalog, dict) or not isinstance(catalog.get('assets'), list) or not isinstance(catalog.get('categories'), list):
        raise Error('Expected a validated Bible3D planning catalog')
    assets = catalog['assets']
    if not assets or len(assets) > 20_000:
        raise Error('Invalid planning asset count')
    if not isinstance(bindings, dict):
        raise Error('Candidate mapping must be explicitly validated')
    seen, indexed, phases = set(), {}, {}
    for phase in PHASES:
        phases[phase] = {'phase': phase, 'planning_records': 0, 'status_counts': Counter(),
                         'candidate_bindings': 0}
    for row in assets:
        if not isinstance(row, dict):
            raise Error('Invalid planning row')
        ident, phase, status = row.get('id'), row.get('phase'), row.get('status')
        if not isinstance(ident, str) or not ident or ident in seen or phase not in phases or status not in STATUSES:
            raise Error('Unknown, duplicate or malformed catalog coverage identity')
        seen.add(ident)
        indexed[ident] = row
        phases[phase]['planning_records'] += 1
        phases[phase]['status_counts'][status] += 1
    if len(bindings) > len(assets):
        raise Error('Too many candidate bindings')
    for catalog_id, binding in bindings.items():
        if (catalog_id not in seen or not isinstance(binding, dict)
                or binding.get('catalog_id') != catalog_id
                or binding.get('disposition') != 'CANDIDATE_UNREVIEWED'):
            raise Error('Unvalidated candidate binding in planning coverage')
        row = indexed[catalog_id]
        phases[row['phase']]['candidate_bindings'] += 1
    books = catalog.get('book_coverage')
    if not isinstance(books, list) or len(books) > 100:
        raise Error('Invalid book planning register')
    rows = [
        {'phase': phase,
         'planning_records': phases[phase]['planning_records'],
         'candidate_bindings': phases[phase]['candidate_bindings'],
         'status_counts': dict(sorted(phases[phase]['status_counts'].items()))}
        for phase in PHASES
    ]
    if sum(row['planning_records'] for row in rows) != len(assets):
        raise Error('Phase coverage does not reconcile')
    return {'schema': 'bible3d.planning-coverage/1',
            'status': 'PASS',
            'total_planning_records': len(assets),
            'category_count': len(catalog['categories']),
            'phases': rows,
            'bound_candidate_records': len(bindings),
            'book_register': {'entries': len(books), 'coverage_audit': 'NOT_ESTABLISHED'},
            'produced_assets': 'NOT_SCANNED_OR_INFERRED',
            'editorial_approvals': 'NOT_INFERRED',
            'rights_approvals': 'NOT_INFERRED',
            'writes_performed': False}
