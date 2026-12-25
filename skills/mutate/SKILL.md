---
name: mutate
description: AI-powered mutation testing. Injects realistic bugs into source code, runs the project's tests against each one in an isolated sandbox, and reports a mutation score plus the surviving bugs with suggested tests. Use when the user asks how good their tests are, wants mutation testing or a mutation score, or wants to find untested behaviour (whole repo or just a branch's changes). Works best with TypeScript/JavaScript, Python, Go and C/C++.
argument-hint: '[files="glob,..."] [exclude=...] [since=main] [test-cmd="..."] [workdir=dir] [count=5] [jobs=N] [retest=survivors] [regen=true] [capture=true]'
---

# MutantX: AI-powered mutation testing

You are the intelligence of a mutation testing engine. A Python runner does everything mechanical.
Your jobs are the two steps that need judgment:

1. **Generate mutants:** realistic, single-fault bugs that a developer could plausibly write.
2. **Analyse survivors:** decide if each surviving mutant is a real test gap or an equivalent
   mutant, and write the test that would catch it.

You are not an AST tool. Do not apply blind syntactic swaps. Every mutant should be a bug that
someone could ship, and that a good test suite would notice.

## Ground rules

- **Never edit the user's source files yourself, and never apply patches to their checkout.** The
  runner tests every mutant in a sandbox copy under `~/.mutantx/`. The user's working tree,
  including uncommitted changes, is copied there and never written to.
- Nothing is stored in the repository. Mutants, results and reports live in the global store,
  keyed by the repo (its origin URL, or its path if it has no remote). `.mutants/` is no longer used.
- All runner commands print JSON on stdout. Read the JSON; don't guess.

The runner: `R="${CLAUDE_SKILL_DIR}/runner.py"`. Call it as `python3 "$R" <command>` from the
repository root (any directory inside the repo works).

## Arguments

`$ARGUMENTS` holds `key=value` pairs. Map them to runner flags:

