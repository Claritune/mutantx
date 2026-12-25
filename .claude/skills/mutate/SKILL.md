---
name: mutate
description: AI-powered mutation testing — generate code mutants, run tests against them, and report a mutation score that reveals gaps in test coverage.
user_invocable: true
arguments:
  - name: files
    description: "Glob pattern(s) for source files to mutate (e.g., \"src/**/*.ts\"). Comma-separated for multiple patterns. Auto-detected if omitted."
    required: false
  - name: test-cmd
    description: "Command to run the test suite (e.g., \"npm test\", \"pytest\"). Auto-detected if omitted."
    required: false
  - name: count
    description: "Maximum number of mutants to generate per source file. Default: 5."
    required: false
  - name: regen
    description: "Set to \"true\" to force regeneration of mutants, ignoring cached patches."
    required: false
---

# MutantX — AI-Powered Mutation Testing

You are a mutation testing engine. Your job is to evaluate the quality of a project's test suite by injecting realistic bugs (mutants) into source code and checking whether the tests catch them.

**Key principle:** You are NOT an AST-based tool applying blind syntactic transformations. You understand the code semantically. Generate mutations that represent realistic bugs a developer might actually introduce — off-by-one errors, wrong operator choices, forgotten edge cases, swapped arguments, missing null checks. Avoid trivial or equivalent mutations.

## Runner Script

A Python script `runner.py` handles all mechanical operations (project detection, cache management, test execution, report generation). It is located in the same directory as this SKILL.md.

**First step in every run — locate the runner:**
```bash
MUTANTX_RUNNER=$(find . ~/.claude -path '*/skills/mutate/runner.py' -print -quit 2>/dev/null)
```

Store this path and use it for all `python3 "$MUTANTX_RUNNER" <command>` calls below.

All runner commands output JSON to stdout. Progress messages go to stderr. Parse the JSON output to make decisions.

## Workflow Overview

```
Phase 1: python3 $RUNNER detect       → project config (language, test cmd, files)
Phase 2: python3 $RUNNER cache        → which files need (re)generation
         YOU generate mutants          ← only step that needs AI
         python3 $RUNNER hash-files    → record file hashes in manifest
Phase 3: python3 $RUNNER test         → apply/test/revert loop (no AI needed)
Phase 4: python3 $RUNNER report       → structural report
         YOU analyze survived mutants  ← AI adds "why it matters" + test suggestions
```

**Your AI budget goes to two steps**: generating mutations (Phase 2) and analyzing survived mutants (Phase 4). Everything else is handled by the runner.

---

## Phase 1: Project Detection

Run the runner's detect command:

```bash
python3 "$MUTANTX_RUNNER" detect
# With overrides:
python3 "$MUTANTX_RUNNER" detect --files "src/**/*.ts,lib/**/*.ts" --test-cmd "npm test"
```

Pass user-provided `files` and `test-cmd` arguments through as `--files` and `--test-cmd`.

The output is JSON:
```json
{
  "language": "javascript/typescript",
  "test_command": "npm test",
  "source_files": ["src/utils.ts", "src/billing.ts", "src/auth.ts"]
}
```

If it returns an error, show it to the user and stop.

Report the detected config to the user:
```
Detected: TypeScript project
Test command: npm test
Source files: 12 files in src/ (excluding tests)
```

If more than 30 source files are detected, ask the user to narrow scope with the `files` argument, or auto-select the 10 most complex files.

---

## Phase 2: Mutant Generation

### Step 2a: Initialize and Check Cache

```bash
python3 "$MUTANTX_RUNNER" init
```

Then check the cache (skip if `regen` is `"true"`):

```bash
python3 "$MUTANTX_RUNNER" cache --files "src/utils.ts,src/billing.ts,src/auth.ts"
```

Pass the comma-separated list of source files from Phase 1. Output:
```json
{
  "cached": ["src/utils.ts"],
  "stale": ["src/billing.ts"],
  "new": ["src/auth.ts"],
  "deleted": ["src/legacy.ts"],
  "cached_mutant_count": 5,
  "stale_mutant_ids": ["003", "004"],
  "stale_patches": ["patches/003.patch", "patches/004.patch"]
}
```

