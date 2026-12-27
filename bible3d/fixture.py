"""Explicit synthetic review fixture. Never a substitute for Blender execution.

This narrow GLB writer is used only by `demo` and tests. Real `build` always
uses Blender's exporter and never silently falls back to this file.
"""
from __future__ import annotations
import json
import math
from pathlib import Path
import struct
import uuid
from .io import write_bytes,write_json,digest,record_files,fresh_dir
from .geometry import compile_geometry
from .contracts import validate_recipe
from .glb import inspect
from .build import ROOT

def glb_bytes(recipe):
    recipe=validate_recipe(recipe);parts=compile_geometry(recipe)
    binary=bytearray();views=[];accessors=[];meshes=[];nodes=[]
    def accessor(data,kind,shape,minimum=None,maximum=None):
        while len(binary)%4:binary.append(0)
        off=len(binary);fmt="f" if kind==5126 else "I"
        flat=[n for row in data for n in row] if isinstance(data[0],list) else data
        binary.extend(struct.pack("<"+fmt*len(flat),*flat));vi=len(views)
        views.append({"buffer":0,"byteOffset":off,"byteLength":len(binary)-off})
        a={"bufferView":vi,"componentType":kind,"count":len(data),"type":shape}
        if minimum is not None:a["min"]=minimum;a["max"]=maximum
        accessors.append(a);return len(accessors)-1
    for part in parts:
        # Expand face corners for clean flat normals in a deliberately synthetic preview.
        verts=[];norms=[];indices=[]
        for face in part.faces:
            for j in range(1,len(face)-1):
                tri=[part.vertices[i] for i in (face[0],face[j],face[j+1])]
                # Proper rotation from Blender Z-up to glTF Y-up.
                tri=[[x,z,-y] for x,y,z in tri]
                a,b,c=tri;u=[b[k]-a[k] for k in range(3)];v=[c[k]-a[k] for k in range(3)]
                n=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]]
                length=math.sqrt(sum(x*x for x in n));n=[x/length for x in n]
                for point in tri:indices.append(len(verts));verts.append(point);norms.append(n)
        p=accessor(verts,5126,"VEC3",[min(v[i] for v in verts) for i in range(3)],[max(v[i] for v in verts) for i in range(3)])
        n=accessor(norms,5126,"VEC3");ind=accessor(indices,5125,"SCALAR")
        meshes.append({"primitives":[{"attributes":{"POSITION":p,"NORMAL":n},"indices":ind,"material":0,"mode":4}]})
        nodes.append({"name":part.id,"mesh":len(meshes)-1,"extras":{"bible3d_part_id":part.id,"bible3d_label":part.label}})
    m=recipe["material"]
    doc={"asset":{"version":"2.0","generator":"Bible3D explicit synthetic fixture writer; NOT Blender"},
         "scene":0,"scenes":[{"nodes":list(range(len(nodes)))}],"nodes":nodes,"meshes":meshes,
         "materials":[{"pbrMetallicRoughness":{"baseColorFactor":[*m["base_color"],1],"metallicFactor":m["metallic"],"roughnessFactor":m["roughness"]},"doubleSided":True}],
         "buffers":[{"byteLength":len(binary)}],"bufferViews":views,"accessors":accessors}
    js=json.dumps(doc,separators=(",",":"),allow_nan=False).encode();js+=b" "*((-len(js))%4)
    binary+=b"\0"*((-len(binary))%4)
    return struct.pack("<4sII",b"glTF",2,28+len(js)+len(binary))+struct.pack("<II",len(js),0x4e4f534a)+js+struct.pack("<II",len(binary),0x004e4942)+binary

def create(out:Path):
    recipe=json.loads((ROOT/"recipes/synthetic-vessel.json").read_text());parts=compile_geometry(recipe)
    out=fresh_dir(out)
    write_json(out/"inputs/recipe.json",recipe)
    write_bytes(out/"exports/model.glb",glb_bytes(recipe))
    write_json(out/"exports/parts.json",{"schema":"bible3d.parts/1","asset_id":recipe["asset_id"],"recipe_sha256":digest(recipe),"parts":[p.metadata() for p in parts]})
    report=inspect(out/"exports/model.glb",{p.id for p in parts})
    write_json(out/"reports/glb.json",report)
    result={"schema":"bible3d.result/1","version":"0.1.0","build_id":"fixture-"+uuid.uuid4().hex,"asset_id":recipe["asset_id"],"title":recipe["title"],
        "status":"FIXTURE","mode":"fixture","recipe_sha256":digest(recipe),"runtime_sha256":None,
        "profile":"synthetic-review-only","requested_views":[],"render_requested":False,"render_status":"NOT_RUN",
        "editorial_status":"synthetic","visual_status":"NOT_REVIEWED","rights_status":"NOT_REVIEWED",
        "geometry":{"vertices":report["vertices"],"triangles":report["triangles"],"parts":len(parts)},
        "toolchain":{"blender":None,"qualification":"NOT_RUN"},
        "limitations":["Explicit synthetic GLB for browser/contract testing.","Not produced or rendered by Blender.","Not a historical object or publication-approved asset."],
        "artifacts":record_files(out,["inputs/recipe.json","exports/model.glb","exports/parts.json","reports/glb.json"])}
    write_json(out/"result.json",result)
    return {"status":"FIXTURE","run":str(out),"blender":"NOT_RUN","build_id":result["build_id"]}
