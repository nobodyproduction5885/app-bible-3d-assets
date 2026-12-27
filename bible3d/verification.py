"""Cross-record checks for saved runs. Reads data; never imports frozen Python."""
from pathlib import Path
import math
from .io import Error, load, digest, file_hash, read_limited
from .contracts import PROFILES, VIEWS, sha, ident
from .png import png_info



# Narrow historical read-only inspection pins, not executable runtime grants.

# SHA-256 below applies to the LF file bytes, not the Git object.
_LEGACY_A_GEOMETRY_SHA256 = "b6515d7e0844ae480f13ff19888cd07e0329527ae4ce9ddecc1befa58e3a4699"
_LEGACY_A_RECIPE_SHA256 = "4dc1b5971f2705b0440c2c89d249591b7843af82c2f8888a8d7b58e55ab816cf"


def _inspection_geometry_compatibility(recipe: dict, frozen_sha256: str) -> str:
    """Accept exact current semantics or one reviewed legacy A data-only source.

    The caller separately checks frozen file hashes, all 15 source parts,
    saved GLB/native/toolchain records and the unmodified saved inventory.
    No saved Python is imported, executed, restored or trusted for reproduction.
    """
    observed = sha(frozen_sha256)
    if observed == file_hash(Path(__file__).with_name("geometry.py")):
        return "CURRENT_SOURCE"
    if (observed == _LEGACY_A_GEOMETRY_SHA256
            and recipe.get("generator") == "altar.v1"
            and recipe.get("asset_id") == "bronze-altar"
            and recipe.get("interpretation", {}).get("id") == "altar-hypothesis-a"
            and digest(recipe) == _LEGACY_A_RECIPE_SHA256):
        return "REVIEWED_LEGACY_ALTAR_A_READ_ONLY"
    raise Error("Unsupported saved generator semantics; source is preserved")


def verify_records(run: Path, result: dict, recipe: dict, expected: dict,
                   exported: dict, runtime_files: tuple[str, ...]) -> None:
    if result.get("title") != recipe["title"] or result.get("editorial_status") != recipe["interpretation"]["status"]:
        raise Error("Result title/interpretation differs from recipe")
    if any(result.get(k) != "NOT_REVIEWED" for k in ("visual_status", "rights_status")):
        raise Error("A technical run cannot grant its own review approval")
    render_status = "PASS" if result["render_requested"] else "NOT_RUN"
    if result.get("render_status") != render_status:
        raise Error("Render status differs from requested work")
    expected_paths = {"inputs/recipe.json", "exports/model.glb", "exports/parts.json", "reports/glb.json"}
    if result["mode"] == "fixture":
        if result.get("runtime_sha256") is not None or result.get("profile") != "synthetic-review-only" or result["render_requested"]:
            raise Error("Synthetic fixture cannot claim production or rendered output")
    else:
        if result.get("profile") not in PROFILES:
            raise Error("Unsupported run profile")
        expected_paths |= {"inputs/job.json", "inputs/toolchain.json", "inputs/runtime-manifest.json", "native/asset.blend", "reports/worker.json"}
        expected_paths |= {"inputs/runtime/" + name for name in runtime_files}
        expected_paths |= {f"renders/{name}.png" for name in result["requested_views"]}
        if result["mode"] == "render":
            expected_paths.add("inputs/base.blend")
        _production(run, result, recipe, expected)
    if {row["path"] for row in result["artifacts"]} != expected_paths:
        raise Error("Run artifact allowlist differs from requested work")
    if load(run / "reports/glb.json") != exported:
        raise Error("Stored GLB report differs from final-byte validation")


