"""Trusted Blender main-thread worker. Launch with --factory-startup --disable-autoexec.

Data selects one registered generator; no eval, exec, dynamic code, URLs or
arbitrary file imports are accepted. Blender supplies bpy/bmesh/mathutils.
"""
from __future__ import annotations
import argparse
import math
from pathlib import Path
import platform
import sys
import traceback

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from bible3d.io import Error,load,write_json,digest,file_hash,ordinary
from bible3d.contracts import PROFILES,VIEWS,validate_recipe
from bible3d.geometry import compile_geometry

def configure(scene,profile):
    scene.unit_settings.system="METRIC";scene.unit_settings.scale_length=1.0
    scene.render.engine="CYCLES";scene.cycles.device="CPU";scene.cycles.samples=profile["samples"]
    scene.cycles.use_denoising=False;scene.cycles.seed=0
    scene.render.resolution_x=profile["resolution"];scene.render.resolution_y=profile["resolution"]
    scene.render.resolution_percentage=100
    scene.render.image_settings.file_format="PNG";scene.render.image_settings.color_mode="RGBA"
    scene.render.image_settings.color_depth="8";scene.render.film_transparent=False
    scene.render.threads_mode="FIXED";scene.render.threads=4
    scene.view_settings.view_transform="AgX";scene.view_settings.exposure=0;scene.view_settings.gamma=1

def create_geometry(bpy,bmesh,recipe):
    parts=compile_geometry(recipe);collection=bpy.data.collections.new("Bible3D.Asset")
    bpy.context.scene.collection.children.link(collection)
    materials={}
    for role in ("primary","pole"):
        mat=bpy.data.materials.new("Bible3D."+role);mat.use_nodes=True
        bsdf=mat.node_tree.nodes.get("Principled BSDF")
        source=recipe["material"];color=source["base_color"] if role=="primary" else [.20,.095,.035]
        bsdf.inputs["Base Color"].default_value=(*color,1)
        bsdf.inputs["Metallic"].default_value=source["metallic"] if role=="primary" else .30
        bsdf.inputs["Roughness"].default_value=source["roughness"] if role=="primary" else .50
        mat.diffuse_color=(*color,1);materials[role]=mat
    objects=[]
    for part in parts:
        mesh=bpy.data.meshes.new(part.id+".mesh");mesh.from_pydata(part.vertices,[],part.faces);mesh.update()
        bm=bmesh.new();bm.from_mesh(mesh);bmesh.ops.recalc_face_normals(bm,faces=list(bm.faces));bm.to_mesh(mesh);bm.free()
        mesh.update()
        for face in mesh.polygons:face.use_smooth=part.smooth
        # Procedural projection only. No texture baking or texel-density approval is claimed.
        uv=mesh.uv_layers.new(name="UVMap")
        for poly in mesh.polygons:
            axis=max(range(3),key=lambda i:abs(poly.normal[i]));axes=[i for i in range(3) if i!=axis]
            for li in poly.loop_indices:
                co=mesh.vertices[mesh.loops[li].vertex_index].co
                uv.data[li].uv=(co[axes[0]],co[axes[1]])
        ob=bpy.data.objects.new(part.id,mesh);collection.objects.link(ob);ob.data.materials.append(materials[part.material])
        ob["bible3d_part_id"]=part.id;ob["bible3d_label"]=part.label;ob["bible3d_geometry_sha256"]=part.metadata()["geometry_sha256"]
        ob["bible3d_asset_id"]=recipe["asset_id"];objects.append(ob)
    return parts,objects

def select_export_objects(view_layer, objects):
    """Select only the new source objects, not stale view-layer entries.

    Factory-startup objects have already been removed in the build path.
    Blender 5.2.2 can leave None entries when iterating view_layer.objects
    immediately after removing old objects. Never enumerate that collection
    to deselect the deleted objects; only explicitly select the new models.
    """
    if not objects or any(obj is None for obj in objects):
        raise Error("Cannot export an empty or incomplete asset object list")
    view_layer.update()
    for obj in objects:
        obj.select_set(True, view_layer=view_layer)
    view_layer.objects.active = objects[0]


def add_rig(bpy,scene,box):
    from mathutils import Vector
    old=bpy.data.collections.get("Bible3D.ReviewRig")
    if old:
        for ob in list(old.objects):bpy.data.objects.remove(ob,do_unlink=True)
        bpy.data.collections.remove(old)
    rig=bpy.data.collections.new("Bible3D.ReviewRig");scene.collection.children.link(rig)
    low=Vector(box["min"]);high=Vector(box["max"]);target=(low+high)/2;size=max(high-low)
    size=max(size,.1)
    world=bpy.data.worlds.new("Bible3D.NeutralWorld");world.use_nodes=True
    world.node_tree.nodes["Background"].inputs["Color"].default_value=(.22,.25,.29,1)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value=.7;scene.world=world
    for name,offset,power in [("key",(2,-3,4),900),("fill",(-3,-1,2),600),("rim",(1,3,3),850)]:
        light=bpy.data.lights.new(name,"AREA");light.energy=power*size*size;light.shape="DISK";light.size=size*2
        ob=bpy.data.objects.new("light."+name,light);rig.objects.link(ob);ob.location=target+Vector(offset)*size
        ob.rotation_euler=(target-ob.location).to_track_quat("-Z","Y").to_euler()
    shots={}
    directions={"perspective":(1.8,-2.5,1.7),"front":(0,-3,0),"side":(3,0,0),"top":(0,-.0001,3)}
    for name,direction in directions.items():
        camera=bpy.data.cameras.new("camera."+name);camera.type="ORTHO";camera.ortho_scale=size*1.5
        camera.clip_start=.001;camera.clip_end=size*100
        ob=bpy.data.objects.new("camera."+name,camera);rig.objects.link(ob);ob.location=target+Vector(direction)*size
        ob.rotation_euler=(target-ob.location).to_track_quat("-Z","Y").to_euler();shots[name]=ob
    return shots

