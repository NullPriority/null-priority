# OpenAI routing

Load only for an OpenAI-led campaign. Keep the common skill, queue and acceptance contract. The main chat coordinates; do not spawn a second coordinator.

## Resolve the live model inventory

Select the highest **available 6.x Sol** for normal subagents and the highest **available 6.x Luna** for qualified simple work. Compare numeric versions within each family: 6.10 outranks 6.3; an unqualified 6 is 6.0. Do not select Astra because its number is higher, invent a future alias, or substitute a generic "latest" model from another family.

| Role | Model selection | Normal effort |
| --- | --- | --- |
| Main coordinator | Retain the user-selected main model; preferred Astra 6.3 | Retain effective setting; Low/Light is a preference for a new session, not an override |
| Mapper | Highest available 6.x Sol | Medium |
| Integration/test hub | Highest available 6.x Sol | Medium |
| Routine implementer | Highest available 6.x Sol | Medium |
| Qualified simple consumer or mechanical mapping | Highest available 6.x Luna | Extra High |
| Foundation or difficult repair | Highest available 6.x Sol, with bounded scope and explicit dependencies | High when Medium is insufficient |
| Independent reviewer | Astra 6.3 | **Medium exactly** |

Use supported runtime configuration and record the actual model and effort for each launched agent. Map Extra High to the runtime's documented value, such as `xhigh`; do not guess enum spellings. A prompt does not change a running session. Read effective settings and overrides rather than trusting a tracked config file or an agent's statement.

When a preferred new family version is absent, choose the highest available version **within that same family**. If Luna is unavailable, use Sol Medium for that work. If Sol is unavailable, do not silently replace it with an unqualified Luna route. Preserve ready work and report the concrete missing route. Required Astra Medium review remains mandatory for OpenAI implementations; split large candidates instead of raising its effort automatically. Any newly instructed reviewer route must be recorded explicitly.

The family/version preference is an allocation rule, not proof of lower usage. Compare total attributable implementation, failed-attempt, repair, hub and review usage per accepted ID. Keep cached input as a subset. Do not infer subscription percentage from token count.

## Scope effort and qualify inexpensive lanes

Use Sol Medium for bounded owner mapping, normal implementation and integration. Use High for novel rules, uncertain dependency closures or repeated semantic repairs; record why and narrow the packet. Return routine follow-on work to Medium once the contract is proved.

Luna trends higher in reasoning effort than Sol: use Extra High for narrow work with complete evidence and an established owner. Low complexity means no new shared semantic contract, registry redesign or ambiguous rules interaction. Qualify the task family with representative work that passes the full independent review and acceptance gates. Do not give Luna independent review, unfamiliar foundations or authority to prune the queue.

Use the common roughly 30-card ownership batches after lane qualification; difficulty and shared dependencies may justify a smaller batch. The goal is twelve implementers when actual capacity permits, with support roles accounted for separately. Use isolated fresh briefs. Where the runtime exposes them, set the resolved model, reasoning effort and `fork_turns="none"` through supported controls. Reuse a warm worker for adjacent work and repairs. Count all support roles against runtime limits, and reserve host resources for verification. The current root setting, family selection and concurrency are separate facts.
