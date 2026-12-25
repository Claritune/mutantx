# MutantX

AI-powered mutation testing, shipped as a global Claude Code skill (`/mutate`).

## Layout

- `skills/mutate/SKILL.md`: the skill. Claude generates mutants and analyses survivors.
- `skills/mutate/runner.py`: everything mechanical (plan, add, run, report, annotate, config,
  where, gc). Stdlib only, Python ≥ 3.8, JSON on stdout.
- `skills/mutate/languages/*.md`: per-language mutation guides, loaded on demand.
- `install.sh`: symlinks `skills/mutate` into `${CLAUDE_CONFIG_DIR:-~/.claude}/skills/`.
- `tests/test_runner.py`: end-to-end tests that build throwaway repos per language.

## Invariants (don't break these)

- The runner never writes to the user's repository. Mutants run in sandbox copies under
  `$MUTANTX_HOME` (default `~/.mutantx`).
- Claude never writes diffs. It sends `original`/`replacement` text and the runner builds
  patches.
- Mutant sets are keyed by (file path, file content hash). Results are keyed by a fingerprint
  of the whole tree plus the commands.
- `compile_error`, `equivalent`, `skipped` and `error` are excluded from the score.
- A mutant or restore write must land in a later second than the last build finished
  (whole-second mtime build tools).

## Testing

```bash
python3 -m pytest tests -q
```

Tests create repos in pytest's tmp dir. Never build fixtures inside this repository.
