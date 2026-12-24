# Use SpannerCG for an owner question

Follow the root [agent instructions](../../../../AGENTS.md#code-navigation) and
[repository graph settings](../../../../spannercg.json). Reuse a source/index-bound
answer in the work ledger when it still fits. Otherwise use the configured
`spannercg_explore` tool when available. Discover the actual interface before
calling it. The repository ID is `NullPriority/null-priority`. Supply the absolute
worktree as `projectPath` when required. Start with `maxFiles` of 1–3 when exposed.

## Ask for a real relationship

- Name the caller and proposed owner, or both endpoints of a flow. Ask one
  question. For example, find the compiler production selected by this clause and
  confirm the named consumer reaches it. For impact, ask which named consumer
  reaches the changing owner and where its witness enters the route.
- Check the returned call or ownership edge and its endpoints against an exact
  source excerpt. A symbol count or filename leaves the relationship open.
  Record the query, paths and symbols, edge kind, coordinates and indexed full SHA.
  Keep only relevant excerpts and known gaps.
- Widen one dependency at a time for an identified missing edge. Reuse a verified
  answer for unchanged inputs. Requery for changed bindings, a new consumer or a
  changed decision. For a known line, literal, log or configuration value, read
  the exact source directly.

## Reconcile source, index and exclusions

Record the selected source separately from the checkout commit/tree, local patch
and indexed full SHA. Compare the index SHA to both the selected revision and
checkout HEAD. Inspect committed changes between the revisions, including added
and deleted paths, then inspect staged, unstaged and untracked changes. Recheck
intersecting definitions and callers in the actual source. If a revision is missing
or the committed delta cannot be inspected, record the affected graph facts as
unknown. If a query omits its index SHA, use the read-only status procedure in the
[local census guide](../../../../docs/development/agent-workflow.md#local-spannercg-census)
when the configured CLI is available. `projectPath` selects source context.
Updating an index requires its own controller operation.

For a missing or ambiguous edge, search targeted ranges and literal references
for imports, aliases, registries, manifests, plugins, fixture and test discovery,
dynamic dispatch, native exports and FFI adapters. Check relevant paths excluded
by `spannercg.json`. Distinguish source syntax, compiler-backed edges, configuration
and runtime observations. Require positive evidence from supported entry points
before retiring code, and keep unknown dynamic or native edges explicit.

## Use the existing read-only fallback

If the tool, indexed revision or edge is unavailable, continue with bounded local
search and the existing source inventories, reusable-piece catalog, architecture
and impact policies. Reuse the external owner map only where its source pins still
match. Record what graph evidence is unavailable and proceed from the strongest
directly checked relationship. The [code-health guide](../../../../docs/development/code-health.md)
provides existing census commands and owner-map guidance.

The designated integration checkout and controller are the single graph writer.
Readers use existing read-only query surfaces. Keep the last verified index during
a consolidation hold. Assemble successors in another worktree, and refresh only
when the supported controller transition and current scope permit it. Keep refresh
attempts and skips separate from the last successful verification and actual index
build. Follow the root freshness policy and the
[local census guide](../../../../docs/development/agent-workflow.md#local-spannercg-census).