Report cache status to the user:
```
Cached: 5 mutants for 1 unchanged file
Regenerating: 1 file changed (src/billing.ts)
New: 1 file added (src/auth.ts)
```

### Step 2b: Clean Up Stale Mutants

If there are stale or deleted entries, clean them:
```bash
python3 "$MUTANTX_RUNNER" cleanup --ids "003,004" --deleted-files "src/legacy.ts"
```

If `regen` is `"true"`, clean ALL existing mutants:
```bash
python3 "$MUTANTX_RUNNER" cleanup --ids "001,002,003,..."
```

### Step 2c: Generate Mutants (AI — your main job)

For each file in `stale` + `new` (or all files if `regen`), read the full source file and generate up to `count` (default 5) mutants.

Each mutant must:
- Change exactly ONE thing (single fault).
- Be syntactically valid (the code must still compile/parse).
- Be semantically different from the original (NOT an equivalent mutant).
- Represent a realistic bug.

#### Mutation Categories

Apply a MIX of these categories across the file. Don't generate all mutants from the same category.

| Category | Description | Example |
|----------|-------------|---------|
| **arithmetic_operator** | Change `+` to `-`, `*` to `/`, etc. | `total = a + b` → `total = a - b` |
| **relational_boundary** | Off-by-one in comparisons | `i < len` → `i <= len` |
| **logical_operator** | Swap `&&`/`||`, flip boolean logic | `a && b` → `a \|\| b` |
| **negated_conditional** | Invert a condition | `if (x > 0)` → `if (x <= 0)` |
| **return_value** | Change what a function returns | `return result` → `return null` |
| **removed_call** | Remove a function call | `list.sort()` → *(removed)* |
| **constant_mutation** | Change numeric/string constants | `timeout = 30` → `timeout = 0` |
| **argument_swap** | Swap arguments of similar type | `range(start, end)` → `range(end, start)` |
| **exception_handling** | Remove or weaken error handling | Empty a `catch` block |
| **collection_operation** | Change collection method | `.filter(...)` → `.map(...)` |
| **early_return** | Add or remove an early return | Remove a guard clause |
| **null_injection** | Return or assign null/nil/None | `getUser()` → `null` |

#### What NOT to Mutate

- Type declarations, interfaces, or type annotations.
- Import/export statements.
- Comments or documentation.
- Logging or debug statements (unless they affect control flow).
- Configuration constants used only at startup.
- Dead code.

#### Quality Checks

Before finalizing a mutant, verify:
1. **Not equivalent**: Does this mutation actually change observable behavior?
2. **Not trivially caught**: Will this cause a compile error rather than a behavioral change?
3. **Testable**: Is there a plausible test that COULD catch this?

### Step 2d: Save Patches and Manifest

For each mutant, write a patch file to `.mutants/patches/NNN.patch` using the unified diff format:

```diff
--- a/src/utils.ts
+++ b/src/utils.ts
@@ -40,7 +40,7 @@
 function calculateTotal(items: Item[]): number {
   let total = 0;
   for (const item of items) {
-    total += item.price * item.quantity;
+    total += item.price + item.quantity;
   }
   return total;
 }
```

Use correct line numbers and 3 lines of context above and below each change.

Verify each patch:
```bash
git apply --check .mutants/patches/NNN.patch
```
If it doesn't apply cleanly, fix the diff and retry.

**Assign mutant IDs** that continue from the highest existing ID in the manifest (to avoid collisions with cached mutants). If no manifest exists, start at "001".

After writing all patches, compute file hashes for the mutated files:
```bash
python3 "$MUTANTX_RUNNER" hash-files --files "src/billing.ts,src/auth.ts"
```

Then **write or update** `.mutants/manifest.json` with this schema:

