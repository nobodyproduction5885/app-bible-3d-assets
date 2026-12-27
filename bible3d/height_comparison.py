"""Read-only source-mesh A/B height comparison; never an archaeology decision.

Hypothesis B is derived in memory from the one original A recipe. No B recipe,
Brief, GLB, Blender job, revision history or output file is created or approved.
"""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from .altar_diagnostics import EXPECTED, audit_geometry
from .contracts import validate_recipe
from .geometry import compile_geometry
from .io import Error, digest, load

PINNED_A_RECIPE = "4dc1b5971f2705b0440c2c89d249591b7843af82c2f8888a8d7b58e55ab816cf"
# Exact canonical contents of research/bronze-altar/hypothesis-a.json at the

PINNED_A_BRIEF = "4388878ba1c629c93ab5cb5bcacd907664fabf5869579935d022e354b6fbd778"


def _z_extent(parts: dict[str, dict], prefix: str) -> tuple[float, float]:
    bounds = [item["bounds_m"] for pid, item in parts.items() if pid.startswith(prefix)]
    if not bounds:
        raise Error("Missing required altar source parts: " + prefix)
    return (round(min(box["min"][2] for box in bounds), 8),
            round(max(box["max"][2] for box in bounds), 8))


def _z_center(part: dict) -> float:
    box = part["bounds_m"]
    return round((box["min"][2] + box["max"][2]) / 2, 8)


def compare_unreviewed_height(recipe: dict, brief: dict) -> dict:
    """Compare actual maintained v1/v2 SOURCE meshes without creating a B asset."""
    a = validate_recipe(recipe)
    if (digest(a) != PINNED_A_RECIPE or a["generator"] != "altar.v1"
            or a["asset_id"] != "bronze-altar"
            or a["interpretation"]["id"] != "altar-hypothesis-a"
            or a["interpretation"]["status"] != "unreviewed_reconstruction"):
        raise Error("PINNED_A_ONLY: unsupported source baseline for height comparison")

    # This validates the exact pinned Reader-file observation and original A
    # feature-to-part coverage, not independent Scripture truth or text rights.
    source = audit_geometry(a, brief)
    observed = source["source_observation"]
    if (source["parts"]["count"] != 15 or
            observed["feature_count"] != 8 or
            observed["status"] != "observed_repository_text_not_reader_binding"):
        raise Error("Unexpected original A feature/source inventory")
    if observed["brief_sha256"] != PINNED_A_BRIEF:
        raise Error("PINNED_A_BRIEF_ONLY: changed source observation requires a new review")

    proposed = deepcopy(a)
    proposed["generator"] = "altar.v2"
    proposed["title"] = "Bronze Altar - height-inclusive Hypothesis B (source-only)"
    proposed["interpretation"] = {
        "id": "altar-hypothesis-b",
        "status": "unreviewed_reconstruction",
        "notes": [
            "CONDITIONAL SOURCE-ONLY geometric comparison, not a published model.",
            "Three illustrative cubits measure the horn tops; original A remains intact.",
            "No historical, editorial, visual, rights or consumer approval.",
        ],
    }
    proposed["parameters"]["total_height_cubits"] = proposed["parameters"].pop("body_height_cubits")
    proposed = validate_recipe(proposed)

    pa = {part.id: part.metadata() for part in compile_geometry(a)}
    pb = {part.id: part.metadata() for part in compile_geometry(proposed)}
    if len(pa) != 15 or set(pa) != EXPECTED or set(pb) != EXPECTED:
        raise Error("Unexpected v1/v2 semantic part inventory")

    changes = []
    for pid in sorted(EXPECTED):
        older, newer = pa[pid], pb[pid]
        if older["geometry_sha256"] == newer["geometry_sha256"]:
            raise Error("Conditional height comparison unexpectedly retained an unchanged part")
        if ("/parameters/total_height_cubits" not in newer["parameters"] or
                "/parameters/horn_height_m" not in newer["parameters"] or
                "/parameters/body_height_cubits" in newer["parameters"]):
            raise Error("Height-dependent part metadata is incomplete: " + pid)
        changes.append({
            "part_id": pid,
            "a_geometry_sha256": older["geometry_sha256"],
            "b_source_only_geometry_sha256": newer["geometry_sha256"],
            "a_bounds_m": older["bounds_m"],
            "b_source_only_bounds_m": newer["bounds_m"],
            "b_parameter_paths": newer["parameters"],
        })

    a_body = _z_extent(pa, "altar.body.")
    b_body = _z_extent(pb, "altar.body.")
    a_horn = _z_extent(pa, "altar.horn.")
    b_horn = _z_extent(pb, "altar.horn.")
    if (a_body[0] != 0 or b_body[0] != 0 or
            b_horn[1] <= b_body[1] or a_horn[1] <= a_body[1]):
        raise Error("Conditional height measurement geometry inconsistent")

    return {
        "schema": "bible3d.altar-height-comparison/1",
        "status": "PASS",
        "scope": "SOURCE_ONLY_CONDITIONAL_TEACHING_COMPARISON",
        "asset_id": "bronze-altar",
        "a": {
            "hypothesis_id": "altar-hypothesis-a",
            "generator": "altar.v1",
            "recipe_sha256": digest(a),
            "body_top_m": a_body[1],
            "horn_top_m": a_horn[1],
            "grating_nominal_z_m": source["grating"]["nominal_z_m"],
            "ring_center_z_m": _z_center(pa["altar.ring.left_front"]),
            "pole_center_z_m": _z_center(pa["altar.carrying_pole.left"]),
            "saved_real_run": "NOT_INSPECTED_BY_THIS_COMMAND",
        },
        "b": {
            "hypothesis_id": "altar-hypothesis-b",
            "generator": "altar.v2",
            "candidate_recipe_sha256": digest(proposed),
            "candidate_record": "IN_MEMORY_ONLY_NOT_CHECKED_IN",
            "body_top_m": b_body[1],
            "horn_top_m": b_horn[1],
            "grating_nominal_z_m": round(b_body[1] * proposed["parameters"]["grate_fraction"], 8),
            "ring_center_z_m": _z_center(pb["altar.ring.left_front"]),
            "pole_center_z_m": _z_center(pb["altar.carrying_pole.left"]),
            "blender_model": "NOT_CREATED",
        },
        "comparison": {
            "parts_present_in_both": 15,
            "changed_source_parts": changes,
            "height_convention": "UNDECIDED_HUMAN_EDITORIAL_GATE",
            "ledge_in_current_sources": "NOT_MODELED",
            "mechanical_ring_pole_support": "NOT_ESTABLISHED",
            "acacia_bronze_layering": "NOT_MODELED",
        },
        "source": {
            "a_brief_sha256": observed["brief_sha256"],
            "observed_reader_text": observed["status"],
            "features": observed["feature_count"],
            "b_source_brief": "NOT_CREATED",
            "scripture_text_included": False,
        },
        "review": {
            "editorial": "NOT_ESTABLISHED",
            "visual": "NOT_ESTABLISHED",
            "rights": "NOT_ESTABLISHED",
            "consumer": "NOT_ESTABLISHED",
            "publication": "NOT_AUTHORIZED",
        },
        "writes_performed": False,
        "blender_execution": "NOT_RUN",
    }


def inspect_height_comparison(recipe_path: Path, brief_path: Path) -> dict:
    return compare_unreviewed_height(
        load(recipe_path, max_bytes=500_000),
        load(brief_path, max_bytes=1_000_000),
    )
