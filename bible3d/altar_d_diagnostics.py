"""Source-only inspection of original Bronze Altar A for layer proposal D.

Inspects independently reviewed A recipe/brief and its existing pure meshes.
No wood core, bronze skin, joined horns, Blender run or publication is created.
"""
from __future__ import annotations

from pathlib import Path

from .altar_diagnostics import EXPECTED, audit_geometry
from .contracts import validate_recipe
from .geometry import bounds, compile_geometry
from .io import Error, digest, load

PINNED_A_RECIPE = "4dc1b5971f2705b0440c2c89d249591b7843af82c2f8888a8d7b58e55ab816cf"
PINNED_A_BRIEF = "4388878ba1c629c93ab5cb5bcacd907664fabf5869579935d022e354b6fbd778"

WALLS = ("front", "back", "left", "right")
HORNS = ("front_left", "front_right", "back_left", "back_right")
POLES = ("left", "right")


def _n(number: float) -> float:
    return round(float(number), 8)


def _length(box: dict, axis: int) -> float:
    return _n(box["max"][axis] - box["min"][axis])


def _horizontal_face_count(part, z: float) -> int:
    return sum(
        all(abs(part.vertices[i][2] - z) < 0.0000001 for i in face)
        for face in part.faces
    )


def audit_material_layers_d(recipe: dict, brief: dict) -> dict:
    """Report retained A topology and source material roles; D is not modeled."""
    original = validate_recipe(recipe)
    if (original["asset_id"] != "bronze-altar"
            or original["generator"] != "altar.v1"
            or original["interpretation"]["id"] != "altar-hypothesis-a"
            or original["interpretation"]["status"] != "unreviewed_reconstruction"
            or digest(original) != PINNED_A_RECIPE):
        raise Error("PINNED_A_ONLY: material audit requires the exact original A")

    source = audit_geometry(original, brief)["source_observation"]
    if (source["brief_sha256"] != PINNED_A_BRIEF
            or source["feature_count"] != 8
            or source["status"] != "observed_repository_text_not_reader_binding"):
        raise Error("PINNED_A_BRIEF_ONLY: research brief differs from reviewed A")

    compiled = compile_geometry(original)
    pieces = {part.id: part for part in compiled}
    if len(compiled) != 15 or set(pieces) != EXPECTED:
        raise Error("Unexpected A semantic part inventory for layered-material audit")

    expected_roles = {
        pid: ("pole" if pid.startswith("altar.carrying_pole.") else "primary")
        for pid in EXPECTED
    }
    if any(part.material != expected_roles[pid] for pid, part in pieces.items()):
        raise Error("Unexpected A part material roles; source review required")

    p = original["parameters"]
    width = p["width_cubits"] * p["cubit_m"]
    depth = p["depth_cubits"] * p["cubit_m"]
    body_height = p["body_height_cubits"] * p["cubit_m"]
    wall_thickness = p["wall_m"]

    wall_rows = []
    wall_boxes = {}
    for side in WALLS:
        pid = "altar.body." + side
        part = pieces[pid]
        box = bounds(part.vertices)
        wall_boxes[side] = box
        bottom_faces = _horizontal_face_count(part, 0)
        top_faces = _horizontal_face_count(part, body_height)
        if (len(part.vertices) != 8 or len(part.faces) != 6
                or any(len(face) != 4 for face in part.faces)
                or bottom_faces != 1 or top_faces != 1
                or _length(box, 2) != _n(body_height)):
            raise Error("Wall topology differs from the reviewed A source boxes")
        wall_rows.append({
            "part_id": pid,
            "material_role": part.material,
            "mesh_vertices": len(part.vertices),
            "mesh_faces": len(part.faces),
            "individual_top_cap_faces": top_faces,
            "individual_bottom_cap_faces": bottom_faces,
            "bounds_m": box,
            "dimensions_m": [_length(box, j) for j in range(3)],
            "geometry_sha256": part.metadata()["geometry_sha256"],
        })

    # Derive center opening from the actual four wall boxes, not an invented
    # historical wall/board layering or a fabricated floor.
    clear_x = _n(wall_boxes["right"]["min"][0] - wall_boxes["left"]["max"][0])
    clear_y = _n(wall_boxes["back"]["min"][1] - wall_boxes["front"]["max"][1])
    if (clear_x <= 0 or clear_y <= 0
            or clear_x != _n(width - 2 * wall_thickness)
            or clear_y != _n(depth - 2 * wall_thickness)):
        raise Error("Original A wall opening does not match its source geometry")

    horn_rows = []
    for corner in HORNS:
        part = pieces["altar.horn." + corner]
        box = bounds(part.vertices)
        if part.material != "primary" or _length(box, 2) != _n(p["horn_height_m"]):
            raise Error("Horn source geometry differs from its original A contract")
        horn_rows.append({
            "part_id": part.id,
            "material_role": part.material,
            "independent_semantic_mesh": True,
            "height_m": _length(box, 2),
            "geometry_sha256": part.metadata()["geometry_sha256"],
        })

    pole_rows = []
    for side in POLES:
        part = pieces["altar.carrying_pole." + side]
        box = bounds(part.vertices)
        if (_length(box, 1) != _n(depth + 2 * p["pole_extension_m"])
                or _length(box, 0) != _n(2 * p["pole_radius_m"])):
            raise Error("Pole source geometry differs from original A parameters")
        pole_rows.append({
            "part_id": part.id,
            "material_role": part.material,
            "bounds_m": box,
            "y_length_m": _length(box, 1),
            "diameter_m": _length(box, 0),
            "separate_acacia_core": False,
            "separate_bronze_sleeve": False,
            "geometry_sha256": part.metadata()["geometry_sha256"],
        })

    role_counts = {
        "primary": sum(part.material == "primary" for part in compiled),
        "pole": sum(part.material == "pole" for part in compiled),
    }
    if role_counts != {"primary": 13, "pole": 2}:
        raise Error("Unexpected source material-role inventory")

    return {
        "schema": "bible3d.altar-layer-audit/1",
        "status": "PASS",
        "scope": "ORIGINAL_A_SOURCE_MESHES_ONLY_FOR_UNREVIEWED_D_RESEARCH",
        "asset_id": "bronze-altar",
        "audited_hypothesis_id": "altar-hypothesis-a",
        "recipe_sha256": digest(original),
        "feature_brief_sha256": source["brief_sha256"],
        "source": {
            "reader_repository": brief["source"]["repository"],
            "reader_commit": brief["source"]["repository_commit"],
            "verse_file_git_blob_sha1": brief["source"]["verse_file_git_blob_sha1"],
            "passage_locators": ["Exodus 27:1-2", "Exodus 27:6-8",
                                 "Exodus 38:1-2", "Exodus 38:6-7"],
            "scripture_text_included": False,
            "live_reader_binding": "NOT_ESTABLISHED",
        },
        "observed_a": {
            "part_count": len(pieces),
            "wall_mesh_count": len(wall_rows),
            "wall_meshes": wall_rows,
            "nominal_stylized_wall_thickness_m": _n(wall_thickness),
            "clear_center_xy_between_wall_boxes_m": [clear_x, clear_y],
            "center_cavity_depth_m": "NOT_ESTABLISHED_BY_WALL_FOOTPRINT_ALONE",
            "separate_bottom_floor_slab": False,
            "separate_top_roof_slab": False,
            "joined_board_edges": "NOT_MODELED",
            "horn_mesh_count": len(horn_rows),
            "horns": horn_rows,
            "horns_welded_to_wall_meshes": "NOT_MODELED_AS_ONE_SOURCE_MESH",
            "actual_integral_fabrication": "NOT_ESTABLISHED",
            "carrying_pole_count": len(pole_rows),
            "carrying_poles": pole_rows,
            "source_material_role_counts": role_counts,
            "bronze_like_primary_style": {
                "base_color": original["material"]["base_color"],
                "roughness": original["material"]["roughness"],
                "metallic": original["material"]["metallic"],
                "is_historical_material_identification": False,
            },
            "wood_core_part_count": 0,
            "bronze_overlay_part_count": 0,
            "acacia_plank_joint_part_count": 0,
            "separate_pole_core_or_sleeve_part_count": 0,
        },
        "hypothesis_d": {
            "id": "altar-hypothesis-d",
            "status": "PROPOSED_NOT_MODELED",
            "acacia_structural_boards": "NOT_MODELED",
            "distinct_bronze_overlay_surfaces": "NOT_MODELED",
            "integral_corner_horns": "NOT_MODELED_AS_CONNECTED_SOURCE_MESH",
            "layered_pole_core_and_overlay": "NOT_MODELED",
            "wood_plank_count": "UNDETERMINED",
            "wood_plank_thickness_m": "UNDETERMINED",
            "bronze_covering_thickness_m": "UNDETERMINED",
            "board_joinery": "UNDETERMINED",
            "thermal_fireproofing_and_fill": "NOT_AUTHORIZED",
            "recipe": "NOT_CREATED",
            "evidence_brief": "NOT_CREATED",
            "blender_native_model": "NOT_CREATED",
        },
        "pending_decisions": [
            "AUTHORIZE_SEPARATE_UNREVIEWED_LAYERED_TEACHING_DEPICTION_OR_DEFER",
            "WOOD_BOARD_COUNT_JOINTS_AND_THICKNESS_UNDETERMINED",
            "BRONZE_COVERING_THICKNESS_AND_SEAMS_UNDETERMINED",
            "HORN_INTEGRATION_GEOMETRY_UNDETERMINED",
            "POLE_CORE_COVERING_AND_SUPPORT_UNDETERMINED",
            "HEARTH_FILL_AND_THERMAL_ASSUMPTIONS_NOT_AUTHORIZED",
        ],
        "review": {
            "editorial": "NOT_ESTABLISHED",
            "visual": "NOT_ESTABLISHED",
            "rights": "NOT_ESTABLISHED",
            "consumer": "NOT_ESTABLISHED",
            "mechanical_or_thermal_safety": "NOT_ESTABLISHED",
            "publication": "NOT_AUTHORIZED",
        },
        "writes_performed": False,
        "blender_execution": "NOT_RUN",
        "edge_execution": "NOT_RUN",
    }


def inspect_material_layers_d(recipe_path: Path, brief_path: Path) -> dict:
    return audit_material_layers_d(
        load(recipe_path, max_bytes=500_000),
        load(brief_path, max_bytes=1_000_000),
    )
