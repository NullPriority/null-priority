# Claude routing

Load only for a Claude-led campaign. Keep the canonical skill, wave roster, evidence gates and single integration writer. The main chat coordinates and keeps the user's selected model; routing does not replace the running coordinator or authorize another application, paid API account or campaign.

## Resolve the available family and effort

Inspect capabilities already exposed by the current host: permitted families, resolved model versions, delegation controls, effort values and effective overrides. Prefer the newest actually available version within the selected family. A public model list or an alias alone does not establish account access or the version that ran.

| Role or scope | Preferred available family | Effort preference when supported |
| --- | --- | --- |
| Main coordinator | Retain the selected main session | Retain effective settings |
| Mapper, normal implementer, routine integration | Sonnet | Medium |
| Qualified simple card consumer | Haiku | High; complete source and proved owner required |
| Mechanical lookup or formatting | Haiku | Low or Medium for bounded objective work |
| Novel shared owner, uncertain interaction, difficult repair | Opus | High |
| Independent final candidate review | Opus | High |

These are routing defaults, not claims that every family/version supports each level. If the host/model lacks a supported effort control, omit that override and record `runtime_default` plus the observed limitation. If a supported effective setting differs, record it and reassess qualification before accepting the result. Do not translate OpenAI or Gemini effort names by spelling alone or alter account-wide settings to make a requested route appear available.

Haiku implementation is for a task family already qualified through complete independent review and acceptance, with no unresolved behavior decision or new semantic contract. Use a small separate qualification assignment first; a qualified family may subsequently fill a normal ownership batch. Escalate to Sonnet when scope or ambiguity grows, and to Opus for difficult architecture/rules work. Group by actual file ownership, not by model family. A cheaper model's repair and review cost belongs in its usage measurement.

Use the current delegation interface as documented. Claude Code's ordinary per-call Agent model control accepts family aliases; definitions may support full IDs. Same-family aliases can retain the parent's pinned version. Resolve and record what actually ran, including environment/organization overrides. Do not invent a full model ID or pass one into a field that only accepts aliases. Per-invocation effort support depends on the installed version and non-fork interface; verify the actual schema. A prompt stating a setting is not runtime evidence.

An independent Opus reviewer covers the complete integrated candidate and every included card's clauses. Record the resolved non-alias `model_id`, `family: opus`, effective effort, agent and invocation identity, with raw runtime evidence. Seal that exact route in the plan. The reviewer cannot be an implementation author, integrator who changed the candidate, or coordinator. An unavailable required review route leaves acceptance pending; do not silently count a substitute as Opus review.

## Load the single canonical skill

The portable entry point is the conditional card-campaign instruction in the repository's `AGENTS.md`, pointing to `.agents/skills/null-priority-card-throughput/SKILL.md`. Confirm that the actual host reads it. Current Claude Code supports direct `AGENTS.md` loading in eligible configurations, but a project/ancestor `CLAUDE.md` or `CLAUDE.local.md` can affect that behavior.

If a compatibility bridge is needed, preserve existing instructions and have `CLAUDE.md` import `@AGENTS.md`. Do not import the full skill eagerly, duplicate its body in `.claude/skills`, rely on Windows symlinks, or promise slash-command discovery from `.agents/skills`. Explicitly reading the canonical skill and this reference works when automatic discovery is unavailable. Inspect before adding any bridge; do not overwrite an existing instruction file.

SpannerCG cadence, whole-batch reconciliation, testing, cleanup and provider handoff use the common workflow. Give each child a fresh bounded brief and applicable repository instructions, not all provider references or the parent transcript. Preserve unfinished IDs on limits, timeouts and context resets.

Host guidance: [skills](https://code.claude.com/docs/en/skills), [subagents](https://code.claude.com/docs/en/sub-agents), [model configuration](https://code.claude.com/docs/en/model-config), [project memory](https://code.claude.com/docs/en/memory). Documentation describes supported mechanisms; actual host access and settings must still be observed.
