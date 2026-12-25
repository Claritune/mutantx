# Contributing to MutantX

MutantX is AI-powered mutation testing, shipped as a Claude Code plugin. Claude writes the
mutants and analyses the survivors; a stdlib Python runner does everything mechanical.

## Project structure

```
.claude-plugin/        plugin manifest and marketplace listing
skills/mutate/
  SKILL.md             the skill: workflow Claude follows for /mutantx:mutate
  runner.py            plan, add, capture, run, status, report, annotate, config, where, gc
  languages/*.md       per-language mutation guides (TypeScript, Python, Go, C++)
tests/test_runner.py   end-to-end tests; each builds a throwaway repo in a temp dir
demos/python, demos/cpp  small projects with deliberate test gaps
```

`CLAUDE.md` lists the invariants the runner must keep (it never writes to the user's repo,
Claude never writes diffs, how mutants and results are keyed, what the score excludes).

## Setup

```bash
git clone git@github.com:Claritune/mutantx.git && cd mutantx
./install.sh            # links the repo as a plugin in ~/.claude/skills/mutantx
python3 -m pytest tests -q
```

The tests skip languages whose toolchain is missing. Never build test fixtures inside this
repository: use pytest's `tmp_path`.

## What to contribute

- **Mutation guidance:** sharper, realistic bug patterns in `languages/*.md`, or a guide for a
  new language. Give the category, a one-line description and a concrete example.
- **Runner:** better command detection for a build system or test runner, compile-error and
  crash patterns, speedups. Add an end-to-end test for each behaviour change.
- **Demos:** small, self-contained projects with a README, real logic, and tests that
  deliberately miss some cases. No external services.
- **Roadmap items:** see `ROADMAP.md`.

## Checks before a pull request

1. `python3 -m pytest tests -q` passes.
2. `claude plugin validate .` passes.
3. If the skill changed, run `/mutantx:mutate` on a demo and read the report.
4. Bump `version` in `.claude-plugin/plugin.json` for a user-visible change.

## License

By contributing, you agree that your contributions are licensed under the MIT License.
