# Claude routing

Load only for a Claude-led campaign. Keep the canonical skill, wave roster, evidence gates and single integration writer. The main chat coordinates and keeps the user's selected model; routing does not replace the running coordinator or authorize another application, paid API account or campaign.

## Resolve the available family and effort

Inspect capabilities already exposed by the current host: permitted families, resolved model versions, delegation controls, effort values and effective overrides. Prefer the newest actually available version within the selected family. A public model list or an alias alone does not establish account access or the version that ran.

Apply [campaign roles](../roles.md) only through supported controls. Record actual effort and effective overrides. Never infer support by translating another host's effort names. Qualify simple work through a complete independent review and acceptance. Reassess the scope if an unresolved interaction needs a new owner.

The [reviewer policy](../../scripts/provider_adapter.py) can validate route fields. This alone cannot authenticate a completed invocation. Without an admitted native evidence collector, leave the review pending. Preserve sealed reviewers and original evidence.


Use the current delegation interface as documented. Claude Code's ordinary per-call Agent model control accepts family aliases; definitions may support full IDs. Same-family aliases can retain the parent's pinned version. Resolve and record what actually ran, including environment/organization overrides. Do not invent a full model ID or pass one into a field that only accepts aliases. Per-invocation effort support depends on the installed version and non-fork interface; verify the actual schema. A prompt stating a setting is not runtime evidence. The sealed review route requires `provider: claude`, `family: opus`, the resolved `model_id` and observed `effort`. Use `runtime_default` only where no effort override is supported and document the limitation.

When collecting evidence, record the resolved non-alias model ID, family, effective effort, agent and invocation identity. Bind the exact route to the plan. Preserve raw runtime evidence and require independence from the coordinator, implementers and integrator.

## Load the single canonical skill

The portable entry point is the conditional card-campaign instruction in the repository's `AGENTS.md`, pointing to `.agents/skills/null-priority-card-throughput/SKILL.md`. Confirm that the actual host reads it. Current Claude Code supports direct `AGENTS.md` loading in eligible configurations, but a project/ancestor `CLAUDE.md` or `CLAUDE.local.md` can affect that behavior.

If a compatibility bridge is needed, preserve existing instructions and have `CLAUDE.md` import `@AGENTS.md`. Do not import the full skill eagerly, duplicate its body in `.claude/skills`, rely on Windows symlinks, or promise slash-command discovery from `.agents/skills`. Explicitly reading the canonical skill and this reference works when automatic discovery is unavailable. Inspect before adding any bridge; do not overwrite an existing instruction file.

Source mapping, whole-batch reconciliation, testing, cleanup and provider handoff use the common workflow. Give each child a fresh bounded brief and applicable repository instructions, not all provider references or the parent transcript. Preserve unfinished IDs on limits, timeouts and context resets.

Host guidance: [skills](https://code.claude.com/docs/en/skills), [subagents](https://code.claude.com/docs/en/sub-agents), [model configuration](https://code.claude.com/docs/en/model-config), [project memory](https://code.claude.com/docs/en/memory). Documentation describes supported mechanisms; actual host access and settings must still be observed.
