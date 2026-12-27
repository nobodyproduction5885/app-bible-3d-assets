"""Focused real Edge acceptance of read-only Bible3D library and exact reviewer links.

This does not launch Blender, import a Studio model or change saved assets.
"""
from __future__ import annotations
import argparse
import json
import struct
from pathlib import Path
import sys
import threading
import traceback

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from bible3d.io import Error,fresh_dir,write_json
from bible3d.fixture import create
from bible3d.library_server import LibraryServer


CHECK_NAMES = (
    'Library page and strict CSP',
    'Planning count remains backlog',
    'Milestone phase counts remain planning-only',
    'Only explicit assets appear',
    'Fixture never promoted to native',
    'Missing fixture render has an explicit preview status',
    'Real saved build labeled validated',
    'Only one real version; no fabricated comparison',
    'Asset card and revision preview show decoded identical saved PNG',
    'Studio remains non-imported',
    'Study preview remains unapproved and non-promotable',
    'Catalog exact M2 Bronze Altar filter',
    'Only selected real whole altar links exact verified build',
    'Milestone card filters 701 M6 plans without typing',
    'Load next planning page retains 48 unique records',
    'One-click Bronze Altar shortcut resets prior pagination',
    'Click reveals original planning gate not approval',
    'Clear filters restores entire backlog without fabricated builds',
    'Exact saved-build card navigates to its planning record',
    'No desktop horizontal overflow',
    'No mobile horizontal overflow',
    'Existing reviewer opens exact fixture',
    'Existing reviewer opens exact real run',
    'Unsafe POST unavailable',
    'No uncaught browser errors',
)


class QualificationChecks:
    """Name a check before its actions so a failed wait cannot disappear."""

    def __init__(self, report, names=CHECK_NAMES):
        self.report = report
        self.rows = {name: {'check': name, 'status': 'NOT_RUN'} for name in names}
        report['checks'] = list(self.rows.values())
        self.active = None

    def begin(self, name):
        self.active = name

    def check(self, name, ok):
        if name != self.active:
            raise Error('Qualification check was not started: ' + name)
        if not ok:
            raise Error(name)
        self.rows[name]['status'] = 'PASS'
        self.active = None

    def fail(self, stage, exc, private_url=None):
        status = 'BLOCKED' if stage in ('setup', 'Edge navigation') else 'FAIL'
        clean = lambda text: text.replace(private_url, '<private library URL>') if private_url else text
        self.report.update(status=status, stage=stage, failed_check=self.active or stage,
                           error_type=type(exc).__name__, error=clean(str(exc)),
                           traceback=clean(''.join(traceback.format_exception(type(exc), exc, exc.__traceback__))))
        if self.active:
            self.rows[self.active]['status'] = status

    def summarize(self):
        for status in ('PASS', 'FAIL', 'BLOCKED', 'NOT_RUN'):
            self.report[status.lower() + '_count'] = sum(row['status'] == status for row in self.rows.values())
        self.report['count'] = len(self.rows) - self.report['not_run_count']


def observe_page(page, messages, private_url):
    """Observe library and reviewer pages without evaluating code under CSP."""
    clean = lambda text: str(text).replace(private_url, '<private library URL>')
    page.on('pageerror', lambda error: messages.append(
        {'type': 'pageerror', 'page': clean(page.url), 'text': clean(error)}))

    def console(message):
        if message.type in ('warning', 'error'):
            location = message.location
            messages.append({'type': message.type, 'page': clean(page.url), 'text': clean(message.text),
                             'location': {**location, 'url': clean(location.get('url', ''))}})

    page.on('console', console)


