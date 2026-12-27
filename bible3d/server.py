"""Bounded read-only loopback reviewer. No command or filesystem write API."""
from __future__ import annotations
from functools import partial
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import secrets
import threading
from urllib.parse import urlsplit,unquote
import os
import shutil
import subprocess
from .build import ROOT,verify_run
from .io import Error,load,under,file_hash

class ReviewServer(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=False
    def __init__(self,run:Path,port:int=4318):
        self.run=run.absolute();result=verify_run(self.run)
        self.token=secrets.token_urlsafe(32);self.prefix="/s/"+self.token+"/"
        self.files={}
        for path in (ROOT/"ui/dist").rglob("*"):
            if path.is_file():self.files[path.relative_to(ROOT/"ui/dist").as_posix()]=path
        if "index.html" not in self.files:raise Error("Prebuilt review UI missing")
        # Do not leak executable paths, local logs or worker environment in UI exports.
        public_keys=("build_id","asset_id","title","mode","status","recipe_sha256",
                     "runtime_sha256","requested_views","geometry")
        public_result={key:result.get(key) for key in public_keys}
        public_result["artifacts"]=[row for row in result["artifacts"]
                                    if row["path"]=="exports/model.glb" or
                                    row["path"].startswith("renders/") and row["path"].endswith(".png")]
        self.payload={"result":public_result,"recipe":load(self.run/"inputs/recipe.json"),"parts":load(self.run/"exports/parts.json")}
        # Only verified delivery assets can be fetched. Native source, job paths,
        # logs, directory listings and private profile content are never served.
        for row in result["artifacts"]:
            name=row["path"]
            if name=="exports/model.glb" or name.startswith("renders/") and name.endswith(".png"):
                self.files[name]=under(self.run,name)
        self.expected={name:file_hash(p) for name,p in self.files.items()}
        super().__init__(("127.0.0.1",port),Handler)
        self.allowed_host=f"127.0.0.1:{self.server_port}";self.origin="http://"+self.allowed_host
        self.url=self.origin+self.prefix

class Handler(BaseHTTPRequestHandler):
    server:ReviewServer
    def log_message(self,*args):pass  # Avoid printing bearer URLs / user notes.
    def end_headers(self):
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob: data:; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        self.send_header("Permissions-Policy","camera=(), microphone=(), geolocation=()")
        super().end_headers()
    def body(self,code,data,mime):
        self.send_response(code);self.send_header("Content-Type",mime);self.send_header("Content-Length",str(len(data)));self.end_headers()
        if self.command!="HEAD":self.wfile.write(data)
    def _get(self):
        if self.headers.get("Host")!=self.server.allowed_host:
            self.body(403,b"Forbidden host","text/plain");return
        origin=self.headers.get("Origin")
        if origin and origin!=self.server.origin:
            self.body(403,b"Cross-origin access refused","text/plain");return
        if self.headers.get("Sec-Fetch-Site") in ("cross-site",):
            self.body(403,b"Cross-site access refused","text/plain");return
        path=urlsplit(self.path).path
        if not path.startswith(self.server.prefix):self.body(404,b"Not found","text/plain");return
        relative=path[len(self.server.prefix):] or "index.html"
        # Deliberately no normalization of encoded/slashed traversal into a file.
        if "%" in relative or "\\" in relative or ".." in relative.split("/"):
            self.body(404,b"Not found","text/plain");return
        if relative=="api/review":
            self.body(200,json.dumps(self.server.payload,ensure_ascii=False).encode(),"application/json; charset=utf-8");return
        p=self.server.files.get(relative)
        if not p:self.body(404,b"Not found","text/plain");return
        try:
            if p.is_symlink() or file_hash(p)!=self.server.expected[relative]:raise Error("Served file changed")
            data=p.read_bytes()
        except (OSError,Error):self.body(409,b"File changed; reopen the verified review session","text/plain");return
        mime={".js":"text/javascript; charset=utf-8",".css":"text/css; charset=utf-8",".html":"text/html; charset=utf-8",".glb":"model/gltf-binary",".png":"image/png"}.get(p.suffix,"application/octet-stream")
        self.body(200,data,mime)
    def do_GET(self):self._get()
    def do_HEAD(self):self._get()
    def do_POST(self):self.body(405,b"Read-only review server","text/plain")
    def do_PUT(self):self.do_POST()
    def do_DELETE(self):self.do_POST()
    def do_OPTIONS(self):self.do_POST()

def serve(run:Path,port:int=4318,open_browser=False):
    server=ReviewServer(run,port)
    print(json.dumps({"status":"READY","url":server.url,"read_only":True,"stop":"Ctrl+C in this console"}),flush=True)
    if open_browser:
        candidates=[shutil.which("msedge")]
        if os.name=="nt":
            candidates += [str(Path(os.environ.get(k,"C:/Program Files"))/"Microsoft/Edge/Application/msedge.exe") for k in ("ProgramFiles(x86)","ProgramFiles")]
        edge=next((p for p in candidates if p and Path(p).is_file()),None)
        if edge:subprocess.Popen([edge,server.url],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        else:print(json.dumps({"browser":"NOT_OPENED","reason":"Microsoft Edge not found; open the printed URL in Edge."}),flush=True)
    try:server.serve_forever(poll_interval=.25)
    except KeyboardInterrupt:pass
    finally:server.server_close()
    return {"status":"STOPPED","data_deleted":False}
