"""Immutable run orchestration. A Blender exit code never substitutes for validation."""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
import json
import platform
import shutil
import struct
import time
import uuid
import zipfile
import zlib
from . import __version__
from .contracts import validate_recipe, PROFILES, VIEWS, obj, text, sha
from .geometry import compile_geometry
from .io import Error,load,digest,file_hash,write_json,write_bytes,fresh_dir,record_files,verify_files,under,ordinary
from .glb import inspect
from .process import probe,run_worker,Cancelled

ROOT=Path(__file__).resolve().parents[1]
RUNTIME_FILES=("bible3d/__init__.py","bible3d/io.py","bible3d/contracts.py","bible3d/geometry.py","worker/run_asset.py")

def runtime_manifest(root: Path = ROOT):
    return record_files(root,list(RUNTIME_FILES))

def load_recipe(path):return validate_recipe(load(path))

def plan(recipe_path,profile="draft",views=None,render=True):
    if type(render) is not bool: raise Error("Render selection must be Boolean")
    recipe=load_recipe(recipe_path);parts=compile_geometry(recipe)
    if profile not in PROFILES:raise Error("Unknown profile")
    views=list(VIEWS if views is None else views)
    if not views or len(set(views))!=len(views) or any(v not in VIEWS for v in views):raise Error("Invalid view selection")
    return {"schema":"bible3d.plan/1","asset_id":recipe["asset_id"],"recipe_sha256":digest(recipe),
            "generator":recipe["generator"],"part_count":len(parts),"parts":[p.metadata() for p in parts],
            "profile":profile,"settings":PROFILES[profile],"views":views if render else [],
            "stages":["validate","construct","export","native-save",*( ["render"] if render else []),"final-byte-validate"],
            "editorial_status":recipe["interpretation"]["status"],"writes_performed":False}

from .png import png_info

def _check_lock(lock_path,tool,runtime_sha):
    if lock_path is None:return
    lock=load(lock_path)
    if lock.get("schema")!="bible3d.toolchain/1":raise Error("Invalid toolchain lock")
    for key in ("version","executable_sha256"):
        if lock.get("blender",{}).get(key)!=tool[key]:raise Error(f"Toolchain lock mismatch: {key}")
    if lock.get("runtime_sha256")!=runtime_sha:raise Error("Toolchain runtime source mismatch")

