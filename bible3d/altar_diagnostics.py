"""Source-measured Bronze Altar diagnostics; no editorial or build authority.

The current altar.v1's 15 named pieces are an intentionally bounded pilot.
Unknown generator revisions fail closed rather than acquiring false coverage.
"""
from __future__ import annotations
from pathlib import Path
from .contracts import validate_recipe
from .geometry import compile_geometry, bounds
from .io import Error, digest, file_hash, load, ordinary

EXPECTED = frozenset({
    *(f'altar.body.{side}' for side in ('front', 'back', 'left', 'right')),
    *(f'altar.horn.{corner}' for corner in ('front_left', 'front_right', 'back_left', 'back_right')),
    'altar.grating',
    *(f'altar.ring.{side}_{end}' for side in ('left', 'right') for end in ('front', 'back')),
    *(f'altar.carrying_pole.{side}' for side in ('left', 'right')),
})


def _n(value: float) -> float:
    return round(float(value), 8)


def _extent(box: dict, axis: int) -> float:
    return _n(box['max'][axis] - box['min'][axis])


def _center(box: dict) -> list[float]:
    return [_n((lo + hi) / 2) for lo, hi in zip(box['min'], box['max'])]


def _unite(boxes: list[dict]) -> dict:
    return {'min': [min(b['min'][i] for b in boxes) for i in range(3)],
            'max': [max(b['max'][i] for b in boxes) for i in range(3)]}


