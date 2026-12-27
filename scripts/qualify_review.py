"""Live reviewer acceptance in an isolated browser context. No injected app mocks."""
from pathlib import Path
import argparse
from contextlib import ExitStack
import json
import sys
import threading

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from bible3d.io import Error, fresh_dir, load, write_json, file_hash
from bible3d.fixture import create
from bible3d.server import ReviewServer
from bible3d.contracts import validate_feedback
from bible3d.build import verify_run


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--browser',help='Explicit Chromium executable; omit to use installed Microsoft Edge')
    parser.add_argument('--headed',action='store_true',help='Show an isolated test window; no manual actions required')
    args=parser.parse_args()
    try:
        from playwright.sync_api import sync_playwright, expect
    except ImportError:
        print(json.dumps({'status':'BLOCKED','reason':'Optional Python Playwright is not installed. No installation attempted.'}))
        return 2
    try:out=fresh_dir(args.out)
    except (Error,OSError) as exc:
        print(json.dumps({'status':'FAIL','reason':str(exc)}));return 2
    report={'schema':'bible3d.live-review/1','status':'FAIL','checks':[],
            'scope':'Isolated live loopback navigation; actual clipboard, downloads and localStorage; synthetic geometry only',
            'blender':'NOT_RUN','edge':'NOT_RUN' if args.browser else 'PENDING',
            'viewports':[[1440,1000],[860,900],[390,844]],'mocks':[]}
    server=None;thread=None;context=None;browser=None
    stage='startup'
    def check(name,condition):
        if not condition:raise Error(name)
        report['checks'].append({'check':name,'status':'PASS'})
    try:
        create(out/'fixture');run=verify_run(out/'fixture')
        server=ReviewServer(out/'fixture',0);thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        with sync_playwright() as pw, ExitStack() as cleanup:
            options={'executable_path':args.browser} if args.browser else {'channel':'msedge'}
            browser=pw.chromium.launch(headless=not args.headed,**options)
            cleanup.callback(browser.close)
            report['browser_version']=browser.version
            context=browser.new_context(viewport={'width':1440,'height':1000},accept_downloads=True)
            cleanup.callback(context.close)
            context.grant_permissions(['clipboard-read','clipboard-write'],origin=server.origin)
            page=context.new_page();errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
            stage='navigation'
            response=page.goto(server.url,wait_until='networkidle',timeout=30000)
            check('Live document and correct page',response is not None and response.status==200 and 'Bible3D' in page.title())
            page.locator('#loading').wait_for(state='hidden',timeout=20000)
            stage='interactions'
            check('Model rendered without error',not page.locator('#viewer-error').is_visible())
            report['renderer']=page.locator('#status').inner_text()
            check('Semantic part tree',page.locator('[data-part]').count()==3)
            page.locator('[data-part]').first.click();part=page.locator('#selected-id').inner_text()
            label=page.locator('#selected-name').inner_text()
            page.locator('#comment').fill('Synthetic acceptance: round the lip; preserve height.')
            page.locator('[data-part]').nth(1).click();page.locator('#add-annotation').click()
            check('Draft target preserved across selection',label in page.locator('#annotation-list').inner_text())
            page.locator('#copy-feedback').click()
            expect(page.locator('#status')).to_contain_text('copied',timeout=10000)
            text=page.evaluate('navigator.clipboard.readText()')
            check('Real clipboard text retains exact target',part in text and run['recipe_sha256'] in text and 'Complete recipe' in text)
            with page.expect_download() as event:page.locator('#download-feedback').click()
            download=event.value;download.save_as(out/'feedback.json')
            f=load(out/'feedback.json');validate_feedback(f,run,{p['id'] for p in load(out/'fixture/exports/parts.json')['parts']})
            check('Downloaded feedback validates against exact run',f['annotations'][0]['part_id']==part)
            page.locator('#copy-image').click()
            expect(page.locator('#status')).to_contain_text('PNG copied',timeout=10000)
            image_size=page.evaluate("async()=>{for(const item of await navigator.clipboard.read()){if(item.types.includes('image/png'))return(await item.getType('image/png')).size;}return 0;}")
            check('Real clipboard PNG is present',image_size>1000)
            with page.expect_download() as event:page.locator('#download-image').click()
            event.value.save_as(out/'annotated.png');check('Actual image file download',(out/'annotated.png').stat().st_size>1000)
            page.reload(wait_until='networkidle');page.locator('#loading').wait_for(state='hidden',timeout=20000)
            check('Real localStorage restores exact-build annotations',page.locator('#annotation-count').inner_text()=='1')
            bad=dict(f);bad['recipe_sha256']='0'*64
            page.locator('#feedback-file').set_input_files({'name':'stale.json','mimeType':'application/json','buffer':json.dumps(bad).encode()})
            expect(page.locator('#status')).to_contain_text('different build',timeout=10000)
            check('Stale feedback refused without deleting notes',page.locator('#annotation-count').inner_text()=='1')
            page.locator('[data-part]').first.click();page.locator('#wireframe').click()
            check('Wireframe toggles',page.locator('#wireframe').get_attribute('aria-pressed')=='true')
            page.locator('#wireframe').click();page.locator('#isolate').click()
            check('Isolation toggles',page.locator('#isolate').get_attribute('aria-pressed')=='true')
            page.locator('#isolate').click();page.screenshot(path=str(out/'review-desktop.png'),full_page=True)
            # At intermediate widths, feedback belongs immediately under the
            # viewer, not after the taller component/identity sidebar.
            page.set_viewport_size({'width':860,'height':900})
            mid_viewer=page.locator('.center-panel').bounding_box()
            mid_feedback=page.locator('.right-panel').bounding_box()
            check('Medium-width feedback immediately follows the viewer',
                  mid_viewer is not None and mid_feedback is not None and
                  abs(mid_feedback['x']-mid_viewer['x']) <= 2 and
                  abs(mid_feedback['y']-(mid_viewer['y']+mid_viewer['height'])) <= 2)
            check('Medium-width no horizontal overflow',
                  page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
            page.screenshot(path=str(out/'review-medium.png'),full_page=True)
            page.set_viewport_size({'width':390,'height':844});page.screenshot(path=str(out/'review-mobile.png'),full_page=True)
            check('Narrow layout does not overflow',page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'))
            check('No uncaught application errors',not errors)
            report['model_sha256']=file_hash(out/'fixture/exports/model.glb')
            report['status']='PASS'
            if not args.browser:report['edge']='PASS: isolated installed msedge channel'
    except Exception as exc:
        report['status']='BLOCKED' if stage in ('startup','navigation') else 'FAIL'
        message=str(exc)
        # Do not persist or print the loopback bearer URL in shared diagnostics.
        if server:message=message.replace(server.url,'<private review URL>')
        report['stage']=stage;report['error']=message[:4000]
        if not args.browser and report['edge']=='PENDING':
            report['edge']='ATTEMPTED_NOT_ACCEPTED' if report.get('browser_version') else 'NOT_RUN'
    finally:
        # Browser/context cleanup is normally handled by Playwright's owner.
        if server:
            if thread:
                server.shutdown();thread.join(timeout=5)
            server.server_close()
        report['count']=len(report['checks']);write_json(out/'review-qualification.json',report)
        print(json.dumps(report,indent=2))
    return 0 if report['status']=='PASS' else 1

if __name__=='__main__':raise SystemExit(main())
