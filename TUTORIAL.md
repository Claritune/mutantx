# MutantX Tutorial

How to install MutantX, run it on the demo projects and on your own code, read the report, close
the gaps it finds, and test bugs you write yourself.

## Contents

- [What mutation testing is](#what-mutation-testing-is)
- [How MutantX differs from AST tools](#how-mutantx-differs-from-ast-tools)
- [How a run works](#how-a-run-works)
- [Install](#install)
- [First run: the demo projects](#first-run-the-demo-projects)
- [Running it on your own project](#running-it-on-your-own-project)
- [Reading the report](#reading-the-report)
- [Closing the gaps](#closing-the-gaps)
- [Hand-written mutants](#hand-written-mutants)
- [Caching and re-testing](#caching-and-re-testing)
- [Arguments](#arguments)
- [Common workflows](#common-workflows)
- [Interpreting your score](#interpreting-your-score)
- [The demo projects' gaps](#the-demo-projects-gaps)
- [Runner commands](#runner-commands)
- [Troubleshooting](#troubleshooting)
- [Extending MutantX](#extending-mutantx)

## What mutation testing is

Code coverage tells you which lines ran during the tests. It does not tell you whether the tests
would notice if those lines were wrong. You can have 100% coverage with weak assertions and
untested edge cases.

Mutation testing asks a harder question: **if this code had a bug, would the tests fail?**

1. Inject a bug (a *mutant*) into the source, for example change `<` to `<=`.
2. Run the tests against the mutated code.
3. If a test fails, the mutant is **killed**: the tests caught the bug.
4. If every test passes, the mutant **survived**: the tests missed it.

The **mutation score** is the share of mutants the tests detected. Each survivor is a concrete
place where a bug could ship unnoticed.

## How MutantX differs from AST tools

Classic tools (Stryker, mutmut, PIT, go-mutesting, Mull) apply every syntactic operator
everywhere: every `+` becomes `-`, every `<` becomes `<=`, every `true` becomes `false`. That
gives:

- thousands of mutants, most of them uninteresting,
- many **equivalent** mutants that change nothing observable and waste review time,
- many mutants that don't compile,
- no sense of what matters: boilerplate gets as many mutants as business rules.

MutantX lets Claude read each file and choose a few mutants that look like bugs a developer could
actually write:

- an off-by-one at a boundary (`>=` → `>` on a free-shipping threshold),
- a dropped null/None/nil check, `??` → `||`,
- a removed side effect (`cache.invalidate(k)`, `mu.Unlock()`, a missing `await`),
- swapped arguments of the same type,
- a swallowed or broadened error.

Fewer, more realistic mutants, and for each survivor an explanation of why it matters and a test
that would catch it.

## How a run works

```
plan ──► Claude generates mutants ──► add ──► run (background) ──► report ──► Claude analyses survivors ──► annotate
```

The work is split between Claude and a Python runner (`skills/mutate/runner.py`, stdlib only).
Claude does the two steps that need judgment; the runner does everything mechanical.

| Step | Who | What |
|---|---|---|
| `plan` | runner | detect the language and commands, select files (skips tests, generated and vendored code, logic-free files), report which files already have cached mutants |
| generate | Claude | read each file and the language guide, choose realistic single-fault mutants |
| `add` | runner | Claude sends `{original, replacement, line}` per mutant. The runner finds the text, rejects ambiguous, duplicate or (for Python) syntactically invalid mutants, and builds the patch. Claude never writes diffs |
| `run` | runner | copy the working tree into a sandbox, run setup once, check the baseline, then per mutant: apply → build → quick tests → full tests → restore |
| `report` | runner | score, per-file table, survivors with diffs |
| analyse | Claude | per survivor: a real gap (with why and a suggested test) or equivalent (excluded from the score) |
| `annotate` | runner | store the analyses and recommendations, re-render the report |

Token cost is in generation and survivor analysis. Running mutants costs nothing, and mutants
are cached, so later runs only generate for files that changed.

### Your checkout is never modified

Mutants are applied in a **sandbox copy** of the repository under `~/.mutantx/`, never in your
working tree. There is no clean-tree check and no revert step. You can keep editing while a run
is going, and a crash or Ctrl-C can't leave a bug in your code.

The sandbox:

- is a copy of your *working tree*: tracked files, untracked non-ignored files and submodules,
  uncommitted edits included,
- persists between runs and only re-copies changed files, so build directories stay warm,
- links dependency directories instead of copying them (`node_modules` as a directory of links,
  `.venv` as a link; `PYTHONPATH` puts the sandbox's sources first),
- repairs itself if a run died with a mutant applied.

Each mutant's tests run in their own process group; on timeout the whole group is killed.

### Where data lives

Everything lives in `$MUTANTX_HOME` (default `~/.mutantx`). Nothing is written to your repository.

```
~/.mutantx/repos/<name>-<id>/            one per repository (keyed by origin URL, else path)
  config.json                            saved commands and patterns
  annotations.json                       Claude's survivor analyses (gap / equivalent)
  mutants/<file>/<content-sha>.json      mutants for one version of one file
  checkouts/<dir>-<id>/                  one per clone / worktree on disk
    plan.json results.json progress.json report.md
    sandbox-0/ sandbox-1/ ...
    runs/<timestamp>/report.md
```

`python3 skills/mutate/runner.py where` prints the paths for the current repository.

## Install

MutantX is a Claude Code plugin (`mutantx`) with one skill, `/mutantx:mutate`.

From the marketplace:

```
/plugin install mutantx --marketplace Claritune/mutantx
```

From a clone, for developing MutantX:

```bash
git clone git@github.com:Claritune/mutantx.git ~/Code/mutantx
~/Code/mutantx/install.sh      # links the repo as ${CLAUDE_CONFIG_DIR:-~/.claude}/skills/mutantx
```

The clone loads as `mutantx@skills-dir`; edits apply in the next session. `install.sh --uninstall`
removes the link. Use one install method at a time.

Requirements: Python ≥ 3.8, git, and your project's own toolchain. macOS and Linux only.

To check it is installed, type `/mutantx:mutate` in Claude Code; it should autocomplete.

## First run: the demo projects

`demos/python` and `demos/cpp` are small calculators whose tests pass but have deliberate gaps.
Run them from the root of a MutantX clone, inside Claude Code. With `files=` pointing into a demo,
the runner takes the language and the project folder from that file and detects the commands
there, so no other arguments are needed.

### C++ demo

Needs `make` and a C++17 compiler.

```
/mutantx:mutate files="demos/cpp/calculator.cpp"
```

Detected: language `cpp`, workdir `demos/cpp`, build `make -j`, test `make test`.

### Python demo

Needs `pytest` importable by `python3` (there is no `.venv` in the demo, so the runner uses
`python3` and warns about it).

```
/mutantx:mutate files="demos/python/calculator.py"
```

Detected: language `python`, workdir `demos/python`, test `python3 -m pytest -x -q -p no:cacheprovider`.

### What happens

1. **Plan.** Claude shows the detected commands and the file count and asks once whether they are
   right. They are saved for this repository, so later runs need no arguments.
2. **Generate.** Claude reads the language guide and `calculator.*`, and submits about 5 mutants.
   It does not read the tests first, so the mutants aren't chosen to dodge or hit them.
3. **Run.** The runner starts in the background. Claude tells you how many mutants it will test;
   you can keep working. Ask "how is it going?" and Claude runs `status` (done/total, counts, ETA).
4. **Report.** When the run ends, Claude reads the report, analyses each survivor and presents a
   summary.

Expect a low score on both demos. The survivors should point at the gaps listed in
[The demo projects' gaps](#the-demo-projects-gaps).

The demo commands write nothing into the clone: builds happen in the sandbox copy. If you want to
edit the demo (add tests, capture a bug) without touching the clone, copy it out as its own
repository first:

```bash
cp -R demos/cpp /tmp/mx-cpp && cd /tmp/mx-cpp && make clean
git init -q && git add -A && git commit -qm init
```

Then run `/mutantx:mutate` there with no arguments; it detects `make test` and `make -j` the same
way.

## Running it on your own project

In any repository, inside Claude Code:

```
/mutantx:mutate
```

Asking "how good are my tests?" also triggers the skill. On the first run Claude shows what it
detected:

| Language | Detected test command | Quick pass | Compile errors detected by |
|---|---|---|---|
| TypeScript/JS | `vitest run --bail=1` / `jest --ci --bail` / `npm test` / `node --test` (pnpm, yarn, bun aware) | `vitest related {file}` / `jest --findRelatedTests {file}` | `error TSxxxx` in output |
| Python | `.venv/bin/python -m pytest -x -q` (unittest fallback) | none | in-process `compile()` at `add` time |
| Go | `go test -failfast ./...` (from the `go.mod` dir) | `go test ./{dir}` | `[build failed]` in output |
| C/C++ | CMake: configure once, `cmake --build`, `ctest --stop-on-failure`; Meson, Bazel, Make | none | separate build step |

Rust, Java, C#, Ruby and Elixir work with basic detection; you will usually pass `test-cmd`.

If something is wrong, correct it in the answer or pass it explicitly:

```
/mutantx:mutate test-cmd=".venv/bin/python -m pytest tests/unit -x -q"
```

The test command must exit non-zero when a test fails, and it must actually run tests. A command
that runs zero tests is rejected, because every mutant would "survive".

For large repositories Claude caps the selection at `max-files` (default 40, keeping the files
with most logic) and offers to narrow it with `files=` or `since=` when many files need new
mutants, since generation costs tokens.

## Reading the report

Claude's summary looks like this:

```
Mutation score: 25.0% (2 killed / 8 scored)
Survivors: 6. Full report: ~/.mutantx/repos/<repo>/checkouts/<checkout>/report.md

Biggest gaps:
  - calculator.cpp:28: clamp() is never tested; the lower boundary can move
  - calculator.cpp:55: fibonacci(0) is never checked
```

The full report (`report.md`, path printed by `report` and `where`) has:

- **Summary:** total, killed, crashed, survived, timeout and the others, the score with the number
  of mutants scored, and a one-line verdict.
- **By file:** killed, survived and score per file.
- **Survived mutants:** for each, its id, category, location, description and diff, and after
  Claude's analysis, *Why it matters* and a *Suggested test* in your framework.
- **Equivalent mutants (excluded):** survivors Claude judged equivalent, with the reason.
- **Recommendations:** 2–5 prioritised areas to test next.
- **Killed:** a compact table of what the tests caught.

Each run also keeps a copy under `runs/<timestamp>/report.md`.

### Statuses

| Status | Meaning | Score |
|---|---|---|
| `killed` | a test failed. Flagged `crashed` if the test process crashed (segfault, sanitizer, Go panic). C `assert()` failures and uncaught C++ exceptions are plain kills | detected |
| `timeout` | the tests hung (infinite loop, deadlock) | detected |
| `survived` | all tests passed | missed |
| `compile_error` | the build failed, or Go `[build failed]` / TS `error TSxxxx` | excluded |
| `equivalent` | Claude judged that no input can tell it from the original | excluded |
| `skipped` / `error` | the mutant could not be applied, or the runner failed | excluded |

**Score = (killed + timeout) / (killed + timeout + survived).** The report always says how many
mutants were scored; with fewer than 10 it calls the score a sample, not a verdict.

A `crashed` kill still counts as detected, but a crash ends the test run early, so later failures
went unseen. It often points at an unsafe test helper. A failed `assert()` or an uncaught C++
exception also aborts the test binary, but it is an ordinary test failure, so it is not flagged.

### Survivor analysis

For every survivor not yet analysed, Claude reads the code around it and the tests covering it,
and records one of two verdicts:

- **gap:** the behaviour change is real and no test checks it. Claude writes *why* (what would
  break in production) and a *test* that fails with the mutant and passes without it, using the
  repository's own framework, names and fixtures.
- **equivalent:** no input can distinguish the mutant (an unreachable boundary, a reordered pure
  expression). It is excluded from the score. "Hard to test" is not equivalent.

Analyses are stored per mutant, so a later run only asks about new survivors. Claude offers to add
the suggested tests but does not write them unasked.

## Closing the gaps

1. Add the tests (yourself, or ask Claude to add the suggested ones).
2. Re-check only the survivors:

   ```
   /mutantx:mutate retest=survivors
   ```

Earlier kills, timeouts and compile errors are kept; the other mutants (survivors, and any not
yet tested) run again against the new tests. No new mutants are generated if the source files didn't change. The score goes up as the
new tests kill survivors.

Without `retest=survivors`, any change to the tree (a new test included) re-tests every mutant.
That is the safe default; `retest=survivors` is the fast path when you only added tests.

## Hand-written mutants

To check whether the tests would catch a specific bug of your own:

1. Write the bug into the file. Don't commit it. For example, in `demos/cpp/calculator.cpp`
   change `if (n <= 1) {` in `is_prime` to `if (n < 1) {`.
2. Run:

   ```
   /mutantx:mutate capture=true
   ```

   Each edited tracked file becomes one mutant of its staged (else committed) content, marked
   `origin: manual`. A description helps; Claude passes it as `-d "..."`.
3. Revert the edit. The runner doesn't touch your checkout, so it stays edited until you do:

   ```bash
   git restore demos/cpp/calculator.cpp
   ```

   Claude offers to run this, and asks first, since it discards your edit.
4. Run `/mutantx:mutate` (or let Claude continue). The hand-written mutant is tested and reported
   alongside the generated ones.

Notes:

- If the file is not in the current plan, the `capture` output has a hint; re-plan with
  `files=` before running.
- A file with only hand-written mutants shows as `manual-only` in the plan and still gets
  generated mutants, unless you only want your own.
- `regen=true` discards generated mutants but keeps hand-written ones.
- Capturing the same edit twice is rejected as `already captured`.

## Caching and re-testing

**Mutants are keyed by file content.** Each set is stored under the SHA of the file it was
generated for.

| Situation | What happens | Tokens |
|---|---|---|
| file unchanged | cached mutants reused | none |
| file edited | new mutants for that file only | for that file |
| switched branch and back | both versions' mutants reused | none |
| another clone of the same remote | mutants shared | none |
| `regen=true` | generated mutants for the selected files discarded and regenerated | yes |

In the plan, each file has a state: `new`, `changed`, `cached`, `partial` (only changed-line
mutants from a `since=` run), `manual-only`, or `nothing-to-mutate`.

**Results are keyed by a fingerprint of the whole tree plus the commands.** Change anything (a
source file, a test, a command) and mutants are re-tested; nothing stale is reported. `retest`
controls how much:

| `retest=` | Re-tests |
|---|---|
| `changed` (default) | every mutant whose result was recorded against a different tree or commands |
| `survivors` | everything except earlier kills, timeouts and compile errors |
| `all` | everything |

Runs are resumable: results are saved after every mutant, so an interrupted run continues where
it stopped.

Use `regen=true` after a heavy refactor, after raising `count`, or when the cached mutants miss
the areas you care about.

## Arguments

`/mutantx:mutate` takes `key=value` pairs. Any command value `none` (e.g. `quick-cmd=none`)
disables a detected command.

| Argument | Meaning |
|---|---|
| `files`, `exclude` | comma-separated globs |
| `since` | git ref; mutate only files and lines changed since the merge base (PR mode) |
| `language` | choose the language in a mixed repo |
| `test-cmd` | full test command (must exit non-zero on failure) |
| `quick-cmd` | fast first pass per mutant, `{file}` / `{dir}` substituted |
| `build-cmd` | build step; a failure means "did not compile" (excluded), not "killed" |
| `setup-cmd` | one-time sandbox setup, e.g. `cmake -S . -B build-mutantx` |
| `count` | mutants per file (default 5) |
| `max-files` | cap on files (default 40, keeps the ones with most logic) |
| `jobs` | parallel sandboxes (default 1) |
| `retest` | `changed` (default), `survivors`, `all` |
| `regen` | `true` discards cached generated mutants for the selected files |
| `timeout` | fixed seconds per test run (default: 2× baseline + 10s) |
| `fail-under` | report exits non-zero below this score |
| `capture` | `true` stores your uncommitted edit as a hand-written mutant |

## Common workflows

```
/mutantx:mutate since=main                        # only code changed on this branch (PR mode)
/mutantx:mutate files="src/billing/**/*.ts"       # one area
/mutantx:mutate files="src/billing/**/*.py" count=8
/mutantx:mutate jobs=4                            # parallel sandboxes
/mutantx:mutate retest=survivors                  # after adding tests
/mutantx:mutate regen=true                        # fresh mutants for the selected files
/mutantx:mutate capture=true                      # test a bug you wrote
```

**PR mode.** `since=main` selects files changed since the merge base with `main` and asks Claude
to mutate only inside the changed lines.

**Slow suites.** Each mutant runs the tests, so the suite time multiplies. Use a `quick-cmd`
(e.g. `jest --findRelatedTests {file}`; the full suite only runs if the quick pass passes), a
narrower `test-cmd`, `jobs=N` (only if tests don't share ports, databases or files), and scope
with `files=` or `since=`.

**Change saved settings.** `python3 skills/mutate/runner.py config` shows them;
`config --set test_cmd="..."` or `--unset key` changes them. Keys: `test_cmd`, `quick_cmd`,
`build_cmd`, `setup_cmd`, `workdir`, `files`, `exclude`, `count`, `jobs`, `timeout`, `link`,
`language`.

**CI.** Once mutants exist, the runner works without Claude. Re-test cached mutants on a schedule:

```bash
python3 skills/mutate/runner.py plan
python3 skills/mutate/runner.py run --jobs 4
python3 skills/mutate/runner.py report --fail-under 70     # exits 3 below 70%
```

Set `MUTANTX_HOME` to a cached directory so mutants persist between CI runs. New or changed files
get no mutants without Claude; `run` reports which files are missing them.

## Interpreting your score

| Score | Assessment | What it means |
|---|---|---|
| 80% or more | strong | the tests catch most realistic bugs; the survivors are your highest-value gaps |
| 60–80% | real gaps | look for patterns: survivors clustered in one file or one category |
| under 60% | weak | many realistic bugs would go unnoticed; start with the files with most survivors |

Always read the score next to the number of mutants scored. Five mutants is a sample.

Patterns in the survivors:

- many `return_value` survivors: the tests don't assert on results, or only on the happy path,
- many `relational_boundary` survivors: edge cases (zero, empty, exact threshold) are untested,
- many `exception_handling` or `early_return` survivors: error paths are untested,
- a file where everything survives: that file has little or no real testing.

**100% may be suspicious.** The tests may be thorough, or the file got too few mutants or too
easy ones. Try a higher `count` or `regen=true`.

**0% usually means the tests aren't testing the sandbox.** The runner warns when every mutant
survives. See [Troubleshooting](#troubleshooting).

## The demo projects' gaps

### Python: `demos/python`

`calculator.py` (8 functions), `test_calculator.py` (7 tests).

| Function | Tested | Missing |
|---|---|---|
| `add`, `subtract`, `multiply` | basic cases | — |
| `divide` | normal division | division-by-zero guard |
| `percentage` | nothing | every mutant survives |
| `apply_discount` | normal discount | boundaries: 0%, 100%, negative, over 100% |
| `compound_interest` | one normal case | zero principal, zero rate |
| `split_bill` | one normal case | zero tip, single person |

### C++: `demos/cpp`

`calculator.h`, `calculator.cpp` (9 functions), `test_calculator.cpp` (7 test functions using
`assert`).

| Function | Tested | Missing |
|---|---|---|
| `Calculator::add`, `subtract`, `multiply` | basic cases | — |
| `Calculator::divide` | normal division | divide-by-zero exception |
| `clamp` | nothing | no tests at all |
| `factorial` | nothing | no tests at all |
| `fibonacci` | `fib(5)`, `fib(10)` | `fib(0)`, `fib(1)` |
| `gcd` | three normal pairs | `gcd(n, 0)`, `gcd(0, n)` |
| `is_prime` | 7, 13, 9, 15 | 0, 1, 2, negatives; squares of primes such as 25 |

Because the C++ tests use `assert()`, a failing check aborts the binary; MutantX counts that as a
plain kill, not a crash.

## Runner commands

Claude calls these for you; they are also usable directly. Run from anywhere inside the
repository as `python3 <skill dir>/runner.py <command>`. All print JSON on stdout.

| Command | What it does |
|---|---|
| `plan [--files] [--exclude] [--since] [--language] [--test-cmd] [--quick-cmd] [--build-cmd] [--setup-cmd] [--workdir] [--count] [--max-files] [--regen] [--save]` | detect config, select files, report cache state; `--save` stores the config for the repo |
| `add` | store mutants given as JSON on stdin (`{"file", "scope", "mutants": [{"line", "original", "replacement", "category", "description"}]}`) |
| `capture [files] [-d DESC] [--category]` | store uncommitted edits as hand-written mutants |
| `run [--jobs] [--timeout] [--timeout-factor] [--retest changed\|survivors\|all] [--limit N]` | test mutants in the sandbox; `--limit` tests at most N (smoke test) |
| `status` | progress of the current or last run |
| `report [--fail-under N]` | render the report; exits 3 below N |
| `annotate` | store survivor analyses (gap / equivalent) and recommendations from JSON on stdin |
| `config [--set KEY=VALUE] [--unset KEY]` | show or change saved settings |
| `where` | store, checkout, report and sandbox paths |
| `gc [--days 30] [--sandboxes]` | prune old mutant versions, runs, deleted checkouts and, optionally, sandboxes |

## Troubleshooting

**"Baseline tests fail on unmutated code."** The runner refuses to test mutants while the suite
fails. Run the test command yourself, fix it or narrow `test-cmd`, and run again. Remember the
baseline runs in the sandbox copy of your working tree, uncommitted edits included.

**"The test command ran zero tests."** Wrong runner or wrong directory. Fix `test-cmd`.

**Every mutant survived.** The tests are probably not running the sandbox copy: an absolute path,
an editable install pointing at the checkout, a Go `replace` outside the repo, or a test command
that `cd`s into the real repository. Check the test command and the language guide. For C++,
prefer a separate `build-cmd` (e.g. `make -j`): a build failure is then reported as
`compile_error` instead of a kill. (The runner waits for a new second after the build, or after
`test-cmd` when it builds, so tools comparing whole-second timestamps such as Apple's `make`
3.81 always rebuild.)

**Many `compile_error`s.** The mutants are not type-correct. They are excluded from the score but
wasted. The language guides cover this; prefer value and condition changes over structural ones.

**`crashed` on killed mutants.** The mutant crashed the test process. It still counts as killed,
but later tests didn't run. Look for unsafe test helpers.

**Flaky tests.** A flaky failure counts as a kill and inflates the score. Narrow `test-cmd` to
deterministic suites.

**Slow runs.** See *Slow suites* under [Common workflows](#common-workflows). `timeout=N` fixes
the per-run timeout if the default (2× baseline + 10s) is wrong for your suite.

**A sandbox build looks broken**, or dependencies changed a lot: delete the sandboxes with
`runner.py gc --sandboxes`; the next run rebuilds them.

**No test command found.** Pass `test-cmd` (and `build-cmd` for compiled languages).

**An old `.mutants/` directory in the repo** comes from an earlier version of MutantX and is no
longer used. Delete it.

## Extending MutantX

**Language guides.** `skills/mutate/languages/*.md` hold the realistic bug patterns, compile
traps and toolchain notes Claude reads before generating mutants for a language. Improving
mutants for a language usually means editing its guide. A new language needs detection in
`runner.py` (`detect_commands`) plus a guide.

**Mutant rules.** The generation and analysis rules, including the category table, are in
`skills/mutate/SKILL.md`.

**Demo projects.** A demo under `demos/` needs source with enough logic to mutate, tests that
pass but miss some edge cases, a README listing the gaps, and a test command that exits non-zero
on failure. `tests/test_runner.py` uses the demos as fixtures.

**Tests.** `python3 -m pytest tests -q` builds throwaway repositories per language in pytest's
temporary directory.
