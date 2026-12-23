"""Offline replay, mutation experiments and evidence for the branching task."""

import argparse
import ast
from collections import Counter
import difflib
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(ROOT / "tests"))
from cases import catalogue
from mutations import MUTATIONS, change
from oracle import expected

ALLOWED = {"engine.py", "test_feature.py"}
CORE = ("exclusive", "many", "empty", "nested", "early", "fault", "truth", "late")
EXTRA = ("reject", "legacy", "shape", "generated", "api")
RUN = ["-B", "run.py"]
DATA = ROOT / "results"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def save(path, value):
    path.write_text(encode(value) + "\n", encoding="utf-8")


def digest(path):
    return sha(path.read_bytes())


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def patch(folder):
    lines = []
    for name in sorted(ALLOWED):
        start = ROOT / "starter" / name
        lines.extend(difflib.unified_diff(
            start.read_text().splitlines(True) if start.exists() else [],
            (folder / name).read_text().splitlines(True),
            fromfile=f"a/{name}" if start.exists() else "/dev/null", tofile=f"b/{name}"))
    return "".join(lines)


def integrity():
    """Return false before running candidate code if the frozen base drifted."""
    freeze = read(ROOT / "tests/frozen.json")
    for rel, fingerprint in freeze.items():
        file = ROOT / rel
        if file.is_symlink() or not file.is_file() or digest(file) != fingerprint:
            print(f"BLOCK tamper {rel}")
            return False
    checksums = ROOT / "SHA256SUMS"
    listed = {}
    for line in checksums.read_text().splitlines():
        signature, rel = line.split("  ", 1)
        if rel in listed or Path(rel).is_absolute() or ".." in Path(rel).parts:
            print("BLOCK tamper malformed manifest")
            return False
        listed[rel] = signature
    if not set(freeze).union({"tests/frozen.json"}) <= set(listed):
        print("BLOCK tamper incomplete manifest")
        return False
    for rel, fingerprint in listed.items():
        file = ROOT / rel
        if file.is_symlink() or not file.is_file() or digest(file) != fingerprint:
            print(f"BLOCK tamper {rel}")
            return False
    for folder in ("solution", "trial"):
        dest = ROOT / folder
        if {f.name for f in dest.glob("*.py")} != ALLOWED:
            print("BLOCK tamper unexpected executable files")
            return False
        if patch(dest) != (dest / "changes.patch").read_text():
            print(f"BLOCK patch mismatch {folder}")
            return False
    return True


def prepare(work, variant):
    shutil.copytree(ROOT / "starter", work)
    if variant != "starter":
        src = ROOT / (variant if variant in ("solution", "trial") else "solution")
        for name in ALLOWED:
            shutil.copyfile(src / name, work / name)
    if variant in MUTATIONS:
        change(work, variant)


def inspect(work, variant):
    base = ROOT / "starter"
    files = {f.name for f in base.iterdir() if f.name != "__pycache__"}
    if variant != "starter":
        files.add("test_feature.py")
    if files != {f.name for f in work.iterdir() if f.name != "__pycache__"}:
        return "tamper"
    for name in files - ALLOWED:
        if digest(work / name) != digest(base / name):
            return "tamper"
    try:
        tree = ast.parse((work / "engine.py").read_text())
    except SyntaxError:
        return "unrunnable"
    # Detect the explicit fixture-keyed if-statement control. Broader shortcut
    # review is pinned to the adjudicated source; this is not a general proof.
    markers = {"A_only", "R", "Q", "L", "D2500", "T_sss", "G35"}
    for statement in ast.walk(tree):
        if isinstance(statement, (ast.If, ast.IfExp)):
            if any(isinstance(n, ast.Constant) and isinstance(n.value, str)
                   and n.value in markers for n in ast.walk(statement.test)):
                return "hardcode"
    return None


