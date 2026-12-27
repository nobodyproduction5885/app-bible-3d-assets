"""Launch only explicitly configured executables; retain logs and own cancellation.

On Windows a kill-on-close Job Object bounds descendants. No machine-wide
process-name kills, shell dispatch, downloads or automatic dependency installs.
"""
from __future__ import annotations
import ctypes
import hashlib
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import time
from .io import Error, ordinary, file_hash

class Cancelled(Error): pass

class WindowsJob:
    def __init__(self):
        self.handle=None
        if os.name!="nt": return
        from ctypes import wintypes as w
        class BASIC(ctypes.Structure):
            _fields_=[("PerProcessUserTimeLimit",ctypes.c_int64),("PerJobUserTimeLimit",ctypes.c_int64),("LimitFlags",w.DWORD),
                      ("MinimumWorkingSetSize",ctypes.c_size_t),("MaximumWorkingSetSize",ctypes.c_size_t),
                      ("ActiveProcessLimit",w.DWORD),("Affinity",ctypes.c_size_t),("PriorityClass",w.DWORD),("SchedulingClass",w.DWORD)]
        class IO(ctypes.Structure):
            _fields_=[(n,ctypes.c_uint64) for n in ("ReadOperationCount","WriteOperationCount","OtherOperationCount","ReadTransferCount","WriteTransferCount","OtherTransferCount")]
        class EXT(ctypes.Structure):
            _fields_=[("BasicLimitInformation",BASIC),("IoInfo",IO),("ProcessMemoryLimit",ctypes.c_size_t),
                      ("JobMemoryLimit",ctypes.c_size_t),("PeakProcessMemoryUsed",ctypes.c_size_t),("PeakJobMemoryUsed",ctypes.c_size_t)]
        self.k=ctypes.WinDLL("kernel32",use_last_error=True)
        self.k.CreateJobObjectW.argtypes=[ctypes.c_void_p,w.LPCWSTR]; self.k.CreateJobObjectW.restype=w.HANDLE
        self.k.SetInformationJobObject.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD]; self.k.SetInformationJobObject.restype=w.BOOL
        self.k.AssignProcessToJobObject.argtypes=[w.HANDLE,w.HANDLE]; self.k.AssignProcessToJobObject.restype=w.BOOL
        self.k.TerminateJobObject.argtypes=[w.HANDLE,w.UINT]; self.k.TerminateJobObject.restype=w.BOOL
        self.k.CloseHandle.argtypes=[w.HANDLE];self.k.CloseHandle.restype=w.BOOL
        self.handle=self.k.CreateJobObjectW(None,None)
        if not self.handle: raise Error("Cannot create owned Windows Job Object")
        settings=EXT();settings.BasicLimitInformation.LimitFlags=0x2000  # KILL_ON_JOB_CLOSE
        if not self.k.SetInformationJobObject(self.handle,9,ctypes.byref(settings),ctypes.sizeof(settings)):
            self.close(); raise Error("Cannot configure owned Windows Job Object")
    def attach(self,proc):
        if self.handle and not self.k.AssignProcessToJobObject(self.handle,int(proc._handle)):
            proc.kill();proc.wait();raise Error("Cannot isolate Blender descendants; build stopped")
    def stop(self):
        if self.handle: self.k.TerminateJobObject(self.handle,130)
    def close(self):
        if self.handle:
            self.k.CloseHandle(self.handle);self.handle=None

def resolve_blender(value: str | None) -> Path:
    value=value or os.environ.get("BIBLE3D_BLENDER")
    if value:
        p=ordinary(Path(value))
        if not p.is_file(): raise Error("Blender executable not found at the supplied path")
        return p.resolve()
    executable=shutil.which("blender")
    if executable: return ordinary(Path(executable)).resolve()
    if os.name=="nt":
        root=Path(os.environ.get("ProgramFiles","C:/Program Files"))/"Blender Foundation"
        candidates=list(root.glob("Blender */blender.exe")) if root.is_dir() else []
        if len(candidates)==1: return ordinary(candidates[0]).resolve()
        if len(candidates)>1: raise Error("Multiple Blender installations: supply --blender explicitly")
    raise Error("Blender is not installed/discoverable. Supply --blender with its full executable path. No installation was attempted.")

def probe(value: str | None) -> dict:
    exe=resolve_blender(value)
    try:
        completed=subprocess.run([str(exe),"--version"],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=15,check=False)
    except (OSError,subprocess.TimeoutExpired) as exc: raise Error(f"Blender version probe failed: {exc}") from exc
    match=re.search(r"^Blender\s+(\d+)\.(\d+)\.(\d+)",completed.stdout,re.M)
    if completed.returncode or not match: raise Error("Configured executable did not report a Blender version")
    version=tuple(int(x) for x in match.groups())
    if version[:2] not in ((4,5),(5,2)): raise Error("Unsupported Blender line; this source targets 4.5 LTS / 5.2 LTS only")
    return {"executable":str(exe),"executable_sha256":file_hash(exe),"version":".".join(map(str,version)),
            "reported_version":completed.stdout[:8192].strip(),"qualification":"NOT_RUN_ON_THIS_HOST"}

def run_worker(exe: Path, script: Path, job_path: Path, run_root: Path, timeout: int = 900) -> int:
    log=run_root/"logs";log.mkdir(exist_ok=True)
    env=os.environ.copy()
    for key in ("PYTHONPATH","PYTHONHOME","PYTHONSTARTUP","BLENDER_SYSTEM_SCRIPTS","BLENDER_SYSTEM_PYTHON","BLENDER_USER_SCRIPTS"):
        env.pop(key,None)
    config=run_root/"runtime";config.mkdir(exist_ok=True)
    env["BLENDER_USER_CONFIG"]=str(config/"config");env["BLENDER_USER_SCRIPTS"]=str(config/"scripts")
    env["PYTHONNOUSERSITE"]="1"
    args=[str(exe),"--background","--factory-startup","--disable-autoexec","--offline-mode","--python-exit-code","1","--python",str(script),"--","--job",str(job_path)]
    proc=None;owner=WindowsJob()
    kwargs={"creationflags":subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=="nt" else {"start_new_session":True}
    def stop():
        if not proc:return
        if os.name=="nt":owner.stop()
        else:
            try:os.killpg(proc.pid,signal.SIGTERM)
            except ProcessLookupError:pass
        try:proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            if os.name=="nt":owner.stop()
            else:
                try:os.killpg(proc.pid,signal.SIGKILL)
                except ProcessLookupError:pass
            proc.wait(timeout=5)
    try:
        with (log/"blender.stdout.log").open("xb") as out,(log/"blender.stderr.log").open("xb") as err:
            proc=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=out,stderr=err,cwd=str(run_root),env=env,**kwargs)
            owner.attach(proc);start=time.monotonic()
            while proc.poll() is None:
                if time.monotonic()-start>timeout:stop();raise Error("Blender timeout; owned process stopped, output retained")
                if os.fstat(out.fileno()).st_size+os.fstat(err.fileno()).st_size>64_000_000:stop();raise Error("Blender log resource budget exceeded")
                time.sleep(.1)
            if os.fstat(out.fileno()).st_size+os.fstat(err.fileno()).st_size>64_000_000:
                raise Error("Blender log resource budget exceeded at exit")
            return proc.returncode
    except KeyboardInterrupt as exc:
        stop();raise Cancelled("Build cancelled; owned process tree stopped, evidence retained") from exc
    finally:
        if proc and proc.poll() is None:stop()
        owner.close()
