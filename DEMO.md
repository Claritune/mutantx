# MutantX live demo: C++

A script for a live demo on the C++ calculator in `demos/cpp` (test command `make test`).
About 20 minutes. Acts 4, 8 and 9 can be dropped for a shorter slot.

Mutant generation is done by Claude, so the exact mutants, ids and score differ between runs. The
script says what to look for, not exact numbers.

## Setup (before the demo)

The demo edits the C++ files (a hand-written bug, a new test), so run it in a copy of the demo,
not in the MutantX clone. Use a fresh `MUTANTX_HOME` so no earlier mutants or saved commands
are reused.

```bash
# MutantX installed as a plugin (/plugin install mutantx --marketplace Claritune/mutantx)
# or from a clone with ./install.sh

rm -rf /tmp/mx-demo /tmp/mx-demo-home
cp -R ~/Code/mutantx/demos/cpp /tmp/mx-demo
cd /tmp/mx-demo
git init -q && git add -A && git commit -qm "C++ calculator demo"

make test && make clean     # => All tests passed!
export MUTANTX_HOME=/tmp/mx-demo-home
claude                      # start Claude Code here, with MUTANTX_HOME set
```

Have `calculator.cpp` and `test_calculator.cpp` open in an editor.

Without the copy, the same run works from the root of the MutantX clone with
`/mutantx:mutate files="demos/cpp/calculator.cpp"` (it detects workdir `demos/cpp`, `make -j` and
`make test`). Acts 6 and 7 then edit files in the clone; revert them afterwards.

## Act 1: the problem (2 min)

**Say:** "These tests pass. A coverage tool would show most lines as hit. Would they catch a bug?"

Show the code:

- `calculator.cpp`: 9 functions: add, subtract, multiply, divide, clamp, factorial, fibonacci,
  gcd, is_prime.
- `test_calculator.cpp`: 7 test functions using `assert`. The comments admit the gaps:
  - `clamp()` and `factorial()` have no tests at all,
  - `divide()` never checks the divide-by-zero exception,
  - `fibonacci()` never checks `fib(0)` or `fib(1)`,
  - `gcd()` never passes a 0,
  - `is_prime()` never checks 0, 1, 2 or negatives.

**Say:** "Mutation testing puts realistic bugs into the code and checks whether the tests fail.
Let's see how many of these gaps it finds without being told."

## Act 2: the first run (5 min)

```
/mutantx:mutate
```

Narrate as it goes:

1. **Plan.** "The runner detects C++ with a Makefile: build `make -j`, test `make test`, one file
   to mutate, `calculator.cpp`. The header has no logic, so it's skipped." Claude asks once
   whether the commands are right. Confirm. "They're saved for this repo; next time no
   questions."
2. **Generate.** "Claude reads the C/C++ guide and the source, not the tests, and picks about
   five bugs a person could write: off-by-ones, inverted conditions, wrong return values. It
   sends each as an original/replacement text pair; the runner builds and checks the patch."
3. **Run.** "This runs in the background in a sandbox copy under `~/.mutantx`, not in my
   checkout. For each mutant: apply, build, run the tests, restore." Ask "how is it going?" to
   show `status` (done/total, counts, ETA). The demo suite is fast; the run takes seconds.
4. **Report.** Claude presents the score with the number of mutants scored, and the biggest gaps.

**Key moment:** the score is low. Point at the "scored" count: "Five or eight mutants is a
sample, and the report says so. Still, every survivor is a concrete bug the tests would let
through."

If a mutant shows as `crashed` (a segfault, say): "Still counted as caught, but a crash stops the
run, so the tests after it didn't run." Failed `assert()`s and uncaught exceptions are plain
kills, not crashes.

## Act 3: survivor analysis (3 min)

Open the report. Claude printed the path; `where` shows it too.

Walk through 2–3 survivors. For each:

- **The diff:** what bug was injected.
- **Why it matters:** Claude's explanation of what would break.
- **Suggested test:** an `assert`-style test in the project's own style that fails with the bug.

**Say:** "For each survivor Claude decided: real gap, or equivalent, meaning no input can tell the
difference. Equivalent ones are excluded from the score. 'Hard to test' doesn't count as
equivalent."

Point out the **Recommendations** section and the **By file** table.

## Act 4: caching (1 min)

Run again without changing anything:

```
/mutantx:mutate
```

**Point out:** "The plan says `calculator.cpp` is cached: no generation, no tokens. Nothing in the
tree changed, so the results are still valid and nothing is re-tested. Mutants are stored by the
file's content hash, results by a fingerprint of the whole tree plus the commands."

## Act 5: the checkout is untouched (1 min)

