"""Pure, deterministic mesh construction, independent of Blender.

Positions are meters, right-handed Z-up. Front is -Y; left is -X.
These functions are the source of production meshes, not visual mocks.
"""
from __future__ import annotations
from dataclasses import dataclass
import math
from .contracts import validate_recipe
from .io import Error, digest

@dataclass
class Part:
    id: str
    label: str
    vertices: list[list[float]]
    faces: list[list[int]]
    pointers: list[str]
    smooth: bool = False
    material: str = "primary"

    def metadata(self) -> dict:
        return {"id": self.id, "label": self.label, "parameters": self.pointers,
                "geometry_sha256": digest({"vertices": self.vertices, "faces": self.faces}),
                "vertices": len(self.vertices), "triangles": sum(len(f)-2 for f in self.faces),
                "bounds_m": bounds(self.vertices), "coordinate_frame": "RH_Z_UP_FRONT_MINUS_Y",
                "material": self.material}

def rounded(v):
    return [round(float(x), 8) for x in v]

def bounds(vertices):
    return {"min": [min(v[i] for v in vertices) for i in range(3)],
            "max": [max(v[i] for v in vertices) for i in range(3)]}

def box(center, size):
    x,y,z = center; a,b,c = (d/2 for d in size)
    vertices = [[x+sx*a,y+sy*b,z+sz*c] for sx,sy,sz in
                [(-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),(-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1)]]
    return [rounded(v) for v in vertices], [[0,3,2,1],[4,5,6,7],[0,1,5,4],[1,2,6,5],[2,3,7,6],[3,0,4,7]]

def combine(meshes):
    vertices, faces = [], []
    for vs, fs in meshes:
        offset = len(vertices); vertices.extend(vs)
        faces.extend([[i+offset for i in face] for face in fs])
    return vertices, faces

def lathe(profile, segments=48):
    """Revolve a closed radius/Z section; zero-radius points are single poles."""
    vertices, rings, faces = [], [], []
    for radius,z in profile:
        ring=[]
        for j in range(1 if radius == 0 else segments):
            angle=2*math.pi*j/segments
            ring.append(len(vertices)); vertices.append(rounded((radius*math.cos(angle),radius*math.sin(angle),z)))
        rings.append(ring)
    for a,b in zip(rings, rings[1:]):
        if len(a)==1 and len(b)==1: continue
        for j in range(segments):
            k=(j+1)%segments
            if len(a)==1: faces.append([a[0], b[k], b[j]])
            elif len(b)==1: faces.append([a[j],a[k],b[0]])
            else: faces.append([a[j],a[k],b[k],b[j]])
    return vertices, faces

def torus(center, radius, tube, axis="y", segments=32, sides=12):
    vertices,faces=[],[]
    for i in range(segments):
        a=2*math.pi*i/segments
        for j in range(sides):
            b=2*math.pi*j/sides
            p=[(radius+tube*math.cos(b))*math.cos(a), tube*math.sin(b), (radius+tube*math.cos(b))*math.sin(a)]
            if axis=="x": p=[p[1],p[0],p[2]]
            vertices.append(rounded([p[k]+center[k] for k in range(3)]))
    for i in range(segments):
        for j in range(sides):
            faces.append([i*sides+j,((i+1)%segments)*sides+j,((i+1)%segments)*sides+(j+1)%sides,i*sides+(j+1)%sides])
    return vertices,faces

def cylinder_y(center, radius, length, segments=32):
    vs,fs=lathe([(0,-length/2),(radius,-length/2),(radius,length/2),(0,length/2)],segments)
    return [rounded((x+center[0],z+center[1],-y+center[2])) for x,y,z in vs], fs

def horn(center, radius, height, curve, direction):
    vertices,faces=[],[]; n=24; levels=10
    for i in range(levels+1):
        t=i/levels; rad=radius*(1-.92*t)**.8
        for j in range(n):
            a=2*math.pi*j/n
            vertices.append(rounded((center[0]+radius*curve*t*t*direction[0]+rad*math.cos(a),
                                     center[1]+radius*curve*t*t*direction[1]+rad*math.sin(a),center[2]+height*t)))
    for i in range(levels):
        for j in range(n):
            k=(j+1)%n; faces.append([i*n+j,i*n+k,(i+1)*n+k,(i+1)*n+j])
    faces.append(list(reversed(range(n)))); faces.append([levels*n+j for j in range(n)])
    return vertices,faces

def part(pid,label,mesh,pointers,smooth=False,material="primary"):
    return Part(pid,label,mesh[0],mesh[1],["/parameters/"+x for x in pointers],smooth,material)

def vessel(r):
    p=r["parameters"]; h=p["height_m"]; rad=p["radius_m"]; wall=p["wall_m"]; neck=rad*p["neck_ratio"]
    outer=[(0,0),(rad*.48,0),(rad*.54,h*.06),(rad*.84,h*.15),(rad,h*.35),(rad*.97,h*.55),(rad*.8,h*.72),(neck,h*.84),(neck,h*.96),(neck+wall*.45,h),(neck-wall,h)]
    inner=[(max(wall,rr-wall),zz) for rr,zz in reversed(outer[2:9])]
    profile=outer+inner+[(0,wall*1.5)]
    parts=[part("vessel.body","Hollow vessel",lathe(profile,p["segments"]),["height_m","radius_m","neck_ratio","wall_m","segments"],True)]
    if p["handles"]:
        for sign,name in ((-1,"left"),(1,"right")):
            mesh=torus((sign*rad*.93,0,h*.63),h*.16,wall*.8,"y",32,12)
            parts.append(part("vessel.handle."+name,name.title()+" handle",mesh,["handles","height_m","radius_m","wall_m"],True))
    return parts

