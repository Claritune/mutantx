"""End-to-end tests for skills/mutate/runner.py.

Each test builds a small throwaway git repo in a temp dir, adds mutants the way the
skill does (JSON on stdin), runs them and checks the outcome per mutant.

    python3 -m pytest tests -q            # all languages whose toolchain is installed
"""

import json
import os
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

RUNNER = Path(__file__).resolve().parents[1] / "skills" / "mutate" / "runner.py"


@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "mutantx-home"
    monkeypatch.setenv("MUTANTX_HOME", str(h))
    return h


def make_repo(root: Path, files: dict):
    root.mkdir(parents=True, exist_ok=True)
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(text).lstrip("\n"))
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}
    for cmd in (["git", "init", "-q", "-b", "main"], ["git", "add", "-A"], ["git", "commit", "-qm", "init"]):
        subprocess.run(cmd, cwd=root, check=True, env=env)
    return root


def run(repo, *args, stdin=None, ok=True):
    res = subprocess.run([sys.executable, str(RUNNER), *args], cwd=repo, input=stdin,
                         capture_output=True, text=True)
    try:
        data = json.loads(res.stdout)
    except json.JSONDecodeError:
        raise AssertionError(f"non-JSON output:\n{res.stdout}\n{res.stderr}")
    if ok:
        assert res.returncode == 0, (data, res.stderr)
    return data


def add(repo, file, mutants, **extra):
    return run(repo, "add", stdin=json.dumps({"file": file, "mutants": mutants, **extra}))


def statuses(repo):
    data = run(repo, "where")
    results = json.loads((Path(data["checkout"]) / "results.json").read_text())
    return results


def by_desc(repo, add_result, mutants):
    """Map each mutant's description to its run status."""
    ids = add_result["results"][0]["accepted"]
    res = statuses(repo)
    return {m["description"]: res[i]["status"] for m, i in zip(mutants, ids)}


# ─── Python ──────────────────────────────────────────────────────────────────

PY_FILES = {
    "pyproject.toml": """
        [project]
        name = "calc"
    """,
    "src/calc/__init__.py": "",
    "src/calc/ops.py": """
        def clamp(x, lo, hi):
            if x < lo:
                return lo
            if x > hi:
                return hi
            return x


        def total(items):
            s = 0
            for price, qty in items:
                s += price * qty
            return s
    """,
    "tests/test_ops.py": """
        from calc.ops import clamp, total

        def test_clamp():
            assert clamp(5, 0, 10) == 5
            assert clamp(-1, 0, 10) == 0

        def test_total():
            assert total([(2, 3)]) == 6
    """,
}


