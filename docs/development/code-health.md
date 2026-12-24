---
title: "Audit duplication and behavior ownership"
status: "current"
authoritative_source: "scripts/code_health_audit.py, tools/code-health/audit.json, and platform/architecture-policy.json"
verified: "2026-12-23"
audience: "maintainers and coding agents"
maintenance: "hand-maintained"
---

# Audit duplication and behavior ownership

Use this guide to establish a source baseline and choose a bounded refactor.
The goal is fewer competing behavior owners and safer changes. A large source
count or similar syntax alone does not establish unnecessary code.

For a bounded migration of related card implementations, use the
[card family consolidation skill](../../.agents/skills/null-priority-card-family-consolidation/SKILL.md).
Its hub routes mapping, implementation, native-boundary decisions and verification
planning to focused references. It reuses this guide's analysis infrastructure,
the existing candidate template and the campaign's acceptance authority. Keep
changing refactor catalogues and receipts in the external evidence directory.

## Inspect existing evidence

Start with [reusable rules pieces](../architecture/reusable-rules-pieces.md),
[dependency rules](../architecture/dependency-rules.md), the
[architecture policy](../../platform/architecture-policy.json), and
[test-impact policy](../../platform/change-impact-policy.json). Inspect
`spannercg.json` and any available graph's source revision before querying callers.
A configuration file does not establish that a graph is running or current.
The bootstrap's temporary import graph supplies review candidates; existing
architecture owners and guards remain authoritative.

Use the worktree's CPython 3.12 environment. The bootstrap uses only the standard
library and Git, does not import application modules, install tools, rewrite
source or update existing reports. It needs Linux or WSL for no-follow file
descriptor operations. Native Windows users run it inside the project's WSL
checkout and environment. Keep the source stable during a scan.

## Prepare a queryable owner map

For campaign preparation or repeated owner analysis, reuse or build a disposable
external projection of existing piece IDs and implementation
owners for the queued mechanic families. Reuse the reusable-piece matrix, card
relations, interaction evidence, architecture policy and impact planner. Do not
make a second capability or ownership registry or hand-catalog every method in
the repository. Deterministic source inventories and compiler indexes supply
coordinates; semantic review concentrates on the relevant owner groups.

Each inspected owner records its path/symbol and content identity, source commit
and local delta, indexed revision/query evidence (or explicit unknowns), known
callers and registration
entry points, material contract differences, existing witness IDs, matched impact
rules and their policy fingerprint. Keep unknown dynamic/FFI edges explicit.
The projection may answer owner, consumer, reuse-candidate and test-impact lookups;
its rows do not grant support, trust or acceptance. Invalidate affected rows when
source, graph, policy or dependencies change.

Produce short worker packets from that projection, with the existing interface,
examples, exclusions, shared prerequisite and write ownership. Store full scans
and filled candidate records outside Git. Rank a bounded consolidation shortlist
by relevance to the queued work, repeated repair/conflict cost and independent
owner reuse. Report measured source categories and honest scope/caps; candidate
lines and predicted savings are not verified removable lines. Preserve the first
wave's working interfaces while evaluating broader changes separately.

## Run the source census

Choose a new report directory outside every active source worktree. Its parent
must already exist. The command rejects an existing output directory, an output
inside the audited repository, and output paths containing symlinks.

```bash
python scripts/code_health_audit.py --root . \
  --config tools/code-health/audit.json \
  --output ../null-priority-health-baseline-001
```

The default input is Git-tracked `.py` and `.rs` files in this worktree. Add
`--include-untracked` only when untracked source is part of the intended baseline;
Git-ignored untracked files remain excluded. Default build/cache/environment
directories are skipped and counted. The census reports physical and nonblank
lines, not logical SLOC. It records per-file hashes, read failures, source HEAD,
dirty source paths, settings and before/after source checks. It is not an atomic
snapshot; a clean frozen worktree gives stronger evidence than a live worktree.

Read `summary.md` first, then only the relevant sections of `census.json` and
`python-structure.json`. Do not put complete reports into every agent's context.

| Output | Meaning |
| --- | --- |
| Census categories | Authored production, tests/fixtures/benchmarks, tooling, generated and vendor files, classified at file level. |
| Identical AST body candidates | Same Python body structure and values. Signatures and decorators are outside the comparison; these are not complete-function equivalence claims. |
| Local-rename shape candidates | A conservative subset of renamed local variables/parameters; literals, attributes and external names remain material. Complex scope constructs are skipped for this pass. |
| Function hotspots | Long function spans for triage; not cognitive-complexity scores or a split mandate. |
| Static import cycles | Python components including conditional and function-local imports. Dynamic loading, runtime resolution, Rust macros/features and FFI edges require separate analysis. |

Rust receives a file census only in this bootstrap. Rust code inside
`#[cfg(test)]` within a production file stays in that file's category. The Python
candidate and import analyses cover authored files including tests/tools, with
candidate groups separated by category. They cannot identify equivalent Python
and Rust implementations by themselves.

