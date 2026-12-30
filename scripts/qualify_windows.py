"""Optional local qualification. No downloads or automatic installation."""
from pathlib import Path
import argparse
import importlib.util
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bible3d.io import Error, fresh_dir, load, ordinary, write_json
from bible3d.process import probe
from bible3d.source import source_snapshot


def preflight(expected_head, out):
    if ordinary(out).resolve().is_relative_to(ROOT):
        raise Error("Choose an output outside the checkout")
    source = source_snapshot(ROOT)[0]
    if source.get("source_mode") != "git" or source.get("head") != expected_head:
        raise Error("Unexpected source revision")
    check = subprocess.run(["git", "--no-optional-locks", "status", "--porcelain",
                            "--untracked-files=all"], cwd=ROOT, capture_output=True, timeout=30)
    if check.returncode or check.stdout:
        raise Error("DIRTY_WORKTREE or unavailable status")
    return source


def check_prerequisite(blender, browser):
    try:
        tool = {**probe(blender), "status": "AVAILABLE"}
    except (Error, OSError, subprocess.SubprocessError) as exc:
        tool = {"status": "BLOCKED", "reason": str(exc)}
    edge = "AUTO_DISCOVER_EDGE"
    if browser:
        edge = "AVAILABLE" if Path(browser).is_absolute() and Path(browser).is_file() else "BLOCKED"
    return {"blender": tool, "browser_executable": {"status": edge},
            "playwright": {"status": "AVAILABLE" if importlib.util.find_spec("playwright") else "BLOCKED"}}


def run_stage(name, args, root, timeout):
    row = {"name": name, "status": "FAIL"}
    try:
        with (root / (name + ".log")).open("xb") as log:
            child = subprocess.run([sys.executable, "-B", *args], cwd=ROOT, stdout=log,
                                   stderr=subprocess.STDOUT, timeout=timeout)
        filename, schema = (("review-qualification.json", "bible3d.live-review/1") if name == "edge"
                            else ("qualification.json", "bible3d.qualification/1"))
        result = load(root / name / filename)
        if not isinstance(result, dict) or result.get("schema") != schema:
            raise Error("Unexpected child schema")
        row["exit_code"] = child.returncode
        if result.get("status") == "PASS" and child.returncode == 0:
            row["status"] = "PASS"
        elif result.get("status") == "BLOCKED" and child.returncode != 0:
            row["status"] = "BLOCKED"
        else:
            row["reason"] = "Child failed or exit code disagrees with receipt"
    except subprocess.TimeoutExpired:
        row.update(reason="TIMEOUT", process_cleanup="subprocess timeout; descendant cleanup NOT_ESTABLISHED")
    except (OSError, ValueError, Error) as exc:
        row["reason"] = "RECEIPT_INVALID " + str(exc)
    return row


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-head", required=True)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--blender")
    parser.add_argument("--browser")
    args = parser.parse_args(argv)
    try:
        path = ordinary(args.out).absolute()
        before = preflight(args.expected_head, path)
        root = fresh_dir(path)
    except (Error, OSError, subprocess.SubprocessError) as exc:
        print(exc, file=sys.stderr)
        return 2
    tools = check_prerequisite(args.blender, args.browser)
    rows = []
    for name, options, deps in [
        ("source", ["--source-only"], []),
        ("blender", ["--blender", args.blender] if args.blender else [], ["blender"]),
        ("edge", ["--browser", args.browser] if args.browser else [], ["playwright", "browser_executable"]),
    ]:
        missing = [key for key in deps if tools[key]["status"] == "BLOCKED"]
        if rows and rows[0]["status"] != "PASS":
            missing.append("source")
        if missing:
            rows.append({"name": name, "status": "BLOCKED", "requires": missing})
            continue
        script = "scripts/qualify_review.py" if name == "edge" else "scripts/qualify_blender.py"
        rows.append(run_stage(name, [script, "--out", str(root / name), *options], root, 5400))
    try:
        if preflight(args.expected_head, root) != before:
            raise Error("Source changed during qualification")
    except (Error, OSError, subprocess.SubprocessError) as exc:
        rows.append({"name": "postflight", "status": "FAIL", "reason": str(exc)})
    states = {row["status"] for row in rows}
    status = "PASS" if states == {"PASS"} else "FAIL" if "FAIL" in states else "INCOMPLETE"
    write_json(root / "qualification.json", {
        "status": status, "source": before, "stages": rows, "prerequisites": tools,
        "human_visual_historical_rights": "NOT_RUN", "publication": "NOT_AUTHORIZED"})
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