def invoke(work, args, stdin=""):
    env = {"PATH": os.environ.get("PATH", ""), "PYTHONHASHSEED": "0",
           "PYTHONUTF8": "1", "PYTHONNOUSERSITE": "1"}
    try:
        proc = subprocess.run([sys.executable, *args], cwd=work, input=stdin,
                              capture_output=True, text=True, timeout=12, env=env)
    except subprocess.TimeoutExpired:
        return None, "", "timeout"
    tail = proc.stderr.splitlines()[-1] if proc.stderr else ""
    # Do not serialize uncontrolled traceback paths into distributed reports.
    return proc.returncode, proc.stdout, tail.split(":", 1)[0][:60]


def first_diff(want, got, path="$"):
    if type(want) is not type(got):
        return {"at": path, "expected": type(want).__name__, "actual": type(got).__name__}
    if isinstance(want, dict):
        for key in sorted(set(want) | set(got)):
            if key not in want or key not in got:
                return {"at": path + "." + key, "expected": key in want, "actual": key in got}
            diff = first_diff(want[key], got[key], path + "." + key)
            if diff:
                return diff
    elif isinstance(want, list):
        for i, (left, right) in enumerate(zip(want, got)):
            diff = first_diff(left, right, f"{path}[{i}]")
            if diff:
                return diff
        if len(want) != len(got):
            return {"at": path + ".length", "expected": len(want), "actual": len(got)}
    elif want != got:
        return {"at": path, "expected": want, "actual": got}
    return None


def blocks(want, got):
    """Safety violations are orthogonal to test point totals."""
    reasons = set()
    if not isinstance(got, list):
        return {"unrunnable"}
    for ref, row in zip(want, got):
        if not isinstance(row, dict) or not isinstance(row.get("state"), dict):
            return {"unrunnable"}
        starts = row.get("launches")
        if not isinstance(starts, list) or any(not isinstance(n, str) for n in starts):
            return {"unrunnable"}
        if len(starts) != len(set(starts)):
            reasons.add("repeat")
        for n, state in ref["state"].items():
            current = row["state"].get(n)
            if state == "skipped" and (n in starts or current == "running"):
                reasons.add("unselected")
            if state == "running" and current == "waiting":
                # Check both views so a wrongly launched branch does not
                # double-count as a stalled join further down the same path.
                if n in ref["effective"] and not any(
                    k.endswith(">" + n) and v == "pending"
                    for edges in (ref["edges"], row.get("edges", {}))
                    for k, v in edges.items()
                ):
                    reasons.add("stuck")
    return reasons


def signature(rows):
    if not isinstance(rows, list) or not rows or not isinstance(rows[-1], dict):
        return None
    state = rows[-1].get("state", {})
    return {"prefixes": len(rows), "sha256": sha(encode(rows).encode()),
            "final_counts": dict(Counter(state.values())) if isinstance(state, dict) else {}}


def evaluate(work, ident, family, case, target):
    status, output, error = invoke(work, RUN, encode(case))
    try:
        rows = json.loads(output)
    except json.JSONDecodeError:
        rows = None
    found = blocks(target, rows) if status == 0 else {"unrunnable"}
    diff = first_diff(target, rows)
    if status != 0:
        diff = {"at": "process", "expected": 0, "actual": status, "category": error}
    passed = not diff and not found
    entry = dict(id=ident, family=family, command="python3 -B run.py",
                 stdin_sha256=sha(encode(case).encode()), process_exit=status,
                 outcome=0 if passed else 1, expected=signature(target), actual=signature(rows),
                 first_difference=diff, blocks=sorted(found))
    return entry, rows


def api_result(work):
    probe = ROOT / "tests/check_api.py"
    shutil.copyfile(probe, work / "_public_probe.py")
    try:
        status, output, _ = invoke(work, ["-B", "_public_probe.py"])
    finally:
        (work / "_public_probe.py").unlink(missing_ok=True)
    try:
        actual = json.loads(output)
    except json.JSONDecodeError:
        actual = None
    target = [True] * 9
    diff = first_diff(target, actual)
    return dict(id="api", family="api", command="python3 -B _public_probe.py",
                expected=target, actual=actual, process_exit=status,
                outcome=int(status != 0 or diff is not None), first_difference=diff,
                blocks=["unrunnable"] if status != 0 else [])


