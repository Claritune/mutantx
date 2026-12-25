# MutantX

AI-powered mutation testing, shipped as a Claude Code plugin (`mutantx`, skill `/mutantx:mutate`).

## Layout

- `skills/mutate/SKILL.md`: the skill. Claude generates mutants and analyses survivors.
- `skills/mutate/runner.py`: everything mechanical (plan, add, capture, run, status, report,
  annotate, config, where, gc). Stdlib only, Python ≥ 3.8, JSON on stdout.
- `skills/mutate/languages/*.md`: per-language mutation guides, loaded on demand.
- `.claude-plugin/plugin.json`, `marketplace.json`: plugin manifest, and a marketplace listing this
  repo as the plugin. Bump `version` to ship an update. Check with `claude plugin validate .`.
- `install.sh`: dev install; links the repo as `${CLAUDE_CONFIG_DIR:-~/.claude}/skills/mutantx`
  (loads as `mutantx@skills-dir`).
- `tests/test_runner.py`: end-to-end tests that build throwaway repos per language. Some copy
  `demos/` into a temp repo, so changing a demo's code or tests can break them.
- `demos/python`, `demos/cpp`: small calculators whose tests have deliberate gaps.
- `ROADMAP.md`: open work. `TUTORIAL.md`, `DEMO.md`: user walkthrough and live-demo script.

## Invariants (don't break these)

- The runner never writes to the user's repository. Mutants run in sandbox copies under
  `$MUTANTX_HOME` (default `~/.mutantx`).
- Claude never writes diffs. It sends `original`/`replacement` text and the runner builds
  patches.
- Mutant sets are keyed by (file path, file content hash). Results are keyed by a fingerprint
  of the whole tree plus the commands.
- `compile_error`, `equivalent`, `skipped` and `error` are excluded from the score. `crashed`
  is a flag on `killed`, not a status of its own.
- A mutant or restore write must land in a later second than the last build finished
  (whole-second mtime build tools).

## Testing

```bash
python3 -m pytest tests -q
```

Tests create repos in pytest's tmp dir. Never build fixtures inside this repository.
