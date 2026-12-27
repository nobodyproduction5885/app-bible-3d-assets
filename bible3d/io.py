"""Bounded JSON, stable identities, and portable no-clobber file operations."""
from __future__ import annotations
import hashlib
import json
import math
import os
from pathlib import Path, PurePosixPath
import re
import stat
from typing import Any

class Error(ValueError):
    """Expected validation / operational error; safe for a concise CLI result."""

def _pairs(items: list[tuple[str, Any]]) -> dict:
    result = {}
    for key, value in items:
        if key in result:
            raise Error(f"Duplicate JSON key: {key}")
        result[key] = value
    return result

def _constant(value: str) -> None:
    raise Error(f"Non-finite JSON number: {value}")

def read_limited(path: str | Path, max_bytes: int) -> bytes:
    """Read regular file bytes once, enforcing the budget before and during I/O."""
    if type(max_bytes) is not int or max_bytes < 1:
        raise Error("Invalid file read budget")
    p = ordinary(Path(path))
    if not p.is_file() or p.stat().st_size > max_bytes:
        raise Error(f"Missing or oversized file: {p.name}")
    with p.open("rb") as stream:
        raw = stream.read(max_bytes + 1)
    if len(raw) > max_bytes:
        raise Error(f"File grew beyond read budget: {p.name}")
    return raw

def load(path: str | Path, max_bytes: int = 2_000_000) -> Any:
    p = Path(path)
    try:
        value = json.loads(read_limited(p, max_bytes).decode("utf-8"),
                           object_pairs_hook=_pairs, parse_constant=_constant)
        # JSON numeric overflow (1e400) does not pass through parse_constant.
        canonical(value)
        return value
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise Error(f"Invalid UTF-8 JSON: {p.name}: {exc}") from exc

def canonical(value: Any) -> bytes:
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                          separators=(",", ":")).encode("utf-8")
    except (ValueError, TypeError, RecursionError) as exc:
        raise Error(f"Cannot canonicalize record: {exc}") from exc

def digest(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()

def file_hash(path: str | Path) -> str:
    h = hashlib.sha256()
    with ordinary(Path(path)).open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def ordinary(path: Path) -> Path:
    """Reject symlink/reparse parents, including ancestors of a new destination."""
    path = path.absolute()
    for p in (path, *path.parents):
        try:
            info = p.lstat()
        except FileNotFoundError:
            continue
        # is_junction() is unavailable in supported Python 3.11. Reject all
        # Windows reparse points instead of silently following those paths.
        reparse = getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)
        if stat.S_ISLNK(info.st_mode) or reparse:
            raise Error(f"Symbolic links / reparse points are not supported: {p}")
    return path

def relative_name(name: str) -> str:
    if not isinstance(name, str) or not name or len(name) > 240:
        raise Error("Invalid portable path")
    if "\\" in name or ":" in name or "\0" in name or not name.isascii():
        raise Error("Non-portable path")
    p = PurePosixPath(name)
    if p.is_absolute() or str(p) != name or any(x in (".", "..", "") for x in name.split("/")):
        raise Error("Escaping or ambiguous path")
    for part in p.parts:
        if part.endswith((" ", ".")) or not re.fullmatch(r"[A-Za-z0-9_.-]+", part):
            raise Error("Unsafe path component")
        if part.split(".")[0].upper() in {"CON", "PRN", "AUX", "NUL", *[f"COM{i}" for i in range(1,10)], *[f"LPT{i}" for i in range(1,10)]}:
            raise Error("Reserved Windows path component")
    return name

def under(root: Path, name: str) -> Path:
    return ordinary(ordinary(root) / relative_name(name))

def fresh_dir(path: str | Path) -> Path:
    p = ordinary(Path(path))
    if p.exists():
        raise Error(f"Output already exists; choose a new path: {p}")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.mkdir()
    return p

def write_bytes(path: Path, data: bytes) -> None:
    path = ordinary(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
    except FileExistsError as exc:
        raise Error(f"Refusing to overwrite: {path}") from exc

def write_json(path: Path, value: Any) -> None:
    canonical(value)  # Validate finite / serializable before opening an output.
    write_bytes(path, (json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8"))

def record_files(root: Path, names: list[str]) -> list[dict]:
    result = []
    seen = set()
    for name in sorted(names):
        relative_name(name)
        if name.casefold() in seen:
            raise Error("Duplicate case-insensitive artifact path")
        seen.add(name.casefold())
        p = under(root, name)
        if not p.is_file():
            raise Error(f"Missing artifact: {name}")
        result.append({"path": name, "bytes": p.stat().st_size, "sha256": file_hash(p)})
    return result

def verify_files(root: Path, entries: list[dict], max_total: int = 2_000_000_000) -> None:
    if not isinstance(entries, list) or not entries or len(entries) > 2000:
        raise Error("Invalid artifact inventory")
    seen, total = set(), 0
    for row in entries:
        if not isinstance(row, dict) or set(row) != {"path", "bytes", "sha256"}:
            raise Error("Malformed inventory record")
        name = relative_name(row["path"])
        if name.casefold() in seen:
            raise Error("Duplicate artifact identity")
        seen.add(name.casefold())
        size = row["bytes"]
        if type(size) is not int or size < 1 or not isinstance(row["sha256"], str) or not re.fullmatch(r"[a-f0-9]{64}", row["sha256"]):
            raise Error("Invalid artifact length/hash")
        total += size
        if total > max_total:
            raise Error("Artifact inventory exceeds resource limit")
        p = under(root, name)
        if not p.is_file() or p.stat().st_size != size or file_hash(p) != row["sha256"]:
            raise Error(f"Artifact identity mismatch: {name}")