def test_python_end_to_end(tmp_path, home):
    repo = make_repo(tmp_path / "py", PY_FILES)
    plan = run(repo, "plan")
    assert plan["language"] == "python"
    assert [f["path"] for f in plan["files"]] == ["src/calc/__init__.py", "src/calc/ops.py"] or \
        "src/calc/ops.py" in plan["needs_generation"]
    assert str(home) in plan["store"]

    muts = [
        {"line": 2, "original": "x < lo", "replacement": "x <= lo", "category": "relational_boundary",
         "description": "lower boundary"},                       # survives: no test at x == lo
        {"line": 5, "original": "return hi", "replacement": "return lo", "category": "return_value",
         "description": "upper returns lo"},                     # survives: upper branch untested
        {"line": 11, "original": "price * qty", "replacement": "price + qty",
         "category": "arithmetic_operator", "description": "mul to add"},   # killed
        {"line": 11, "original": "s +=", "replacement": "s -=", "description": "subtract"},  # killed
    ]
    bad = [
        {"line": 3, "original": "return  lo", "replacement": "return hi", "description": "not found"},
        {"line": 3, "original": "return lo", "replacement": "return lo:", "description": "syntax"},
        {"original": "return", "replacement": "yield", "description": "ambiguous"},
        {"line": 4, "original": "return", "replacement": "yield", "description": "tie"},  # lines 3 and 5
    ]
    a = add(repo, "src/calc/ops.py", muts + bad)
    assert a["accepted"] == 4, a
    reasons = [r["reason"] for r in a["results"][0]["rejected"]]
    assert "not found verbatim" in reasons[0]
    assert "not valid Python" in reasons[1]
    assert "occurs" in reasons[2]
    assert "ambiguous" in reasons[3]

    summary = run(repo, "run")
    assert summary["killed"] == 2 and summary["survived"] == 2, summary
    st = by_desc(repo, a, muts)
    assert st["mul to add"] == "killed" and st["lower boundary"] == "survived"

    # The user's checkout is never touched.
    assert subprocess.run(["git", "status", "--porcelain"], cwd=repo, capture_output=True,
                          text=True).stdout == ""

    # Second run: everything cached, nothing re-tested.
    again = run(repo, "run")
    assert again.get("note", "").startswith("All results are up to date")

    rep = run(repo, "report")
    assert len(rep["survivors_needing_analysis"]) == 2
    assert Path(rep["report_path"]).exists()

    # Mark one survivor equivalent, annotate the other: score changes, report renders analysis.
    s_ids = [s["id"] for s in rep["survivors_needing_analysis"]]
    ann = run(repo, "annotate", stdin=json.dumps({
        "mutants": [{"id": s_ids[0], "verdict": "equivalent", "why": "test reasons"},
                    {"id": s_ids[1], "verdict": "gap", "why": "untested branch", "test": "def test_x(): ..."}],
        "recommendations": ["Test clamp's upper bound."]}))
    assert ann["summary"]["equivalent"] == 1 and ann["still_needing_analysis"] == []
    text = Path(ann["report_path"]).read_text()
    assert "untested branch" in text and "Test clamp's upper bound." in text

    # Adding a test changes the fingerprint: results are re-tested and the gap closes.
    (repo / "tests/test_more.py").write_text(
        "from calc.ops import clamp\n\ndef test_hi():\n    assert clamp(11, 0, 10) == 10\n"
        "\ndef test_lo_edge():\n    assert clamp(0, 0, 10) == 0\n")
    third = run(repo, "run")
    assert third["survived"] == 0 and third["killed"] == 3, third


def test_python_since_scopes_to_changed_lines(tmp_path, home):
    repo = make_repo(tmp_path / "py", PY_FILES)
    subprocess.run(["git", "checkout", "-qb", "feature"], cwd=repo, check=True)
    ops = repo / "src/calc/ops.py"
    ops.write_text(ops.read_text() + "\n\ndef double(x):\n    return x * 2\n")
    plan = run(repo, "plan", "--since", "main")
    assert [f["path"] for f in plan["files"]] == ["src/calc/ops.py"]
    assert plan["files"][0]["changed_lines"] == [[14, 17]]


def test_interrupted_sandbox_is_repaired(tmp_path, home):
    repo = make_repo(tmp_path / "py", PY_FILES)
    run(repo, "plan")
    add(repo, "src/calc/ops.py", [{"line": 11, "original": "price * qty", "replacement": "price - qty",
                                   "description": "x"}])
    run(repo, "run")
    where = run(repo, "where")
    sb = Path(where["sandboxes"][0])
    # Simulate a crash that left a mutant applied.
    (sb / "src/calc/ops.py").write_text("garbage(")
    (sb / ".mutantx-applied").write_text("src/calc/ops.py")
    run(repo, "run", "--retest", "all")
    assert (sb / "src/calc/ops.py").read_text() == (repo / "src/calc/ops.py").read_text()


def test_timeout_kills_process_group(tmp_path, home):
    repo = make_repo(tmp_path / "py", {**PY_FILES, "src/calc/loop.py": """
        def spin(n):
            i = 0
            while i < n:
                i += 1
            return i
    """, "tests/test_loop.py": """
        from calc.loop import spin
        def test_spin():
            assert spin(3) == 3
    """})
    run(repo, "plan", "--files", "src/calc/loop.py")
    a = add(repo, "src/calc/loop.py", [{"line": 4, "original": "i += 1", "replacement": "i += 0",
                                        "description": "infinite loop"}])
    s = run(repo, "run", "--timeout", "3")
    assert s["timeout"] == 1 and s["score"] == 1.0
    # No orphaned pytest left spinning.
    ps = subprocess.run(["pgrep", "-f", "mutantx-home.*sandbox"], capture_output=True, text=True)
    assert ps.stdout.strip() == ""


