# Roadmap

Open work on MutantX. Many items come from field notes on a C++20 project (Cats vs Mutants,
"cvm": 4 source files, 121 GoogleTest tests, 52 mutants across two runs, plus 31 hand-written
mutants). Item numbers (#N) refer to those notes.

## Done in v2 (2026-12)

v2 replaced the modular `mx-*` skills and scripts with one plugin skill (`/mutantx:mutate`) and
one stdlib runner (`skills/mutate/runner.py`). These items from the October list are covered:

- **#7 Clean tree, safe reverts.** Mutants run in sandbox copies under `~/.mutantx`. The
  checkout is never written to, so there is no clean-tree check and nothing to revert.
- **#8 Stale builds.** Each mutant write and restore waits for a new wall-clock second (Make
  compares mtimes to the second); `PYTHONDONTWRITEBYTECODE=1` rules out stale `.pyc`.
- **#14 Re-test when tests change.** Results are keyed by a fingerprint of the whole tree plus
  the commands, so any change to code or tests re-tests. `retest=all|survivors` forces it.
- **#15 Pending mutants first.** Not needed: `run` tests whatever lacks a fresh result.
- **#3 Crashes.** A killed mutant whose test process crashed (signal, CTest `SegFault`,
  sanitizer, Go `panic:`) is flagged `crashed`. C `assert()` aborts are ordinary kills. A
  timeout is reported separately from a signal.
- **Manual mutants** (`mx-capture.py`): `runner.py capture` / `capture=true`. Unlike the old
  script it does not revert the edit, because the runner never writes to the repo.
- **Regression tests for the runner:** `tests/test_runner.py` (Python, TypeScript, Go, C++
  CMake, both demos, crash classification, capture).
- **Sample size on the score line:** "78.6% of 28 scored"; a score from fewer than 10 is called
  a sample.
- **Parallel runs:** `jobs=N` runs N persistent sandboxes.

Decided against: **`killed-build`.** v2 counts a mutant that breaks the build as
`compile_error` and leaves it out of the score. A mutant the compiler rejects says nothing
about the tests.

## Follow-ups

- [ ] **Remove the October installs.** `~/.claude/skills/{mutate,mx-*}`, `~/.claude/scripts/mx-*.py`
      and the cvm project's `.claude/` still hold the old skills and scripts.
- [ ] **Re-run cvm on v2.** The 34 cached results in its `.mutants/` predate v2 and don't carry
      over; v2 regenerates and re-tests.
- [ ] **Recover kills hidden by a crash (#3).** When a mutant is `crashed`, re-run the tests
      one at a time (or one suite at a time) to get the full failure list. In cvm, a crash
      hid 26 of 32 failing tests. Needs the per-framework test listing from #2.
- [ ] **Name the crashing test (#3)** when the framework reports it.

## Kill data (the base for most of the analysis features)

- [ ] **#2 Record which tests killed each mutant.** Parse failing test names (GoogleTest
      `[  FAILED  ]`, pytest, JUnit XML, Jest JSON, `go test -json`) and store them as
      `killed_by: [...]`. The report gets a Kill Analysis table and a **single-test kills**
      section (fragile spots). Conflict: v2's detected commands use fail-fast flags (`-x`,
      `--bail`, `-failfast`, `--stop-on-failure`) for speed, which cut the list short. Likely
      shape: an opt-in `kill-detail=true` that re-runs killed mutants without fail-fast.
      Reference format: `kills.json` / `test_kills.json` built by hand in the cvm run.
- [ ] **#9 Test contribution report** (needs #2). Write `test_kills.json`
      (test → mutants it kills) and list sole killers, zero-kill tests and identical kill
      sets. Label zero-kill tests "not exercised by this mutant set", **never**
      "redundant": in cvm, 19 of 24 zero-kill tests caught a hand mutant aimed at them.
      Show the sample size next to every redundancy claim.

## Generator quality (`skills/mutate/SKILL.md`, `languages/*.md`)

- [ ] **#6 `statement_reorder` category**: swap two adjacent calls whose order matters.
- [ ] **#11 Config bypass category**: replace a config or injected value with its default
      literal.
- [ ] **#12 Generation rules from missed mutants.** Fold into the existing categories as
      sharper examples rather than 12 new rows: remove/weaken each guard clause, drop one
      conjunct of a multi-part filter, mutate range starts, `<=`/`>=` → `==`,
      empty-case return values, common-case constant substitution, success-flag lies,
      deferred instead of immediate effects, reordered validation, over-eager validation,
      branch cross-contamination. Add **coverage rules** the cap cannot override: every
      guard clause gets one mutant, every bool/status-returning function gets a
      "success lie", every multi-part filter gets a "drop one conjunct". These rules come
      from a single project, so validate on `demos/` before relying on them.
- [ ] **#4 Cap per function, not per file.** Add `count-per-function`, keep `count` as an
      overall limit. Record mutants dropped by a cap and report how many. (In cvm, the
      dropped mutants were exactly the ones that later mattered.)
- [ ] **#5 Blind mode.** The skill already tells Claude not to read the tests before
      generating, but generation runs in the main conversation, which may have seen them.
      `blind=true` would generate in a fresh subagent that may not read test directories or
      earlier reports, and record `blind` and the generator model with the mutant set.

## Honest scores

- [ ] **List functions with no tested mutant** (first step of #1). Have the generator record
      the function per mutant and the functions with logic per file.
- [ ] **#1 Mutation-space inventory.** List every candidate site (token scanner first,
      tree-sitter later), optionally pruned by line coverage. An AI pass classifies each site
      as relevant / likely-equivalent / compile-error / trivial, then a selection strategy
      picks what to test (all, N per function, stratified). Report candidates, relevant and
      tested next to the score. Keep "likely equivalent" marks across runs.

## Test-quality signals

- [ ] **#10 Test-directed generation** (needs #2). For each zero-kill test, show the generator
      only the test's *name* and ask for one realistic mutant that breaks that rule. Tag
      results `origin: test-directed` and score them separately.
- [ ] **#13 Weak-test detection** (needs #10). If a test-directed mutant is killed by other
      tests but survives its target test, report the target as a **suspected weak test**,
      with an AI note on why. Classify tests no single mutant can break as
      `unkillable: double-guarded | sanity | design-intent | equivalent-only`.

## Performance (compiled languages)

- [ ] Run only the tests that cover the mutated line (needs coverage data). `quick-cmd` with
      `{file}`/`{dir}` is the coarse version that exists today.
- [ ] Mutant schemata: compile all mutants once, switch them on at run time.

## Other

- [ ] **Cursor.** The October line shipped a Cursor copy of the skills. v2 is Claude Code
      only; a Cursor port would need the skill text adapted and the runner path resolved
      without `${CLAUDE_SKILL_DIR}`.
