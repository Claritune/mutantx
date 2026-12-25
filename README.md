# MutantX

AI-powered mutation testing as a global [Claude Code](https://code.claude.com) skill. Claude
writes realistic bugs into your code. A runner tests each one against your suite in an isolated
sandbox, and you get a mutation score, the bugs your tests missed, and the tests that would
catch them.

Built for TypeScript/JavaScript, Python, Go and C/C++. Rust, Java, C#, Ruby and Elixir work
with basic detection.

## Why mutation testing, and why AI

Coverage tells you which lines ran. Mutation testing tells you whether your tests would notice
if those lines were wrong:

1. Inject a bug (a *mutant*) into the source.
2. Run the tests. If they fail, the mutant is **killed**; if they pass, it **survived**.
3. **Mutation score** = killed / (killed + survived).

Classic tools (Stryker, mutmut, PIT, go-mutesting, Mull) apply every syntactic operator
everywhere. That gives thousands of mutants, many of them equivalent or trivial. MutantX
generates a few mutants per file that read like real bugs: `??` → `||`, a shadowed `err`, an
off-by-one at a pagination boundary, a missing `await`. For each survivor, Claude explains why
it matters and writes the test.

## Install

MutantX is a Claude Code plugin (`mutantx`) with one skill, run as `/mutantx:mutate`.

**From the marketplace** (recommended for using it):

```
/plugin install mutantx --marketplace Claritune/mutantx
```

Updates arrive through `/plugin` when the version in `.claude-plugin/plugin.json` changes.

**From a clone** (for developing MutantX):

```bash
git clone git@github.com:Claritune/mutantx.git ~/Code/mutantx
~/Code/mutantx/install.sh      # links the repo as ${CLAUDE_CONFIG_DIR:-~/.claude}/skills/mutantx
```

Claude Code loads the clone as `mutantx@skills-dir`, and edits apply in the next session.
`install.sh --uninstall` removes the link. Use one install method at a time.

Requirements: Python ≥ 3.8 (stdlib only), git, and your project's own toolchain.

## Use

In any repository, inside Claude Code. Asking "how good are my tests?" also works:

```
/mutantx:mutate                                   # auto-detect everything
/mutantx:mutate since=main                        # only code changed on this branch (PR mode)
/mutantx:mutate files="src/billing/**/*.ts"       # target an area
/mutantx:mutate test-cmd=".venv/bin/python -m pytest tests/unit -x -q"
/mutantx:mutate jobs=4                            # parallel sandboxes
/mutantx:mutate retest=survivors                  # after adding tests: re-check only the survivors
/mutantx:mutate regen=true                        # throw away cached mutants for the selected files
/mutantx:mutate capture=true                      # test a bug you wrote yourself (see below)
```

On the first run in a repo, Claude shows the detected commands and asks once. They are saved
per repo, so later runs need no arguments.

| Argument | Meaning |
|---|---|
| `files`, `exclude` | comma-separated globs |
| `since` | git ref; mutate only files and lines changed since the merge base |
| `language` | choose the language in a mixed repo |
| `test-cmd` | full test command (must exit non-zero on failure) |
| `quick-cmd` | fast first pass per mutant, `{file}`/`{dir}` substituted (e.g. `jest --findRelatedTests {file}`) |
| `build-cmd` | build step; a failure means "did not compile" (excluded from the score), not "killed" |
| `setup-cmd` | one-time sandbox setup, e.g. `cmake -S . -B build-mutantx` |
| `workdir` | folder the commands run in (default: the project folder nearest the selected files) |
| `count` | mutants per file (default 5) |
| `max-files` | cap on files (default 40, keeps the ones with most logic) |
| `jobs` | parallel sandboxes (default 1) |
| `retest` | `changed` (default), `survivors`, `all` |
| `timeout` | fixed seconds per test run (default: 2× baseline + 10s) |
| `fail-under` | report exits non-zero below this score (for CI) |
| `capture` | store your uncommitted edit as a hand-written mutant |

### Hand-written mutants

To check whether the tests would catch a specific bug, write it into the file (don't commit),
then run `/mutantx:mutate capture=true`. The edit is stored as a mutant of the unedited file;
revert it afterwards (`git restore <file>`) and the next run tests it with the generated
mutants. `regen=true` keeps hand-written mutants.

## How it works

```
plan ──► Claude generates mutants ──► add ──► run (background) ──► report ──► Claude analyses survivors ──► annotate
```

| Step | Who | What |
|---|---|---|
| `plan` | runner | detect language and commands, select files (skips tests, generated and vendored code, logic-free files), report which files already have cached mutants |
| generate | Claude | read each file plus the language guide, choose realistic single-fault mutants |
| `add` | runner | Claude sends `{original, replacement, line}`. The runner finds the text, rejects ambiguous, duplicate or (for Python) syntactically invalid mutants, and builds the patch. Claude never writes diffs |
| `run` | runner | sync the working tree into a sandbox, run setup once, check the baseline, then per mutant: apply → build → quick tests → full tests → restore |
| `report` | runner | score, per-file table, survivors with diffs |
| analyse | Claude | per survivor: real gap (with a suggested test) or equivalent (excluded) |

### Isolation: your checkout is never modified

Mutants are applied in a **sandbox copy** of the repo under `~/.mutantx/`, never in your
working tree. You can keep editing while a run is going, and a crash or Ctrl-C can't leave a
bug in your code. The sandbox:

- is a copy of your *working tree*: tracked files, untracked non-ignored files and submodules,
  uncommitted edits included,
- persists between runs and only re-copies changed files, so C++ build dirs stay warm and
  rebuilds are incremental,
- links dependency dirs instead of copying them. `node_modules` is rebuilt as a dir of links,
  so workspace packages resolve to the sandbox copy. `.venv` is linked, and `PYTHONPATH` puts
  the sandbox's sources first,
- repairs itself if a run died with a mutant applied.

Each mutant runs in its own process group. On timeout the whole group is killed, so there are
no orphaned test processes.

### Statuses and score

| Status | Meaning | Score |
|---|---|---|
| `killed` | a test failed (flagged `crashed` if the test process segfaulted, hit a sanitizer or panicked; C `assert()` aborts and uncaught C++ exceptions are plain kills) | detected |
| `timeout` | tests hung (e.g. infinite loop, deadlock) | detected |
| `survived` | all tests passed | missed |
| `compile_error` | the build failed, or Go `[build failed]` / TS `error TSxxxx` | excluded |
| `equivalent` | Claude judged no input can distinguish it | excluded |
| `skipped` / `error` | the mutant could not be applied, or the runner failed | excluded |

Score = (killed + timeout) / (killed + timeout + survived). The report shows how many
mutants were scored, and calls a score from fewer than 10 a sample.

The baseline must pass, and must actually run tests. A command that runs zero tests is
rejected, because every mutant would "survive". If every mutant survives anyway, the report
warns that the tests are probably not running the sandbox copy.

### Storage and caching

Everything lives in `$MUTANTX_HOME` (default `~/.mutantx`). Nothing is written to your repo.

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

- **Mutants are keyed by file content.** Editing a file generates new mutants for it alone.
  Switching branches back and forth reuses both versions' mutants. Clones of the same remote
  share them.
- **Results are keyed by a fingerprint of the whole tree plus the commands.** Change anything
  (add a test, say) and mutants are re-tested; nothing stale is reported. With
  `retest=survivors`, earlier kills are kept and only survivors run again.
- Runs are resumable: results are saved after every mutant.
- `runner.py gc [--days 30] [--sandboxes]` prunes old file versions, runs, checkouts that no
  longer exist and, optionally, sandboxes.

## Language support

Each language has a guide that Claude reads before generating mutants. The guides cover
realistic bug patterns, how to avoid compile errors, and toolchain traps:
[TypeScript](skills/mutate/languages/typescript.md), [Python](skills/mutate/languages/python.md),
[Go](skills/mutate/languages/go.md), [C/C++](skills/mutate/languages/cpp.md).

| Language | Detected test command | Quick pass | Compile errors detected by |
|---|---|---|---|
| TypeScript/JS | `vitest run --bail=1` / `jest --ci --bail` / `npm test` / `node --test` (pnpm, yarn, bun aware) | `vitest related {file}` / `jest --findRelatedTests {file}` | `error TSxxxx` in output |
| Python | `.venv/bin/python -m pytest -x -q` (unittest fallback) | none | in-process `compile()` at `add` time |
| Go | `go test -failfast ./...` (from the `go.mod` dir) | `go test ./{dir}` (the mutant's package) | `[build failed]` in output |
| C/C++ | CMake: configure once, `cmake --build`, `ctest --stop-on-failure`; Meson, Bazel, Make | none | separate build step |

## Using it in CI

The runner is a plain CLI and works without Claude once mutants exist. Cached mutants can be
re-tested in CI, for example on a schedule:

```bash
python3 skills/mutate/runner.py plan
python3 skills/mutate/runner.py run --jobs 4
python3 skills/mutate/runner.py report --fail-under 70
```

Set `MUTANTX_HOME` to a cached directory so mutants persist between CI runs.

## Limitations

- **Cost:** generating mutants uses LLM tokens, once per file version. Running them costs
  nothing. Scope with `files=` or `since=`.
- **Time:** each mutant runs the tests, so a slow suite multiplies. Use a `quick-cmd`, a narrower
  `test-cmd`, and `jobs=N`.
- **Flaky tests** inflate the score: a flaky failure counts as a kill.
- **Absolute paths:** tests that hard-code the checkout's absolute path, or Go `replace`
  directives pointing outside the repo, see the real code instead of the sandbox.
- macOS and Linux only (uses `fcntl` and process groups).

## Try it on the demos

`demos/python` and `demos/cpp` are small calculators whose tests have deliberate gaps. See
[TUTORIAL.md](TUTORIAL.md) for a walkthrough and [DEMO.md](DEMO.md) for a live-demo script.
[simple_demo.txt](simple_demo.txt) is a single prompt that imitates MutantX with no install.

## Development

```bash
python3 -m pytest tests -q   # end-to-end tests: Python, TS (node --test), Go, C++ (CMake, Make demo); skips missing toolchains
```

Open work is in [ROADMAP.md](ROADMAP.md). See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

MIT, see [LICENSE](LICENSE).