Exit `0` means the selected bootstrap analysis completed. It does not mean the
code is healthy. Exit `2` means partial, capped, failed or changed-source evidence;
inspect the reasons before using it. Exit `1` means setup or report failure.
Do not convert a skipped pass into zero findings. Source-changing runs are not
actionable and must be repeated against stable source.

## Set scope and resource limits

The [configuration](../../tools/code-health/audit.json) supplies conservative
ceilings for files, bytes, AST nodes, functions, edges and displayed candidates.
It is a discovery setting, not a new CI pass/fail threshold. Large scans can
finish with partial results because a cap or parse failure was reached. Inspect
the reported gap, then use a reviewed temporary configuration or raise one bound
within the script's documented hard ceilings. Do not raise every limit blindly.
Temporary exclusions narrow the measured scope and must stay in the report.

Classification priority is generated, vendor, tests, tools, then authored
production. Lists extend the script defaults; `module_roots` replaces the default
module roots. Patterns are case-sensitive Python `fnmatch` patterns on relative
POSIX paths, not gitignore patterns. Unknown keys and excessive limits fail.

The generated list intentionally starts empty. Inspect
[generated-artifacts policy](../../platform/generated-artifacts.json) and the
owning generator before adding exact source paths or specific patterns. A header
such as "do not edit" is reported as a hint, not proof. Never classify handwritten
generator code as generated merely because its filename starts with `generated_`.
Analyze test and vendor repetition separately; preserve independent assertions.

## Expand the shortlist with established tools

Load the [tool reference](../../.agents/skills/null-priority-card-throughput/references/code-health-tools.md)
only when operating those tools. The default progression is jscpd token clones,
separate normalized/near-miss passes, ast-grep searches for a reviewed pattern,
and the existing graph plus architecture guards for callers and boundaries.
Check installed versions and help before optional flags. If a required tool is
missing, use a pinned isolated development-tool installation under the normal
repository workflow; do not add it to gameplay dependencies. Record unavailable
passes when the environment cannot support them.

The [jscpd starting config](../../tools/code-health/jscpd.json) disables semantic
scanning and name/literal normalization, leaves the repository's CI thresholds
unchanged, and uses console output by default. Pass it explicitly to avoid
inheriting unrelated settings. With a verified compatible installed version:

```bash
jscpd --config tools/code-health/jscpd.json --debug
jscpd --config tools/code-health/jscpd.json rust/rules-runtime/src
```

Choose the actual Python owner from the inventory for a corresponding scan.
For persisted JSON add `--reporters json --output EXTERNAL_NEW_REPORT_DIRECTORY`.
That directory and any source snippets in the detector report stay outside Git.
Unlike the bootstrap, jscpd can inspect nonignored untracked files, so run it on
the same frozen source and record its file inventory before comparing counts.
Normalized and AST-similarity passes use explicit separate commands/reports from
the tool reference. Preserve literal and parameter differences in their reviews.

Import Linter and cargo-modules can fill identified Python/Rust dependency gaps.
LibCST or rust-analyzer can assist an already scoped migration. Semantic embedding
scans remain optional experiments because similar-purpose functions can still
have incompatible contracts. Do not automatically fetch a model, send repository
code to an API or provision a graph backend as part of the bootstrap.

## Turn a candidate into a verified change

Keep a small ranked shortlist using the
[candidate template](../../tools/code-health/candidate-template.json), copied to
the external campaign evidence directory. It is a review record, not an enforced
schema or an alternative ownership registry. `null` means unknown. Do not fill
unknowns with zero or fabricated estimates. Each member needs a relative path,
symbol, source hash and line range. Count overlapping candidate intervals once
per file; this union is not estimated removable source.

Prefer candidates with repeated maintenance, unclear mutation ownership,
conflicting behavior paths, cycles across a reviewed boundary, or direct benefit
to the current mechanic wave. Rank within the campaign's P1, then P2, then P3
order. Review the actual behavior and callers before proposing an abstraction.
Choose the correct existing owner, record meaningful differences, and preserve
independent Python/Rust oracles, validators and compatibility surfaces. A
separately authorized consolidation session follows the current user's scope;
it does not implicitly start the campaign or inherit its numeric targets.

Start with one behavior family. Add meaningful characterization and boundary
tests where behavior risk requires them, establish the shared primitive, migrate
its callers, and run the checks selected by the existing impact policy. Compare
both paths with independently expected outcomes; agreement alone can preserve a
shared bug. Include legal-action behavior, event ordering, deterministic replay,
rollback, privacy and Python/Rust conversion/error boundaries as applicable.

Follow the [agent workflow](agent-workflow.md) and
[CI pipeline](ci-pipeline.md) for exact-source evidence. Inspect
`scripts/quick_gate.py --dry-run`, run the affected focused checks, and satisfy
the required documentation/generated checks in the normal local or CI route.
Do not turn this exploratory audit into a full-corpus check for every packet.
The throughput skill's independent review and testing controller own acceptance
and worktree cleanup. Track ownership improvement and regressions alongside
authored-production size; measure accepted-card throughput separately.