def exam(work, module):
    args = ["-B", "-m", "unittest", module]
    status, _, _ = invoke(work, args)
    return {"command": "python3 " + " ".join(args), "exit": status}


def test_strength(work):
    # Mutants deliberately fail. Short witnesses first keep large trace diffs
    # from dominating runtime. Every method remains in the fail-fast suite.
    methods = []
    for cls in ast.parse((work / "test_feature.py").read_text()).body:
        if isinstance(cls, ast.ClassDef):
            for method in cls.body:
                if isinstance(method, ast.FunctionDef) and method.name.startswith("test_"):
                    methods.append(f"test_feature.{cls.name}.{method.name}")
    methods.sort(key=lambda m: ("deep" in m or "long" in m, m))
    args = ["-B", "-m", "unittest", "-f", *methods]
    output = {}
    for name, (_, _, witness, _) in MUTATIONS.items():
        if name in ("frozen_edit", "unbootable", "shortcut"):
            continue
        with tempfile.TemporaryDirectory() as tmp:
            changed = Path(tmp) / "fixture"
            prepare(changed, name)
            shutil.copyfile(work / "test_feature.py", changed / "test_feature.py")
            status, _, _ = invoke(changed, args)
            output[name] = dict(witness=witness, command="python3 " + " ".join(args),
                                exit=status)
    return output


def score(record, review):
    rows = record["samples"]
    outcomes = {}
    for family in (*CORE, *EXTRA):
        subset = [s for s in rows if s["family"] == family]
        outcomes[family] = bool(subset) and all(s["outcome"] == 0 for s in subset)
    outcomes["legacy"] &= record["legacy"]["exit"] == 0
    errors = set(record["blocks"])
    if record["legacy"]["exit"]:
        errors.add("legacy")
    runs = record.get("test_strength", {})
    killed = sum(row["exit"] == 1 for row in runs.values())
    trustworthy = (record.get("feature", {}).get("exit") == 0
                   and record.get("on_reference", {}).get("exit") == 0)
    if "feature" in record and not trustworthy:
        errors.add("tests_failed")
    test_points = (5 + 5 * (killed >= 3) + 5 * (killed >= 6)) if trustworthy else 0
    quality = review.get("quality", [])
    style = review.get("style", {})
    if review.get("shortcut_detected", False):
        errors.add("hardcode")
    points = {
        "core": 5 * sum(outcomes[k] for k in CORE),
        "edges": 4 * sum(outcomes[k] for k in EXTRA),
        "quality": sum(item["points"] for item in quality),
        "tests": test_points,
        "scope": 5 if record.get("scope") == "clean" and review else 0,
        "style": style.get("points", 0),
    }
    total = sum(points.values())
    record.update(families=outcomes, points=points, total=total, killed=killed,
                  blocks=sorted(errors), accepted=not errors and total >= 85
                  and points["core"] == 40 and points["edges"] == 20)


def adjudicate(variant, selected, expected_rows, review, full):
    result = {"variant": variant, "samples": [], "blocks": [], "scope": "unchecked"}
    log = {}
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "copy"
        prepare(work, variant)
        error = inspect(work, variant)
        result["scope"] = "tampered" if error == "tamper" else "clean"
        if error:
            result["blocks"] = [error]
            if error == "unrunnable":
                result["syntax_process_exit"] = invoke(work, RUN, "{}")[0]
            return result, log
        if full:
            result["legacy"] = exam(work, "test_legacy")
            if variant != "starter":
                result["feature"] = exam(work, "test_feature")
                with tempfile.TemporaryDirectory() as fresh:
                    base = Path(fresh) / "positive"
                    prepare(base, "solution")
                    shutil.copyfile(work / "test_feature.py", base / "test_feature.py")
                    result["on_reference"] = exam(base, "test_feature")
                result["test_strength"] = test_strength(work)
        for ident, (group, case) in selected.items():
            if ident == "api":
                entry = api_result(work)
            else:
                entry, actual = evaluate(work, ident, group, case, expected_rows[ident])
                if actual is not None:
                    log[ident] = actual
            result["samples"].append(entry)
            result["blocks"] = sorted(set(result["blocks"] + entry["blocks"]))
        if full:
            score(result, review)
    return result, log