def _production(run: Path, result: dict, recipe: dict, expected: dict) -> None:
    runtime_sha = sha(result.get("runtime_sha256"))
    manifest = load(run / "inputs/runtime-manifest.json")
    if set(manifest) != {"schema", "files"} or manifest["schema"] != "bible3d.runtime/1":
        raise Error("Unsupported runtime manifest")
    # Only exact reviewed A v1 can cross source versions for read-only inspection.
    # Complete frozen file and compiled part/GLB identity checks are still required.
    geometry = next(row for row in manifest["files"] if row["path"] == "bible3d/geometry.py")
    _inspection_geometry_compatibility(recipe, geometry["sha256"])
    toolchain = load(run / "inputs/toolchain.json")
    if toolchain != result.get("toolchain") or toolchain.get("schema") != "bible3d.toolchain/1" or toolchain.get("runtime_sha256") != runtime_sha:
        raise Error("Toolchain/result identity mismatch")
    tool = toolchain["blender"]
    sha(tool["executable_sha256"])
    key = digest({"recipe": result["recipe_sha256"], "runtime": runtime_sha,
                  "blender": tool["executable_sha256"], "profile": result["profile"],
                  "views": result["requested_views"]})
    if key != result.get("content_key"):
        raise Error("Result content key mismatch")
    job = load(run / "inputs/job.json")
    keys = {"schema", "mode", "build_id", "recipe_sha256", "runtime_sha256", "blender_version", "profile", "views", "render", "output_root", "base_native"}
    if set(job) != keys or job["schema"] != "bible3d.job/1":
        raise Error("Unsupported saved job")
    for name in ("mode", "build_id", "recipe_sha256", "runtime_sha256", "profile"):
        if job[name] != result[name]:
            raise Error("Job/result mismatch: " + name)
    if type(job["render"]) is not bool or job["render"] != result["render_requested"] or job["blender_version"] != tool["version"]:
        raise Error("Saved job render/tool mismatch")
    if not isinstance(job["output_root"], str) or not job["output_root"]:
        raise Error("Missing historical output root")
    # Original output_root is retained as historical data after moving a run.
    # It is not a current path grant and is never followed by this reader.
    if not isinstance(job["views"], list) or not job["views"] or len(set(job["views"])) != len(job["views"]) or any(v not in VIEWS for v in job["views"]):
        raise Error("Invalid saved job views")
    if job["render"] and job["views"] != result["requested_views"]:
        raise Error("Job view order differs from result")
    if job["mode"] == "build":
        if job["base_native"] is not None:
            raise Error("Build job cannot claim native reuse")
    else:
        ident(result.get("parent_build_id"), "parent build")
        base = job["base_native"]
        if not isinstance(base, dict) or set(base) != {"path", "sha256"} or base["path"] != "inputs/base.blend" or base["sha256"] != file_hash(run / "inputs/base.blend"):
            raise Error("Saved native reuse identity mismatch")
    native = run / "native/asset.blend"
    if native.stat().st_size < 32:
        raise Error("Invalid native snapshot length")
    with native.open("rb") as stream:
        if stream.read(7) != b"BLENDER":
            raise Error("Invalid uncompressed native snapshot header")
    worker = load(run / "reports/worker.json")
    if worker.get("schema") != "bible3d.worker-result/1" or worker.get("status") != "PASS":
        raise Error("Missing successful worker result")
    for name in ("build_id", "recipe_sha256", "runtime_sha256"):
        if worker.get(name) != result[name]:
            raise Error("Worker/result mismatch: " + name)
    profile = PROFILES[result["profile"]]
    if worker.get("blender_version") != tool["version"] or worker.get("profile") != profile or worker.get("render_engine") != profile["engine"] or worker.get("device") != profile["device"] or worker.get("render_status") != result["render_status"]:
        raise Error("Worker tool/profile/render mismatch")
    bounds = {end: [fn(part["bounds_m"][end][i] for part in expected.values()) for i in range(3)]
              for end, fn in (("min", min), ("max", max))}
    if worker.get("part_count") != len(expected) or worker.get("source_bounds_m") != bounds:
        raise Error("Worker source geometry summary mismatch")
    views = worker.get("views")
    if not isinstance(views, list) or [v["name"] for v in views] != result["requested_views"]:
        raise Error("Worker output views differ from request")
    for view in views:
        if view.get("path") != f"renders/{view['name']}.png":
            raise Error("Worker render path mismatch")
        matrix = view.get("camera_world_matrix")
        if not isinstance(matrix, list) or len(matrix) != 4 or any(not isinstance(row, list) or len(row) != 4 for row in matrix):
            raise Error("Invalid saved camera matrix")
        if any(type(v) not in (int, float) or not math.isfinite(v) for row in matrix for v in row):
            raise Error("Non-finite saved camera")
        scale = view.get("ortho_scale")
        if type(scale) not in (int, float) or not math.isfinite(scale) or scale <= 0:
            raise Error("Invalid saved camera scale")
        size = png_info(run / view["path"])
        if size != {"width": profile["resolution"], "height": profile["resolution"]}:
            raise Error("Saved render dimensions differ from profile")