def test_global_storage_keyed_by_remote(tmp_path, home):
    a = make_repo(tmp_path / "a", PY_FILES)
    b = tmp_path / "b"
    subprocess.run(["git", "clone", "-q", str(a), str(b)], check=True)
    for r in (a, b):
        subprocess.run(["git", "remote", "remove", "origin"], cwd=r, capture_output=True)
        subprocess.run(["git", "remote", "add", "origin", "git@github.com:Acme/Calc.git"], cwd=r, check=True)
    wa, wb = run(a, "where"), run(b, "where")
    assert wa["repo_store"] == wb["repo_store"]          # mutants shared between clones
    assert wa["checkout"] != wb["checkout"]              # sandboxes and results are not
    assert wa["identity"] == "remote:github.com/Acme/Calc"
    run(a, "plan")
    add(a, "src/calc/ops.py", [{"line": 11, "original": "price * qty", "replacement": "price - qty",
                                "description": "x"}])
    assert run(b, "plan")["cached_mutants"] == 1


# ─── TypeScript (node's built-in runner, no npm install needed) ──────────────

@pytest.mark.skipif(not shutil.which("node"), reason="node not installed")
def test_typescript_node_test_and_workspace_links(tmp_path, home):
    repo = make_repo(tmp_path / "ts", {
        "package.json": '{"name": "root", "private": true, "type": "module", "scripts": {"test": "node --test"}}\n',
        ".gitignore": "node_modules/\n",
        "packages/money/package.json": '{"name": "@acme/money", "type": "module", "main": "index.ts"}\n',
        "packages/money/index.ts": """
            export function cents(amount: number): number {
              return Math.round(amount * 100);
            }

            export function fmt(c: number, currency: string = "USD"): string {
              const sign = c < 0 ? "-" : "";
              return `${sign}${Math.abs(c) / 100} ${currency}`;
            }
        """,
        "test/money.test.ts": """
            import { test } from "node:test";
            import assert from "node:assert/strict";
            import { cents } from "@acme/money";

            test("cents", () => {
              assert.equal(cents(1.25), 125);
            });
        """,
    })
    # A workspace symlink like npm/pnpm create: node_modules/@acme/money -> ../../packages/money
    (repo / "node_modules/@acme").mkdir(parents=True)
    os.symlink("../../packages/money", repo / "node_modules/@acme/money")

    plan = run(repo, "plan")
    assert plan["language"] == "typescript"
    assert plan["config"]["test_cmd"] == "npm test"
    assert [f["path"] for f in plan["files"]] == ["packages/money/index.ts"]
    muts = [
        {"line": 2, "original": "amount * 100", "replacement": "amount * 10", "description": "scale"},
        {"line": 6, "original": 'c < 0 ? "-" : ""', "replacement": 'c <= 0 ? "-" : ""', "description": "sign"},
    ]
    a = add(repo, "packages/money/index.ts", muts)
    s = run(repo, "run")
    st = by_desc(repo, a, muts)
    # Killed only if the test imported the *sandbox* copy through the workspace link.
    assert st == {"scale": "killed", "sign": "survived"}, (st, s)
    sb = Path(run(repo, "where")["sandboxes"][0])
    link = sb / "node_modules/@acme/money"
    assert link.resolve() == (sb / "packages/money").resolve()


# ─── Go ──────────────────────────────────────────────────────────────────────

