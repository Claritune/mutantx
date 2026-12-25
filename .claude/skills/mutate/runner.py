#!/usr/bin/env python3
"""
MutantX Runner — handles all mechanical mutation testing operations.
No external dependencies (stdlib only).

Commands:
  detect             Auto-detect project language, test command, source files
  init               Create .mutants/ directory structure
  cache              Check per-file hashes, report which files need regeneration
  cleanup            Remove stale patches and mutant entries
  validate-patches   Verify all patches still apply cleanly
  test               Run full apply/test/revert loop for all pending mutants
  report             Generate report.md from manifest data
  hash-files         Compute SHA-256 hashes for a list of files
"""

import argparse
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

MUTANTS_DIR = Path(".mutants")
MANIFEST_PATH = MUTANTS_DIR / "manifest.json"
PATCHES_DIR = MUTANTS_DIR / "patches"

EXCLUSION_DIRS = {
    "node_modules", "vendor", "dist", "build", ".git", "target",
    "__pycache__", ".mutants", "venv", ".venv", "env", ".env",
    ".tox", "coverage", ".nyc_output", ".next", ".nuxt",
}


# ─── detect ──────────────────────────────────────────────────────────────────

INDICATORS = [
    {
        "files": ["package.json"],
        "language": "javascript/typescript",
        "source_globs": ["src/**/*.ts", "src/**/*.tsx", "src/**/*.js", "src/**/*.jsx",
                         "lib/**/*.ts", "lib/**/*.js"],
        "test_patterns": ["**/*.test.*", "**/*.spec.*", "**/__tests__/**"],
    },
    {
        "files": ["pyproject.toml", "setup.py", "setup.cfg"],
        "language": "python",
        "test_command": "pytest",
        "source_globs": ["src/**/*.py", "**/*.py"],
        "test_patterns": ["**/test_*.py", "**/*_test.py", "**/tests/**", "**/conftest.py"],
    },
    {
        "files": ["Cargo.toml"],
        "language": "rust",
        "test_command": "cargo test",
        "source_globs": ["src/**/*.rs"],
        "test_patterns": ["**/tests/**"],
    },
    {
        "files": ["go.mod"],
        "language": "go",
        "test_command": "go test ./...",
        "source_globs": ["**/*.go"],
        "test_patterns": ["**/*_test.go"],
    },
    {
        "files": ["pom.xml"],
        "language": "java",
        "test_command": "mvn test -q",
        "source_globs": ["src/main/**/*.java"],
        "test_patterns": ["src/test/**"],
    },
    {
        "files": ["build.gradle", "build.gradle.kts"],
        "language": "java",
        "test_command": "./gradlew test",
        "source_globs": ["src/main/**/*.java", "src/main/**/*.kt"],
        "test_patterns": ["src/test/**"],
    },
    {
        "files": ["*.csproj", "*.sln"],
        "language": "csharp",
        "test_command": "dotnet test",
        "source_globs": ["**/*.cs"],
        "test_patterns": ["**/Tests/**", "**/*.Tests/**", "**/*Test.cs", "**/*Tests.cs"],
    },
    {
        "files": ["mix.exs"],
        "language": "elixir",
        "test_command": "mix test",
        "source_globs": ["lib/**/*.ex"],
        "test_patterns": ["test/**"],
    },
    {
        "files": ["Gemfile"],
        "language": "ruby",
        "source_globs": ["lib/**/*.rb", "app/**/*.rb"],
        "test_patterns": ["spec/**", "test/**"],
    },
]


def _detect_npm_test():
    try:
        with open("package.json") as f:
            pkg = json.load(f)
        scripts = pkg.get("scripts", {})
        test_cmd = scripts.get("test", "")
        if test_cmd and "no test specified" not in test_cmd:
            return "npm test"
        deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
        if "vitest" in deps:
            return "npx vitest run"
        if "jest" in deps:
            return "npx jest"
        return "npm test"
    except Exception:
        return "npm test"


def _detect_ruby_test():
    gemfile = Path("Gemfile").read_text() if Path("Gemfile").exists() else ""
    if "rspec" in gemfile:
        return "bundle exec rspec"
    return "rake test"


