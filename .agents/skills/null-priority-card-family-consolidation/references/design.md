# Design rationale and source guidance

Read this spoke when maintaining the skill's structure, routing, delegation or
verification policy. Routine family work uses the operational spokes. Repository
policy and executable behavior remain authoritative for implementation decisions.

## What the primary sources support

- OpenAI's [Build skills](https://learn.chatgpt.com/docs/build-skills) recommends
  focused workflows, explicit inputs and outputs, and instructions before scripts
  unless deterministic behavior or external tooling warrants code. Keep the skill
  name descriptive of its task, with a clear description of its scope.
- The [Agent Skills specification](https://agentskills.io/specification) describes
  progressive loading of discovery information, instructions and resources. Keep
  reference files focused and link them directly from `SKILL.md` using relative
  paths. Exact discovery behavior depends on the client.
- Anthropic's [Skill authoring best practices](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices)
  recommends conditional reference loading, shallow links and evaluation around
  observed task failures. Instructions should address demonstrated needs rather
  than accumulate imagined edge cases.
- Anthropic's [Effective context engineering](https://www.anthropic.com/research/effective-context-engineering-for-ai-agents)
  favors relevant context, retrieval through lightweight identifiers, and durable
  notes for long tasks. Focused workers can return compact findings while keeping
  detailed exploration outside the coordinator's working context.
- Anthropic's [Building effective agents](https://www.anthropic.com/research/building-effective-agents)
  describes simple composable workflows, parallel independent subtasks, and an
  orchestrator that delegates and synthesizes. These are architectural patterns;
  more orchestration also adds coordination cost.
- OpenAI's [Best practices](https://learn.chatgpt.com/guides/best-practices) calls
  for explicit goals, context, constraints and completion conditions, with relevant
  checks and review. It does not establish that reducing test coverage preserves
  reliability.

## How this repository applies the guidance

The hub-and-spoke arrangement is our application of progressive disclosure.
The sources support selective loading and direct links; they do not establish
this name, a particular spoke count, or this layout as uniquely optimal. Keep
scope, execution boundaries, routing and completion requirements in the hub.
Move conditional detail into a directly linked spoke with a clear reading trigger.

Compact packets carry decisions, source coordinates and artifact locations.
They do not replace complete relevant Oracle clauses, rulings, material variants
or independent expected outcomes. Reuse canonical repository guidance instead of
copying its commands, changing measurements or ownership rules into the skill.

One shared-contract writer and disjoint consumer claims are repository workflow
choices. Use parallel work where dependencies permit it; the hub retains integration
and scheduling responsibility. This skill does not introduce another campaign
controller, acceptance process or runtime registry.

The verification spoke's coherent cohorts and deduplicated requests are also
engineering choices, not a research finding that fewer tests are better. Preserve
required scenarios, identities, independent witnesses and gates. Reduce repeated
setup or equivalent requests only where the existing runner and repository policy
support it. Never substitute a compact report for missing evidence.

## Maintain through observed needs

When evaluation is authorized, compare representative tasks, including exceptions
and incorrect routing, against the prior workflow. Measure actual usage, repeated
work, iteration time and missed obligations before claiming improvement. Do not
infer correctness or savings from a shorter instruction file or one demonstration.

Prefer revising an existing spoke. Add one only for a distinct decision that
benefits from selective loading. An explicit source-authoring restriction also
applies to skill maintenance: document future checks without running evaluations,
validators, preflight or application commands. Ordinary repository obligations
resume when the authorized execution scope permits them.