@pytest.mark.skipif(not shutil.which("go"), reason="go not installed")
def test_go_compile_errors_are_not_kills(tmp_path, home):
    repo = make_repo(tmp_path / "go", {
        "go.mod": "module example.com/rate\n\ngo 1.21\n",
        "rate/limit.go": """
            package rate

            import "errors"

            var ErrEmpty = errors.New("empty")

            func Allow(used, limit int) bool {
            	return used < limit
            }

            func Avg(xs []int) (int, error) {
            	if len(xs) == 0 {
            		return 0, ErrEmpty
            	}
            	sum := 0
            	for _, x := range xs {
            		sum += x
            	}
            	return sum / len(xs), nil
            }
        """,
        "rate/limit_test.go": """
            package rate

            import "testing"

            func TestAllow(t *testing.T) {
            	if !Allow(1, 5) || Allow(9, 5) {
            		t.Fatal("allow")
            	}
            }

            func TestAvg(t *testing.T) {
            	if v, _ := Avg([]int{2, 4}); v != 3 {
            		t.Fatal(v)
            	}
            }
        """,
    })
    plan = run(repo, "plan")
    assert plan["language"] == "go" and plan["config"]["quick_cmd"] == "go test -failfast ./{dir}"
    muts = [
        {"line": 8, "original": "used < limit", "replacement": "used <= limit", "description": "boundary"},
        {"line": 18, "original": "sum / len(xs)", "replacement": "sum / (len(xs) + 1)", "description": "avg"},
        {"line": 16, "original": "sum += x", "replacement": "sum += y", "description": "undefined var"},
        {"line": 13, "original": "return 0, ErrEmpty", "replacement": "return 0, nil", "description": "drop err"},
    ]
    a = add(repo, "rate/limit.go", muts)
    s = run(repo, "run")
    st = by_desc(repo, a, muts)
    assert st == {"boundary": "survived", "avg": "killed", "undefined var": "compile_error",
                  "drop err": "survived"}, (st, s)
    assert s["score"] == pytest.approx(1 / 3, abs=1e-3)


# ─── C++ (CMake + CTest) ─────────────────────────────────────────────────────

@pytest.mark.skipif(not (shutil.which("cmake") and shutil.which("ctest")), reason="cmake not installed")
def test_cpp_cmake_ctest_incremental(tmp_path, home):
    repo = make_repo(tmp_path / "cpp", {
        "CMakeLists.txt": """
            cmake_minimum_required(VERSION 3.20)
            project(stats CXX)
            set(CMAKE_CXX_STANDARD 17)
            enable_testing()
            add_library(stats src/stats.cpp)
            target_include_directories(stats PUBLIC include)
            add_executable(stats_test tests/stats_test.cpp)
            target_link_libraries(stats_test stats)
            add_test(NAME stats_test COMMAND stats_test)
        """,
        "include/stats.h": """
            #pragma once
            #include <vector>
            int max_of(const std::vector<int>& v);
            bool in_range(int x, int lo, int hi);
        """,
        "src/stats.cpp": """
            #include "stats.h"

            int max_of(const std::vector<int>& v) {
              int best = v[0];
              for (size_t i = 1; i < v.size(); ++i) {
                if (v[i] > best) best = v[i];
              }
              return best;
            }

            bool in_range(int x, int lo, int hi) {
              return x >= lo && x <= hi;
            }
        """,
        "tests/stats_test.cpp": """
            #include "stats.h"
            #include <cstdio>
            int main() {
              if (max_of({1, 7, 3}) != 7) { std::puts("max"); return 1; }
              if (!in_range(5, 0, 10)) { std::puts("range"); return 1; }
              return 0;
            }
        """,
    })
    plan = run(repo, "plan")
    assert plan["language"] == "cpp" and plan["config"]["setup_cmd"].startswith("cmake -S . -B build-mutantx")
    assert [f["path"] for f in plan["files"]] == ["src/stats.cpp"]
    muts = [
        {"line": 6, "original": "v[i] > best", "replacement": "v[i] < best", "description": "compare"},
        {"line": 12, "original": "x <= hi", "replacement": "x < hi", "description": "upper bound"},
        {"line": 4, "original": "int best = v[0];", "replacement": "int best = v[0]", "description": "no semicolon"},
        {"line": 12, "original": "x >= lo && x <= hi", "replacement": "x >= lo || x <= hi", "description": "or"},
    ]
    a = add(repo, "src/stats.cpp", muts)
    s = run(repo, "run")
    st = by_desc(repo, a, muts)
    assert st == {"compare": "killed", "upper bound": "survived", "no semicolon": "compile_error",
                  "or": "survived"}, (st, s)
    # The restore after each mutant must trigger a rebuild; re-testing must give identical results.
    s2 = run(repo, "run", "--retest", "all")
    assert by_desc(repo, a, muts) == st, s2


