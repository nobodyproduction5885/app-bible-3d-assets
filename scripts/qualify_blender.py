"""Automated real-Blender vertical slice. No manual 3D editing, downloads or publication."""
from pathlib import Path
import argparse,json,subprocess,sys,time
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from bible3d.io import fresh_dir,write_json,Error,load
from bible3d import build
from bible3d.process import probe
from bible3d.contracts import validate_patch
from bible3d.io import digest
from bible3d.source import source_snapshot

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--blender',help='Explicit executable; otherwise use BIBLE3D_BLENDER, PATH, or one discoverable installation');p.add_argument('--out',required=True,type=Path)
    p.add_argument('--timeout',type=int,default=900);p.add_argument('--source-only',action='store_true',help='Run source checks only; never claim Blender acceptance');a=p.parse_args()
    if not 15<=a.timeout<=7200:raise SystemExit('--timeout must be 15–7200 seconds')
    # Probe before creating the qualification directory; no fake or fallback build.
    try:
        source_before=source_snapshot(ROOT)[0]
        tool=None if a.source_only else probe(a.blender)
        dest=fresh_dir(a.out)
    except (Error,OSError) as e:
        print(json.dumps({'status':'FAIL','classification':'SOURCE_ENVIRONMENT_OR_OUTPUT_PREFLIGHT','error':str(e),'builds_performed':0}));return 2
    checks=[];started=time.monotonic()
    report={'schema':'bible3d.qualification/1','status':'FAIL','checks':checks,'tool':tool,'source':source_before,
            'scope':'source-only' if a.source_only else 'real-Blender vertical slice',
            'browser_edge_clipboard':'NOT_RUN','windows_cancellation':'NOT_RUN',
            'editorial_visual_rights':'NOT_RUN; review output separately, not manual modeling'}
    try:
        with (dest/'python-tests.log').open('x',encoding='utf-8') as f:
            cp=subprocess.run([sys.executable,'-m','bible3d','self-test'],cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,check=False,timeout=300)
        if cp.returncode:raise Error('Python test suite failed; see retained log')
        checks.append({'check':'Python suite','status':'PASS'})
        if a.source_only:
            if source_snapshot(ROOT)[0] != source_before:raise Error('Source changed during qualification')
            checks.append({'check':'Source preserved','status':'PASS'})
            report['status']='PASS'
            report['blender']='NOT_RUN: explicitly source-only'
            return 0
        build.build(ROOT/'recipes/synthetic-vessel.json',dest/'vessel',a.blender,timeout=a.timeout)
        checks.append({'check':'Vessel native/GLB/four PNG views','status':'PASS'})
        build.build(ROOT/'recipes/bronze-altar.json',dest/'altar',a.blender,timeout=a.timeout)
        checks.append({'check':'Altar native/GLB/four PNG views','status':'PASS'})
        build.build(dest/'vessel/inputs/recipe.json',dest/'vessel-reproduced',a.blender,timeout=a.timeout,reproduce_from=dest/'vessel')
        comparison=build.compare(dest/'vessel',dest/'vessel-reproduced');write_json(dest/'reproduction-comparison.json',comparison)
        if comparison['geometry_changed'] or comparison['added_parts'] or comparison['removed_parts']:raise Error('Reproduction changed source geometry')
        checks.append({'check':'Frozen-source reproduction','status':'PASS','exact_glb_equal':comparison['same_model_bytes']})
        build.build(dest/'vessel/inputs/recipe.json',dest/'vessel-rerendered',a.blender,timeout=a.timeout,base_run=dest/'vessel')
        c=build.compare(dest/'vessel',dest/'vessel-rerendered');write_json(dest/'rerender-comparison.json',c)
        if not c['same_model_bytes']:raise Error('Render-only reuse changed GLB bytes')
        checks.append({'check':'Native reopen and render-only geometry preservation','status':'PASS'})
        recipe=load(ROOT/'recipes/synthetic-vessel.json');patch={'schema':'bible3d.patch/1','base_recipe_sha256':digest(recipe),'reason':'Qualification: controlled neck-width change','changes':[{'path':'/parameters/neck_ratio','old':recipe['parameters']['neck_ratio'],'value':.55}]}
        candidate=validate_patch(patch,recipe);write_json(dest/'candidate.json',candidate)
        build.build(dest/'candidate.json',dest/'vessel-candidate',a.blender,timeout=a.timeout)
        change=build.compare(dest/'vessel',dest/'vessel-candidate');write_json(dest/'candidate-comparison.json',change)
        if not change['geometry_changed']:raise Error('Candidate failed to produce a geometry delta')
        checks.append({'check':'Guarded candidate builds and compares','status':'PASS','changed_parts':change['geometry_changed']})
        build.pack(dest/'vessel',dest/'vessel-review.zip','review')
        checks.append({'check':'Reopened data-only review package','status':'PASS'})
        if source_snapshot(ROOT)[0] != source_before:raise Error('Source changed during qualification')
        checks.append({'check':'Source preserved','status':'PASS'})
        report['status']='PASS'
    except (Exception,KeyboardInterrupt) as e:
        report['error']=str(e) or 'Interrupted; output preserved'
    finally:
        report['elapsed_seconds']=round(time.monotonic()-started,3);write_json(dest/'qualification.json',report);print(json.dumps(report,indent=2))
    return 0 if report['status']=='PASS' else 1
if __name__=='__main__':raise SystemExit(main())