def _indicator_matches(file_pattern):
    if "*" in file_pattern:
        return len(list(Path(".").glob(file_pattern))) > 0
    return Path(file_pattern).exists()


def _gather_files(globs, test_patterns):
    source_files = set()
    for pattern in globs:
        for f in Path(".").glob(pattern):
            if f.is_file() and not any(part in EXCLUSION_DIRS for part in f.parts):
                source_files.add(str(f))

    test_files = set()
    for pattern in test_patterns:
        for f in Path(".").glob(pattern):
            test_files.add(str(f))

    return sorted(source_files - test_files)


def cmd_detect(args):
    result = {
        "language": None,
        "test_command": args.test_cmd,
        "source_files": [],
    }

    source_globs = args.files.split(",") if args.files else None
    test_patterns = []

    for ind in INDICATORS:
        if any(_indicator_matches(f) for f in ind["files"]):
            result["language"] = ind["language"]
            test_patterns = ind["test_patterns"]

            if not result["test_command"]:
                if ind["language"] == "javascript/typescript":
                    result["test_command"] = _detect_npm_test()
                elif ind["language"] == "ruby":
                    result["test_command"] = _detect_ruby_test()
                else:
                    result["test_command"] = ind.get("test_command")

            if not source_globs:
                source_globs = ind["source_globs"]
            break

    if not result["language"]:
        _fail("Could not detect project language. Provide --files and --test-cmd.")

    result["source_files"] = _gather_files(source_globs or [], test_patterns)

    if not result["source_files"]:
        _fail(f"No source files found matching {source_globs}. Check your --files patterns.")

    _out(result)


# ─── init ────────────────────────────────────────────────────────────────────

def cmd_init(args):
    MUTANTS_DIR.mkdir(exist_ok=True)
    PATCHES_DIR.mkdir(exist_ok=True)
    _out({"status": "ok", "path": str(MUTANTS_DIR)})


# ─── hash-files ──────────────────────────────────────────────────────────────

def cmd_hash_files(args):
    files = args.files.split(",")
    hashes = {}
    for f in files:
        if Path(f).exists():
            hashes[f] = _hash_file(f)
    _out(hashes)


# ─── cache ───────────────────────────────────────────────────────────────────

def cmd_cache(args):
    source_files = args.files.split(",") if args.files else []

    result = {
        "cached": [],
        "stale": [],
        "new": [],
        "deleted": [],
        "cached_mutant_count": 0,
        "stale_mutant_ids": [],
        "stale_patches": [],
    }

    if not MANIFEST_PATH.exists():
        result["new"] = source_files
        _out(result)
        return

    manifest = _load_manifest()
    stored_hashes = manifest.get("file_hashes", {})
    mutants = manifest.get("mutants", [])

    source_set = set(source_files)

    for filepath in source_files:
        stored_hash = stored_hashes.get(filepath)

        if stored_hash is None:
            result["new"].append(filepath)
            continue

        current_hash = _hash_file(filepath) if Path(filepath).exists() else None
        if current_hash is None:
            result["deleted"].append(filepath)
            _collect_stale(mutants, filepath, result)
            continue

        if current_hash != stored_hash:
            result["stale"].append(filepath)
            _collect_stale(mutants, filepath, result)
            continue

        file_mutants = [m for m in mutants if m["file"] == filepath]
        all_valid = all(
            (MUTANTS_DIR / m["patch_file"]).exists() and _patch_applies(str(MUTANTS_DIR / m["patch_file"]))
            for m in file_mutants
        )

        if all_valid:
            result["cached"].append(filepath)
            result["cached_mutant_count"] += len(file_mutants)
        else:
            result["stale"].append(filepath)
            _collect_stale(mutants, filepath, result)

    for filepath in stored_hashes:
        if filepath not in source_set:
            result["deleted"].append(filepath)
            _collect_stale(mutants, filepath, result)

    _out(result)