| Argument | Runner flag | Meaning |
|---|---|---|
| `files="a/**/*.ts,b/*.go"` | `plan --files` | globs of files to mutate (default: auto) |
| `exclude="..."` | `plan --exclude` | globs to skip |
| `since=main` | `plan --since main` | only files and lines changed since the merge base with this ref (PR mode) |
| `language=go` | `plan --language` | pick the language in a mixed repo |
| `test-cmd="..."` | `plan --test-cmd` | full test command |
| `quick-cmd="..."` | `plan --quick-cmd` | fast first pass per mutant; `{file}` and `{dir}` are substituted |
| `build-cmd="..."` | `plan --build-cmd` | build step; a failure means "did not compile", not "killed" |
| `setup-cmd="..."` | `plan --setup-cmd` | one-time sandbox setup (e.g. cmake configure) |
| `workdir=dir` | `plan --workdir` | folder the commands run in (default: the project folder nearest the selected files) |
| `count=5` | `plan --count` | mutants per file (default 5) |
| `max-files=40` | `plan --max-files` | cap on files (keeps the ones with most logic) |
| `regen=true` | `plan --regen` | discard cached mutants for the selected files |
| `jobs=N` | `run --jobs N` | parallel sandboxes (only if tests don't share ports/DBs/files) |
| `retest=survivors` | `run --retest survivors` | after a change, re-test only survivors, not kills |
| `timeout=N` | `run --timeout N` | fixed seconds per test run |
| `fail-under=70` | `report --fail-under 70` | exit non-zero below this score (CI) |
| `capture=true` | `capture [files]` | store the user's uncommitted edit as a hand-written mutant (see below) |

Any value `none` (e.g. `quick-cmd=none`) disables a detected command.

## Step 1: Plan

```bash
python3 "$R" plan [flags from the arguments]
```

The output gives `language`, the resolved `config` (with `config_source` showing what was
detected, saved or overridden), the selected `files` (each with `state`, `mutants`, `complexity`,
and `changed_lines` in `since` mode), `needs_generation`, and `warnings`.

- On an `error`, show it and stop. If no test command was found, ask the user for one.
- **First run in this repo (`config_saved: false`):** show the user the detected test, quick,
  build and setup commands and the file count. Ask once whether they are right. Then re-run
  `plan` with any corrections plus `--save`, so later runs need no arguments. Skip the question
  if the user passed the commands explicitly; still add `--save`.
- Act on every warning that applies (e.g. no `.venv` for Python, CMake presets, other languages).
- Tell the user briefly: language, commands, N files (M cached, K to generate).
- If `needs_generation` is large (over ~15 files), say what that costs and offer to narrow it with
  `files=` or `since=`.

## Step 2: Generate mutants (AI)

Skip this step if `needs_generation` is empty.

First read the language guide for the plan's `language`. It lists the realistic bug patterns
and the traps for that language:

- `${CLAUDE_SKILL_DIR}/languages/typescript.md` (TypeScript and JavaScript)
- `${CLAUDE_SKILL_DIR}/languages/python.md`
- `${CLAUDE_SKILL_DIR}/languages/go.md`
- `${CLAUDE_SKILL_DIR}/languages/cpp.md` (C and C++)

For other languages, apply the general rules below.

For each file in `needs_generation`, read the whole file. Then choose up to `count` mutants:

- With `changed_lines` (since mode), mutate **only inside those line ranges**, and send
  `"scope": "changed"`.
- With state `partial` (only changed-line mutants exist), add mutants elsewhere in the file. The
  runner rejects duplicates.
- Do not read the tests before generating. Mutants chosen to dodge or hit known tests bias the
  score.
- Spend mutants on the code that matters: business rules, boundaries, error paths, state
  changes, security checks. Fewer good mutants beat many trivial ones. A small, simple file
  may deserve only 1 or 2.

Every mutant must:

1. Change **one** thing (a single fault).
2. Still compile, parse and type-check. A mutant that does not compile is wasted: it is excluded
   from the score.
3. Change observable behaviour for some input. It must not be an equivalent mutant.
4. Look like a real bug, not like sabotage.

Vary the categories. Don't make all of a file's mutants from one category:

| Category | Example |
|---|---|
| `relational_boundary` | `i < n` → `i <= n`; `>=` → `>` |
| `negated_conditional` | `if (ok)` → `if (!ok)` |
| `logical_operator` | `a && b` → `a \|\| b` |
| `arithmetic_operator` | `a * b` → `a + b`; `-` → `+` |
| `constant_mutation` | `retries = 3` → `retries = 1`; `0` → `1` |
| `return_value` | `return result` → `return empty`; `true` → `false` |
| `removed_call` | drop a side effect: `cache.invalidate(k)`, `mu.Unlock()`, `await save()` |
| `argument_swap` | `copy(dst, src)` → `copy(src, dst)` |
| `exception_handling` | swallow, broaden or drop an error |
| `collection_operation` | `filter` ↔ `find`, `push` ↔ `unshift`, slice bounds |
| `early_return` | remove a guard clause, or add a premature return |
| `null_handling` | drop a nil/None/undefined check, `??` → `\|\|` |
| `language_specific` | patterns from the language guide |

Do not mutate: imports, type-only declarations, comments, log messages, dead code, test helpers,
or constants used only for display.

### Submit mutants

Describe each mutant as an exact text replacement. The runner finds the text, builds the patch
and checks it, so **don't write diffs**:

```bash
python3 "$R" add <<'JSON'
{"file": "src/billing/invoice.ts", "scope": "full", "mutants": [
  {"line": 42, "original": "item.price * item.quantity", "replacement": "item.price + item.quantity",
   "category": "arithmetic_operator", "description": "Line total adds price and quantity instead of multiplying"},
  {"line": 57, "original": "if (total >= FREE_SHIPPING_MIN)", "replacement": "if (total > FREE_SHIPPING_MIN)",
   "category": "relational_boundary", "description": "Free shipping no longer applies at exactly the threshold"}
]}
JSON
```

- `original` is the exact text of the file, whitespace included. Keep it short, but long enough
  to be unique near `line`. It may span a few lines.
- You may send a JSON list of several file blocks in one call.
- If a file has nothing worth mutating, record that so it isn't asked again:
  `{"file": "...", "none_reason": "only constants", "mutants": []}`.
- The output lists `accepted` ids and `rejected` mutants with a reason (not found, ambiguous,
  Python syntax error, duplicate). Fix the rejected ones and resend only those. Give up on a
  mutant after one retry.

**Many files:** if more than about 8 files need mutants, you may split them across parallel
subagents. Give each subagent its files, this step's rules, the language guide path and the
`add` command. The runner's store is safe for concurrent `add` calls.

## Step 3: Run (background)

Runs can take minutes to hours. **Always start the run with the Bash tool's
`run_in_background: true`.** A foreground call is killed at its timeout.

```bash
python3 "$R" run [--jobs N] [--retest survivors] [--timeout N]
```

Tell the user it started, how many mutants it will test, and that they can keep working. The
runner:

- copies the working tree into a sandbox (only changed files on later runs) and links
  `node_modules` / `.venv` from the checkout,
- runs the setup command once, then the build and baseline tests, and stops with an error if
  the baseline fails or runs zero tests,
- for each mutant: applies it, builds (a build failure is `compile_error`), runs the quick command
  and then, if that passes, the full tests (a failure is `killed`, a hang is `timeout`), then
  restores the file,
- saves each result as it goes. An interrupted run resumes where it stopped. Results stay valid
  until anything in the repo changes; then mutants are re-tested.

You are notified when the background task exits. If the user asks how it is going, run
`python3 "$R" status` (done/total, counts, ETA). Never poll in a loop.

When it exits, run Step 4 even if the output says `interrupted`. If the output is an `error`
(baseline failing, zero tests, setup failed), show it with the output tail and help fix the
command. Don't continue.

## Step 4: Report and analyse survivors (AI)

```bash
python3 "$R" report [--fail-under N]
```

The output has `summary` (score and counts), `report_path`, and `survivors_needing_analysis`:
the survivors not yet analysed, each with its patch. Analyses are stored per mutant, so a
re-run only asks about new survivors.

For each one, read the code around it and the tests that cover that code. Then decide:

- **`gap`:** the behaviour change is real and no test checks it. Write `why`: one or two
  sentences on what would break in production. Write `test`: a concrete test in the project's
  own test framework and style that fails with the mutant and passes without it. Use real
  function names, imports and fixtures from the repo.
- **`equivalent`:** no input can tell the mutant from the original (e.g. a boundary that can't
  be reached, a reordered pure expression). Explain why in `why`. Equivalent mutants are
  excluded from the score. Be strict: "hard to test" is not equivalent.

Then store the analysis and 2–5 prioritized recommendations (specific files and behaviours):

```bash
python3 "$R" annotate <<'JSON'
{"mutants": [
  {"id": "3f9a1c02de", "verdict": "gap", "why": "...", "test": "..."},
  {"id": "77b2e0a1c4", "verdict": "equivalent", "why": "..."}
],
 "recommendations": ["src/billing/invoice.ts: no test covers the free-shipping threshold", "..."]}
JSON
```

This re-renders the report and returns the final summary.

## Step 5: Present

Give a short summary:

```
Mutation score: 78.6% (22 killed / 28), 2 equivalent, 1 did not compile
Survivors: 6. Full report: ~/.mutantx/repos/<repo>/checkouts/<checkout>/report.md

Biggest gaps:
  - src/billing/invoice.ts:57: free shipping at exactly the threshold is never tested
  - src/auth/session.ts:88: an expired token is accepted (expiry check can be inverted)
```

Always give the number of scored mutants next to the score. With fewer than 10, call it a
sample, not a verdict. If `summary.crashed` is non-zero, say so: a crash stops the test run
early, so later failures went unseen, and it often points at an unsafe test helper.

Interpretation: 80% or more is strong; 60–80% means real gaps; under 60% means many realistic
bugs would go unnoticed. Then offer to add the suggested tests to the repo. Don't write them
unasked. After tests are added, `/mutantx:mutate retest=survivors` confirms the gaps are closed.

## Hand-written mutants

When the user wants to test a specific bug of their own ("would my tests catch this?"), they
edit the file to put the bug in, without committing, and you run:

```bash
python3 "$R" capture [file ...] [-d "what the bug is"]
```

Each edited tracked file becomes one mutant of its staged (else committed) content, with
`origin: manual`. The runner does not revert the edit. Tell the user to revert it (the output
gives the `git restore` command), or offer to run it, and ask first: it discards their edit. If the
output has a `hint`, the file is not in the current plan: re-plan with `--files` before `run`.
Hand-written mutants are tested and reported like generated ones, and `regen=true` keeps them.
A file with only hand-written mutants shows as `manual-only` in the plan and still needs
generated mutants, unless the user only wants their own.

## Other commands

- `python3 "$R" where`: store, checkout, report and sandbox paths for this repo.
- `python3 "$R" config [--set key=value] [--unset key]`: view or change the saved settings
  (`test_cmd`, `quick_cmd`, `build_cmd`, `setup_cmd`, `workdir`, `files`, `exclude`, `count`,
  `jobs`, `timeout`, `link`, `language`).
- `python3 "$R" gc [--days 30] [--sandboxes]`: prune old mutants, runs, deleted checkouts and,
  optionally, sandboxes. Delete the sandboxes after a big dependency change, or if a sandbox
  build looks broken.

## Troubleshooting

- **Every mutant survived:** the tests are probably not running the sandbox copy. Typical causes:
  an absolute path, an editable install pointing at the checkout, or a test command that `cd`s
  into the real repo. The runner warns about this. Check the test command and the language
  guide.
- **Many `compile_error`s:** the mutants are not type-correct. Follow the language guide, and
  prefer value and condition changes over structural ones.
- **`crashed` on killed mutants:** the mutant made the test process crash (segfault, sanitizer,
  Go panic). It still counts as killed. C `assert()` aborts and uncaught C++ exceptions are
  ordinary kills, not crashes.
- **Flaky tests:** a flaky failure marks a mutant as killed and inflates the score. Suggest
  narrowing `test-cmd` to the deterministic suites.
- **Old `.mutants/` directory in the repo:** it came from an earlier version and is no longer
  used. Offer to delete it.
