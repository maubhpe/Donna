# FIX-RT-185 land report — Review Tables max update depth

## What was looping

In `apps/web-next/lib/review-tables.tsx`, when LA library keys were empty (Library off):

```ts
const libraryFiles = laLibraryKeys.length ? asList(...) : [];
```

produced a **new `[]` every render**. That value was a dependency of the primary/correlate sync `useEffect`, which called `setPrimaryFileId` / `setCorrelateFileIds`. Even when logical values were unchanged, `setCorrelateFileIds(prev => prev.filter(...))` and `setCorrelateFileIds([])` returned **new array references**, so React re-rendered → fresh `[]` → effect again → **React #185 Maximum update depth**.

Same path hit on pane open, matter switch, and Library off (empty keys).

## How guarded

1. **Stabilize `libraryFiles`** with `useMemo` on `[laLibraryKeys, libraryFilesQuery.data]`, returning module-level `EMPTY_LIBRARY_FILES` when keys are empty — never a bare inline `[]` as an effect dependency.
2. **Bail out of setState** when the next primary id / correlate id list is identical (`sameIdList` / return `prev`), including the primary→correlate exclusion effect.

## Verify

- `cd apps/web-next && npm run build` (green expected).
- Grep: `libraryFiles` effect dep is memoized; no `|| []` / ternary bare `[]` feeding that effect.
- Lawyer rail: **Review Tables** (not Tabular Review / SCRAP-TR).

## Repro (manual)

1. Open Review Tables with Library collections cleared / off.
2. Switch matters repeatedly.
3. Confirm no #185 in console; primary/correlate pickers still sync when files load.
