"""Current Git content versus immutable delivery manifests; never rewrite evidence."""
from pathlib import Path
import hashlib
import json
import subprocess
import zipfile
from .io import Error, ordinary, relative_name, read_limited, load, verify_files, file_hash

TEXT_SUFFIXES = {".py", ".ps1", ".md", ".json", ".csv", ".ts", ".js", ".css", ".html", ".toml"}

def _git(root: Path, *args: str) -> bytes:
    try:
        result = subprocess.run(["git", "--no-optional-locks", "-C", str(root), *args],
                                capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise Error("Git source inspection unavailable; no delivery fallback inside a checkout") from exc
    if result.returncode:
        raise Error("Git source inspection failed; a committed checkout is required")
    return result.stdout

def _blob(raw: bytes) -> str:
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest()

def source_snapshot(root: Path, *, delivery: bool = False) -> tuple[dict, dict[str, bytes]]:
    root = ordinary(root)
    payloads = {}
    normalized = []
    if (root / ".git").exists() and not delivery:
        ordinary(root / ".git")
        top = Path(_git(root, "rev-parse", "--show-toplevel").decode().strip()).resolve()
        if top != root.resolve():
            raise Error("Source root differs from Git worktree root")
        head = _git(root, "rev-parse", "HEAD").decode().strip()
        tree = _git(root, "rev-parse", "HEAD^{tree}").decode().strip()
        records = _git(root, "ls-tree", "-rz", "--full-tree", "HEAD").split(b"\0")
        total = 0
        names = set()
        for row in filter(None, records):
            header, raw_name = row.split(b"\t", 1)
            mode, kind, expected = header.decode("ascii").split()
            name = relative_name(raw_name.decode("utf-8"))
            if name.casefold() in names:
                raise Error("Case-insensitive source path collision")
            names.add(name.casefold())
            if mode not in ("100644", "100755") or kind != "blob":
                raise Error("Unsupported Git source entry: " + name)
            raw = read_limited(root / name, 16_000_000)
            if _blob(raw) != expected:
                # LF conversion is explicit and reported, never applied to binaries.
                text_file = Path(name).suffix in TEXT_SUFFIXES or name in (".gitattributes", ".gitignore")
                if not text_file or b"\0" in raw or _blob(raw.replace(b"\r\n", b"\n")) != expected:
                    raise Error("Working source differs from committed Git content: " + name)
                normalized.append(name)
            payloads[name] = raw
            total += len(raw)
            if total > 64_000_000 or len(payloads) > 2000:
                raise Error("Source snapshot exceeds budget")
        if _git(root, "rev-parse", "HEAD").decode().strip() != head:
            raise Error("Git HEAD changed during source inspection")
        scope = {"source_mode": "git", "head": head, "tree": tree,
                 "lf_normalized_paths": normalized,
                 "scope": "Tracked working content against HEAD; untracked files excluded, not full worktree cleanliness or authenticated provenance"}
    else:
        manifest = load(root / "SOURCE-MANIFEST.json", max_bytes=5_000_000)
        if manifest.get("schema") != "bible3d.source-manifest/1":
            raise Error("Unsupported source manifest")
        verify_files(root, manifest["files"], max_total=64_000_000)
        for entry in manifest["files"]:
            payloads[entry["path"]] = read_limited(root / entry["path"], 16_000_000)
            if hashlib.sha256(payloads[entry["path"]]).hexdigest() != entry["sha256"]:
                raise Error("Source changed while capturing snapshot")
        scope = {"source_mode": "delivery", "scope": "Declared delivery bytes; no Git or author authentication"}
    if not payloads:
        raise Error("Empty source inventory")
    return {"status": "PASS", "files": len(payloads), **scope}, payloads

def bundle(root: Path, recipe: dict, out: Path) -> dict:
    from .io import digest
    report, payloads = source_snapshot(root)
    out = ordinary(out)
    if out.is_relative_to(ordinary(root)):
        raise Error("Portable output must be outside product source")
    # Only an inspected tracked/declared inventory is exported. No folder sweep,
    # untracked credentials, caches, extra scripts or arbitrary symlink payloads.
    payloads.pop("SOURCE-MANIFEST.json", None)
    payloads["recipes/selected.json"] = (json.dumps(recipe, indent=2, ensure_ascii=False) + "\n").encode()
    entries = [{"path": name, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
               for name, data in sorted(payloads.items())]
    manifest = {"schema": "bible3d.source-manifest/1", "files": entries}
    payloads["SOURCE-MANIFEST.json"] = (json.dumps(manifest, indent=2) + "\n").encode()
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        with zipfile.ZipFile(out, "x", zipfile.ZIP_DEFLATED) as archive:
            for name, data in sorted(payloads.items()):
                archive.writestr("Bible3D-Portable/" + relative_name(name), data)
    except FileExistsError as exc:
        raise Error("Refusing to overwrite portable bundle") from exc
    with zipfile.ZipFile(out) as archive:
        if archive.testzip() is not None or set(archive.namelist()) != {"Bible3D-Portable/" + n for n in payloads}:
            raise Error("Portable archive inventory failure")
        for name, expected in payloads.items():
            if archive.read("Bible3D-Portable/" + name) != expected:
                raise Error("Portable archive bytes differ from captured source")
    return {"status": "PASS", "path": str(out), "sha256": file_hash(out),
            "recipe_sha256": digest(recipe), "source": report,
            "blender": "External executable required; not bundled"}
