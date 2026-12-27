"""Authoritative v1 semantic checks; JSON Schema companions are in schemas/."""
from __future__ import annotations
from copy import deepcopy
import math
import re
from typing import Any
from .io import Error, canonical, digest

GENERATORS = {
    "vessel.v1": {
        "height_m": (0.12, 2.0, 0.55), "radius_m": (0.05, 0.7, 0.23),
        "neck_ratio": (0.25, 0.85, 0.48), "wall_m": (0.003, 0.06, 0.015),
        "handles": (0, 2, 2), "segments": (16, 96, 48),
    },
    "altar.v1": {
        "width_cubits": (5.0, 5.0, 5.0), "depth_cubits": (5.0, 5.0, 5.0),
        "body_height_cubits": (3.0, 3.0, 3.0), "cubit_m": (0.40, 0.60, 0.4572),
        "wall_m": (0.035, 0.15, 0.065), "horn_height_m": (0.08, 0.4, 0.19),
        "horn_radius_m": (0.025, 0.12, 0.065), "horn_curve": (0.0, 0.8, 0.32),
        "grate_fraction": (0.3, 0.7, 0.5), "grate_spacing_m": (0.08, 0.3, 0.16),
        "pole_radius_m": (0.02, 0.055, 0.035), "pole_extension_m": (0.3, 1.2, 0.65),
        "ring_radius_m": (0.06, 0.14, 0.075),
    },
    "altar.v2": {
        # Explicitly independent parameter identity: three cubits is the TOP of the horns.
        # Do not inherit v1 bounds: that would silently change a versioned contract.
        "width_cubits": (5.0, 5.0, 5.0), "depth_cubits": (5.0, 5.0, 5.0),
        "total_height_cubits": (3.0, 3.0, 3.0), "cubit_m": (0.40, 0.60, 0.4572),
        "wall_m": (0.035, 0.15, 0.065), "horn_height_m": (0.08, 0.4, 0.19),
        "horn_radius_m": (0.025, 0.12, 0.065), "horn_curve": (0.0, 0.8, 0.32),
        "grate_fraction": (0.3, 0.7, 0.5), "grate_spacing_m": (0.08, 0.3, 0.16),
        "pole_radius_m": (0.02, 0.055, 0.035), "pole_extension_m": (0.3, 1.2, 0.65),
        "ring_radius_m": (0.06, 0.14, 0.075),
    },
}
INTEGER_PARAMS = {"handles", "segments"}
PROFILES = {
    "draft": {"resolution": 640, "samples": 12, "engine": "CYCLES", "device": "CPU"},
    "study": {"resolution": 1024, "samples": 32, "engine": "CYCLES", "device": "CPU"},
}
VIEWS = ("perspective", "front", "side", "top")

def obj(value: Any, fields: set[str], name: str, required: set[str] | None = None) -> dict:
    if not isinstance(value, dict) or set(value) - fields or (required if required is not None else fields) - set(value):
        raise Error(f"{name}: missing or unsupported fields")
    return value

def text(value: Any, name: str, limit: int = 2000, allow_empty: bool = False) -> str:
    if not isinstance(value, str) or len(value) > limit or (not allow_empty and not value.strip()) or any(ord(c) < 32 and c not in '\n\t' for c in value):
        raise Error(f"{name}: invalid text")
    return value

def ident(value: Any, name: str = "id") -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[a-z][a-z0-9._-]{0,95}", value):
        raise Error(f"Invalid {name}")
    return value

def sha(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value):
        raise Error("Expected SHA-256 identity")
    return value

def number(value: Any, lo: float, hi: float, name: str) -> float:
    if type(value) not in (int, float) or not math.isfinite(value) or not lo <= value <= hi:
        raise Error(f"{name}: must be finite and between {lo} and {hi}")
    return value