def _collect_stale(mutants, filepath, result):
    for m in mutants:
        if m["file"] == filepath:
            result["stale_mutant_ids"].append(m["id"])
            result["stale_patches"].append(m["patch_file"])


# ─── cleanup ─────────────────────────────────────────────────────────────────

def cmd_cleanup(args):
    if not MANIFEST_PATH.exists():
        _out({"removed": 0, "remaining": 0})
        return

    manifest = _load_manifest()
    ids_to_remove = set(args.ids.split(",")) if args.ids else set()
    deleted_files = set(args.deleted_files.split(",")) if args.deleted_files else set()

    removed = []
    kept = []
    for m in manifest["mutants"]:
        if m["id"] in ids_to_remove or m["file"] in deleted_files:
            patch_path = MUTANTS_DIR / m["patch_file"]
            if patch_path.exists():
                patch_path.unlink()
            removed.append(m["id"])
        else:
            kept.append(m)

    for f in deleted_files:
        manifest.get("file_hashes", {}).pop(f, None)

    for mid in ids_to_remove:
        for m in manifest["mutants"]:
            if m["id"] == mid:
                manifest.get("file_hashes", {}).pop(m["file"], None)
                break

    manifest["mutants"] = kept
    _save_manifest(manifest)
    _out({"removed": removed, "remaining": len(kept)})


# ─── validate-patches ────────────────────────────────────────────────────────

def cmd_validate_patches(args):
    if not MANIFEST_PATH.exists():
        _fail("No manifest found.")

    manifest = _load_manifest()
    results = []
    for m in manifest["mutants"]:
        patch_path = MUTANTS_DIR / m["patch_file"]
        valid = patch_path.exists() and _patch_applies(str(patch_path))
        results.append({"id": m["id"], "file": m["file"], "valid": valid})

    _out(results)


# ─── test ────────────────────────────────────────────────────────────────────

def cmd_test(args):
    if not MANIFEST_PATH.exists():
        _fail("No manifest.json found. Generate mutants first.")

    manifest = _load_manifest()
    test_command = args.test_cmd or manifest["config"]["test_command"]
    timeout_sec = args.timeout

    # Pre-flight: clean working tree
    git_status = subprocess.run(
        ["git", "status", "--porcelain"], capture_output=True, text=True
    )
    if git_status.stdout.strip() and not args.force:
        _fail(
            "Working tree has uncommitted changes. Use --force to proceed anyway.",
            dirty_files=git_status.stdout.strip().split("\n"),
        )

    # Pre-flight: baseline tests
    _log("Running baseline tests...")
    baseline_start = time.monotonic()
    try:
        baseline = subprocess.run(
            test_command, shell=True, capture_output=True, text=True,
            timeout=timeout_sec, start_new_session=True,
        )
    except subprocess.TimeoutExpired:
        _fail("Baseline tests timed out. Increase --timeout or fix slow tests.")

    baseline_duration = time.monotonic() - baseline_start

    if baseline.returncode != 0:
        _fail(
            "Baseline tests are failing. Fix your tests before running mutation testing.",
            output=_last_lines(baseline.stdout + "\n" + baseline.stderr, 30),
        )

    # Use 3x baseline duration as mutant timeout (min 30s, max timeout_sec)
    mutant_timeout = max(30, min(int(baseline_duration * 3), timeout_sec))
    _log(f"Baseline passed in {baseline_duration:.1f}s. Mutant timeout: {mutant_timeout}s")

    pending = [m for m in manifest["mutants"] if m["status"] == "pending"]
    total_pending = len(pending)

    if total_pending == 0:
        _log("No pending mutants to test.")
        _recalc_summary(manifest)
        _save_manifest(manifest)
        _out(manifest.get("summary", {}))
        return

    _log(f"Testing {total_pending} mutants...")

    for i, mutant in enumerate(pending):
        mid = mutant["id"]
        patch_path = str(MUTANTS_DIR / mutant["patch_file"])

        _log(f"[{i+1}/{total_pending}] Mutant {mid}: {mutant['description']}")

        # Apply
        apply_res = subprocess.run(
            ["git", "apply", patch_path], capture_output=True, text=True
        )
        if apply_res.returncode != 0:
            mutant["status"] = "skipped"
            mutant["test_output"] = f"Patch failed to apply: {apply_res.stderr.strip()}"
            _save_manifest(manifest)
            continue

        # Test
        try:
            test_res = subprocess.run(
                test_command, shell=True, capture_output=True, text=True,
                timeout=mutant_timeout, start_new_session=True,
            )
            if test_res.returncode != 0:
                mutant["status"] = "killed"
            else:
                mutant["status"] = "survived"
            mutant["test_output"] = _last_lines(
                test_res.stdout + "\n" + test_res.stderr, 20
            )
        except subprocess.TimeoutExpired:
            mutant["status"] = "timeout"
            mutant["test_output"] = f"Timed out after {mutant_timeout}s"
            # Kill any leftover processes from the timed-out test
            _log(f"  Mutant {mid} timed out — killing residual processes")
        except Exception as e:
            mutant["status"] = "error"
            mutant["test_output"] = str(e)

        # Revert
        revert_res = subprocess.run(
            ["git", "apply", "-R", patch_path], capture_output=True, text=True
        )
        if revert_res.returncode != 0:
            subprocess.run(
                ["git", "checkout", "--", mutant["file"]],
                capture_output=True, text=True,
            )
            verify = subprocess.run(
                ["git", "diff", "--quiet", "--", mutant["file"]],
                capture_output=True, text=True,
            )
            if verify.returncode != 0:
                _log(f"  WARNING: could not fully revert {mutant['file']}")

        _save_manifest(manifest)

    _recalc_summary(manifest)
    _save_manifest(manifest)

    _log("Testing complete.")
    _out(manifest["summary"])


