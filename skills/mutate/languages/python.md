# Python

## Bugs worth injecting

| Pattern | Mutation |
|---|---|
| Truthiness vs None | `if x is not None:` → `if x:` (breaks on `0`, `""`, `[]`); `x or default` where `x` can be `0` |
| Identity | `is None` → `is not None`; avoid `==` ↔ `is` on small ints and strings (equivalent by accident) |
| Boundaries | `range(n)` → `range(n - 1)`; `<` ↔ `<=`; slice `items[1:]` → `items[2:]`, `[:-1]` → `[:]` |
| Division | `//` → `/` where the result is used as an int that still works (e.g. in arithmetic, not indexing), `round()` removed |
| Dict access | `d.get(k, default)` → `d.get(k)` (None leaks out); `d.setdefault` → `d.get` (no write-back) |
| Mutating shared state | `items = list(items)` removed before mutating; `copy.deepcopy(cfg)` → `cfg` |
| Exceptions | `except ValueError:` → `except Exception:` (swallows more); `raise` → `pass`; drop `raise ... from` re-raise |
| Context/cleanup | remove a `finally` cleanup call, `with lock:` body moved out (only if it still parses) |
| Sorting | `sorted(xs, key=k)` → `sorted(xs)`; `reverse=True` → `reverse=False` |
| Boolean ops | `and` ↔ `or`; `any` ↔ `all`; `not in` ↔ `in` |
| Return values | `return result` → `return None` where callers use it; `return True` → `return False` |
| Comprehension filter | drop the `if` in `[x for x in xs if x.active]` |
| Dates/time | `<` ↔ `<=` on `datetime`, `timedelta(days=1)` → `timedelta(days=0)`, naive vs aware (`tz=` removed) |
| Async | drop `await` on a coroutine whose result is used later (shows as a warning plus a wrong value) |
| Defaults | change a keyword default value. Never introduce a mutable default: it's sabotage, not a realistic edit |

## Stay valid

The runner compiles each mutant and rejects Python syntax errors at `add` time. It can't see
`NameError`, `AttributeError` or a wrong-type crash at import, which count as kills but tell
nothing. Keep names and signatures intact.

Avoid mutating: type hints, `__all__`, dataclass field declarations (unless it's a default value
with behaviour), `__repr__`/`__str__`, logging calls, and `if TYPE_CHECKING:` blocks.

## Toolchain notes

- The detected command is `.venv/bin/python -m pytest -x -q -p no:cacheprovider`, using the
  repo's `.venv` (linked into the sandbox, not copied). `-x` stops at the first failure.
- **Don't use `uv run`, `poetry run`, `hatch run` or `tox` as the test command.** In the
  sandbox they may re-sync or re-install the project into the shared `.venv` and point it at
  the sandbox. Call the env's interpreter directly. For a central poetry venv:
  `test-cmd="$(poetry env info -p)/bin/python -m pytest -x -q"` (resolve the path once and save it).
- Editable installs (`pip install -e .`) point the venv at the real checkout. The runner puts
  the sandbox's `src/` and root first on `PYTHONPATH`, which wins for src and flat layouts. If
  every mutant survives, check `python -c "import pkg; print(pkg.__file__)"` from the sandbox
  (`runner.py where` gives its path).
- `PYTHONDONTWRITEBYTECODE=1` is set, so stale `.pyc` files can't hide a mutant.
- Slow suites: narrow `test-cmd` to the relevant test dir (`... -m pytest tests/billing -x -q`), or
  add `-n auto` if `pytest-xdist` is installed. Exclude tests that need network or Docker
  (`-m "not integration"`).
- Django: `test-cmd=".venv/bin/python manage.py test --failfast --parallel 1"`. Make sure the
  test settings use SQLite or a test DB, and use `jobs=1` unless each sandbox gets its own DB.