def build(recipe_path,out,blender=None,profile="draft",views=None,render=True,timeout=900,lock_path=None,base_run=None,reproduce_from=None):
    if type(timeout) is not int or not 15 <= timeout <= 7200:
        raise Error("Timeout must be an integer from 15 to 7200 seconds")
    if base_run is not None and reproduce_from is not None:
        raise Error("Choose render reuse or reproduction, not both")
    recipe=load_recipe(recipe_path);planning=plan(recipe_path,profile,views,render)
    if digest(recipe) != planning["recipe_sha256"]:
        raise Error("Recipe changed while planning; no output was created")
    source_runtime=ROOT;previous=None
    if base_run or reproduce_from:
        previous=verify_run(Path(base_run or reproduce_from))
        if previous["mode"]=="fixture":raise Error("Synthetic review fixtures are not Blender source runs")
        source_runtime=Path(base_run or reproduce_from).absolute()/"inputs/runtime"
        if digest(recipe)!=previous["recipe_sha256"]:raise Error("Source reuse requires an identical recipe")
    files=runtime_manifest(source_runtime);runtime_sha=digest(files)
    # Frozen source is executable. Its own manifest cannot approve itself.
    # The only historical runtime admitted here is the connector-verified birth

    trusted = {digest(runtime_manifest()), "2ef2b87cdfcfe9396c6f76ceb0a08514339d0cee6cba67721833b5cc04d6990c"}
    if previous and runtime_sha not in trusted:
        raise Error("Unrecognized frozen runtime; review producer code before execution or build a new candidate from the recipe")
    tool=probe(blender)
    _check_lock(lock_path,tool,runtime_sha)
    if previous and reproduce_from:
        previous_tool=previous["toolchain"]["blender"]
        if any(tool[k]!=previous_tool[k] for k in ("version","executable_sha256")):
            raise Error("Reproduction requires the same Blender executable bytes; use a new build for a toolchain change")
    out=fresh_dir(out);start=time.monotonic();build_id="run-"+uuid.uuid4().hex
    mode="render" if base_run else "build"
    result={"schema":"bible3d.result/1","version":__version__,"build_id":build_id,"asset_id":recipe["asset_id"],
            "title":recipe["title"],"mode":mode,"recipe_sha256":digest(recipe),"runtime_sha256":runtime_sha,
            "status":"FAIL","created_utc":datetime.now(timezone.utc).isoformat(),
            "profile":profile,"requested_views":planning["views"],"render_requested":render,
            "toolchain":{"schema":"bible3d.toolchain/1","blender":tool,"runtime_sha256":runtime_sha,"host_python":platform.python_version()},
            "parent_build_id":previous["build_id"] if previous else None,
            "content_key":digest({"recipe":digest(recipe),"runtime":runtime_sha,"blender":tool["executable_sha256"],"profile":profile,"views":planning["views"]}),
            "editorial_status":recipe["interpretation"]["status"],"visual_status":"NOT_REVIEWED","rights_status":"NOT_REVIEWED","artifacts":[]}
    try:
        frozen=out/"inputs/runtime"
        for entry in files:write_bytes(under(frozen,entry["path"]),under(source_runtime,entry["path"]).read_bytes())
        verify_files(frozen,files)
        write_json(out/"inputs/runtime-manifest.json",{"schema":"bible3d.runtime/1","files":files})
        write_json(out/"inputs/recipe.json",recipe);write_json(out/"inputs/toolchain.json",result["toolchain"])
        base_native=None
        if base_run:
            base=ordinary(Path(base_run))
            for name in ("exports/model.glb","exports/parts.json"):
                write_bytes(out/name,(base/name).read_bytes())
            write_bytes(out/"inputs/base.blend",(base/"native/asset.blend").read_bytes())
            base_native={"path":"inputs/base.blend","sha256":file_hash(out/"inputs/base.blend")}
        job={"schema":"bible3d.job/1","mode":mode,"build_id":build_id,"recipe_sha256":digest(recipe),"runtime_sha256":runtime_sha,
             "blender_version":tool["version"],"profile":profile,"views":list(views or VIEWS),"render":render,"output_root":str(out),"base_native":base_native}
        write_json(out/"inputs/job.json",job)
        if file_hash(tool["executable"]) != tool["executable_sha256"]:
            raise Error("Blender executable changed after probe")
        code=run_worker(Path(tool["executable"]),frozen/"worker/run_asset.py",out/"inputs/job.json",out,timeout)
        if code:raise Error(f"Blender exited {code}; inspect retained logs in {out/'logs'}")
        if file_hash(tool["executable"]) != tool["executable_sha256"]:
            raise Error("Blender executable changed during production")
        worker=load(out/"reports/worker.json")
        if worker.get("status")!="PASS" or worker.get("build_id")!=build_id or worker.get("recipe_sha256")!=digest(recipe) or worker.get("runtime_sha256")!=runtime_sha or worker.get("blender_version")!=tool["version"]:
            raise Error("Worker result does not identify this exact job")
        expected={p.id for p in compile_geometry(recipe)}
        report=inspect(out/"exports/model.glb",expected);write_json(out/"reports/glb.json",report)
        native=out/"native/asset.blend"
        if not native.is_file() or native.stat().st_size<32:raise Error("Missing or invalid uncompressed native snapshot")
        with native.open("rb") as f:
            if f.read(7)!=b"BLENDER":raise Error("Invalid uncompressed native header")
        if render:
            if worker.get("render_status")!="PASS" or [v["name"] for v in worker.get("views",[])]!=list(views or VIEWS):raise Error("Missing render outcomes")
            for name in views or VIEWS:
                info=png_info(out/f"renders/{name}.png")
                if info!={"width":PROFILES[profile]["resolution"],"height":PROFILES[profile]["resolution"]}:raise Error("Unexpected render dimensions")
        result["status"]="PASS";result["render_status"]="PASS" if render else "NOT_RUN"
        result["geometry"]={"vertices":report["vertices"],"triangles":report["triangles"],"parts":len(report["parts"])}
        names=["inputs/recipe.json","inputs/toolchain.json","inputs/job.json","inputs/runtime-manifest.json",
               *["inputs/runtime/"+x["path"] for x in files],"exports/model.glb","exports/parts.json","native/asset.blend","reports/worker.json","reports/glb.json"]
        if base_native:names.append("inputs/base.blend")
        names.extend(f"renders/{name}.png" for name in planning["views"])
        result["artifacts"]=record_files(out,names)
        verify_run(out, _candidate=result)
    except BaseException as exc:
        result["status"]="CANCELLED" if isinstance(exc,(KeyboardInterrupt,Cancelled)) else "FAIL"
        result["error"]={"type":type(exc).__name__,"message":str(exc)[:4000]}
        result["duration_seconds"]=round(time.monotonic()-start,3)
        write_json(out/"result.json",result)
        raise
    result["duration_seconds"]=round(time.monotonic()-start,3)
    write_json(out/"result.json",result)
    return {"status":"PASS","run":str(out),"build_id":build_id,"geometry":result["geometry"],"render_status":result["render_status"],"editorial_status":result["editorial_status"]}