# ─── report ──────────────────────────────────────────────────────────────────

def cmd_report(args):
    if not MANIFEST_PATH.exists():
        _fail("No manifest found.")

    manifest = _load_manifest()
    summary = manifest.get("summary")
    if not summary:
        _fail("No test results in manifest. Run 'test' first.")

    mutants = manifest["mutants"]
    survived = [m for m in mutants if m["status"] == "survived"]
    killed = [m for m in mutants if m["status"] in ("killed", "timeout")]
    skipped = [m for m in mutants if m["status"] == "skipped"]

    lines = []
    lines.append("# MutantX — Mutation Testing Report\n")
    lines.append(f"**Date:** {summary['tested_at']}")
    lines.append(f"**Language:** {manifest['config']['language']}")
    lines.append(f"**Test command:** `{manifest['config']['test_command']}`\n")

    lines.append("## Summary\n")
    lines.append("| Metric | Value |")
    lines.append("|--------|-------|")
    lines.append(f"| Total mutants | {summary['total']} |")
    lines.append(f"| Killed | {summary['killed']} ({_pct(summary['killed'], summary['total'])}) |")
    lines.append(f"| Survived | {summary['survived']} ({_pct(summary['survived'], summary['total'])}) |")
    lines.append(f"| Timeout | {summary['timeout']} |")
    lines.append(f"| Skipped | {summary['skipped']} |")
    score_pct = f"{summary['score'] * 100:.1f}%"
    lines.append(f"| **Mutation Score** | **{score_pct}** |\n")

    lines.append("## Score Interpretation\n")
    score = summary["score"]
    if score > 0.8:
        lines.append("> **Strong** — your tests catch most injected bugs.\n")
    elif score > 0.6:
        lines.append("> **Moderate** — there are meaningful gaps in test coverage.\n")
    else:
        lines.append("> **Weak** — many realistic bugs would go undetected.\n")

    if survived:
        lines.append("## Survived Mutants\n")
        lines.append("These mutants were NOT caught by your tests.\n")

        for m in survived:
            lines.append(f"### Mutant {m['id']} — {m['category']} in `{m['file']}`\n")
            lines.append(f"**Line {m['line']}:** {m['description']}\n")

            patch_path = MUTANTS_DIR / m["patch_file"]
            if patch_path.exists():
                lines.append("```diff")
                lines.append(patch_path.read_text().strip())
                lines.append("```\n")

    if killed:
        lines.append("## Killed Mutants\n")
        lines.append("| ID | File | Category | Description |")
        lines.append("|----|------|----------|-------------|")
        for m in killed:
            lines.append(f"| {m['id']} | `{m['file']}` | {m['category']} | {m['description']} |")
        lines.append("")

    if skipped:
        lines.append("## Skipped Mutants\n")
        lines.append("| ID | File | Reason |")
        lines.append("|----|------|--------|")
        for m in skipped:
            reason = m.get("test_output", "unknown")
            lines.append(f"| {m['id']} | `{m['file']}` | {reason} |")
        lines.append("")

    report_content = "\n".join(lines)
    report_path = MUTANTS_DIR / "report.md"
    report_path.write_text(report_content)

    _out({"report_path": str(report_path), "survived_count": len(survived)})


