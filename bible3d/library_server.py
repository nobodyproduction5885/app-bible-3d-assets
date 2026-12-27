"""Opt-in, read-only loopback library with links to existing exact-run reviewer.

Only explicitly supplied, independently validated local runs are exposed.
A qualified Studio transport report remains a non-imported, unreviewed card.
"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import re
import secrets
import shutil
import os
import subprocess
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
from .build import ROOT, verify_run
from .io import Error, file_hash, load, ordinary, under
from .server import Handler
from . import library
from .revisions import summarize_revisions
from .catalog_links import selected_candidate_links
from .catalog_coverage import summarize_planning_coverage

LIBRARY_ASSETS = ('index.html', 'main.js', 'style.css')
REVIEW_ASSETS = ('index.html', 'main.js', 'glb.js', 'math.js', 'viewer.js', 'style.css')
MAX_LIBRARY_RUNS = 8
MIME = {'.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
        '.html': 'text/html; charset=utf-8', '.png': 'image/png',
        '.glb': 'model/gltf-binary'}


def _register(files: dict[str, Path], root: Path, names) -> None:
    for name in names:
        path = ordinary(root / name)
        if not path.is_file():
            raise Error('Missing required prebuilt library/review file: ' + name)
        files[name] = path


def _review_payload(run: Path, result: dict) -> dict:
    fields = ('build_id', 'asset_id', 'title', 'mode', 'status', 'recipe_sha256',
              'runtime_sha256', 'requested_views', 'geometry')
    return {'result': {**{key: result.get(key) for key in fields},
                       'artifacts': [a for a in result['artifacts'] if
                                     a['path'] == 'exports/model.glb' or
                                     (a['path'].startswith('renders/') and
                                      a['path'].endswith('.png'))]},
            'recipe': load(run / 'inputs/recipe.json'),
            'parts': load(run / 'exports/parts.json')}


class LibraryServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, paths: list[Path], port: int = 0,
                 studio_report: dict | None = None,
                 study_preview_file: Path | None = None,
                 expected_study_preview_sha256: str | None = None):
        if not isinstance(paths, list) or len(paths) > MAX_LIBRARY_RUNS:
            raise Error('Library browse accepts at most eight explicitly named local runs')
        if not isinstance(port, int) or not 0 <= port <= 65535:
            raise Error('Port must be 0–65535')
        # No disk traversal; the full catalogue remains planning-only.
        catalogue, categories = library.catalog_snapshot()
        self.catalogue_count = len(catalogue['assets'])
        self.coverage = summarize_planning_coverage(catalogue, library.candidate_bindings(catalogue))
        self.catalogue_sha256 = file_hash(library.CATALOG_FILE)
        self.binding_sha256 = file_hash(library.BINDINGS_FILE)
        self.categories = [{'code': code, 'name': name} for code, name in sorted(categories.items())]
        self.study_preview_path = None
        self.study_preview_sha256 = None
        self.study_preview_candidate = None
        if (study_preview_file is None) != (expected_study_preview_sha256 is None):
            raise Error('Study preview requires both an exact ZIP path and a SHA-256')
        if study_preview_file is not None:
            if not isinstance(study_preview_file, Path) or not study_preview_file.is_absolute():
                raise Error('Study preview path must be absolute')
            if (not isinstance(expected_study_preview_sha256, str) or
                    re.fullmatch(r'[0-9a-f]{64}', expected_study_preview_sha256) is None):
                raise Error('Study preview SHA-256 must be 64 lowercase hex characters')
            selected = ordinary(study_preview_file)
            if file_hash(selected) != expected_study_preview_sha256:
                raise Error('Study preview ZIP does not match supplied SHA-256')
            from .study_preview import verify_preview
            inspected = verify_preview(selected)
            if file_hash(selected) != expected_study_preview_sha256:
                raise Error('Study preview ZIP changed during validation')
            if (inspected.get('schema') != 'bible3d.study-preview/1' or
                    inspected.get('status') != 'PASS' or
                    inspected.get('scope') != 'ARCHIVE_BYTES_AND_STRUCTURE_ONLY' or
                    inspected.get('reader_binding') != 'UNRESOLVED' or
                    inspected.get('editorial_review') != 'NOT_REVIEWED'):
                raise Error('Unsupported Study preview validation outcome')
            self.study_preview_path = selected
            self.study_preview_sha256 = expected_study_preview_sha256
            # Never expose ZIP paths, raw Reader records, original source text,
            # export or promotion operations through the library API.
            self.study_preview_candidate = {
                'asset_id': inspected['asset_id'],
                'target_id': inspected['target_id'],
                'image_sha256': inspected['image_sha256'],
                'classification': 'PREVIEW_ONLY_NOT_READER_ACCEPTED',
                'archive_check': 'BYTES_AND_STRUCTURE_ONLY',
                'editorial': 'NOT_REVIEWED',
                'visual': 'NOT_REVIEWED',
                'rights': 'NOT_REVIEWED',
                'consumer': 'NOT_REVIEWED',
                'reader_binding': 'UNRESOLVED',
                'library_import': 'NOT_IMPLEMENTED',
                'publication': 'NOT_AUTHORIZED',
                'producer_authentication': 'NOT_ESTABLISHED',
            }
        self.studio = None
        if studio_report is not None:
            if (not isinstance(studio_report, dict) or
                studio_report.get('status') != 'PASS' or
                studio_report.get('asset_id') != 'bible-vessel' or
                studio_report.get('consumer_acceptance') != 'NOT_RUN' or
                studio_report.get('bible3d_library_import') != 'NOT_IMPLEMENTED' or
                studio_report.get('writes_performed') is not False):
                raise Error('Studio card must be a validated, non-imported candidate')
            self.studio = {'asset_id': 'bible-vessel', 'classification': 'TRANSPORT_VERIFIED_ONLY',
                           'parts': len(studio_report['semantic_parts']),
                           'views': len(studio_report['images']),
                           'consumer_acceptance': 'NOT_RUN', 'library_import': 'NOT_IMPLEMENTED'}
        self.token = secrets.token_urlsafe(32)
        self.prefix = '/s/' + self.token + '/'
        self.file_sets: list[dict[str, Path]] = []
        self.expected_sets: list[dict[str, str]] = []
        self.review_payloads: list[dict] = []
        self.run_cards: list[dict] = []
        primary = {}
        _register(primary, ROOT / 'ui/library', LIBRARY_ASSETS)
        self.file_sets.append(primary)
        self.expected_sets.append({name: file_hash(p) for name, p in primary.items()})
        # Only the actual selected saved run may be opened. The query contains no
        # editable path, and the browser cannot ask the server to open another.
        if paths:
            library.runs(paths)  # Deep file/semantic check, including duplicate paths.
        for n, candidate in enumerate(paths):
            if not isinstance(candidate, Path) or not candidate.is_absolute():
                raise Error('A library run path must be absolute')
            run = ordinary(candidate)
            result = verify_run(run)
            assets = {}
            _register(assets, ROOT / 'ui/dist', REVIEW_ASSETS)
            for row in result['artifacts']:
                name = row['path']
                if name == 'exports/model.glb' or (
                    name in {'renders/' + v + '.png' for v in ('perspective', 'front', 'side', 'top')}
                ):
                    assets[name] = under(run, name)
            if 'exports/model.glb' not in assets:
                raise Error('Saved run missing exact review GLB')
            self.file_sets.append(assets)
            self.expected_sets.append({name: file_hash(p) for name, p in assets.items()})
            payload = _review_payload(run, result)
            self.review_payloads.append(payload)
            mode = result['mode']
            recipe = payload['recipe']
            self.run_cards.append({
                'index': n, 'asset_id': result['asset_id'],
                'parent_build_id': result.get('parent_build_id'),
                'recipe_sha256': result['recipe_sha256'],
                'title': result['title'], 'build_id': result['build_id'],
                'hypothesis_id': recipe['interpretation']['id'],
                'model_sha256': next(a['sha256'] for a in result['artifacts'] if a['path'] == 'exports/model.glb'),
                'parts': len(payload['parts']['parts']),
                'mode': mode, 'classification': 'SYNTHETIC_FIXTURE_ONLY' if mode == 'fixture' else 'VALIDATED_SAVED_BUILD',
                'interpretation': recipe['interpretation']['status'],
                'editorial': 'NOT_REVIEWED', 'rights': 'NOT_REVIEWED',
                'reader_import': 'NOT_IMPLEMENTED',
                'review_url': 'runs/' + str(n) + '/',
                'preview_url': ('runs/' + str(n) + '/renders/perspective.png')
                                if 'renders/perspective.png' in assets else None,
            })
        self.revisions = summarize_revisions(self.run_cards, paths)
        self.catalog_evidence = selected_candidate_links(self.run_cards)
        super().__init__(('127.0.0.1', port), LibraryHandler)
        self.allowed_host = '127.0.0.1:' + str(self.server_port)
        self.origin = 'http://' + self.allowed_host
        self.url = self.origin + self.prefix

    @property
    def catalog_summary(self):
        return {'status': 'PASS', 'planning_records': self.catalogue_count,
                'coverage': self.coverage,
                'validated_saved_builds': sum(c['mode'] != 'fixture' for c in self.run_cards),
                'synthetic_fixtures': sum(c['mode'] == 'fixture' for c in self.run_cards),
                'runs': self.run_cards, 'revisions': self.revisions,
                'catalog_evidence': self.catalog_evidence,
                'studio_candidate': self.studio,
                'study_preview_candidate': self.study_preview_candidate,
                'categories': self.categories, 'writes_performed': False,
                'publication': 'NOT_PERFORMED', 'reader_import': 'NOT_IMPLEMENTED'}


class LibraryHandler(Handler):
    server: LibraryServer

    def _get(self):
        if self.headers.get('Host') != self.server.allowed_host:
            self.body(403, b'Forbidden host', 'text/plain'); return
        origin = self.headers.get('Origin')
        if origin and origin != self.server.origin:
            self.body(403, b'Cross-origin access refused', 'text/plain'); return
        if self.headers.get('Sec-Fetch-Site') == 'cross-site':
            self.body(403, b'Cross-site access refused', 'text/plain'); return
        url = urlsplit(self.path)
        path = url.path
        if not path.startswith(self.server.prefix):
            self.body(404, b'Not found', 'text/plain'); return
        relative = path[len(self.server.prefix):]
        if '%' in relative or '\\' in relative or '..' in relative.split('/'):
            self.body(404, b'Not found', 'text/plain'); return
        if relative == 'api/library':
            if url.query:
                self.body(400, b'Unexpected library query', 'text/plain'); return
            if self.server.study_preview_path is not None:
                try:
                    if file_hash(self.server.study_preview_path) != self.server.study_preview_sha256:
                        raise Error('Study preview ZIP changed')
                except (OSError, Error):
                    self.body(409, b'Preview changed; reopen validated library session', 'text/plain'); return
            if (file_hash(library.CATALOG_FILE) != self.server.catalogue_sha256 or
                    file_hash(library.BINDINGS_FILE) != self.server.binding_sha256):
                self.body(409, b'Catalog binding changed; reopen validated session', 'text/plain'); return
            self._json(self.server.catalog_summary); return
        if relative == 'api/catalog':
            try:
                if len(url.query) > 350:
                    raise Error('Catalog query too long')
                params = parse_qs(url.query, keep_blank_values=True)
                if set(params) - {'q', 'phase', 'category', 'status', 'limit', 'offset'} or any(len(v) != 1 for v in params.values()):
                    raise Error('Unexpected catalog query')
                get = lambda key: params.get(key, [''])[0]
                text = get('q')
                if len(text) > 100:
                    raise Error('Catalog query too long')
                limit = get('limit') or '24'
                if not limit.isdecimal() or not 1 <= int(limit) <= 60:
                    raise Error('Catalog limit is 1–60')
                offset = get('offset') if 'offset' in params else '0'
                if not offset.isdecimal() or not 0 <= int(offset) <= 2000:
                    raise Error('Catalog offset is 0–2000')
                if get('phase') and get('phase') not in ('M2', 'M3', 'M4', 'M5', 'M6', 'M7'):
                    raise Error('Unknown phase')
                if get('category') and get('category') not in (
                    [entry['code'] for entry in self.server.categories] +
                    [entry['name'] for entry in self.server.categories]
                ):
                    raise Error('Unknown category')
                # File-scope library import must remain the only binding in _get.
                if (file_hash(library.CATALOG_FILE) != self.server.catalogue_sha256 or
                        file_hash(library.BINDINGS_FILE) != self.server.binding_sha256):
                    self.body(409, b'Planning catalog changed; reopen this library session', 'text/plain'); return
                data = library.search(text, int(limit), get('phase') or None,
                                      get('category') or None, get('status') or None,
                                      offset=int(offset))
                self._json(data)
            except (Error, ValueError):
                self.body(400, b'Invalid planning query', 'text/plain')
            return
        if relative in ('', 'index.html', 'main.js', 'style.css'):
            self._file(self.server.file_sets[0], self.server.expected_sets[0], relative or 'index.html')
            return
        match = re.fullmatch(r'runs/([0-7])/(.*)', relative)
        if match:
            number = int(match.group(1))
            if number >= len(self.server.run_cards):
                self.body(404, b'Not found', 'text/plain'); return
            name = match.group(2) or 'index.html'
            if name == 'api/review':
                self._json(self.server.review_payloads[number]); return
            self._file(self.server.file_sets[number+1], self.server.expected_sets[number+1], name)
            return
        self.body(404, b'Not found', 'text/plain')

    def _json(self, data):
        self.body(200, json.dumps(data, ensure_ascii=False, allow_nan=False).encode('utf-8'),
                  'application/json; charset=utf-8')

    def _file(self, files, expected, name):
        path = files.get(name)
        if path is None:
            self.body(404, b'Not found', 'text/plain'); return
        try:
            real = ordinary(path)
            data = real.read_bytes()
            if hashlib.sha256(data).hexdigest() != expected[name]:
                raise Error('Stale validated source/asset bytes')
        except (OSError, Error):
            self.body(409, b'File changed; reopen library after validation', 'text/plain'); return
        self.body(200, data, MIME.get(path.suffix, 'application/octet-stream'))


def serve_library(run_paths: list[Path], port: int = 0, open_browser: bool = False,
                  studio_file: Path | None = None, expected_studio_sha256: str | None = None,
                  study_preview_file: Path | None = None,
                  expected_study_preview_sha256: str | None = None) -> dict:
    if (studio_file is None) != (expected_studio_sha256 is None):
        raise Error('Optional Studio candidate requires BOTH file and exact ZIP SHA-256')
    if (study_preview_file is None) != (expected_study_preview_sha256 is None):
        raise Error('Optional Study preview requires BOTH file and exact ZIP SHA-256')
    studio = None
    if studio_file is not None:
        from .studio_share import inspect_studio_vessel_share
        studio = inspect_studio_vessel_share(studio_file, expected_studio_sha256)
    server = LibraryServer(run_paths, port=port, studio_report=studio,
                           study_preview_file=study_preview_file,
                           expected_study_preview_sha256=expected_study_preview_sha256)
    print(json.dumps({'status': 'READY', 'url': server.url,
                      'read_only': True, 'runs': len(server.run_cards),
                      'studio_import': 'NOT_IMPLEMENTED',
                      'study_preview': 'SELECTED_NOT_ACCEPTED' if server.study_preview_candidate else 'NOT_SELECTED',
                      'stop': 'Ctrl+C in this console'}), flush=True)
    if open_browser:
        candidates = [shutil.which('msedge')]
        if os.name == 'nt':
            candidates += [str(Path(os.environ.get(k, 'C:/Program Files')) / 'Microsoft/Edge/Application/msedge.exe')
                           for k in ('ProgramFiles(x86)', 'ProgramFiles')]
        edge = next((p for p in candidates if p and Path(p).is_file()), None)
        if edge: subprocess.Popen([edge, server.url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else: print(json.dumps({'browser': 'NOT_OPENED', 'reason': 'Microsoft Edge not found; open printed URL in Edge'}), flush=True)
    try:
        server.serve_forever(poll_interval=.25)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return {'status': 'STOPPED', 'data_deleted': False}