def validate_recipe(value: Any) -> dict:
    r = obj(value, {"schema", "asset_id", "title", "generator", "seed", "parameters", "material", "interpretation", "source_references"}, "Recipe")
    if r["schema"] != "bible3d.recipe/1": raise Error("Unsupported recipe schema")
    ident(r["asset_id"], "asset_id"); text(r["title"], "title", 120)
    if r["generator"] not in GENERATORS: raise Error("Unsupported generator; no fallback asset is substituted")
    if type(r["seed"]) is not int or not 0 <= r["seed"] <= 2**31-1: raise Error("Invalid seed")
    rules = GENERATORS[r["generator"]]
    params = obj(r["parameters"], set(rules), "Parameters")
    for key, (lo, hi, _) in rules.items():
        number(params[key], lo, hi, key)
        if key in INTEGER_PARAMS and type(params[key]) is not int: raise Error(f"{key} must be an integer")
    if r["generator"] == "vessel.v1":
        if params["handles"] not in (0, 2): raise Error("handles supports only 0 or 2")
        if params["wall_m"] >= min(params["radius_m"] * params["neck_ratio"] * .4, params["height_m"] * .15):
            raise Error("Vessel wall is too thick for this profile")
        if not .55 <= params["height_m"] / params["radius_m"] <= 5.5:
            raise Error("Unsupported vessel proportion")
    m = obj(r["material"], {"base_color", "roughness", "metallic"}, "Material")
    if not isinstance(m["base_color"], list) or len(m["base_color"]) != 3: raise Error("base_color must contain three linear RGB numbers")
    for n in m["base_color"]: number(n, 0, 1, "base_color")
    number(m["roughness"], .05, 1, "roughness"); number(m["metallic"], 0, 1, "metallic")
    i = obj(r["interpretation"], {"id", "status", "notes"}, "Interpretation")
    ident(i["id"])
    if i["status"] not in ("synthetic", "unreviewed_reconstruction"): raise Error("Recipe cannot declare editorial approval")
    if not isinstance(i["notes"], list) or not 1 <= len(i["notes"]) <= 20: raise Error("Interpretation notes required")
    for note in i["notes"]: text(note, "interpretation note", 1200)
    if r["generator"] in ("altar.v1", "altar.v2") and i["status"] != "unreviewed_reconstruction":
        raise Error("Altar is an unreviewed reconstruction, not a verified artifact")
    if r["generator"] == "altar.v2" and (
        r["asset_id"] != "bronze-altar" or i["id"] != "altar-hypothesis-b"
    ):
        raise Error("altar.v2 is restricted to the separate unreviewed Bronze Altar Hypothesis B")
    refs = r["source_references"]
    if not isinstance(refs, list) or len(refs) > 30: raise Error("Invalid source references")
    for ref in refs:
        obj(ref, {"locator", "edition", "kind", "status", "note"}, "Reference")
        text(ref["locator"], "locator", 200)
        if ref["edition"] is not None: text(ref["edition"], "edition", 160)
        if ref["kind"] not in ("scripture_locator", "project_note"): raise Error("Unsupported source kind")
        if ref["status"] != "unverified_locator": raise Error("This build does not verify source editions")
        text(ref["note"], "source note", 1000)
    canonical(r)
    return deepcopy(r)

def validate_patch(value: Any, recipe: dict) -> dict:
    p = obj(value, {"schema", "base_recipe_sha256", "reason", "changes"}, "Patch")
    if p["schema"] != "bible3d.patch/1" or sha(p["base_recipe_sha256"]) != digest(recipe):
        raise Error("STALE_BASELINE: patch does not identify this exact recipe")
    text(p["reason"], "reason", 2000)
    if not isinstance(p["changes"], list) or not 1 <= len(p["changes"]) <= 30: raise Error("Patch requires 1–30 changes")
    candidate, paths = deepcopy(recipe), set()
    for ch in p["changes"]:
        obj(ch, {"path", "old", "value"}, "Change")
        path = ch["path"]
        if not isinstance(path, str) or path in paths: raise Error("Duplicate or invalid patch path")
        paths.add(path)
        # Deliberately not arbitrary JSON Patch: geometry parameters and PBR only.
        segments = path.split("/")
        if len(segments) != 3 or segments[0] or segments[1] not in ("parameters", "material"):
            raise Error("Unsupported patch target")
        parent, key = segments[1:]
        if key not in candidate[parent]: raise Error("Unknown patch parameter")
        if canonical(candidate[parent][key]) != canonical(ch["old"]): raise Error("STALE_VALUE: old value no longer matches")
        if canonical(ch["old"]) == canonical(ch["value"]): raise Error("No-op patch change")
        candidate[parent][key] = deepcopy(ch["value"])
    return validate_recipe(candidate)

def validate_feedback(value: Any, result: dict, part_ids: set[str]) -> dict:
    f = obj(value, {"schema", "build_id", "recipe_sha256", "model_sha256", "asset_id", "annotations"}, "Feedback")
    if f["schema"] != "bible3d.feedback/1": raise Error("Unsupported feedback schema")
    expected_model = next((x["sha256"] for x in result["artifacts"] if x["path"] == "exports/model.glb"), None)
    if f["build_id"] != result["build_id"] or f["recipe_sha256"] != result["recipe_sha256"] or f["model_sha256"] != expected_model or f["asset_id"] != result["asset_id"]:
        raise Error("STALE_BASELINE: feedback belongs to another build")
    if not isinstance(f["annotations"], list) or not 1 <= len(f["annotations"]) <= 100: raise Error("Feedback requires 1–100 annotations")
    seen = set()
    for a in f["annotations"]:
        obj(a, {"id", "part_id", "comment", "camera", "point", "view_mode"}, "Annotation")
        if not isinstance(a["id"], str) or not re.fullmatch(r"A[0-9]{1,5}", a["id"]) or a["id"] in seen: raise Error("Invalid annotation identity")
        seen.add(a["id"])
        if a["part_id"] not in part_ids: raise Error("Unknown annotation part")
        text(a["comment"], "comment", 4000)
        if a["view_mode"] not in ("solid", "wireframe"): raise Error("Unknown review mode")
        c = obj(a["camera"], {"yaw", "pitch", "distance", "target"}, "Review camera")
        number(c["yaw"], -1e6, 1e6, "yaw"); number(c["pitch"], -1.55, 1.55, "pitch")
        number(c["distance"], .001, 10000, "distance")
        for name, point in (("target", c["target"]), ("point", a["point"])):
            if point is None and name == "point": continue
            if not isinstance(point, list) or len(point) != 3: raise Error("Invalid annotation vector")
            for n in point: number(n, -10000, 10000, name)
    return deepcopy(f)
