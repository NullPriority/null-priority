# Locate an owner and verify a caller

Start from a concrete behavior, its typed contract and a witness. Follow
[code navigation](../../../../AGENTS.md#code-navigation) in the selected
worktree. Source inspection works offline and includes uncommitted changes.

## Trace a focused route

For a change to entry characteristics, locate the declaration, the code that
constructs it, the native consumer and its tests. Start with focused searches.

~~~powershell
git status --short --branch
git rev-parse HEAD
rg -n -F 'EntryCharacteristicAddition' quorune rust/rules-runtime/src tests
git grep -n -F 'EntryCharacteristicAddition' HEAD -- quorune tests
~~~

Read the relevant ranges, compare field semantics and confirm both ends of each
call. Follow imports and renamed exports. Check registry keys, handler tables,
discovery globs, manifests, fixture lists and Python-to-Rust bindings. Use the
repository readers for sharded records. A missing literal match leaves dynamic
usage unresolved. Record evidence for both the positive path and a refusal.

## Verify scope and reuse findings

Record the repository root, base, HEAD, affected files and symbols, caller
locations, test selectors, unknown dependencies and any local patch identity.
Compare staged and unstaged changes separately. Inspect untracked source files
that are part of the proposed change. Use `git diff --name-status <base>...HEAD`
for committed changes and `git show <commit>:<path>` for a pinned comparison.
Recheck findings whenever a relevant path or registration changes.

Consult the [architecture map](../../../../ARCHITECTURE.md), the
[code-health guide](../../../../docs/development/code-health.md), reusable
piece inventory and change-impact policy. Run the worktree's
`python scripts/quick_gate.py --dry-run --base <checkpoint>` when planning
verification. Compare focused obligations with the cumulative PR plan.
A dry run selects checks. Only actual test results establish behavior.