def audit_geometry(recipe: dict, brief: dict | None = None, run: Path | None = None) -> dict:
    """Measure actual source meshes and optionally check one exact saved real run.

    Data-only and no-clobber. This does not construct Blender-native outputs.
    """
    recipe = validate_recipe(recipe)
    if recipe['generator'] != 'altar.v1' or recipe['asset_id'] != 'bronze-altar' or recipe['interpretation']['status'] != 'unreviewed_reconstruction':
        raise Error('Geometry audit supports only unreviewed bronze-altar altar.v1')
    geometry = compile_geometry(recipe)
    part_map = {part.id: part for part in geometry}
    if len(geometry) != 15 or set(part_map) != EXPECTED:
        raise Error('Unsupported altar generator inventory; review geometry audit contract first')
    boxes = {p.id: bounds(p.vertices) for p in geometry}
    body = _unite([boxes[f'altar.body.{side}'] for side in ('front', 'back', 'left', 'right')])
    horns = [boxes[f'altar.horn.{side}'] for side in ('front_left', 'front_right', 'back_left', 'back_right')]
    top = max(box['max'][2] for box in horns)
    bottom = body['min'][2]
    grate = boxes['altar.grating']
    rings = {pid: _center(boxes[pid]) for pid in sorted(EXPECTED) if pid.startswith('altar.ring.')}
    poles = {pid: _center(boxes[pid]) for pid in sorted(EXPECTED) if pid.startswith('altar.carrying_pole.')}
    p = recipe['parameters']
    alignments = []
    for side in ('left', 'right'):
        axis = poles[f'altar.carrying_pole.{side}']
        for end in ('front', 'back'):
            ring_id = f'altar.ring.{side}_{end}'
            center = rings[ring_id]
            offset = _n(((axis[0] - center[0])**2 + (axis[2] - center[2])**2)**.5)
            alignments.append({'ring_part': ring_id, 'pole_part': f'altar.carrying_pole.{side}',
                               'centerline_xz_offset_m': offset})
    if any(row['centerline_xz_offset_m'] > .00001 for row in alignments):
        raise Error('Current altar ring/pole centerlines diverged from the reviewed source geometry')
    ring_box = boxes['altar.ring.left_front']
    ring_tube = _n(_extent(ring_box, 0) / 2 - p['ring_radius_m'])
    if not 0 < ring_tube < p['ring_radius_m']:
        raise Error('Unexpected source ring tube dimensions')
    horn_rise = _n(top - body['max'][2])
    scenario = _n(p['body_height_cubits'] * p['cubit_m'] - horn_rise)
    source = {'status': 'NOT_CHECKED', 'feature_count': None, 'assumptions': None,
              'alternatives': None, 'review': 'NOT_ESTABLISHED'}
    if brief is not None:
        from .evidence_brief import validate_brief
        checked = validate_brief(brief, recipe)
        source = {'status': checked['source']['status'], 'feature_count': len(checked['features']),
                  'assumptions': len(checked['assumptions']), 'alternatives': len(checked['alternatives']),
                  'brief_sha256': digest(checked), 'review': checked['review']}
    saved = {'status': 'NOT_RUN'}
    if run is not None:
        from .build import verify_run
        run = Path(run)
        if not run.is_absolute():
            raise Error('Saved-run audit requires an explicitly named absolute path')
        run = ordinary(run)
        result = verify_run(run)
        if (result.get('status') != 'PASS' or result.get('mode') == 'fixture' or
                result.get('asset_id') != recipe['asset_id'] or
                result.get('recipe_sha256') != digest(recipe)):
            raise Error('STALE_OR_FIXTURE: saved run does not match this exact real altar recipe')
        saved = {'status': 'PASS_EXACT_SAVED_FILES_VERIFIED', 'build_id': result['build_id'],
                 'recipe_sha256': result['recipe_sha256'],
                 'glb_sha256': file_hash(run / 'exports/model.glb'),
                 'publication': 'NOT_PERFORMED'}
    return {
        'schema': 'bible3d.altar-geometry-audit/1', 'status': 'PASS',
        'scope': 'SOURCE_MESH_MEASUREMENTS_NOT_HISTORICAL_EVIDENCE',
        'asset_id': recipe['asset_id'], 'hypothesis_id': recipe['interpretation']['id'],
        'recipe_sha256': digest(recipe),
        'coordinate_frame': 'RH_Z_UP_FRONT_MINUS_Y_METERS',
        'assumed_cubit_m': p['cubit_m'],
        'body': {'bounds_m': body, 'dimensions_m': [_extent(body, i) for i in range(3)],
                 'body_height_cubits_in_current_recipe': p['body_height_cubits']},
        'horns': {'count': len(horns), 'max_source_z_m': _n(top), 'rise_above_body_m': horn_rise,
                  'total_height_cubits_with_this_cubit': _n((top - bottom) / p['cubit_m'])},
        'grating': {'nominal_z_m': _n(p['body_height_cubits'] * p['cubit_m'] * p['grate_fraction']),
                    'actual_bounds_z_m': [_n(grate['min'][2]), _n(grate['max'][2])],
                    'separate_ledge_part': False},
        'carrying': {'ring_centers_m': rings, 'pole_axis_centers_m': poles,
                     'pole_y_length_m': _extent(boxes['altar.carrying_pole.left'], 1),
                     'derived_ring_tube_radius_m': ring_tube,
                     'nominal_ring_pole_clearance_m': _n(p['ring_radius_m'] - ring_tube - p['pole_radius_m']),
                     'source_axis_alignment': alignments, 'mechanical_fit': 'NOT_ESTABLISHED'},
        'conditional_height_scenario': {'status': 'NOT_MODELED',
                                        'if_total_3_cubits_includes_same_horn_rise_body_height_m': scenario,
                                        'historical_basis': 'NOT_ESTABLISHED'},
        'parts': {'count': len(geometry), 'ids': sorted(part_map),
                  'source_geometry_sha256': {pid: part_map[pid].metadata()['geometry_sha256'] for pid in sorted(part_map)}},
        'not_separately_identified_parts': ['acacia_board_planks', 'bronze_overlay',
                                            'ledge', 'utensils'],
        'source_observation': source, 'saved_real_run': saved,
        'editorial_review': 'NOT_ESTABLISHED', 'visual_review': 'NOT_ESTABLISHED',
        'rights_review': 'NOT_ESTABLISHED', 'consumer_acceptance': 'NOT_ESTABLISHED',
        'scripture_text_included': False, 'writes_performed': False,
    }


def inspect_geometry(recipe_path: Path, brief_path: Path | None = None,
                     run_path: Path | None = None) -> dict:
    recipe = load(recipe_path, max_bytes=500_000)
    brief = load(brief_path, max_bytes=1_000_000) if brief_path is not None else None
    return audit_geometry(recipe, brief, run_path)