def test_parallel_jobs_and_retest_survivors(tmp_path, home):
    repo = make_repo(tmp_path / "py", PY_FILES)
    run(repo, "plan")
    muts = [
        {"line": 2, "original": "x < lo", "replacement": "x <= lo", "description": "lower boundary"},
        {"line": 5, "original": "return hi", "replacement": "return lo", "description": "upper returns lo"},
        {"line": 11, "original": "price * qty", "replacement": "price + qty", "description": "mul to add"},
        {"line": 11, "original": "s +=", "replacement": "s -=", "description": "subtract"},
        {"line": 12, "original": "return s", "replacement": "return 0", "description": "return zero"},
    ]
    a = add(repo, "src/calc/ops.py", muts)
    s = run(repo, "run", "--jobs", "2")
    assert s["killed"] == 3 and s["survived"] == 2, s
    assert len(run(repo, "where")["sandboxes"]) == 2
    # Touch an unrelated file: with --retest survivors only the 2 survivors run again.
    (repo / "README.md").write_text("hi\n")
    s2 = run(repo, "run", "--retest", "survivors")
    assert s2["killed"] == 3 and s2["survived"] == 2 and s2["not_run"] == 0, s2
    prog = json.loads((Path(run(repo, "where")["checkout"]) / "progress.json").read_text())
    assert prog["total"] == 2


# ─── Crash classification ────────────────────────────────────────────────────

def _runner_module():
    import importlib.util
    spec = importlib.util.spec_from_file_location("mx_runner", RUNNER)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("code,out,expected", [
    (1, "FAILED test_add - assert 4 == 5", None),                                  # ordinary failure
    (139, "", "SIGSEGV"),                                                         # shell: 128 + 11
    (-11, "", "SIGSEGV"),                                                         # exec'd directly
    (134, "test_runner: test.cpp:14: Assertion failed: (approx(x, 5))", None),    # assert() abort
    (2, "Assertion `x == 5' failed.\nmake: *** [test] Abort trap: 6", None),      # glibc assert via make
    (134, "Assertion failed: (p)\nAddressSanitizer: heap-buffer-overflow", "AddressSanitizer"),
    (8, "1/1 Test #1: calc ....***Exception: SegFault  0.01 sec", "SegFault"),     # CTest
    (2, "make: *** [test] Segmentation fault: 11", "Segmentation fault"),
    (1, "panic: runtime error: invalid memory address or nil pointer dereference", "panic: runtime error"),
    (1, "--- FAIL: TestX (0.00s)\n    x_test.go:9: got 1", None),
    (134, "libc++abi: terminating due to uncaught exception of type std::invalid_argument", None),
    (134, "terminate called after throwing an instance of 'std::out_of_range'", None),
])
def test_crash_classification(code, out, expected):
    assert _runner_module().crash_signal(code, out) == expected


# ─── Demo projects (demos/) as fixtures ──────────────────────────────────────

DEMOS = Path(__file__).resolve().parents[1] / "demos"


def demo_repo(tmp_path, name):
    files = {str(p.relative_to(DEMOS / name)): p.read_text()
             for p in (DEMOS / name).rglob("*") if p.is_file() and p.suffix != ".o" and p.name != "test_runner"}
    root = tmp_path / name
    root.mkdir()
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    return make_repo(root, {})