def main():
    import bpy,bmesh
    args=sys.argv[sys.argv.index("--")+1:]
    ap=argparse.ArgumentParser();ap.add_argument("--job",required=True);ns=ap.parse_args(args)
    job_path=ordinary(Path(ns.job));job=load(job_path)
    required={"schema","mode","build_id","recipe_sha256","runtime_sha256","blender_version","profile","views","render","output_root","base_native"}
    if not isinstance(job,dict) or set(job)!=required or job["schema"]!="bible3d.job/1":raise Error("Unsupported worker job")
    out=ordinary(Path(job["output_root"]))
    if job_path!=out/"inputs/job.json" or ROOT!=out/"inputs/runtime":raise Error("Worker must run from its own frozen run inputs")
    if job["profile"] not in PROFILES or type(job["render"])is not bool:raise Error("Invalid render profile")
    if not isinstance(job["views"],list) or not job["views"] or len(job["views"])>4 or len(set(job["views"]))!=len(job["views"]) or any(v not in VIEWS for v in job["views"]):raise Error("Invalid shot selection")
    if job["mode"] not in ("build","render"):raise Error("Unsupported worker operation")
    actual_version=".".join(map(str,bpy.app.version))
    if actual_version!=job["blender_version"]:raise Error("Blender runtime differs from probed executable")
    # Recheck every frozen Python byte before invoking the registered generator.
    manifest=load(out/"inputs/runtime-manifest.json")
    from bible3d.io import verify_files
    verify_files(ROOT,manifest["files"])
    if digest(manifest["files"])!=job["runtime_sha256"]:raise Error("Runtime manifest identity mismatch")
    recipe=validate_recipe(load(out/"inputs/recipe.json"))
    if digest(recipe)!=job["recipe_sha256"]:raise Error("Recipe identity mismatch")
    for directory in ("native","exports","renders","reports"):(out/directory).mkdir(exist_ok=True)
    parts=compile_geometry(recipe)
    all_vertices=[v for p in parts for v in p.vertices]
    from bible3d.geometry import bounds
    box=bounds(all_vertices)
    if job["mode"]=="build":
        if job["base_native"] is not None:raise Error("Unexpected native input")
        for ob in list(bpy.data.objects):bpy.data.objects.remove(ob,do_unlink=True)
        parts,objects=create_geometry(bpy,bmesh,recipe)
        select_export_objects(bpy.context.view_layer, objects)
        export=bpy.ops.export_scene.gltf(filepath=str(out/"exports/model.glb"),export_format="GLB",use_selection=True,
            export_extras=True,export_yup=True,export_apply=True,export_animations=False,export_cameras=False,export_lights=False,
            export_materials="EXPORT",export_normals=True,export_texcoords=True,export_tangents=False,check_existing=False)
        if "FINISHED" not in export:raise Error("Blender export did not finish")
        write_json(out/"exports/parts.json",{"schema":"bible3d.parts/1","asset_id":recipe["asset_id"],"recipe_sha256":job["recipe_sha256"],"parts":[p.metadata() for p in parts]})
    else:
        base=job["base_native"]
        if not isinstance(base,dict) or set(base)!={"path","sha256"} or base["path"]!="inputs/base.blend":raise Error("Invalid native source")
        native=out/base["path"]
        if file_hash(native)!=base["sha256"]:raise Error("Native source identity mismatch")
        bpy.ops.wm.open_mainfile(filepath=str(native),use_scripts=False)
        ids={ob.get("bible3d_part_id") for ob in bpy.data.objects if ob.get("bible3d_part_id")}
        if ids!={p.id for p in parts}:raise Error("Native source part IDs mismatch")
    scene=bpy.context.scene;configure(scene,PROFILES[job["profile"]]);shots=add_rig(bpy,scene,box)
    scene.camera=shots["perspective"]
    bpy.ops.wm.save_as_mainfile(filepath=str(out/"native/asset.blend"),compress=False,check_existing=False)
    output_views=[]
    if job["render"]:
        for name in job["views"]:
            scene.camera=shots[name];scene.render.filepath=str(out/f"renders/{name}.png")
            status=bpy.ops.render.render(write_still=True)
            if "FINISHED" not in status:raise Error("Render did not finish")
            output_views.append({"name":name,"path":f"renders/{name}.png","camera_world_matrix":[list(row) for row in scene.camera.matrix_world],"ortho_scale":scene.camera.data.ortho_scale})
    write_json(out/"reports/worker.json",{"schema":"bible3d.worker-result/1","status":"PASS","build_id":job["build_id"],
        "recipe_sha256":job["recipe_sha256"],"runtime_sha256":job["runtime_sha256"],"blender_version":actual_version,
        "blender_build_hash":bpy.app.build_hash.decode("ascii",errors="replace"),"embedded_python":sys.version,
        "platform":platform.platform(),"render_engine":"CYCLES","device":"CPU","profile":PROFILES[job["profile"]],
        "render_status":"PASS" if job["render"] else "NOT_RUN","views":output_views,"part_count":len(parts),"source_bounds_m":box,
        "scope":"Worker execution only; historical, human visual, target-engine and Windows qualification remain separate."})

if __name__=="__main__":
    try:main()
    except Exception:
        traceback.print_exc()
        raise
