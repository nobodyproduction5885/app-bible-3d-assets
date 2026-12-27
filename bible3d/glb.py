"""Independent final-byte validator for the deliberately narrow static GLB profile.

Not a general glTF implementation: no textures, extensions, skins, sparse
accessors, animation, external resources or compression in v0.1 delivery.
"""
from __future__ import annotations
import json
import math
from pathlib import Path
import struct
from itertools import product
from .io import Error, _pairs, _constant, read_limited

IDENTITY=[1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1]

def mul(a,b):
    return [sum(a[k*4+r]*b[c*4+k] for k in range(4)) for c in range(4) for r in range(4)]

def transform(m,p):
    return [sum(m[k*4+r]*p[k] for k in range(3))+m[12+r] for r in range(3)]

def matrix(node):
    if "matrix" in node:
        if any(k in node for k in ("translation","rotation","scale")): raise Error("Conflicting node transforms")
        m=node["matrix"]
        if not isinstance(m,list) or len(m)!=16: raise Error("Invalid node matrix")
        if any(abs(m[i]-x)>1e-8 for i,x in zip((3,7,11,15),(0,0,0,1))): raise Error("Non-affine matrix")
    else:
        t=node.get("translation",[0,0,0]); q=node.get("rotation",[0,0,0,1]); s=node.get("scale",[1,1,1])
        if len(t)!=3 or len(q)!=4 or len(s)!=3: raise Error("Invalid node transform")
        x,y,z,w=q
        if abs(sum(a*a for a in q)-1)>.0001: raise Error("Non-unit quaternion")
        m=[(1-2*y*y-2*z*z)*s[0],(2*x*y+2*z*w)*s[0],(2*x*z-2*y*w)*s[0],0,
           (2*x*y-2*z*w)*s[1],(1-2*x*x-2*z*z)*s[1],(2*y*z+2*x*w)*s[1],0,
           (2*x*z+2*y*w)*s[2],(2*y*z-2*x*w)*s[2],(1-2*x*x-2*y*y)*s[2],0,*t,1]
    if any(type(n) not in (int,float) or not math.isfinite(n) or abs(n)>10000 for n in m): raise Error("Invalid transform number")
    return m

def read_glb(path: Path) -> tuple[dict,bytes]:
    if not path.is_file() or not 28 <= path.stat().st_size <= 64_000_000: raise Error("Missing or oversized GLB")
    raw=read_limited(path, 64_000_000)
    magic,version,size=struct.unpack_from("<4sII",raw)
    if magic!=b"glTF" or version!=2 or size!=len(raw): raise Error("Invalid GLB header / length")
    offset=12; chunks=[]
    while offset<len(raw):
        if offset+8>len(raw): raise Error("Truncated GLB chunk header")
        n,kind=struct.unpack_from("<II",raw,offset);offset+=8
        if n%4 or offset+n>len(raw): raise Error("Invalid GLB chunk bounds")
        chunks.append((kind,raw[offset:offset+n]));offset+=n
    if len(chunks)!=2 or chunks[0][0]!=0x4E4F534A or chunks[1][0]!=0x004E4942: raise Error("Expected one JSON and one BIN chunk")
    try: doc=json.loads(chunks[0][1].decode("utf-8"),object_pairs_hook=_pairs,parse_constant=_constant)
    except (ValueError,UnicodeError,RecursionError) as exc: raise Error("Invalid GLB JSON") from exc
    return doc,chunks[1][1]

def inspect(path: Path, expected_ids: set[str] | None = None, expected_vertices: dict | None = None) -> dict:
    try: return _inspect(path,expected_ids,expected_vertices)
    except (AttributeError,KeyError,IndexError,TypeError,struct.error,OverflowError,ZeroDivisionError) as exc:
        raise Error(f"Malformed GLB structure: {type(exc).__name__}") from exc