def altar(r):
    p=r["parameters"]; w=p["width_cubits"]*p["cubit_m"]; d=p["depth_cubits"]*p["cubit_m"]
    if r["generator"] == "altar.v1":
        # Frozen interpretation A: three cubits for the body, horn rise additional.
        h=p["body_height_cubits"]*p["cubit_m"]
        dims=["width_cubits","depth_cubits","body_height_cubits","cubit_m","wall_m"]
        horn_pointers=dims+["horn_radius_m","horn_height_m","horn_curve"]
    elif r["generator"] == "altar.v2":
        # Candidate B: three cubits includes horn tips; geometry only, NOT editorial approval.
        # All body/grating/ring/pole meshes now depend on horn_height_m as well.
        h=p["total_height_cubits"]*p["cubit_m"]-p["horn_height_m"]
        if h <= 0: raise Error("Horn rise consumes the entire proposed altar height")
        dims=["width_cubits","depth_cubits","total_height_cubits","cubit_m","wall_m","horn_height_m"]
        horn_pointers=dims+["horn_radius_m","horn_curve"]
    else:
        raise Error("Unregistered altar generator")
    t=p["wall_m"]; parts=[]
    walls=[("front",(0,-d/2+t/2,h/2),(w,t,h)),("back",(0,d/2-t/2,h/2),(w,t,h)),
           ("left",(-w/2+t/2,0,h/2),(t,d-2*t,h)),("right",(w/2-t/2,0,h/2),(t,d-2*t,h))]
    for name,c,s in walls: parts.append(part("altar.body."+name,name.title()+" wall",box(c,s),dims))
    for sx,sy,name in [(-1,-1,"front_left"),(1,-1,"front_right"),(-1,1,"back_left"),(1,1,"back_right")]:
        c=(sx*(w/2-t*.75),sy*(d/2-t*.75),h)
        parts.append(part("altar.horn."+name,name.replace("_"," ").title()+" horn",horn(c,p["horn_radius_m"],p["horn_height_m"],p["horn_curve"],(sx,sy)),horn_pointers,True))
    bars=[]; iw=w-2*t; idepth=d-2*t; spacing=p["grate_spacing_m"]; z=h*p["grate_fraction"]
    nx=max(2,round(iw/spacing)); ny=max(2,round(idepth/spacing)); bt=.016
    for i in range(nx+1): bars.append(box((-iw/2+iw*i/nx,0,z),(bt,idepth,bt)))
    for i in range(ny+1): bars.append(box((0,-idepth/2+idepth*i/ny,z+bt),(iw,bt,bt)))
    parts.append(part("altar.grating","Grating (placement hypothesis)",combine(bars),dims+["grate_fraction","grate_spacing_m"]))
    rr=p["ring_radius_m"]; ring_tube=.012
    for sx,name in ((-1,"left"),(1,"right")):
        x=sx*(w/2+rr*.7)
        for sy,end in ((-1,"front"),(1,"back")):
            parts.append(part(f"altar.ring.{name}_{end}",f"{name.title()} {end} carrying ring",torus((x,sy*d*.30,z),rr,ring_tube,"y"),dims+["ring_radius_m","grate_fraction"],True))
        parts.append(part("altar.carrying_pole."+name,name.title()+" carrying pole",cylinder_y((x,0,z),p["pole_radius_m"],d+2*p["pole_extension_m"]),dims+["pole_radius_m","pole_extension_m","ring_radius_m","grate_fraction"],True,"pole"))
    return parts

def compile_geometry(recipe):
    r=validate_recipe(recipe)
    if r["generator"] == "vessel.v1":
        parts=vessel(r)
    elif r["generator"] in ("altar.v1", "altar.v2"):
        parts=altar(r)
    else:
        raise Error("Unregistered mesh generator")
    validate_geometry(parts)
    return parts

def validate_geometry(parts):
    seen=set(); count=0
    for p in parts:
        if p.id in seen: raise Error("Duplicate semantic part ID")
        seen.add(p.id); count+=len(p.vertices)
        if not p.vertices or not p.faces: raise Error("Empty component")
        for v in p.vertices:
            if len(v)!=3 or not all(math.isfinite(n) and abs(n)<100 for n in v): raise Error("Invalid vertex")
        for f in p.faces:
            if len(f)<3 or len(set(f)) != len(f) or any(type(i) is not int or i<0 or i>=len(p.vertices) for i in f): raise Error("Invalid face")
            # Area of the fan must be nonzero. Quads/ngons need not be triangles yet.
            a=p.vertices[f[0]]; area=0.0
            for i in range(1,len(f)-1):
                b=p.vertices[f[i]]; c=p.vertices[f[i+1]]
                u=[b[k]-a[k] for k in range(3)]; v=[c[k]-a[k] for k in range(3)]
                cross=[u[1]*v[2]-u[2]*v[1],u[2]*v[0]-u[0]*v[2],u[0]*v[1]-u[1]*v[0]]
                area+=sum(n*n for n in cross)
            if area < 1e-20: raise Error("Degenerate face")
    if count>200_000 or len(parts)>128: raise Error("Geometry resource budget exceeded")