@pytest.mark.skipif(not (shutil.which("make") and shutil.which("c++")), reason="make or c++ not installed")
def test_demo_cpp_asserts_are_kills_and_crashes_are_flagged(tmp_path, home):
    repo = demo_repo(tmp_path, "cpp")
    plan = run(repo, "plan", "--files", "calculator.cpp", "--test-cmd", "make test")
    assert plan["language"] == "cpp"
    muts = [
        {"original": "return a + b;", "replacement": "return a - b;", "description": "add subtracts"},
        {"original": "return a * b;", "replacement": "return *(volatile double *)0;",
         "description": "multiply dereferences null"},
        {"original": "if (value < min_val)", "replacement": "if (value <= min_val)",
         "description": "clamp lower boundary"},                  # clamp() has no tests
    ]
    a = add(repo, "calculator.cpp", muts)
    assert a["accepted"] == 3, a
    summary = run(repo, "run")
    res = statuses(repo)
    ids = a["results"][0]["accepted"]
    add_res, crash_res, clamp_res = (res[i] for i in ids)
    assert add_res["status"] == "killed" and "crashed" not in add_res, add_res   # assert() abort
    assert crash_res["status"] == "killed" and crash_res.get("crashed"), crash_res
    assert clamp_res["status"] == "survived"
    assert summary["crashed"] == 1 and summary["scored"] == 3
    report = Path(run(repo, "report")["report_path"]).read_text()
    assert "Crashed (counted in killed)" in report and "(crashed:" in report
    assert "of 3 scored" in report and "treat this as a sample" in report


def test_demo_python_capture_manual_mutant(tmp_path, home):
    repo = demo_repo(tmp_path, "python")
    run(repo, "plan", "--files", "calculator.py")
    calc = repo / "calculator.py"
    original = calc.read_bytes()

    # Hand-write a bug in the working tree, then capture it.
    calc.write_text(original.decode().replace("return (value / total) * 100", "return (value / total) * 10"))
    cap = run(repo, "capture", "-d", "percentage off by 10x")
    assert cap["captured"] == 1, cap
    assert "git restore calculator.py" in cap["next"]
    assert calc.read_bytes() != original            # the runner never touches the checkout
    assert run(repo, "capture")["results"][0]["error"] == "already captured"

    subprocess.run(["git", "restore", "calculator.py"], cwd=repo, check=True)
    plan = run(repo, "plan", "--files", "calculator.py")
    assert plan["files"][0]["state"] == "manual-only"
    assert "calculator.py" in plan["needs_generation"]

    a = add(repo, "calculator.py", [{"original": "return a + b", "replacement": "return a - b",
                                     "description": "add subtracts"}])
    assert a["accepted"] == 1
    assert run(repo, "plan", "--files", "calculator.py")["files"][0]["state"] == "cached"
    run(repo, "run")
    res = statuses(repo)
    manual_id = cap["results"][0]["id"]
    assert res[manual_id]["status"] == "survived"     # percentage() has no tests
    assert res[a["results"][0]["accepted"][0]]["status"] == "killed"

    # --regen drops generated mutants but keeps hand-written ones.
    plan = run(repo, "plan", "--files", "calculator.py", "--regen")
    assert plan["files"][0]["state"] == "manual-only" and plan["files"][0]["mutants"] == 1
    assert calc.read_bytes() == original


def test_mixed_repo_detects_from_selected_files(tmp_path, home):
    """files= picks the language and the nearest project folder above the selected files."""
    files = {f"demos/{p.relative_to(DEMOS)}": p.read_text()
             for p in DEMOS.rglob("*") if p.is_file() and p.suffix != ".o" and p.name != "test_runner"}
    files["tools/pyproject.toml"] = '[project]\nname = "tools"\n'
    files["tools/lint.py"] = "def ok(x):\n    return x > 0\n"
    repo = make_repo(tmp_path / "mixed", files)
    cpp = run(repo, "plan", "--files", "demos/cpp/calculator.cpp")
    assert cpp["language"] == "cpp"
    assert cpp["config"]["workdir"] == "demos/cpp" and cpp["config"]["test_cmd"] == "make test"
    py = run(repo, "plan", "--files", "demos/python/*.py")
    assert py["language"] == "python" and py["config"]["workdir"] == "demos/python"