def _inspect(path,expected_ids,expected_vertices):
    doc,blob=read_glb(path)
    if doc.get("asset",{}).get("version")!="2.0": raise Error("Wrong glTF version")
    if any(doc.get(k) for k in ("extensionsUsed","extensionsRequired","extensions","images","textures","skins","animations")):
        raise Error("Unsupported GLB capability; no silent texture/animation fallback")
    buffers=doc.get("buffers",[])
    if len(buffers)!=1 or "uri" in buffers[0] or type(buffers[0].get("byteLength")) is not int or not 0<=len(blob)-buffers[0]["byteLength"]<=3:
        raise Error("Invalid or external GLB buffer")
    declared=buffers[0]["byteLength"]
    views=doc.get("bufferViews",[]); accessors=doc.get("accessors",[])
    if len(views)>1024 or len(accessors)>2048: raise Error("GLB structure budget exceeded")
    for v in views:
        start=v.get("byteOffset",0); length=v["byteLength"]
        if type(v.get("buffer")) is not int or v.get("buffer")!=0 or type(start)is not int or type(length)is not int or min(start,length)<0 or start+length>declared:
            raise Error("Escaping buffer view")
        if v.get("extensions"): raise Error("Unsupported buffer-view extension")
    def accessor(i,required_type=None):
        if type(i)is not int or not 0<=i<len(accessors): raise Error("Bad accessor index")
        a=accessors[i]
        if a.get("sparse") or a.get("normalized") or a.get("extensions"): raise Error("Unsupported accessor")
        kind=a["componentType"]; shape=a["type"]; count=a["count"]
        if kind not in (5121,5123,5125,5126) or shape not in ("SCALAR","VEC2","VEC3","VEC4"): raise Error("Unsupported accessor representation")
        if required_type and shape!=required_type: raise Error("Wrong accessor shape")
        if type(count)is not int or not 1<=count<=1_000_000: raise Error("Accessor count exceeds limits")
        width={"SCALAR":1,"VEC2":2,"VEC3":3,"VEC4":4}[shape]; fmt={5121:"B",5123:"H",5125:"I",5126:"f"}[kind]
        unit=struct.calcsize(fmt); packed=width*unit
        vi=a.get("bufferView")
        if type(vi) is not int or not 0<=vi<len(views): raise Error("Invalid buffer-view index")
        v=views[vi]
        start=a.get("byteOffset",0); stride=v.get("byteStride",packed)
        if type(start)is not int or type(stride)is not int or start<0 or start%unit or stride<packed or stride%unit or stride>252:
            raise Error("Invalid accessor offset/stride")
        if start+(count-1)*stride+packed>v["byteLength"]: raise Error("Accessor escapes view")
        off=v.get("byteOffset",0)+start
        data=[list(struct.unpack_from("<"+fmt*width,blob,off+j*stride)) for j in range(count)]
        if kind==5126 and any(not math.isfinite(n) for row in data for n in row): raise Error("Non-finite GLB values")
        return a,data
    materials=doc.get("materials",[])
    if len(materials)>128: raise Error("Too many materials")
    for mat in materials:
        if mat.get("extensions") or mat.get("alphaMode","OPAQUE")!="OPAQUE": raise Error("Unsupported material")
        pbr=mat.get("pbrMetallicRoughness",{})
        if any(k in pbr for k in ("baseColorTexture","metallicRoughnessTexture")) or any(k in mat for k in ("normalTexture","occlusionTexture","emissiveTexture")):
            raise Error("Texture transport is not in this v0.1 profile")
        col=pbr.get("baseColorFactor",[1,1,1,1])
        if len(col)!=4 or any(type(x) not in (int,float) or not math.isfinite(x) or not 0<=x<=1 for x in col): raise Error("Invalid color")
        for key in ("roughnessFactor","metallicFactor"):
            v=pbr.get(key,1)
            if type(v)not in (int,float) or not math.isfinite(v) or not 0<=v<=1: raise Error("Invalid PBR number")
    nodes=doc.get("nodes",[]); meshes=doc.get("meshes",[])
    if len(nodes)>512 or len(meshes)>128: raise Error("Too many GLB nodes/meshes")
    scene_index=doc.get("scene",0); scenes=doc.get("scenes",[])
    if type(scene_index)is not int or not 0<=scene_index<len(scenes): raise Error("Missing active scene")
    parts=[]; visited=set(); ids=set(); vertex_total=0; triangles=0
    def visit(index,parent,depth=0):
        nonlocal vertex_total,triangles
        if type(index)is not int or not 0<=index<len(nodes) or index in visited or depth>64: raise Error("Invalid, cyclic or multiply-parented node")
        visited.add(index); node=nodes[index]; world=mul(parent,matrix(node))
        if node.get("extensions") or "skin" in node or "camera" in node: raise Error("Unsupported node")
        if "mesh" in node:
            pid=node.get("extras",{}).get("bible3d_part_id")
            if not isinstance(pid,str) or len(pid)>96 or pid in ids: raise Error("Missing or duplicate semantic mesh identity")
            ids.add(pid); points=[]; part_tri=0
            mi=node["mesh"]
            if type(mi) is not int or not 0<=mi<len(meshes): raise Error("Invalid mesh index")
            mesh=meshes[mi]
            if mesh.get("extensions") or mesh.get("weights"): raise Error("Unsupported mesh")
            for prim in mesh["primitives"]:
                if prim.get("mode",4)!=4 or prim.get("targets") or prim.get("extensions"): raise Error("Unsupported primitive")
                attrs=prim["attributes"]
                if set(attrs)-{"POSITION","NORMAL","TEXCOORD_0"}: raise Error("Unsupported vertex attribute")
                a,positions=accessor(attrs["POSITION"],"VEC3")
                if a["componentType"]!=5126: raise Error("Positions must be FLOAT")
                normal,normals=accessor(attrs["NORMAL"],"VEC3")
                if normal["componentType"]!=5126 or len(normals)!=len(positions): raise Error("Normal mismatch")
                if any(not .9<=sum(v*v for v in n)<=1.1 for n in normals): raise Error("Non-unit normal")
                if "TEXCOORD_0" in attrs:
                    _,uvs=accessor(attrs["TEXCOORD_0"],"VEC2")
                    if len(uvs)!=len(positions): raise Error("UV count mismatch")
                ia,indices=accessor(prim["indices"],"SCALAR")
                if ia["componentType"]not in (5121,5123,5125) or len(indices)%3 or any(x[0]>=len(positions) for x in indices): raise Error("Invalid triangle indices")
                mi=prim.get("material")
                if type(mi)is not int or not 0<=mi<len(materials): raise Error("Invalid material binding")
                vertex_total+=len(positions); part_tri+=len(indices)//3
                if vertex_total>250_000: raise Error("Total GLB vertex budget exceeded")
                wp=[transform(world,p) for p in positions]
                if any(abs(v)>10000 for p in wp for v in p): raise Error("GLB spatial bounds exceeded")
                points.extend(wp)
            if expected_vertices is not None:
                _match_positions(points, expected_vertices.get(pid), pid)
            triangles+=part_tri
            if not points: raise Error("Empty mesh")
            parts.append({"id":pid,"node":index,"triangles":part_tri,
                          "bounds_gltf_m":{"min":[min(p[i] for p in points) for i in range(3)],"max":[max(p[i] for p in points) for i in range(3)]}})
        for child in node.get("children",[]): visit(child,world,depth+1)
    for root in scenes[scene_index].get("nodes",[]): visit(root,IDENTITY)
    if not parts or (expected_ids is not None and ids!=expected_ids): raise Error("Exported part identities do not match source")
    if any("mesh" in n and i not in visited for i,n in enumerate(nodes)): raise Error("Unreachable mesh node")
    return {"status":"PASS","profile":"bible3d.static-solid/1","parts":parts,"vertices":vertex_total,"triangles":triangles,
            "coordinate_frame":"glTF_RH_Y_UP_METERS","scope":"Final GLB structure, finite indexed geometry, normals, solid PBR and semantic IDs; not historical, visual, print or game acceptance."}


def _match_positions(actual, source, part_id):
    """Tolerant world-space point-set coverage; not topology or visual approval.

    Export may split vertices at UV/normal seams. Require both directions of
    coverage without comparing exporter-specific vertex numbering/duplication.
    """
    if not source:
        raise Error("Missing source positions for " + part_id)
    epsilon = 1e-5
    cells = {}
    def cell(point): return tuple(math.floor(v / epsilon) for v in point)
    for index, point in enumerate(source):
        cells.setdefault(cell(point), []).append((index, point))
    covered = set()
    offsets = tuple(product((-1, 0, 1), repeat=3))
    for point in actual:
        base = cell(point)
        matched = False
        for delta in offsets:
            key = tuple(base[i] + delta[i] for i in range(3))
            for index, candidate in cells.get(key, ()):
                if max(abs(point[i] - candidate[i]) for i in range(3)) <= epsilon:
                    matched = True
                    covered.add(index)
        if not matched:
            raise Error("Exported vertex differs from source geometry: " + part_id)
    if len(covered) != len(source):
        raise Error("Export omits source vertices: " + part_id)