def verify_run(run: Path, *, _candidate: dict | None = None):
    try:
        return _verify_run(run, _candidate=_candidate)
    except (AttributeError, KeyError, IndexError, TypeError, StopIteration) as exc:
        raise Error(f"Malformed saved run: {type(exc).__name__}") from exc

def _verify_run(run: Path, *, _candidate: dict | None = None):
    run=ordinary(run);result=_candidate if _candidate is not None else load(run/"result.json")
    if result.get("schema")!="bible3d.result/1" or result.get("status") not in ("PASS","FIXTURE"):
        raise Error("Run is not a completed technical result or declared synthetic review fixture")
    if result.get("mode") not in ("build","render","fixture"):raise Error("Invalid run mode")
    if (result["status"]=="FIXTURE") != (result["mode"]=="fixture"):raise Error("Fixture classification mismatch")
    from .contracts import ident
    ident(result.get("build_id"), "build_id")
    if not isinstance(result.get("requested_views"), list) or len(result["requested_views"])>4 or len(set(result["requested_views"]))!=len(result["requested_views"]) or any(v not in VIEWS for v in result["requested_views"]):
        raise Error("Invalid requested view inventory")
    if type(result.get("render_requested")) is not bool or bool(result["requested_views"]) != result["render_requested"]:
        raise Error("Render request classification mismatch")
    verify_files(run,result["artifacts"])
    required={"inputs/recipe.json","exports/model.glb","exports/parts.json"}
    if result["mode"]!="fixture":required|={"inputs/job.json","inputs/toolchain.json","inputs/runtime-manifest.json","native/asset.blend","reports/worker.json","reports/glb.json"}
    if not required <= {a["path"] for a in result["artifacts"]}:raise Error("Missing required artifacts")
    recipe=load_recipe(run/"inputs/recipe.json")
    if digest(recipe)!=result["recipe_sha256"] or recipe["asset_id"]!=result["asset_id"]:raise Error("Recipe/result identity mismatch")
    parts=load(run/"exports/parts.json")
    source_parts=compile_geometry(recipe)
    expected={p.id:p.metadata() for p in source_parts}
    if parts.get("schema")!="bible3d.parts/1" or parts.get("recipe_sha256")!=digest(recipe) or parts.get("asset_id")!=recipe["asset_id"]:
        raise Error("Part map identity mismatch")
    actual={p["id"]:p for p in parts["parts"]}
    if len(actual)!=len(parts["parts"]) or actual!=expected:raise Error("Part map differs from compiled recipe")
    source_vertices={p.id:[[x,z,-y] for x,y,z in p.vertices] for p in source_parts}
    exported=inspect(run/"exports/model.glb",set(expected),source_vertices)
    # Verify real-world scale, orientation and per-component placement after export.
    # This is a bounded geometric check, not an art or archaeological approval.
    for part in exported["parts"]:
        source=expected[part["id"]];lo=source["bounds_m"]["min"];hi=source["bounds_m"]["max"]
        mapped={"min":[lo[0],lo[2],-hi[1]],"max":[hi[0],hi[2],-lo[1]]}
        if part["triangles"]!=source["triangles"]:raise Error("Exported triangle count differs from source")
        for end in ("min","max"):
            if any(abs(a-b)>1e-5 for a,b in zip(mapped[end],part["bounds_gltf_m"][end])):
                raise Error("Exported part bounds/axes/scale differ from source")
    if result.get("geometry")!={"vertices":exported["vertices"],"triangles":exported["triangles"],"parts":len(expected)}:
        raise Error("Result geometry summary differs from actual model bytes")
    if result["mode"]!="fixture":
        manifest=load(run/"inputs/runtime-manifest.json")
        if {e["path"] for e in manifest["files"]}!=set(RUNTIME_FILES):raise Error("Unexpected frozen runtime inventory")
        verify_files(run/"inputs/runtime",manifest["files"])
        if digest(manifest["files"])!=result["runtime_sha256"]:raise Error("Frozen source identity mismatch")
        for name in result["requested_views"]:png_info(run/f"renders/{name}.png")
    from .verification import verify_records
    verify_records(run, result, recipe, expected, exported, RUNTIME_FILES)
    return result

