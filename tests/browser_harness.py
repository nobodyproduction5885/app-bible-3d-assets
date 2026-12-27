"""Isolated source-injected UI check. NOT live HTTP/Edge/clipboard acceptance."""
from pathlib import Path
import base64,json,re,sys,argparse,shutil
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from bible3d.server import ReviewServer
from playwright.sync_api import sync_playwright
ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--out',required=True,type=Path);ap.add_argument('--browser',default=shutil.which('chromium'));args=ap.parse_args()
if not args.browser:raise SystemExit('Supply --browser with an installed Chromium executable. No download attempted.')
root=ROOT;out=args.out.absolute();out.mkdir(parents=True,exist_ok=False)
server=ReviewServer(root/'examples/review-fixture',0);payload=server.payload;server.server_close()
model=(root/'examples/review-fixture/exports/model.glb').read_bytes()
html=(root/'ui/dist/index.html').read_text();html=re.sub(r'<script[^>]+src=[^>]+></script>','',html)
html=re.sub(r'<link[^>]+stylesheet[^>]+>','',html)
source='\n'.join(re.sub(r'^import .*?;\s*','', (root/'ui/dist'/f).read_text(),flags=re.M) for f in ['math.js','glb.js','viewer.js','main.js'])
source=re.sub(r'^export (?=(?:class|function|const|let|var)\b)','',source,flags=re.M)
setup='''
window.__clipboard=[];window.__downloads=[];window.__storage=new Map();
Object.defineProperty(window,'localStorage',{value:{getItem:k=>window.__storage.get(k)||null,setItem:(k,v)=>window.__storage.set(k,v),removeItem:k=>window.__storage.delete(k)},configurable:true});
Object.defineProperty(navigator,'clipboard',{value:{writeText:async text=>window.__clipboard.push({type:'text',text}),write:async items=>{const b=await items[0].getType('image/png');window.__clipboard.push({type:'image',size:b.size});}},configurable:true});
window.ClipboardItem=class{constructor(v){this.v=v;}async getType(k){return this.v[k];}};
HTMLAnchorElement.prototype.click=function(){window.__downloads.push({name:this.download,url:this.href});};
window.__payload=PAYLOAD;
const _bytes=Uint8Array.from(atob('MODEL'),c=>c.charCodeAt(0));
window.fetch=async url=>String(url)==='api/review'?new Response(JSON.stringify(window.__payload),{status:200}):new Response(_bytes,{status:200});
if(!crypto.subtle)Object.defineProperty(crypto,'subtle',{value:{digest:async()=>Uint8Array.from('HASH'.match(/../g),x=>parseInt(x,16)).buffer}});
'''.replace('PAYLOAD',json.dumps(payload)).replace('MODEL',base64.b64encode(model).decode()).replace('HASH',payload['result']['artifacts'][0]['sha256'] if payload['result']['artifacts'][0]['path']=='exports/model.glb' else next(r['sha256'] for r in payload['result']['artifacts'] if r['path']=='exports/model.glb'))
checks=[]
def check(name,truth):
 if not truth:raise AssertionError(name)
 checks.append(name)
with sync_playwright() as p:
 browser=p.chromium.launch(executable_path=args.browser,headless=True,args=['--no-sandbox'])
 page=browser.new_page(viewport={'width':1440,'height':1000},device_scale_factor=1);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
 page.set_content(html);page.add_style_tag(content=(root/'ui/dist/style.css').read_text());page.add_script_tag(content=setup);page.add_script_tag(content='(()=>{'+source+'})();')
 page.wait_for_function("document.querySelector('#loading').hidden",timeout=20000)
 renderer_status=page.locator('#status').inner_text();print('status',renderer_status);print('errors',errors);print('VIEWER ERROR',page.locator('#viewer-error').inner_text())
 check('Actual static-model renderer initialized',not page.locator('#viewer-error').is_visible())
 check('Three stable part selections',page.locator('[data-part]').count()==3)
 page.locator('[data-part]').first.click();page.locator('#comment').fill('Round the lip slightly, but keep the vessel height unchanged.')
 first=page.locator('#selected-id').inner_text();page.locator('[data-part]').nth(1).click();check('Draft remains latched to original part',page.locator('#draft-target').inner_text().endswith(payload['parts']['parts'][0]['label']))
 page.locator('#add-annotation').click();check('Annotation added',page.locator('#annotation-count').inner_text()=='1')
 page.locator('#copy-feedback').click();page.wait_for_timeout(100)
 text=page.evaluate('window.__clipboard.at(-1).text');check('Copied stable part and complete recipe',first in text and 'Complete recipe' in text and payload['result']['recipe_sha256'] in text)
 page.locator('#copy-image').click();page.wait_for_timeout(300);check('Actual viewport PNG Blob generated into mocked clipboard',page.evaluate("window.__clipboard.some(x=>x.type==='image'&&x.size>1000)"))
 page.locator('#download-feedback').click();check('JSON export dispatch',page.evaluate("window.__downloads.some(x=>x.name.endsWith('.json'))"))
 page.locator('#wireframe').click();check('Wireframe toggles',page.locator('#wireframe').get_attribute('aria-pressed')=='true');page.locator('#wireframe').click()
 page.locator('#isolate').click();check('Isolation toggles',page.locator('#isolate').get_attribute('aria-pressed')=='true');page.locator('#isolate').click()
 page.locator('[data-view="front"]').click();page.locator('#fit').click()
 page.locator('#viewport').click(position={'x':300,'y':240});check('Canvas pick does not error',not errors)
 page.locator('[data-part]').first.click();page.screenshot(path=str(out/'review-desktop.png'),full_page=True)
 page.locator('#part-search').fill('does-not-exist');check('Empty search state',page.locator('#part-list').inner_text()=='No matching components.');page.locator('#part-search').fill('')
 page.locator('#help').click();check('Accessible help opens',page.locator('#help-dialog').is_visible());page.locator('#close-help').click()
 page.locator('#comment').fill('Unsubmitted draft');page.locator('#copy-feedback').click();check('Export rejects unsubmitted draft','Add or discard' in page.locator('#status').inner_text());page.locator('#discard-draft').click()
 check('Local draft persistence attempted',page.evaluate('window.__storage.size')==1)
 page.set_viewport_size({'width':390,'height':844});page.wait_for_timeout(150);page.screenshot(path=str(out/'review-mobile.png'),full_page=True)
 check('Narrow layout no horizontal overflow',page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'))
 check('No uncaught browser JavaScript errors',not errors)
 result={'status':'PASS','scope':'Source-injected browser harness on about:blank','checks':checks,'count':len(checks),'browser':browser.version,'viewport':[1440,1000],'narrow_viewport':[390,844], 'mocks':['fetch','storage','clipboard','anchor downloads','crypto.subtle only when opaque origin lacks it'],'live_loopback_navigation':'NOT_TESTED_BY_THIS_INJECTED_HARNESS','actual_clipboard_download':'NOT_RUN','blender':'NOT_RUN','fixture_build':payload['result']['build_id'],'model_sha256':next(x['sha256'] for x in payload['result']['artifacts'] if x['path']=='exports/model.glb'),'renderer':renderer_status,'webgl_execution':'See initialization status; this harness does not require GPU'}
 (out/'browser-harness.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2));browser.close()
