# C / C++

## Bugs worth injecting

| Pattern | Mutation |
|---|---|
| Boundaries | `<` ↔ `<=` in loops and range checks; `size() - 1` → `size()` only if it doesn't index out of bounds |
| Signed/unsigned | `if (n > 0)` → `if (n >= 0)` on a signed value; `int` loop counter compared to `size_t` (keep it warning-free) |
| Logic | `&&` ↔ `\|\|`; `!` dropped; `==` ↔ `!=` |
| Arithmetic | `+` ↔ `-`; `*` → `/` only where the divisor can't be 0; `<<` ↔ `>>` in bit manipulation; `&` ↔ `\|` on flags |
| Switch | drop a `break` (fall-through), drop a `case` |
| Returns and error codes | `return -1;` → `return 0;`; `return false;` → `return true;`; `if (rc != 0) return rc;` removed |
| Constants | buffer/limit constants changed (`kMaxRetries = 3` → `1`); default member initializers |
| Containers | `insert` ↔ `insert_or_assign`/`emplace` (overwrite semantics), `find(...) != end()` → `== end()`, `std::lower_bound` ↔ `std::upper_bound` |
| Copy vs reference | `for (auto& x : v)` → `for (auto x : v)` when the loop modifies `x` (writes are lost) |
| Move | add `std::move` where the source is used later is UB-adjacent; avoid it. Use `std::move` removed from a sink arg (behaviour differs only for move-only side effects, often equivalent) sparingly |
| Floating point | `<` ↔ `<=` against epsilon; `std::floor` ↔ `std::ceil` ↔ `std::round` |
| RAII / locks | remove a `std::lock_guard` line (race; caught only by TSan or a stress test) |

## Never inject undefined behaviour

UB makes results nondeterministic: a mutant may pass, crash or "work" depending on the
optimizer, which turns the score into noise. Don't create:

- out-of-bounds indexing (`v[i]` with `i <= size()`), unless the code checks bounds or uses `.at()`,
- null dereference, use-after-free, use-after-move, dangling references,
- signed integer overflow, shifts by ≥ width, uninitialized reads,
- data races (unless the tests run under TSan).

If the project builds tests with sanitizers (ASan/UBSan), boundary mutants in raw arrays become
fair game. The sanitizer turns UB into a deterministic failure.

## Stay compilable

The runner builds each mutant first. A build failure is `compile_error` and is excluded from the
score. Builds are the slow part, so wasted mutants cost real time:

- Keep types and signatures intact: no `const` removal, no changes to template arguments.
- `-Werror` builds: no unused variables, sign-compare or fallthrough warnings (use
  `[[fallthrough]]` awareness: dropping a `break` may trigger `-Wimplicit-fallthrough`).
- **Prefer `.cpp`/`.cc` files over headers.** A header mutation rebuilds every translation unit
  that includes it. Mutate headers only for inline/template code that has no `.cpp`.
- Don't touch macros, `#if` blocks, `constexpr` used in `static_assert`, or code compiled out
  in the test build.

## Toolchain notes

- CMake (detected): setup `cmake -S . -B build-mutantx -DCMAKE_BUILD_TYPE=Debug -DBUILD_TESTING=ON`,
  build `cmake --build build-mutantx --parallel`, test
  `ctest --test-dir build-mutantx --output-on-failure --stop-on-failure`.
  The build dir lives inside the sandbox and persists, so after the first full build each
  mutant recompiles one translation unit and relinks.
- With `CMakePresets.json`, use the project's test preset:
  `setup-cmd="cmake --preset dev"`, `build-cmd="cmake --build --preset dev"`, `test-cmd="ctest --preset dev --stop-on-failure"`.
  Make sure the preset's `binaryDir` is relative (`${sourceDir}/build/...`).
- Install **ccache** (picked up automatically) and **ninja** (used if present). Both cut
  per-mutant time a lot, especially with `jobs>1` where each sandbox has its own build dir.
- Narrow the test command when possible: `ctest -R stats --stop-on-failure`, or point at one
  GoogleTest binary: `test-cmd="build-mutantx/tests/stats_test --gtest_brief=1"`.
- Meson: `meson setup build-mutantx` / `meson compile -C build-mutantx` / `meson test -C build-mutantx`.
  Bazel: `bazel test //...`. The sandbox is a different workspace path, so the first build is
  cold. Makefiles: `make -j` and `make test`/`make check`.
- The runner guarantees that each mutant and each restore is written in a later second than the
  previous build finished. This prevents stale objects with build tools that compare whole-second
  mtimes (e.g. Apple's make 3.81).
