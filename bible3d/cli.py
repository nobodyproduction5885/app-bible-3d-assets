"""Public, dependency-free CLI. Structured stdout; errors never masquerade as PASS."""
from __future__ import annotations
import argparse
from datetime import datetime,timezone
import json
from pathlib import Path
import sys
import uuid
import zipfile
from . import __version__
from .io import Error,load,write_json,write_bytes,digest,file_hash,fresh_dir,ordinary,verify_files
from .contracts import PROFILES,VIEWS,GENERATORS,validate_recipe
from . import build as engine
from .process import probe,Cancelled
from . import feedback as fb

ROOT=Path(__file__).resolve().parents[1]

def recipe_path(value):
    p=Path(value)
    if not p.exists() and value in ("synthetic-vessel","bronze-altar"):p=ROOT/"recipes"/(value+".json")
    return ordinary(p)

def output(value,stem="run"):
    return ordinary(Path(value)) if value else Path.home()/"Documents/Bible3D/runs"/(stem+"-"+datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")+"-"+uuid.uuid4().hex[:8])

def production_args(p,recipe=True):
    if recipe:p.add_argument("--recipe",required=True,help="JSON path or synthetic-vessel / bronze-altar")
    p.add_argument("--profile",choices=PROFILES,default="draft")
    p.add_argument("--views",nargs="+",choices=VIEWS,default=list(VIEWS))
    p.add_argument("--no-render",action="store_true",help="Export native + GLB without PNG renders; NOT_RUN remains explicit")

def tool_args(p):
    p.add_argument("--blender",help="Full Blender executable path; else BIBLE3D_BLENDER / unique installation")
    p.add_argument("--lock",type=Path,help="Previously captured exact toolchain lock")
    p.add_argument("--timeout",type=int,default=900,help="Per-run Blender timeout in seconds (15–7200)")
    p.add_argument("--out",help="NEW output directory; omitted uses Documents/Bible3D/runs")

def source_tests():
    """Select public tests before importing modules that read source records."""
    import unittest

    directory = ROOT / "tests"
    brief = ROOT / "research/bronze-altar/hypothesis-a.json"
    if brief.exists():
        return unittest.defaultTestLoader.discover(str(directory), pattern="test_*.py")
    optional = {"test_altar_c_diagnostics.py", "test_altar_height_comparison.py",
                "test_evidence_and_study_preview.py"}
    suite = unittest.TestSuite()
    for path in sorted(directory.glob("test_*.py")):
        if path.name in optional:
            def requires_source():
                raise unittest.SkipTest("Exact research brief outside the evaluation edition")
            requires_source.__name__ = path.stem
            suite.addTest(unittest.FunctionTestCase(requires_source, description=path.name))
        else:
            suite.addTests(unittest.defaultTestLoader.discover(str(directory), pattern=path.name))
    return suite


def parser():
    p=argparse.ArgumentParser(prog="python -m bible3d",description="Bible3D — reproducible script-only assets. No manual Blender editing, downloads or cloud account required.")
    p.add_argument("--version",action="version",version=__version__)
    s=p.add_subparsers(dest="command",required=True)
    d=s.add_parser("doctor",help="Read-only tool probe; optional explicit lock output")
    d.add_argument("--blender");d.add_argument("--write-lock",type=Path)
    pl=s.add_parser("plan",help="Validate and inspect a recipe without starting Blender or writing files");production_args(pl)
    b=s.add_parser("build",help="Build with Blender, export, render and independently validate");production_args(b);tool_args(b)
    r=s.add_parser("render",help="New render run from exact preserved native geometry");r.add_argument("--run",required=True,type=Path);production_args(r,False);tool_args(r)
    re=s.add_parser("reproduce",help="Rebuild frozen source with the same Blender executable bytes");re.add_argument("--run",required=True,type=Path);tool_args(re)
    v=s.add_parser("validate",help="Verify a completed run, a recipe, or a narrow static-solid GLB")
    g=v.add_mutually_exclusive_group(required=True);g.add_argument("--run",type=Path);g.add_argument("--recipe");g.add_argument("--glb",type=Path)
    rv=s.add_parser("review",help="Serve one exact result over a read-only loopback session")
    rv.add_argument("--run",required=True,type=Path);rv.add_argument("--port",type=int,default=4318);rv.add_argument("--open",action="store_true",help="Open Microsoft Edge when available; otherwise print URL")
    de=s.add_parser("demo",help="Create an explicit synthetic reviewer fixture WITHOUT Blender; never a production fallback")
    de.add_argument("--out");de.add_argument("--review",action="store_true");de.add_argument("--open",action="store_true");de.add_argument("--port",type=int,default=4318)
    co=s.add_parser("compare",help="Compare exact builds and semantic geometry identities")
    co.add_argument("--left",type=Path,required=True);co.add_argument("--right",type=Path,required=True);co.add_argument("--out",type=Path)
    c=s.add_parser("catalog",help="Read the retained lifetime planning backlog")
    c.add_argument("action",choices=("list","validate","detail","runs","studio-share","browse","coverage"))
    c.add_argument("--query",default="",help="Planning title/ID/category/kind/locator search")
    c.add_argument("--limit",type=int,default=30)
    c.add_argument("--phase",help="Planning stage, e.g. M2")
    c.add_argument("--category",help="Catalog category code or exact full name")
    c.add_argument("--status",help="Planning backlog disposition")
    c.add_argument("--id",help="Exact planning ID for detail or an explicit candidate-bound run")
    c.add_argument("--run",action="append",type=Path,help="Absolute local run directory to inspect (max 16); repeat as needed")
    c.add_argument("--file",type=Path,help="Existing Blender Asset Studio share ZIP: strictly read-only")
    c.add_argument("--expected-sha256",help="Explicit exact previous SHA-256 of the Studio vessel ZIP")
    c.add_argument("--studio-share",type=Path,help="Optional existing Studio vessel ZIP for read-only browsing")
    c.add_argument("--study-preview",type=Path,help="Optional exact Study preview-only ZIP for read-only library status")
    c.add_argument("--expected-preview-sha256",help="Required previous SHA-256 of the Study preview ZIP")
    c.add_argument("--port",type=int,default=0,help="Library loopback port, 0 for ephemeral")
    c.add_argument("--open",action="store_true",help="Open the read-only library in Microsoft Edge")
    e=s.add_parser("evidence",help="Validate source-locator/interpretation structure; does NOT verify Scripture")
    e.add_argument("action",choices=("validate","brief","geometry","compare-height","network","layers"));e.add_argument("--recipe",required=True);e.add_argument("--file",type=Path,help="Exact A research brief for brief/geometry/compare-height/network/layers");e.add_argument("--run",type=Path,help="Optional saved real run, for geometry audit ONLY")
    study=s.add_parser("study",help="Create or verify a static, unreviewed Study preview; never a Reader import")
    study_actions=study.add_subparsers(dest="action",required=True)
    preview=study_actions.add_parser("preview",help="Bundle one real verified render as an UNREVIEWED static candidate")
    preview.add_argument("--run",type=Path,required=True);preview.add_argument("--brief",type=Path,required=True);preview.add_argument("--out",type=Path,required=True)
    preview_verify=study_actions.add_parser("verify",help="Verify a bounded PNG-only preview ZIP without trusting its metadata")
    preview_verify.add_argument("--file",type=Path,required=True)
    f=s.add_parser("feedback",help="Validate imported review JSON or export paste-ready text")
    f.add_argument("action",choices=("import","export"));f.add_argument("--run",required=True,type=Path);f.add_argument("--file",required=True,type=Path);f.add_argument("--out",required=True,type=Path)
    pa=s.add_parser("patch",help="Exact-baseline parameter changes; no scripts or automatic approval")
    ps=pa.add_subparsers(dest="action",required=True)
    for action in ("check","apply"):
        pp=ps.add_parser(action);pp.add_argument("--recipe",required=True);pp.add_argument("--file",type=Path,required=True)
        if action=="apply":pp.add_argument("--out",required=True,type=Path)
    pp=ps.add_parser("propose");pp.add_argument("--recipe",required=True);pp.add_argument("--set",dest="settings",action="append",required=True,help="parameter=value, e.g. horn_height_m=0.22; absolute values only")
    pp.add_argument("--reason",required=True);pp.add_argument("--out",required=True,type=Path)
    pk=s.add_parser("pack",help="Export data-only local review or owner-attested Study ZIP; never publish")
    pk.add_argument("--run",required=True,type=Path);pk.add_argument("--out",required=True,type=Path);pk.add_argument("--profile",choices=("review","study"),default="review");pk.add_argument("--decision",type=Path)
    dec=s.add_parser("attest",help="Explicitly record local owner editorial/visual/rights acceptance for an exact run")
    dec.add_argument("--run",required=True,type=Path);dec.add_argument("--reviewer",required=True);dec.add_argument("--notes",required=True);dec.add_argument("--out",required=True,type=Path)
    dec.add_argument("--accept-editorial-visual-rights",action="store_true",required=True)
    ba=s.add_parser("batch",help="Sequential bounded batch; all run folders retained, no daemon")
    ba.add_argument("--recipes",nargs="+",required=True);ba.add_argument("--profile",choices=PROFILES,default="draft");ba.add_argument("--blender");ba.add_argument("--out",required=True);ba.add_argument("--no-render",action="store_true")
    bu=s.add_parser("bundle",help="Create a portable product-source ZIP with offline reviewer and selected recipe")
    bu.add_argument("--recipe",required=True);bu.add_argument("--out",type=Path,required=True)
    sv=s.add_parser("verify-source",help="Verify current Git content, or exact delivery bytes outside Git")
    sv.add_argument("--delivery",action="store_true",help="Check the immutable original delivery manifest even inside Git")
    st=s.add_parser("self-test",help="Run dependency-free Python tests; Blender/platform tests remain separate")
    return p

def emit(data):print(json.dumps(data,indent=2,ensure_ascii=False,allow_nan=False),flush=True)

def dispatch(a):
    cmd=a.command
    if hasattr(a,"timeout") and not 15<=a.timeout<=7200:raise Error("Timeout must be 15–7200 seconds")
    if hasattr(a,"port") and not 0<=a.port<=65535:raise Error("Port must be 0–65535")
    if cmd=="doctor":
        tool=probe(a.blender);lock={"schema":"bible3d.toolchain/1","blender":tool,"runtime_sha256":digest(engine.runtime_manifest())}
        if a.write_lock:write_json(a.write_lock,lock)
        return {"status":"PASS","scope":"Executable discovery/version/identity only; not a build or platform acceptance",**lock}
    if cmd=="plan":return engine.plan(recipe_path(a.recipe),a.profile,a.views,not a.no_render)
    if cmd=="build":return engine.build(recipe_path(a.recipe),output(a.out),a.blender,a.profile,a.views,not a.no_render,a.timeout,a.lock)
    if cmd=="render":return engine.build(a.run/"inputs/recipe.json",output(a.out,"render"),a.blender,a.profile,a.views,not a.no_render,a.timeout,a.lock,base_run=a.run)
    if cmd=="reproduce":
        old=engine.verify_run(a.run)
        return engine.build(a.run/"inputs/recipe.json",output(a.out,"reproduce"),a.blender,old["profile"],old.get("requested_views") or list(VIEWS),old["render_requested"],a.timeout,a.lock,reproduce_from=a.run)
    if cmd=="validate":
        if a.run:
            r=engine.verify_run(a.run);return {"status":"PASS","scope":"Final bytes and source/semantic consistency","mode":r["mode"],"build_id":r["build_id"],"historical_acceptance":"NOT_ESTABLISHED"}
        if a.recipe:
            r=engine.load_recipe(recipe_path(a.recipe));return {"status":"PASS","recipe_sha256":digest(r),"interpretation":r["interpretation"]["status"]}
        from .glb import inspect
        return inspect(a.glb)
    if cmd=="review":
        from .server import serve
        return serve(a.run,a.port,a.open)
    if cmd=="demo":
        from .fixture import create
        d=create(output(a.out,"fixture"))
        if a.review:
            emit(d)
            from .server import serve
            return serve(Path(d["run"]),a.port,a.open)
        return d
    if cmd=="compare":
        result=engine.compare(a.left,a.right)
        if a.out:write_json(a.out,result)
        return result
    if cmd=="catalog":
        if a.action=="studio-share":
            if a.file is None or not a.expected_sha256:raise Error("Studio vessel inspection needs --file and --expected-sha256")
            from .studio_share import inspect_studio_vessel_share
            return inspect_studio_vessel_share(a.file,a.expected_sha256)
        if a.action=="browse":
            from .library_server import serve_library
            return serve_library(a.run or [],a.port,a.open,a.studio_share,a.expected_sha256,
                                 a.study_preview,a.expected_preview_sha256)
        from . import library
        if a.action=="coverage":
            from .catalog_coverage import summarize_planning_coverage
            catalog,_=library.catalog_snapshot()
            return summarize_planning_coverage(catalog,library.candidate_bindings(catalog))
        if a.action=="validate":return library.validate()
        if a.action=="list":return library.search(a.query,a.limit,a.phase,a.category,a.status)
        if a.action=="detail":
            if not a.id:raise Error("catalog detail requires --id")
            return library.detail(a.id)
        if a.action=="runs":return library.runs(a.run or [],catalog_id=a.id)
        raise Error("Unknown catalog action")
    if cmd=="evidence":
        if a.action=="layers":
            if a.run is not None:
                raise Error("Source-only layered construction audit refuses --run")
            if a.file is None:
                raise Error("Source-only layered construction audit requires exact A --file brief")
            from .altar_d_diagnostics import inspect_material_layers_d
            return inspect_material_layers_d(recipe_path(a.recipe), a.file)
        if a.action=="network":
            if a.run is not None:
                raise Error("Source-only network audit refuses --run; no saved native asset is inspected")
            if a.file is None:
                raise Error("Source-only network audit requires --file with exact original A brief")
            from .altar_c_diagnostics import inspect_network_hypothesis_c
            return inspect_network_hypothesis_c(recipe_path(a.recipe), a.file)
        if a.action=="compare-height":
            if a.run is not None:
                raise Error("Source-only height comparison refuses --run; no saved model is inspected")
            if a.file is None:
                raise Error("Source-only height comparison requires the original --file brief")
            from .height_comparison import inspect_height_comparison
            return inspect_height_comparison(recipe_path(a.recipe), a.file)
        if a.action=="geometry":
            if not a.file:raise Error("Geometry audit requires --file pointing to an exact source brief")
            from .altar_diagnostics import inspect_geometry
            return inspect_geometry(recipe_path(a.recipe),a.file,a.run)
        if a.action=="brief":
            if not a.file:raise Error("A source brief JSON file is required")
            from .evidence_brief import inspect_brief
            return inspect_brief(a.file,recipe_path(a.recipe))
        r=engine.load_recipe(recipe_path(a.recipe));return {"status":"PASS","scope":"Structure only","interpretation":r["interpretation"],"source_references":r["source_references"],"source_verification":"NOT_ESTABLISHED"}
    if cmd=="study":
        from .study_preview import create_preview,verify_preview
        return create_preview(a.run,a.brief,a.out) if a.action=="preview" else verify_preview(a.file)
    if cmd=="feedback":return (fb.import_feedback if a.action=="import" else fb.text_feedback)(a.run,a.file,a.out)
    if cmd=="patch":
        rp=recipe_path(a.recipe)
        if a.action in ("check","apply"):return fb.patch(rp,a.file,getattr(a,"out",None))
        recipe=engine.load_recipe(rp);changes=[]
        for setting in a.settings:
            key,sep,raw=setting.partition("=")
            if not sep:raise Error("--set must be parameter=JSON-value")
            group="parameters"
            if key.startswith("material."):group="material";key=key[9:]
            if key not in recipe[group]:raise Error("Unknown patch parameter")
            try:value=json.loads(raw)
            except json.JSONDecodeError as exc:raise Error("Patch value must be valid JSON") from exc
            changes.append({"path":f"/{group}/{key}","old":recipe[group][key],"value":value})
        proposal={"schema":"bible3d.patch/1","base_recipe_sha256":digest(recipe),"reason":a.reason,"changes":changes}
        from .contracts import validate_patch
        candidate=validate_patch(proposal,recipe);write_json(a.out,proposal)
        return {"status":"PASS","path":str(a.out),"base_recipe_sha256":digest(recipe),"candidate_recipe_sha256":digest(candidate),"recipe_changed":False}
    if cmd=="pack":return engine.pack(a.run,a.out,a.profile,a.decision)
    if cmd=="attest":return engine.make_decision(a.run,a.out,a.reviewer,a.notes)
    if cmd=="batch":
        if not 1<=len(a.recipes)<=32:raise Error("Batch supports 1–32 explicit recipes")
        recipes=[recipe_path(p) for p in a.recipes]
        for rp in recipes:engine.load_recipe(rp)
        probe(a.blender)  # Fail missing-tool preflight before creating a batch root.
        dest=fresh_dir(a.out);rows=[]
        for i,rp in enumerate(recipes):
            try:rows.append(engine.build(rp,dest/f"asset-{i+1:03d}",a.blender,a.profile,render=not a.no_render))
            except Cancelled:raise
            except (Error,OSError) as exc:rows.append({"status":"FAIL","recipe":rp.name,"error":str(exc)})
        summary={"schema":"bible3d.batch/1","status":"PASS" if all(r["status"]=="PASS" for r in rows) else "FAIL","runs":rows}
        write_json(dest/"batch.json",summary);return summary
    if cmd=="bundle":
        from .source import bundle
        return bundle(ROOT, engine.load_recipe(recipe_path(a.recipe)), a.out)
    if cmd=="verify-source":
        from .source import source_snapshot
        return source_snapshot(ROOT, delivery=a.delivery)[0]
    if cmd=="self-test":
        import unittest
        from contextlib import redirect_stdout
        tests=source_tests()
        runner=unittest.TextTestRunner(stream=sys.stderr,verbosity=2)
        # Keep this command's stdout exclusively for the final aggregate JSON.
        # Tests invoking CLI helpers may themselves print JSON; preserve that
        # diagnostic stream on stderr, including when an assertion fails.
        with redirect_stdout(sys.stderr):
            result=runner.run(tests)
        return {"status":"PASS" if result.wasSuccessful() and result.testsRun > len(result.skipped) else "FAIL","tests":result.testsRun,"failures":len(result.failures),"errors":len(result.errors),"skipped":len(result.skipped),"blender_execution":"NOT_PART_OF_THIS_SUITE"}
    raise Error("Unknown command")

def main(argv=None):
    try:
        args=parser().parse_args(argv);data=dispatch(args);emit(data)
        return 1 if data.get("status")=="FAIL" else 0
    except (KeyboardInterrupt,Cancelled) as exc:
        emit({"status":"CANCELLED","message":str(exc) or "Interrupted; existing output and evidence preserved"});return 130
    except (Error,OSError,ValueError,KeyError,TypeError) as exc:
        emit({"status":"FAIL","error":type(exc).__name__,"message":str(exc)});return 2

if __name__=="__main__":raise SystemExit(main())
