# Code health tools for Python and Rust

Use a small stack: the repository's architecture checks and existing SpannerCG
configuration, jscpd for duplicate candidates, ast-grep for focused structural
searches, and the normal verification workflow. Add tools only for a specific
gap. Success means clearer behavior ownership and easier safe changes. Line
count and clone percentage are evidence, not reduction targets.

## Choose the detector for the question

| Question | Tool and practical limit |
| --- | --- |
| Literal/token copies | [jscpd](https://github.com/kucherenko/jscpd) supports Python and Rust. Start with a token scan. `--mode weak` ignores whitespace and comments; it does not establish equivalent behavior. |
| Renamed or edited copies | Current jscpd supports `--ignore-identifiers=consistent`, `--ignore-literals`, `--max-gap-lines`, and function-tree `--similarity`. Keep these results separate from literal findings. Availability depends on the installed version. |
| A known repeated code shape | [ast-grep](https://ast-grep.github.io/reference/cli/run) matches syntax patterns in scoped paths. Use it to expand a reviewed candidate family or inspect callers. It is not an automatic semantic-equivalence checker. |
| Another established token detector | [PMD CPD](https://pmd.github.io/pmd/pmd_userdocs_cpd.html) supports Python and Rust. Use an existing installation when useful, rather than installing two default detectors. Its documented `--ignore-identifiers` and `--ignore-literals` apply to Java/C++, not Python/Rust. |
| Python dependency contracts | [Import Linter](https://import-linter.readthedocs.io/en/latest/) supports forbidden imports, layers, independence and acyclic siblings. [Grimp](https://grimp.readthedocs.io/en/stable/usage.html) exposes the underlying import graph for custom queries. Adopt only contracts missing from existing guards. |
| Rust dependencies and edits | [cargo-modules](https://github.com/regexident/cargo-modules) exposes internal dependencies and cycle checks. [rust-analyzer](https://rust-analyzer.github.io/book/features.html) supports resolved navigation and rename/refactoring assistance. Analyze the intended features and target. |
| Broader impact and callers | [CodeGraph](https://github.com/colbymchenry/codegraph) provides a local SQLite code graph. [SpannerCG](https://github.com/cloudspannerecosystem/spannercg) supports shared Cloud Spanner or local Omni deployment. Reuse the existing graph, check its source revision, and confirm critical edges against source. |

The [jscpd CLI reference](https://jscpd.dev/reference/cli) currently describes
5.4.4. Earlier v5 releases do not have identical capabilities: the
[clone-type guide](https://jscpd.dev/concepts/clone-types) says releases through
5.4.0 limited `--similarity` to JavaScript/TypeScript. Do not describe every v5
installation as supporting Python/Rust AST similarity. Record the installed
version and inspect its help before using optional flags. Prefer repository
pins; if a tool is absent, report the gap rather than fetching an unpinned
`latest` through npm, pip, Cargo or a container.

## Read-only starting commands

Run from the real repository root in its existing environment. These commands
inspect source without rewriting it. Reports, analysis caches and Cargo build
metadata may still be written locally. Inspect configuration before scanning;
do not inherit an unexpected semantic provider or broaden exclusions blindly.

```bash
jscpd --version
jscpd --help
jscpd --config tools/code-health/jscpd.json --debug
ast-grep --version
ast-grep run --help
python scripts/validate_architecture.py --help
python scripts/quick_gate.py --help
```

Here `python` means the worktree's CPython 3.12 environment. Select one verified
owner directory after classifying its files. For example:

```bash
health_owner=quorune/rules/casting
jscpd --config tools/code-health/jscpd.json "$health_owner" --format python --mode weak \
  --min-tokens 80 --min-lines 8 --reporters console
jscpd --config tools/code-health/jscpd.json rust/rules-runtime/src --format rust --mode weak \
  --min-tokens 80 --min-lines 8 --reporters console
ast-grep run --lang python --pattern '$OBJ.get($KEY, $DEFAULT)' "$health_owner"
ast-grep run --lang rust --pattern '$VALUE.unwrap()' rust/rules-runtime/src
```

The ast-grep examples are structural searches, not duplication measurements.
Replace their patterns with the candidate's actual operation. Omit rewrite and
update flags during discovery. Thresholds above are starting filters, not CI
policy or a quality score.

After confirming the installed help supports the flags, run separate scoped
passes for normalized and near-miss candidates:

```bash
jscpd --config tools/code-health/jscpd.json "$health_owner" --format python --mode weak \
  --min-tokens 80 --min-lines 8 --reporters console \
  --ignore-identifiers=consistent --ignore-literals
jscpd --config tools/code-health/jscpd.json "$health_owner" --format python --mode weak \
  --min-tokens 80 --min-lines 8 --reporters console \
  --similarity=0.85 --min-nodes 30 --max-gap-lines 2
```

Normalization can conceal meaningful constants or names. Leave annotation
removal off by default because Python decorators can change behavior. For
Python/Rust AST similarity, use a release whose help and primary documentation
confirm language support; otherwise record that pass as unavailable. Keep the
exact version, options, source revision, exclusions and skipped files with every
report. Do not compare percentages from different scopes or detector settings.

Optional architecture commands, only with already installed tools and an
existing applicable Import Linter configuration:

```bash
lint-imports --version
lint-imports --help
lint-imports --no-cache
cargo modules dependencies --help
CARGO_NET_OFFLINE=true cargo modules dependencies \
  --manifest-path rust/rules-runtime/Cargo.toml --lib \
  --no-externs --no-sysroot --acyclic
```

[Import Linter documents](https://import-linter.readthedocs.io/en/latest/get_started/run/)
`--no-cache`; its [cache guidance](https://import-linter.readthedocs.io/en/latest/caching/)
warns against simultaneous writers. Cargo
analysis may fail when required dependencies are unavailable offline. Report
that limitation rather than downloading them implicitly. A cycle result applies
to the selected graph, features and target, not every possible build.

## Scale discovery by owner

Classify authored production code, tests, generated outputs, fixtures and vendor
code before ranking findings. Prioritize authored production behavior. Trace a
generated duplicate to its generator; evaluate test duplication separately so
independent assertions remain independent. Record excluded paths and parser or
size-limit skips rather than interpreting an incomplete scan as clean.

Bucket candidates by canonical behavior owner, language, function size and
operation/API family. Use token fingerprints or an indexed structural search
to generate a shortlist. Avoid comparing every function with every other
function, or sending the whole repository to a model. Run more expensive
similarity work only within bounded owner buckets. Review cross-owner findings
against the architecture policy before proposing a shared helper.

Rank clusters using repeated maintenance, caller fan-out, recent relevant
churn, dependency cycles and behavior risk. Verify these signals against the
current source and history; a large or frequently touched file alone does not
justify splitting it. Count candidate LOC by merging overlapping intervals per
file and summing that union. Never add every pair's lengths: one fragment can
participate in many pairs. Candidate LOC is not estimated removable LOC.

Reuse `spannercg.json`, including its existing exclusions, and
`platform/architecture-policy.json`. Consult the established
`scripts/update_architecture_audit.py`, `scripts/validate_architecture.py` and
`scripts/change_impact.py` workflow before adding another architecture gate.
Do not reinitialize the graph, replace its configuration, publish source,
provision a backend, or relax existing exceptions as part of discovery. Missing
dynamic, macro, feature-dependent or FFI edges require source review.

## Semantic candidates and behavior contracts

jscpd's [experimental semantic pass](https://jscpd.dev/guides/semantic-clones)
supports Python/Rust functions and same-language or cross-language matching.
It can run a local embedding model or use an embeddings API. Local operation
requires a separate model download; an API receives code. Leave `--semantic`,
model downloads and HTTP providers off by default. A separately authorized
experiment must specify scope, model, storage and cost. Similarity identifies
review candidates; it cannot prove that functions behave alike.

Before consolidation, compare inputs, preconditions, outputs, errors, mutation,
event ordering, dependencies and callers. Preserve deterministic replay,
serialization, rollback and principal-scoped visibility. For Python/Rust pairs,
also compare integer bounds, conversion, ownership/lifetimes and FFI error
mapping. A Python oracle and Rust implementation, or an independent verifier,
may intentionally repeat behavior. Do not delete both paths or make a verifier
call the implementation it is meant to check.

Use [LibCST](https://libcst.readthedocs.io/en/latest/) for a justified Python
codemod that must preserve formatting/comments, and rust-analyzer for supported
Rust edits. Preview a bounded diff and preserve owner boundaries. Add focused
characterization and differential tests when behavior risk warrants them, using
independently expected outcomes rather than merely asserting two implementations
agree. [Hypothesis](https://hypothesis.readthedocs.io/en/latest/stateful.html)
can generate values and action sequences; Rust
[proptest](https://proptest-rs.github.io/proptest/proptest/getting-started.html)
can shrink failures. Retain explicit boundary cases because
[property testing is not exhaustive](https://proptest-rs.github.io/proptest/proptest/limitations.html).
Use the campaign's designated verification executor and existing exact-source
gates. Accept a refactor only after the resulting behavior and architecture are
verified, not because a duplicate count fell.
