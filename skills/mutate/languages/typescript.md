# TypeScript / JavaScript

## Bugs worth injecting

The bugs TS/JS developers actually ship, in rough order of value:

| Pattern | Mutation |
|---|---|
| Nullish vs falsy | `x ?? fallback` → `x \|\| fallback` (breaks on `0`, `""`, `false`); `if (x != null)` → `if (x)` |
| Optional chaining | `user?.address?.city` → `user?.address.city` only where `address` can really be undefined |
| Missing `await` | `await repo.save(x)` → `repo.save(x)` (fire-and-forget; errors and ordering lost) |
| Promise handling | `Promise.all` → `Promise.allSettled` and the result is used unchanged; drop a `.catch` |
| Boundaries | `<` ↔ `<=` in loops, pagination (`offset + limit`), date ranges, `slice(0, n)` → `slice(0, n - 1)` |
| Array method | `find` → `filter(...)[0]` is equivalent, avoid it. Use `some` ↔ `every`, `findIndex` returning `-1` unchecked, `includes` on the wrong array |
| Sort comparator | `(a, b) => a - b` → `(a, b) => b - a`; drop the comparator from a numeric sort (sorts as strings) |
| Equality | `===` → `!==`. Avoid `===` → `==`: it's usually equivalent for same-typed values |
| Defaults | change a default parameter value; drop a spread so defaults overwrite input: `{...defaults, ...opts}` → `{...opts, ...defaults}` |
| Mutation vs copy | `[...arr].sort()` → `arr.sort()` (mutates the caller's array); `structuredClone(x)` → `x` |
| String/number | `parseInt(s, 10)` → `parseInt(s)` is mostly equivalent, avoid it. Use `Number(x)` → `parseInt(x)` (drops decimals) |
| Error paths | `throw new Error(...)` → `return undefined` where the return type allows it; empty a `catch` |
| Regex | drop an anchor `^`/`$`, `+` → `*` in validation patterns |
| Time | `Date.now() > expiresAt` → `>=`; ms vs s (`* 1000` removed) |

## Stay type-correct

With `ts-jest`, `tsc`, or a `build-cmd` that type-checks, a type error becomes `compile_error`
and the mutant is wasted. With vitest or esbuild-based runners, types are stripped, so a
type-invalid mutant still runs, but it isn't a realistic bug either way.

- Replace values with values of the same type: `return []` not `return null` when the return
  type is `T[]`.
- Don't remove `?.` on a non-optional property. The mutant is equivalent.
- Don't touch `interface`, `type`, `enum` declarations, generics, `as` casts or decorators.
- In `.tsx`, mutate the logic (conditions, handlers, derived values), not the JSX markup.

## Toolchain notes

- The runner calls vitest or jest directly with `--bail`, plus a related-tests quick pass:
  `vitest related --run {file}` or `jest --findRelatedTests {file}`. If the project's
  `npm test` script does extra setup (env vars, a custom config path), set `test-cmd` and
  `quick-cmd` to include it: `npx vitest run --config vitest.unit.config.ts --bail=1`.
- `CI=1` is set, so runners never start watch mode.
- Monorepos: commands run in the directory of the nearest `package.json` (`workdir`). For a
  pnpm/yarn/npm workspace, either run from the root with a filter
  (`test-cmd="pnpm --filter @acme/billing test"`), or set `workdir=packages/billing`.
- `node_modules` is not copied. The sandbox gets a directory of links into the real one, and
  workspace packages link to the sandbox copy, so a mutant in `packages/a` is seen by tests in
  `packages/b` that import it by package name.
- Prebuilt workspace packages (`main: dist/index.js`) are imported from `dist`, which the
  mutant doesn't change. Mutate those packages with a `build-cmd` that rebuilds them, or test
  them from their own package.
- Snapshot tests kill almost anything that changes rendered output. Many kills in UI code may
  mean the tests are brittle, not strong.