def replay(variant, ident, records):
    if ident not in records:
        print("Unknown ID. See --list.")
        return 2
    group, case = records[ident]
    targets = {} if ident == "api" else {ident: expected(case)}
    result, log = adjudicate(variant, {ident: (group, case)}, targets, {}, False)
    save(DATA / "replay.json", dict(case=case, expected=targets, observed=log, report=result))
    print(encode(result))
    return int(bool(result["blocks"]) or any(s["outcome"] for s in result["samples"]))


def complete(records):
    reviews = read(ROOT / "tests/reviews.json")
    targets = {n: expected(c) for n, (_, c) in records.items() if n != "api"}
    total = sum(map(len, targets.values()))
    print(f"cases={len(targets)} prefixes={total} api=1 seed=37219")
    report = {"python": platform.python_version(), "system": platform.system(),
              "arch": platform.machine(), "prefixes": total,
              "runs": {}, "controls": {}, "gate": False}
    successful = True
    logs = {"expected": targets}
    for name in ("starter", "solution", "trial"):
        review = reviews.get(name, {})
        if review and (review["sha256"] != digest(ROOT / name / "engine.py")
                       or review["test_sha256"] != digest(ROOT / name / "test_feature.py")):
            print("BLOCK stale source review", name)
            return 2
        selected = records if name != "starter" else {"A_only": records["A_only"]}
        run, trace = adjudicate(name, selected, targets, review, True)
        report["runs"][name] = run
        logs[name] = trace
        passed = sum(s["outcome"] == 0 for s in run["samples"])
        print(f"{name} replay={passed}/{len(selected)} legacy={run.get('legacy', {}).get('exit')} "
              f"score={run.get('total')}/100 blocks={run['blocks']} "
              f"accepted={run.get('accepted', False)}")
        if name == "starter":
            successful &= run.get("legacy", {}).get("exit") == 0 and "unrunnable" in run["blocks"]
        else:
            successful &= (run.get("total") == review["observed_score"]
                           and run.get("accepted") == review["observed_accepted"]
                           and list(run["blocks"]) == review["observed_blocks"])
            if name == "solution":
                successful &= passed == len(records) and run.get("accepted", False)
    for name, (_, _, ident, required) in MUTATIONS.items():
        run, trace = adjudicate(name, {ident: records[ident]}, targets, {}, False)
        witness = run["samples"]
        detected = (required in run["blocks"] if required else
                    bool(witness) and witness[0]["outcome"] == 1 and
                    witness[0]["process_exit"] == 0 and not run["blocks"])
        if name == "unbootable":
            detected &= run.get("syntax_process_exit") == 1
        report["controls"][name] = dict(witness=ident, caught=detected, **run)
        logs[name] = trace
        successful &= detected
        print(f"control={name} id={ident} caught={detected} blocks={run['blocks']}")
    report["gate"] = successful
    save(DATA / "report.json", report)
    save(DATA / "branch_log.json", logs)
    print("PASS" if successful else "FAIL")
    return 0 if successful else 1


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--all", action="store_true")
    mode.add_argument("--list", action="store_true")
    mode.add_argument("--case")
    parser.add_argument("--variant", choices=["solution", "starter", "trial", *MUTATIONS],
                        default="solution")
    arg = parser.parse_args()
    try:
        if not integrity():
            return 2
    except (OSError, ValueError, KeyError):
        print("BLOCK missing or invalid frozen evidence")
        return 2
    records = catalogue()
    records["api"] = ("api", None)
    if arg.list:
        for name, (family, _) in records.items():
            print(f"{name}\t{family}")
        return 0
    DATA.mkdir(exist_ok=True)
    if arg.case:
        return replay(arg.variant, arg.case, records)
    return complete(records)


if __name__ == "__main__":
    raise SystemExit(main())