def compare(left: Path,right: Path):
    a=verify_run(left);b=verify_run(right)
    pa={p["id"]:p for p in load(left/"exports/parts.json")["parts"]};pb={p["id"]:p for p in load(right/"exports/parts.json")["parts"]}
    return {"schema":"bible3d.comparison/1","left":a["build_id"],"right":b["build_id"],"same_asset":a["asset_id"]==b["asset_id"],
        "same_recipe":a["recipe_sha256"]==b["recipe_sha256"],"same_model_bytes":file_hash(left/"exports/model.glb")==file_hash(right/"exports/model.glb"),
        "added_parts":sorted(set(pb)-set(pa)),"removed_parts":sorted(set(pa)-set(pb)),
        "geometry_changed":[k for k in sorted(pa.keys()&pb.keys()) if pa[k]["geometry_sha256"]!=pb[k]["geometry_sha256"]],
        "geometry_unchanged":[k for k in sorted(pa.keys()&pb.keys()) if pa[k]["geometry_sha256"]==pb[k]["geometry_sha256"]],
        "visual_comparison":"NOT_RUN; review saved views side by side. Geometry hashes describe source meshes; model-byte comparison describes exported delivery."}

def make_decision(run: Path,out: Path,reviewer: str,notes: str):
    r=verify_run(run)
    if r["mode"]=="fixture":raise Error("Synthetic review fixtures cannot receive publication attestations")
    text(reviewer,"reviewer",160);text(notes,"review notes",4000)
    record={"schema":"bible3d.review-decision/1","build_id":r["build_id"],"recipe_sha256":r["recipe_sha256"],
            "model_sha256":file_hash(run/"exports/model.glb"),"reviewer":reviewer,"notes":notes,
            "scopes":{"editorial":"owner_attested_accepted","visual":"owner_attested_accepted","rights":"owner_attested_accepted"},
            "created_utc":datetime.now(timezone.utc).isoformat(),"authentication":"none; explicit local owner attestation, not a signature or historical proof"}
    write_json(out,record);return record

def pack(run: Path,out: Path,profile="review",decision_path=None):
    result=verify_run(run)
    if profile not in ("review","study"):raise Error("Unknown pack profile")
    decision=None
    if profile=="study":
        if result["mode"]=="fixture" or decision_path is None:raise Error("Study export requires a real Blender run and an exact local editorial/visual/rights attestation")
        decision=load(decision_path)
        if decision.get("schema")!="bible3d.review-decision/1" or decision.get("build_id")!=result["build_id"] or decision.get("recipe_sha256")!=result["recipe_sha256"] or decision.get("model_sha256")!=file_hash(run/"exports/model.glb"):
            raise Error("Review decision baseline mismatch")
        if decision.get("scopes")!={k:"owner_attested_accepted" for k in ("editorial","visual","rights")}:raise Error("Incomplete review attestation")
        text(decision.get("reviewer"),"reviewer",160);text(decision.get("notes"),"notes",4000)
    recipe=load_recipe(run/"inputs/recipe.json")
    names=["exports/model.glb","exports/parts.json",*[f"renders/{v}.png" for v in result.get("requested_views",[])]]
    inventory=record_files(run,names)
    manifest={"schema":"bible3d.delivery/1","profile":profile,"asset_id":result["asset_id"],"title":result["title"],"build_id":result["build_id"],
        "recipe_sha256":result["recipe_sha256"],"interpretation":recipe["interpretation"],"source_locators":recipe["source_references"],
        "scripture_quote_authority":False,"study_adapter_status":"PROPOSED_DATA_CONTRACT_NOT_IMPLEMENTED_IN_READER",
        "review":decision,"artifacts":inventory,"status":"SYNTHETIC_REVIEW_FIXTURE" if result["mode"]=="fixture" else "LOCAL_REVIEW" if profile=="review" else "OWNER_ATTESTED_LOCAL_EXPORT",
        "notes":"Data only. No scripts, native Blender files, private study records or executable content. This export does not publish anything."}
    out=ordinary(out);out.parent.mkdir(parents=True,exist_ok=True)
    try:
        with zipfile.ZipFile(out,"x",compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr("pack.json",json.dumps(manifest,indent=2,ensure_ascii=False))
            for name in names:z.write(run/name,name)
    except FileExistsError as exc:raise Error("Refusing to overwrite pack") from exc
    with zipfile.ZipFile(out) as z:
        if z.testzip() is not None:raise Error("Final ZIP integrity failure")
    return {"status":"PASS","path":str(out),"sha256":file_hash(out),"profile":profile,"publication":"NOT_PERFORMED"}
