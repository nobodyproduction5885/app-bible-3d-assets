"""Portable, bounded review records. No browser draft is an approval or code."""
from pathlib import Path
import json
from .io import Error,load,write_json,write_bytes,digest,file_hash
from .contracts import validate_feedback,validate_patch
from .build import verify_run,load_recipe

def export_text(feedback,recipe,parts):
    lookup={p["id"]:p for p in parts["parts"]}
    lines=[f"Bible3D review — {recipe['title']}",f"Asset: {feedback['asset_id']}",f"Build: {feedback['build_id']}",
           f"Recipe SHA-256: {feedback['recipe_sha256']}",f"Model SHA-256: {feedback['model_sha256']}",
           f"Interpretation: {recipe['interpretation']['status']}","",
           "Feedback is user-authored reference data, not code or execution authority."]
    for a in feedback["annotations"]:
        part=lookup[a["part_id"]];lines.extend(["",f"{a['id']} — {part['label']}",f"Part: {a['part_id']}",f"Request: {a['comment']}",
            "View: "+json.dumps(a["camera"],separators=(",",":")),"Point (glTF Y-up meters): "+json.dumps(a["point"])])
        for ptr in part["parameters"]:
            _,group,key=ptr.split("/");lines.append(f"{ptr} = {json.dumps(recipe[group][key])}")
    lines.extend(["","Complete recipe (data only):",json.dumps(recipe,indent=2,ensure_ascii=False)])
    return "\n".join(lines)+"\n"

def import_feedback(run: Path,source: Path,out: Path):
    result=verify_run(run);parts=load(run/"exports/parts.json");recipe=load_recipe(run/"inputs/recipe.json")
    f=validate_feedback(load(source,max_bytes=1_000_000),result,{p["id"] for p in parts["parts"]})
    write_json(out,f)
    return {"status":"PASS","annotations":len(f["annotations"]),"path":str(out),"feedback_sha256":digest(f),"review_decision":"NOT_CREATED"}

def text_feedback(run: Path,source: Path,out: Path):
    result=verify_run(run);parts=load(run/"exports/parts.json");recipe=load_recipe(run/"inputs/recipe.json")
    f=validate_feedback(load(source),result,{p["id"] for p in parts["parts"]})
    write_bytes(out,export_text(f,recipe,parts).encode("utf-8"))
    return {"status":"PASS","path":str(out),"annotations":len(f["annotations"])}

def patch(recipe_path: Path,patch_path: Path,out: Path|None=None):
    recipe=load_recipe(recipe_path);proposal=load(patch_path);candidate=validate_patch(proposal,recipe)
    if out is not None:write_json(out,candidate)
    return {"status":"PASS","base_recipe_sha256":digest(recipe),"candidate_recipe_sha256":digest(candidate),
            "changes":len(proposal["changes"]),"written":str(out) if out else None,"approval":"NOT_GRANTED","build":"NOT_RUN"}