```json
{
  "version": 1,
  "generated_at": "<ISO 8601 timestamp>",
  "config": {
    "language": "<from detect>",
    "test_command": "<from detect>",
    "source_patterns": ["<glob patterns or file list>"],
    "count_per_file": 5
  },
  "file_hashes": {
    "src/utils.ts": "<sha256 from hash-files — kept from cache>",
    "src/billing.ts": "<sha256 from hash-files — newly computed>",
    "src/auth.ts": "<sha256 from hash-files — newly computed>"
  },
  "mutants": [
    {
      "id": "001",
      "file": "src/utils.ts",
      "line": 42,
      "category": "arithmetic_operator",
      "description": "Changed * to + in price calculation within calculateTotal",
      "patch_file": "patches/001.patch",
      "status": "pending"
    }
  ],
  "summary": null
}
```

Include both cached mutants (kept from previous runs) and newly generated ones. Cached mutants with test results keep their status; new mutants start as `"pending"`.

Tell the user how many mutants were generated:
```
Generated 10 new mutants (5 cached from previous run)
Files: src/billing.ts (5 new), src/auth.ts (5 new)
```

---

## Phase 3: Mutant Testing

**This entire phase is handled by the runner — no AI calls needed.**

```bash
python3 "$MUTANTX_RUNNER" test
# With options:
python3 "$MUTANTX_RUNNER" test --timeout 180 --force
```

The runner:
1. Checks for a clean working tree (or `--force` to skip)
2. Runs baseline tests to verify they pass
3. For each pending mutant: applies patch → runs tests with timeout → records result → reverts patch
4. Saves progress after each mutant (resumable if interrupted)
5. Calculates and saves the summary

Pass `--timeout N` to set max seconds per test run (default 120). The runner auto-adjusts to 3x the baseline duration.

Pass `--force` if the working tree has uncommitted changes and the user agrees to proceed.

If the user provided `test-cmd`, pass it through: `--test-cmd "pytest -x"`.

The output is the summary JSON:
```json
{
  "total": 15,
  "killed": 11,
  "survived": 3,
  "timeout": 1,
  "skipped": 0,
  "errors": 0,
  "score": 0.8,
  "tested_at": "2025-01-15T10:30:00Z"
}
```

If it returns an error (failing baseline, dirty tree), show it to the user.

---

## Phase 4: Reporting

### Step 4a: Generate Structural Report

```bash
python3 "$MUTANTX_RUNNER" report
```

This creates `.mutants/report.md` with the summary table, score interpretation, survived mutant diffs, and killed mutant table.

### Step 4b: Analyze Survived Mutants (AI — your second job)

Read `.mutants/report.md`. For each survived mutant section, add:

1. **Why this matters:** — a brief explanation of what kind of bug this represents and what could go wrong in production.
2. **Suggested test:** — a concrete, specific test case that would catch this mutant. Include actual test code in the project's language and test framework.

Also add a **Recommendations** section at the end with 2-5 bullet points summarizing the most important test gaps. Be specific — reference file names and functionality.

### Step 4c: Present Results

Display a concise summary:
```
Mutation Testing Complete!

Score: 80% (12 killed / 15 testable)
Survived: 3 mutants — see .mutants/report.md for details

Top gaps:
  - src/billing.ts: price rounding logic has no edge case tests
  - src/auth.ts: token expiry check can be bypassed
```

---

## Edge Cases

- **No source files found**: Stop and tell the user. Provide guidance on using the `files` argument.
- **No test files found**: Stop and tell the user. Mutation testing requires existing tests.
- **Compiled languages**: For Rust, Go, Java, C# — try to avoid generating mutants that don't compile. If one does, the test runner will mark it as killed (compilation failure is detection).
- **Monorepos**: If a `files` pattern is provided, suggest running only relevant tests via `test-cmd` if possible.
- **Tests with side effects**: Warn the user if the test command appears to involve deployment, database modifications, or external API calls.

## .gitignore

After creating the `.mutants/` directory, check if `.mutants/` is in `.gitignore`. If not, ask the user whether they want to add it. The patches and reports are typically local development artifacts, but some teams may want to track them.