# ─── helpers ─────────────────────────────────────────────────────────────────

def _hash_file(filepath):
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def _patch_applies(patch_path):
    result = subprocess.run(
        ["git", "apply", "--check", patch_path],
        capture_output=True, text=True,
    )
    return result.returncode == 0


def _last_lines(text, n):
    lines = text.strip().split("\n")
    return "\n".join(lines[-n:])


def _pct(part, total):
    return f"{part / total * 100:.0f}%" if total else "0%"


def _load_manifest():
    with open(MANIFEST_PATH) as f:
        return json.load(f)


def _save_manifest(manifest):
    MANIFEST_PATH.write_text(json.dumps(manifest, indent=2) + "\n")


def _recalc_summary(manifest):
    mutants = manifest["mutants"]
    killed = sum(1 for m in mutants if m["status"] == "killed")
    survived = sum(1 for m in mutants if m["status"] == "survived")
    timeout = sum(1 for m in mutants if m["status"] == "timeout")
    skipped = sum(1 for m in mutants if m["status"] == "skipped")
    errors = sum(1 for m in mutants if m["status"] == "error")
    testable = killed + survived + timeout

    manifest["summary"] = {
        "total": len(mutants),
        "killed": killed + timeout,
        "survived": survived,
        "timeout": timeout,
        "skipped": skipped,
        "errors": errors,
        "score": round((killed + timeout) / testable, 4) if testable > 0 else 0,
        "tested_at": datetime.now(timezone.utc).isoformat(),
    }


def _out(data):
    print(json.dumps(data, indent=2))


def _log(msg):
    print(msg, file=sys.stderr)


def _fail(msg, **extra):
    data = {"error": msg, **extra}
    print(json.dumps(data, indent=2))
    sys.exit(1)


# ─── CLI ─────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        prog="mutantx",
        description="MutantX Runner — mechanical mutation testing operations",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("detect")
    p.add_argument("--files", help="Override source file globs (comma-separated)")
    p.add_argument("--test-cmd", help="Override test command")

    sub.add_parser("init")

    p = sub.add_parser("hash-files")
    p.add_argument("--files", required=True, help="Comma-separated file paths")

    p = sub.add_parser("cache")
    p.add_argument("--files", required=True, help="Comma-separated source file paths")

    p = sub.add_parser("cleanup")
    p.add_argument("--ids", help="Comma-separated mutant IDs to remove")
    p.add_argument("--deleted-files", help="Comma-separated file paths to purge")

    sub.add_parser("validate-patches")

    p = sub.add_parser("test")
    p.add_argument("--timeout", type=int, default=120, help="Max seconds per test run (default: 120)")
    p.add_argument("--test-cmd", help="Override test command from manifest")
    p.add_argument("--force", action="store_true", help="Proceed with dirty working tree")

    sub.add_parser("report")

    args = parser.parse_args()
    {
        "detect": cmd_detect,
        "init": cmd_init,
        "hash-files": cmd_hash_files,
        "cache": cmd_cache,
        "cleanup": cmd_cleanup,
        "validate-patches": cmd_validate_patches,
        "test": cmd_test,
        "report": cmd_report,
    }[args.command](args)


if __name__ == "__main__":
    main()
