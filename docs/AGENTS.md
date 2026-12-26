---
title: "Documentation instructions"
status: "current"
authoritative_source: "documentation sources and repository maintenance policy"
verified: "2026-12-01"
audience: "coding agents and documentation contributors"
maintenance: "hand-maintained"
---

# Documentation instructions

This repository uses a docs-as-code adaptation of Diátaxis:

- tutorials teach a safe first success;
- how-to guides solve a concrete operator or contributor task;
- reference pages state precise interfaces and facts;
- explanations describe architecture and rationale;
- ADRs preserve durable decisions and consequences;
- generated reports are the only authority for changing counts, fingerprints,
  branch integration state and next-work selection.

For every implementation change, update the smallest existing document that
owns the affected behavior. Do not create a progress diary, branch handoff,
duplicate overview or one-page-per-feature note.

A code-only diff is not evidence that documentation is unaffected. Before
pushing, use the `index.md` task routing table to identify the smallest
existing document that owns any changed:

- responsibility or mutation owner;
- public contract or schema;
- command or contributor workflow;
- supported behavior or limitation;
- compiler, capability, or runtime-component boundary;
- replay, privacy, protocol, or browser behavior;
- extension path.

Update that document when its owned behavior changed. When no documentation
change is required, that conclusion must come from reviewing the owning
document, not from the absence of an edited Markdown file.

Documentation fitness functions validate the documentation and generated
artifacts that exist. They do not by themselves prove that a required
documentation update was not omitted. The generated finalizer owns downstream
status and audit ordering whenever code, documentation, or machine-readable
inputs may have changed.

Living documentation must:

- describe the immediate current state in present tense;
- distinguish implemented behavior from explicit limitations;
- avoid PR/SHA/run/test/card totals and other volatile facts;
- link to generated status instead of copying it;
- have one primary audience and one documentation purpose;
- use sentence-case headings, literal language and repository-relative links;
- identify commands that are safe to copy;
- delete or rewrite superseded guidance in the same PR;
- update `index.md` when files move, appear or disappear.

Use an ADR only for a durable architecture decision whose alternatives and
consequences future contributors need. Supersede accepted ADRs; do not rewrite
their historical decision. Keep historical narrative only in ADRs and
`CHANGELOG.md`.

Run documentation policy after a Markdown change:

```powershell
.\.venv\Scripts\python.exe scripts\validate_documentation.py --check
```

Use the impact plan to identify generated owners whose declared inputs changed.
When their reports are needed locally, warm those owners through the canonical
finalizer and reuse matching content keys. A Markdown-only edit does not itself
require a complete corpus census, manual history rewrite, or full finalization.
CI retains the complete generated and documentation acceptance checks.

If a document disagrees with code or generated evidence, fix or remove the
document. Never preserve a stale statement for continuity.