def screenshot_width(png: bytes) -> int:
    """Read the width of an actual full-page Playwright PNG screenshot.

    A screenshot's full-page width is the browser-reported scrollable width.
    This avoids JavaScript eval under the strict application CSP.
    """
    if not isinstance(png, bytes) or len(png) < 24 or not png.startswith(bytes((137, 80, 78, 71, 13, 10, 26, 10))) or png[12:16] != b'IHDR':
        raise Error('Playwright screenshot did not return a PNG')
    width = struct.unpack_from('>I', png, 16)[0]
    if not 1 <= width <= 16_384:
        raise Error('Unexpected full-page screenshot width')
    return width


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out',type=Path,required=True,help='New absolute Downloads folder')
    parser.add_argument('--run',type=Path,help='Optional previously validated real saved build')
    parser.add_argument('--studio-share',type=Path,help='Optional existing exact Studio vessel ZIP')
    parser.add_argument('--study-preview',type=Path,help='Optional exact existing preview-only Study ZIP')
    parser.add_argument('--expected-preview-sha256',help='Required exact Study preview ZIP SHA-256')
    parser.add_argument('--expected-sha256',help='Required with Studio ZIP')
    parser.add_argument('--browser',help='Explicit Chromium executable; omit for installed Edge')
    args=parser.parse_args()
    if not args.out.is_absolute():parser.error('--out must be absolute')
    if args.run is not None and not args.run.is_absolute():parser.error('--run must be absolute')
    if (args.studio_share is None)!=(args.expected_sha256 is None):parser.error('Studio ZIP needs exact SHA-256')
    if (args.study_preview is None)!=(args.expected_preview_sha256 is None):parser.error('Study preview ZIP needs exact SHA-256')
    if args.study_preview is not None and not args.study_preview.is_absolute():parser.error('Study preview must be an absolute path')
    try:
        from playwright.sync_api import sync_playwright,expect
    except ImportError:
        print(json.dumps({'status':'BLOCKED','reason':'Python Playwright not installed; no installation attempted'}))
        return 2
    try:out=fresh_dir(args.out)
    except (OSError,Error) as exc:
        print(json.dumps({'status':'BLOCKED','reason':str(exc)[:450]}));return 2
    report={'schema':'bible3d.live-library/1','status':'FAIL','checks':[],
            'scope':'Real Edge loopback library, synthetic fixture plus optional real validated build/Studio transport',
            'blender':'NOT_RUN','reader_import':'NOT_IMPLEMENTED','studio_import':'NOT_IMPLEMENTED',
            'edge':'NOT_RUN' if args.browser else 'PENDING',
            'viewports':[[1300,880],[390,844]],'synthetic_fixture':True,'real_run':'NOT_RUN' if args.run is None else 'PENDING',
            'studio_share':'NOT_RUN' if args.studio_share is None else 'PENDING',
            'study_preview':'NOT_RUN' if args.study_preview is None else 'PENDING'}
    server=None; thread=None; stage='setup'
    checks=QualificationChecks(report)
    begin=checks.begin;check=checks.check
    report['browser_messages']=[]
    try:
        fixture=create(out/'fixture')
        run_paths=[Path(fixture['run'])]
        if args.run:run_paths.append(args.run)
        studio=None
        if args.studio_share:
            from bible3d.studio_share import inspect_studio_vessel_share
            studio=inspect_studio_vessel_share(args.studio_share,args.expected_sha256)
        server=LibraryServer(run_paths,0,studio_report=studio,
                             study_preview_file=args.study_preview,
                             expected_study_preview_sha256=args.expected_preview_sha256)
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        stage='Edge navigation'
        with sync_playwright() as pw:
            options={'executable_path':args.browser} if args.browser else {'channel':'msedge'}
            browser=pw.chromium.launch(headless=True,**options)
            try:
                report['browser_version']=browser.version
                context=browser.new_context(viewport={'width':1300,'height':880},accept_downloads=False)
                try:
                    context.on('page',lambda page:observe_page(page,report['browser_messages'],server.url))
                    page=context.new_page()
                    stage='library UI'
                    begin('Library page and strict CSP')
                    response=page.goto(server.url,wait_until='networkidle',timeout=30000)
                    check('Library page and strict CSP',response is not None and response.status==200 and 'Bible3D' in page.title() and "default-src 'none'" in response.headers.get('content-security-policy',''))
                    begin('Planning count remains backlog')
                    expect(page.locator('#catalog-status')).to_contain_text('planning records matched',timeout=10000)
                    check('Planning count remains backlog',page.locator('#planning-count').inner_text()=='1,359')
                    begin('Milestone phase counts remain planning-only')
                    expect(page.locator('#milestone-status')).to_contain_text('1,359 planned records',timeout=10000)
                    check('Milestone phase counts remain planning-only',
                          page.locator('#milestone-list .milestone-card').count()==6 and
                          '17' in page.locator('#milestone-list .milestone-card').first.inner_text() and
                          '701' in page.locator('#milestone-list .milestone-card').nth(4).inner_text() and
                          'NOT_ESTABLISHED' in page.locator('#milestone-status').inner_text())
                    begin('Only explicit assets appear')
                    cards=page.locator('#asset-list .asset-card')
                    expected=1+(1 if args.run else 0)+(1 if studio else 0)+(1 if args.study_preview else 0)
                    check('Only explicit assets appear',cards.count()==expected)
                    begin('Fixture never promoted to native')
                    check('Fixture never promoted to native', 'SYNTHETIC FIXTURE ONLY' in cards.first.inner_text().upper())
                    begin('Missing fixture render has an explicit preview status')
                    fixture_preview = cards.first.locator('.thumb')
                    report['fixture_preview_observation'] = {
                        'state': fixture_preview.get_attribute('data-preview-state'),
                        'img_count': fixture_preview.locator('img').count(),
                        'inner_text': fixture_preview.inner_text(),
                        'visible': fixture_preview.is_visible(),
                        'server_preview_absent': server.run_cards[0]['preview_url'] is None,
                    }
                    # Wait for the actual rendered state and text. Do not treat
                    # a transient DOM observation as a product failure.
                    expect(fixture_preview).to_have_attribute('data-preview-state','missing',timeout=10000)
                    expect(fixture_preview).to_have_text('No saved Blender perspective render',timeout=10000)
                    observation = report['fixture_preview_observation']
                    if (fixture_preview.locator('img').count() != 0 or
                            not fixture_preview.is_visible() or
                            not observation['server_preview_absent']):
                        raise Error('Fixture missing-preview contract mismatch: '+str(observation))
                    check('Missing fixture render has an explicit preview status', True)
                    if args.run:
                        begin('Real saved build labeled validated')
                        check('Real saved build labeled validated', 'VALIDATED SAVED BUILD' in cards.nth(1).inner_text().upper())
                        begin('Only one real version; no fabricated comparison')
                        check('Only one real version; no fabricated comparison',
                              '1 real selected build, 0 comparison pairs.' in page.locator('#revision-status').inner_text() and
                              page.locator('#revision-list .revision-group').count()==1 and
                              page.locator('#revision-list .version-candidate').count()==1)
                        report['real_run']='PASS: validated existing build; no new Blender'
                        begin('Asset card and revision preview show decoded identical saved PNG')
                        card_thumb = cards.nth(1).locator('.thumb')
                        version_thumb = page.locator('#revision-list .version-preview').first
                        expect(card_thumb).to_have_attribute('data-preview-state','ready',timeout=15000)
                        expect(version_thumb).to_have_attribute('data-preview-state','ready',timeout=15000)
                        card_image = card_thumb.locator('img')
                        version_image = version_thumb.locator('img')
                        version_pixels = version_thumb.screenshot(
                            path=str(out/'revision-preview.png'))
                        check('Asset card and revision preview show decoded identical saved PNG',
                              card_image.count()==1 and version_image.count()==1 and
                              card_image.get_attribute('src')==version_image.get_attribute('src') and
                              card_image.is_visible() and version_image.is_visible() and
                              not version_thumb.locator('.preview-message').is_visible() and
                              120<=screenshot_width(version_pixels)<=322)
                    if studio:
                        begin('Studio remains non-imported')
                        studio_card=cards.nth(1+(1 if args.run else 0))
                        check('Studio remains non-imported', 'NOT_IMPLEMENTED' in studio_card.inner_text() and 'NOT_RUN' in studio_card.inner_text())
                        report['studio_share']='PASS: exact transport only; no import'
                    if args.study_preview:
                        begin('Study preview remains unapproved and non-promotable')
                        preview_card=cards.last
                        check('Study preview remains unapproved and non-promotable',
                              'PREVIEW ONLY' in preview_card.inner_text().upper() and
                              'NOT_REVIEWED' in preview_card.inner_text() and
                              'NOT_AUTHORIZED' in preview_card.inner_text() and
                              'NOT_IMPLEMENTED' in preview_card.inner_text() and
                              preview_card.locator('a,button').count()==0 and
                              'preview-only' in page.locator('#asset-status').inner_text())
                        report['study_preview']='PASS: exact preview-only archive, no Reader import'
                    begin('Catalog exact M2 Bronze Altar filter')
                    page.locator('#query').fill('Bronze Altar')
                    page.locator('#phase').select_option('M2')
                    page.locator('#category').select_option('TAB')
                    page.locator('#planning-search button').click()
                    expect(page.locator('#catalog-status')).to_contain_text('12 planning records matched',timeout=10000)
                    check('Catalog exact M2 Bronze Altar filter',page.locator('.planning-record').count()==12)
                    begin('Only selected real whole altar links exact verified build')
                    binding=page.locator('.planning-record .candidate-hint')
                    expected_links=1 if args.run else 0
                    check('Only selected real whole altar links exact verified build',
                          binding.count()==expected_links and
                          (not args.run or
                           (page.locator('.planning-record .candidate-hint a').count()==1 and
                            page.locator('.planning-record .candidate-hint a').first.get_attribute('href')=='runs/1/' and
                            'Planning status remains Backlog' in binding.inner_text())))
                    # Click-first navigation: milestone selection, canonical bounded
                    # pages, shortcut, inspect-on-click and reset. No eval/CSP bypass.
                    begin('Milestone card filters 701 M6 plans without typing')
                    page.locator('#milestone-list .milestone-card').nth(4).click()
                    expect(page.locator('#catalog-status')).to_contain_text(
                        '701 planning records matched; showing 24 of 701',timeout=10000)
                    check('Milestone card filters 701 M6 plans without typing',
                          page.locator('#phase').input_value()=='M6' and
                          page.locator('#query').input_value()=='' and
                          page.locator('#milestone-list .milestone-card').nth(4).get_attribute('aria-pressed')=='true' and
                          page.locator('.planning-record').count()==24)
                    begin('Load next planning page retains 48 unique records')
                    page.locator('#catalog-more').click()
                    expect(page.locator('#catalog-status')).to_contain_text(
                        'showing 48 of 701',timeout=10000)
                    page_ids=[x.get_attribute('data-catalog-id') for x in page.locator('.planning-record').all()]
                    check('Load next planning page retains 48 unique records',
                          len(page_ids)==48 and len(set(page_ids))==48 and
                          page.locator('#catalog-more').is_visible())
                    begin('One-click Bronze Altar shortcut resets prior pagination')
                    page.locator('#quick-altar').click()
                    expect(page.locator('#catalog-status')).to_contain_text(
                        '12 planning records matched; showing 12 of 12',timeout=10000)
                    check('One-click Bronze Altar shortcut resets prior pagination',
                          page.locator('#query').input_value()=='Bronze Altar' and
                          page.locator('#phase').input_value()=='M2' and
                          page.locator('#category').input_value()=='TAB' and
                          page.locator('.planning-record').count()==12 and
                          page.locator('#catalog-more').is_hidden())
                    begin('Click reveals original planning gate not approval')
                    page.locator('.planning-record').first.locator('summary').click()
                    details=page.locator('.planning-record').first.locator('details')
                    expect(details).to_have_attribute('open','')
                    check('Click reveals original planning gate not approval',
                          details.is_visible() and 'Technical gate' in details.inner_text() and
                          'NOT RUN' in details.inner_text() and
                          page.locator('.planning-record').first.get_attribute('data-catalog-id')=='B3D-TAB-001')
                    begin('Clear filters restores entire backlog without fabricated builds')
                    page.locator('#clear-filters').click()
                    expect(page.locator('#catalog-status')).to_contain_text(
                        '1359 planning records matched; showing 24 of 1359',timeout=10000)
                    check('Clear filters restores entire backlog without fabricated builds',
                          page.locator('#phase').input_value()=='' and
                          page.locator('#category').input_value()=='' and
                          page.locator('#query').input_value()=='' and
                          page.locator('.planning-record').count()==24 and
                          page.locator('#catalog-more').is_visible())
                    if args.run:
                        begin('Exact saved-build card navigates to its planning record')
                        cards.nth(1).locator('.planning-focus').click()
                        expect(page.locator('#catalog-status')).to_contain_text(
                            '1 planning records matched',timeout=10000)
                        check('Exact saved-build card navigates to its planning record',
                              page.locator('.planning-record').count()==1 and
                              page.locator('.planning-record').first.get_attribute('data-catalog-id')=='B3D-TAB-001')
                    # Keep baseline screenshot and existing reviewer checks on
                    # the traditional, explicit Bronze Altar planning filter.
                    begin('No desktop horizontal overflow')
                    page.locator('#quick-altar').click()
                    expect(page.locator('#catalog-status')).to_contain_text(
                        '12 planning records matched',timeout=10000)
                    desktop_image=page.screenshot(path=str(out/'library-desktop.png'),full_page=True)
                    check('No desktop horizontal overflow',screenshot_width(desktop_image)<=1301)
                    begin('No mobile horizontal overflow')
                    page.set_viewport_size({'width':390,'height':844})
                    mobile_image=page.screenshot(path=str(out/'library-mobile.png'),full_page=True)
                    check('No mobile horizontal overflow',screenshot_width(mobile_image)<=391)
                    stage='exact reviewer link'
                    begin('Existing reviewer opens exact fixture')
                    with page.expect_popup() as event:cards.first.locator('a').click()
                    review=event.value
                    expect(review).to_have_url(server.url+'runs/0/')
                    review.locator('#loading').wait_for(state='hidden',timeout=15000)
                    fixture_card=server.run_cards[0]
                    expect(review.locator('#run-id')).to_have_text(fixture_card['build_id'])
                    expect(review.locator('#model-hash')).to_have_text(fixture_card['model_sha256'])
                    check('Existing reviewer opens exact fixture',not review.locator('#viewer-error').is_visible() and review.locator('[data-part]').count()==3)
                    if args.run:
                        begin('Existing reviewer opens exact real run')
                        with page.expect_popup() as event:cards.nth(1).locator('a').click()
                        real=event.value
                        expect(real).to_have_url(server.url+'runs/1/')
                        real.locator('#loading').wait_for(state='hidden',timeout=20000)
                        real_card=server.run_cards[1]
                        expect(real.locator('#run-id')).to_have_text(real_card['build_id'])
                        expect(real.locator('#recipe-hash')).to_have_text(real_card['recipe_sha256'])
                        expect(real.locator('#model-hash')).to_have_text(real_card['model_sha256'])
                        check('Existing reviewer opens exact real run',not real.locator('#viewer-error').is_visible() and real.locator('[data-part]').count()==real_card['parts'])
                    begin('Unsafe POST unavailable')
                    check('Unsafe POST unavailable',page.request.post(server.url+'api/library').status==405)
                    begin('No uncaught browser errors')
                    check('No uncaught browser errors',not any(
                        message['type'] in ('error','pageerror') for message in report['browser_messages']))
                    report['status']='PASS'
                    if not args.browser:report['edge']='PASS: installed isolated Microsoft Edge'
                finally:context.close()
            finally:browser.close()
    except Exception as exc:
        checks.fail(stage,exc,server.url if server else None)
        if not args.browser and report['edge']=='PENDING':report['edge']='ATTEMPTED_NOT_ACCEPTED' if report.get('browser_version') else 'NOT_RUN'
    finally:
        if server:
            if thread:server.shutdown();thread.join(timeout=5)
            server.server_close()
        checks.summarize()
        write_json(out/'library-qualification.json',report)
        print(json.dumps(report,indent=2))
    return 0 if report['status']=='PASS' else 1

if __name__=='__main__':raise SystemExit(main())
