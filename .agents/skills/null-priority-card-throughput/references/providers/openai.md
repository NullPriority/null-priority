# OpenAI routing

Load this provider reference only when OpenAI is selected. It is the default for the current request. It supplies role routing for the single throughput skill; it is not a separate campaign or authorization layer.

## Resolve actual settings

The current user's requested aliases are:

| Role | Model alias | Effort | Contract |
| --- | --- | --- | --- |
| Root/coordinator | `gpt-6.3-astra` | `low` (Light) | Queue, dependencies, resource decisions, bounded escalation and delivery |
| Mapper | `gpt-6.2-sol` | `low` | Deterministic index inputs, existing-owner mapping and bounded ready bundles |
| Integration/test hub | `gpt-6.3-astra` | `low` (Light) | Serialized integration and scripted asynchronous checks |
| Independent reviewer | `gpt-6.3-astra` | **`medium` exactly** | Complete exact-candidate review and acceptance evidence |
| Routine implementer | `gpt-6.2-sol` | `low` | Bounded established-mechanism consumers and repairs |
| Foundation/complex repair owner | `gpt-6.3-astra` | `low` (Light) | One bounded shared contract or difficult repair |
| Qualified narrow implementer | `gpt-6-luna` | `low` | A measured, previously qualified narrow task family |

Verify model availability and supported effort settings in the deployment runtime before using these aliases. Record the resolved model and actual effort for each role. Instructions that say “use low” do not change an already running root's model or effort. Use supported configuration or a correctly configured agent/session for the next role; describe any remaining mismatch honestly. Do not claim a setting changed without runtime evidence.

Independent review stays at exact Medium. Do not convert “at least Medium” into automatic High, or escalate review to High because a diff is large. Split a large candidate, provide missing evidence or repair the underlying issue while preserving full review. Any effort/model change beyond the current route needs an applicable current instruction, not a hidden fallback. If a required model/effort is unavailable, use an already authorized compatible route when one exists; otherwise report the concrete unavailable capability. Do not ask again merely because the current user already authorized the available route.

## Qualification and context

Sol at low handles bounded implementation with established owners and complete task briefs. A new shared mechanism gets a qualified owner and a passing canary before its consumers expand. The coordinator can narrow or redistribute difficult work without weakening acceptance.

Use Luna at low only for a family whose representative work has passed the same exact checks and independent review, with acceptable repair cost. Requalify after a material change in mechanism, tooling or source contract. Cheap initial generation that causes repeated repairs is not qualification. Do not route independent review or a novel shared rules design to Luna merely to reduce tokens.

Launch fresh workers with isolated briefs, not inherited conversation history. Where `spawn_agent` exposes these controls, pass the resolved `model`, `reasoning_effort` and `fork_turns="none"`; verify the actual result. Keep an adjacent worker warm while its context is useful. Deterministic scripts perform indexing, resource sampling and process watching; the model handles decisions, integration and failure diagnosis. Actual capacity, ready work and budget determine concurrency. This provider table imposes neither a compulsory 13-agent launch nor an artificial fixed ceiling.