In a terminal:

```bash
git status        # clean
```

**Say:** "Every mutant was applied, built and tested in the sandbox. My working tree was never
written to, so there's nothing to revert and no clean-tree requirement. I could have kept editing
during the run."

## Act 6: a hand-written mutant (3 min)

**Say:** "Say I want to know whether one specific bug would be caught."

Edit `calculator.cpp`, in `is_prime`:

```cpp
    if (n <= 1) {     // change to:   if (n < 1) {
        return false;
    }
```

Save, don't commit. Then:

```
/mutantx:mutate capture=true
```

**Point out:**

- "The edit is stored as a mutant of the committed file, marked as hand-written."
- "The runner doesn't revert it for me. Claude offers to run `git restore calculator.cpp` and
  asks first, because it discards my edit." Accept, or run it yourself.
- Let Claude continue to the run. The hand-written mutant is tested with the generated ones.

**Key moment:** it survives. "No test checks `is_prime(1)`. A real boundary bug, and now we know
the suite wouldn't catch it."

## Act 7: close a gap and re-test only the survivors (3 min)

Pick a survivor from the report, for example one in `factorial` or `is_prime`. Ask Claude to add
its suggested test, or paste one into `test_calculator.cpp`:

```cpp
void test_factorial() {
    assert(factorial(0) == 1);
    assert(factorial(1) == 1);
    assert(factorial(5) == 120);
}

void test_is_prime_boundaries() {
    assert(is_prime(1) == false);
    assert(is_prime(2) == true);
    assert(is_prime(25) == false);
}
```

and call both from `main()`. Then:

```
/mutantx:mutate retest=survivors
```

**Point out:**

- "No generation: `calculator.cpp` didn't change, so its mutants are reused."
- "The tests changed, so results would normally all be re-tested. With `retest=survivors`, the
  earlier kills are kept and only the survivors run again."
- **Show the improved score.** The mutants the new tests target are now killed, including the
  hand-written `is_prime(1)` one.

## Act 8: change the code, regenerate one file (2 min)

Make a real change to `calculator.cpp`, for example a new guard in `clamp`:

```cpp
double clamp(double value, double min_val, double max_val) {
    if (min_val > max_val) {
        throw std::invalid_argument("min greater than max");
    }
    ...
```

```
/mutantx:mutate
```

**Point out:** "The file's content hash changed, so the plan marks it `changed` and Claude
generates mutants for this version. In a bigger repo every other file keeps its cached mutants.
If I undo the change, the old version's mutants are still stored and get reused."

## Act 9: the runner without Claude (1 min)

**Say:** "Generation needs Claude. Running doesn't. In CI, cached mutants can be re-tested with
the plain runner."

```bash
R=~/Code/mutantx/skills/mutate/runner.py     # or the plugin's skills/mutate/runner.py
python3 $R plan
python3 $R run
python3 $R report --fail-under 70; echo "exit $?"    # exit 3 below 70%
```

Output is JSON. With `MUTANTX_HOME` pointing at a cached directory, mutants persist between CI runs.

## Closing (1 min)

1. **Mutation testing checks the tests, not just which lines ran.**
2. **The mutants are realistic bugs** chosen by reading the code, not every operator swapped
   everywhere: a handful per file, few equivalent or uncompilable ones.
3. **Each survivor comes with why it matters and a test** in the project's own style.
4. **Your checkout is never touched.** Mutants run in a sandbox copy; nothing is written to the
   repo.
5. **Cached by content.** Tokens are spent once per file version; re-testing is free, and
   `retest=survivors` re-checks just the gaps after adding tests.
6. **Your own bugs too.** `capture=true` turns an uncommitted edit into a mutant.

## Afterwards

```bash
rm -rf /tmp/mx-demo /tmp/mx-demo-home
```

## Quick reference

| Command | What it does | Tokens |
|---|---|---|
| `/mutantx:mutate` | plan, generate for new or changed files, run, report, analyse survivors | for generation and analysis |
| `/mutantx:mutate files="demos/cpp/calculator.cpp"` | the same, from the root of the MutantX clone | same |
| `/mutantx:mutate capture=true` | store your uncommitted edit as a hand-written mutant | none for the capture |
| `/mutantx:mutate retest=survivors` | keep earlier kills, re-test the rest | analysis of new survivors only |
| `/mutantx:mutate regen=true` | discard cached generated mutants for the selected files | yes |
| `python3 runner.py status` | progress of the current or last run | none |
| `python3 runner.py where` | report, store and sandbox paths | none |
| `python3 runner.py plan` / `run` / `report --fail-under N` | re-test cached mutants without Claude | none |
