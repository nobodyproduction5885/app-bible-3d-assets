"""Read-only Bronze Altar A grating/ring/pole measurements for C research.

This only measures the accepted original A *source meshes*. It does not invent
an exterior network, construct a ledge, launch Blender, or approve Hypothesis C.
"""
from __future__ import annotations

import math
from pathlib import Path

from .altar_diagnostics import EXPECTED, audit_geometry
from .contracts import validate_recipe
from .geometry import compile_geometry
from .io import Error, digest, load

# Exact existing A recipe and canonical research brief; values are data digests
# rather than Git blob IDs or a grant of source rights.
PINNED_A_RECIPE = "4dc1b5971f2705b0440c2c89d249591b7843af82c2f8888a8d7b58e55ab816cf"
PINNED_A_BRIEF = "4388878ba1c629c93ab5cb5bcacd907664fabf5869579935d022e354b6fbd778"


def _n(value: float) -> float:
    return round(float(value), 8)


def _span(box: dict, axis: int) -> float:
    return _n(box["max"][axis] - box["min"][axis])


def _center(box: dict) -> list[float]:
    return [_n((box["min"][i] + box["max"][i]) / 2) for i in range(3)]


def audit_network_hypothesis_c(recipe: dict, brief: dict) -> dict:
    """Observe exact A meshes; C remains independently unmodeled research."""
    a = validate_recipe(recipe)
    if (a["generator"] != "altar.v1" or
            a["asset_id"] != "bronze-altar" or
            a["interpretation"]["id"] != "altar-hypothesis-a" or
            a["interpretation"]["status"] != "unreviewed_reconstruction" or
            digest(a) != PINNED_A_RECIPE):
        raise Error("PINNED_A_ONLY: grating/network audit requires the exact original A")

    # Source validation is for the inspected Reader snapshot/feature mappings,
    # not a new Bible citation, quotation permission or historical verdict.
    observed = audit_geometry(a, brief)
    source = observed["source_observation"]
    if (source["brief_sha256"] != PINNED_A_BRIEF or
            source["feature_count"] != 8 or
            source["status"] != "observed_repository_text_not_reader_binding"):
        raise Error("PINNED_A_BRIEF_ONLY: source observation differs from reviewed A")

    parts = {p.id: p.metadata() for p in compile_geometry(a)}
    if len(parts) != 15 or set(parts) != EXPECTED:
        raise Error("Unexpected A part inventory; do not infer C geometry")
    if any("ledge" in pid or "network_support" in pid for pid in parts):
        raise Error("Unexpected new ledge/support geometry; this audit is A-only")

    grate = parts["altar.grating"]["bounds_m"]
    spans = [_span(grate, i) for i in range(3)]
    if (min(spans[:2]) <= 0 or spans[2] <= 0 or
            spans[2] * 10 >= min(spans[:2])):
        raise Error("Grating no longer measures as the reviewed horizontal mesh")

    body_top = max(parts["altar.body." + side]["bounds_m"]["max"][2]
                   for side in ("front", "back", "left", "right"))
    nominal = _n(observed["grating"]["nominal_z_m"])
    if (nominal != _n(body_top / 2) or
            observed["grating"]["actual_bounds_z_m"] !=
            [_n(grate["min"][2]), _n(grate["max"][2])]):
        raise Error("Horizontal mesh source audit no longer agrees with original A")

    p = a["parameters"]
    pole_rows = []
    ring_rows = []
    for side in ("left", "right"):
        pole_id = "altar.carrying_pole." + side
        pole_box = parts[pole_id]["bounds_m"]
        pole_center = _center(pole_box)
        pole_radius_mesh = _n(_span(pole_box, 0) / 2)
        if abs(pole_radius_mesh - p["pole_radius_m"]) > 0.000001:
            raise Error("Carrying-pole source radial geometry differs from recipe")
        pole_rows.append({
            "part_id": pole_id,
            "axis_center_xz_m": [pole_center[0], pole_center[2]],
            "y_extent_m": [_n(pole_box["min"][1]), _n(pole_box["max"][1])],
            "diameter_m": _n(pole_radius_mesh * 2),
        })

        for end in ("front", "back"):
            ring_id = "altar.ring." + side + "_" + end
            ring_box = parts[ring_id]["bounds_m"]
            rc = _center(ring_box)
            half_x = _n(_span(ring_box, 0) / 2)
            tube = _n(half_x - p["ring_radius_m"])
            if tube <= 0 or tube >= p["ring_radius_m"]:
                raise Error("Unexpected torus tube inferred from source ring bounds")

            # Positive gap along x proves these ring and flat-grate AABBs
            # cannot intersect; no inference is made about wall connections.
            gap = (_n(grate["min"][0] - ring_box["max"][0])
                   if side == "left" else
                   _n(ring_box["min"][0] - grate["max"][0]))
            if gap <= 0:
                raise Error("Ring/grating x-axis separation changed; manual review required")

            gx = grate["min"][0] if side == "left" else grate["max"][0]
            gy = grate["min"][1] if end == "front" else grate["max"][1]
            nearest_corner_xy = _n(math.hypot(rc[0] - gx, rc[1] - gy))
            y_corner_offset = _n(abs(rc[1] - gy))
            xz_offset = _n(math.hypot(rc[0] - pole_center[0],
                                       rc[2] - pole_center[2]))
            if (xz_offset > 0.000001 or
                    ring_box["min"][1] < pole_box["min"][1] or
                    ring_box["max"][1] > pole_box["max"][1]):
                raise Error("Ring/pole centerline or Y-extent source relationship changed")

            clearance = _n(p["ring_radius_m"] - tube - pole_radius_mesh)
            if clearance <= 0:
                raise Error("Nominal ring/pole radial clearance is nonpositive")
            ring_rows.append({
                "part_id": ring_id,
                "center_m": rc,
                "paired_pole_id": pole_id,
                "ring_grid_aabb_x_gap_m": gap,
                "ring_center_to_nearest_grid_corner_xy_m": nearest_corner_xy,
                "ring_center_y_offset_from_grid_corner_m": y_corner_offset,
                "pole_centerline_offset_xz_m": xz_offset,
                "nominal_ring_pole_radial_clearance_m": clearance,
                "grating_contact": "NO_AABB_X_OVERLAP",
                "structural_attachment": "NOT_ESTABLISHED",
            })

    return {
        "schema": "bible3d.altar-network-audit/1",
        "status": "PASS",
        "scope": "EXACT_A_SOURCE_ONLY_FOR_HYPOTHESIS_C_RESEARCH",
        "asset_id": a["asset_id"],
        "audited_hypothesis_id": "altar-hypothesis-a",
        "original_recipe_sha256": digest(a),
        "original_feature_brief_sha256": source["brief_sha256"],
        "reader": {
            "repository": brief["source"]["repository"],
            "commit": brief["source"]["repository_commit"],
            "verse_file_git_blob_sha1": brief["source"]["verse_file_git_blob_sha1"],
            "passage_locators": ["Exodus 27:4-7", "Exodus 38:4-7"],
            "observed_source_not_live_binding": True,
            "scripture_quotes_included": False,
        },
        "observed_a": {
            "part_count": len(parts),
            "body_height_m": _n(body_top),
            "grating_part_id": "altar.grating",
            "grating_orientation": "HORIZONTAL_SOURCE_MESH",
            "grating_bounds_m": grate,
            "grating_dimensions_m": spans,
            "grating_nominal_z_m": nominal,
            "grating_mesh_z_extent_m": [_n(grate["min"][2]),
                                        _n(grate["max"][2])],
            "separate_ledge_part": False,
            "ring_count": len(ring_rows),
            "rings": ring_rows,
            "carrying_poles": pole_rows,
            "ring_to_grating_attachment": "NOT_MODELED_X_BOUNDS_DISJOINT",
            "ring_pole_mechanical_load_capacity": "NOT_ESTABLISHED",
        },
        "hypothesis_c": {
            "id": "altar-hypothesis-c",
            "status": "PROPOSED_NOT_MODELED",
            "exterior_vertical_mesh": "RESEARCH_PROPOSAL_NOT_GENERATED",
            "network_vertical_extent": "UNDETERMINED",
            "separate_ledge_dimensions": "UNDETERMINED",
            "corner_ring_supports": "NOT_GENERATED",
            "mechanical_load_path": "NOT_ESTABLISHED",
            "recipe": "NOT_CREATED",
            "feature_brief": "NOT_CREATED",
            "native_blender_model": "NOT_CREATED",
        },
        "research_decisions": [
            "EXTERIOR_VERSUS_INTERIOR_MESH_UNDECIDED",
            "HALFWAY_DATUM_AND_NETWORK_EXTENT_UNDECIDED",
            "LEDGE_PROJECTION_AND_SUPPORT_UNDECIDED",
            "NETWORK_CORNER_RING_ATTACHMENT_UNDECIDED",
            "POLE_PASSAGE_AND_LOAD_CAPACITY_UNVERIFIED",
        ],
        "review": {
            "source_editorial": "NOT_ESTABLISHED",
            "geometry_technical": "SOURCE_ONLY_NOT_NATIVE",
            "visual": "NOT_ESTABLISHED",
            "rights": "NOT_ESTABLISHED",
            "consumer": "NOT_ESTABLISHED",
            "publication": "NOT_AUTHORIZED",
        },
        "writes_performed": False,
        "blender_execution": "NOT_RUN",
        "edge_execution": "NOT_RUN",
    }


def inspect_network_hypothesis_c(recipe_path: Path, brief_path: Path) -> dict:
    return audit_network_hypothesis_c(
        load(recipe_path, max_bytes=500_000),
        load(brief_path, max_bytes=1_000_000),
    )
