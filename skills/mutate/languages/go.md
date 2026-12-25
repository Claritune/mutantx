# Go

## Bugs worth injecting

| Pattern | Mutation |
|---|---|
| Error checks | `if err != nil {` → `if err == nil {`; drop `return err` so execution continues (keep the code compiling, see below) |
| Wrapped errors | `errors.Is(err, ErrNotFound)` → `err == ErrNotFound` (breaks once errors are wrapped) |
| Error returned | `return nil, err` → `return nil, nil`; `return x, nil` → `return x, ErrSomething` |
| Shadowing | `x, err = f()` → `x, err := f()` inside a block (outer `err` stays nil). Classic, realistic, and compiles if `x` is used |
| Boundaries | `<` ↔ `<=`; `s[:n]` → `s[:n-1]`; `len(s)-1` → `len(s)` only where it doesn't panic for every input |
| Loop control | `continue` ↔ `break`; drop a `break` in a `for`/`select` |
| Concurrency | remove `mu.Lock()`/`defer mu.Unlock()` as a pair; drop `wg.Done()` (hangs: shows as `timeout`, counted killed); `ctx.Done()` case removed |
| Defer | drop a `defer f.Close()` or `defer tx.Rollback()`; swap order of two defers when order matters |
| Maps/slices | `append(dst, src...)` → `append(src, dst...)`; `copy(dst, src)` → `copy(src, dst)`; check `ok` → ignore `ok` |
| Zero values | `return &Config{Timeout: d}` → `return &Config{}`; `time.Duration(n) * time.Second` → `time.Duration(n)` |
| Bool logic | `&&` ↔ `\|\|`; `!ok` → `ok` |
| Switch | drop a case (falls into `default`); `fallthrough` added where it changes the result |
| Time/context | `time.Now().After(exp)` → `time.Now().Before(exp)`; `context.WithTimeout(ctx, d)` → `context.WithTimeout(context.Background(), d)` |

## Compile errors are the main waste in Go

Go refuses to compile unused variables and unused imports, so the runner marks those mutants
`compile_error`. It detects `[build failed]` in `go test` output, and they're excluded from the
score. Avoid these:

- Removing the only use of a variable (`sum += x` → deleted leaves `x` unused): mutate the
  value instead (`sum += x` → `sum -= x`).
- Removing the only call into an imported package: the import becomes unused.
- Removing `return err` leaves a missing return in a function that needs one. Replace
  `return x, err` with `return x, nil` instead.
- Changing `:=` to `=` for a new variable, or `=` to `:=` when nothing new is declared on the left.
- Type mismatches: `int` vs `int64`, `time.Duration` arithmetic with untyped vs typed values.

Don't mutate: struct tags, generated files (`// Code generated ... DO NOT EDIT.` files are
skipped automatically), `String()` methods used only for logging, or `init()` registration.

## Toolchain notes

- Commands: `go test -failfast ./...`, with a quick pass of `go test -failfast ./{dir}` that runs
  only the mutated file's package first. Most kills happen there. Survivors are confirmed with
  the full suite.
- Go's test cache is keyed by file contents, so unchanged packages return cached results almost
  instantly. Don't add `-count=1`.
- `go vet` runs as part of `go test`. A mutant that makes vet fail counts as killed. That is
  usually fair (e.g. a printf verb mismatch).
- Modules: commands run in the directory of the nearest `go.mod` (`workdir`). In a multi-module
  repo, pick the module with `workdir=services/api` and `files="services/api/**/*.go"`.
- `replace` directives pointing outside the repo (`../other`) break in the sandbox. Use absolute
  paths in a `go.work`, or run without `replace`.
- Race-sensitive code: add `-race` to the test command so that removing a lock is caught (slower).
- Integration tests behind build tags (`//go:build integration`) don't run unless the test command
  adds `-tags integration`.
