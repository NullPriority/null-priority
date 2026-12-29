---
title: "ADR 0182: Rank complete seat-visible Commander decisions locally"
status: "ADR"
authoritative_source: "LocalPilot, action forms and the serialized game actor"
verified: "2026-12-29"
audience: "pilot, rules and server contributors"
maintenance: "hand-maintained"
adr_id: "0182"
decision_status: "accepted"
date: "2026-12-29"
---

# ADR 0182 — Rank complete seat-visible Commander decisions locally

## Context

The audit at `ef72efd9d` found that `CommanderSession.next_task` supplies
projected decisions to `SequentialPilotRunner`, which calls
`PilotProvider.decide` and submits through `CommanderSession.act`.
The browser uses `GameActor.observe`, `GameService.command` and the actor
mailbox. `project_decision` supplies capability-scoped legal actions and
`build_action_form` supplies typed controls. The scripted CLI pilot makes
empty combat declarations and its generic fetch response is inappropriate
for other search forms. The browser also checks delegated field names.
Checkpoints and rollback contain secret zones and future randomness. They
do not constitute a seat-safe simulator.

## Decision

Use a separate CPU pilot per principal. Build a complete response from the
current form, score it and re-observe after one accepted action. Use the
engine's automatic mana payment, combat constraints, damage recommendations
and rule validation. Learn nothing from secret state during recovery. The
actor retains authority over capabilities, revisions, idempotence, pause
and resume. The independent headless harness uses the same command checks.
See [runtime](../architecture/server-runtime.md#local-ai-seats) and
[decision coverage](../reference/protocol.md#local-ai-decisions).

A card definition is enriched only after its public or private seat projection
discloses its name and matching identifier. The trusted adapter looks up that
identity in the card catalog and summarizes compiled operations, handler
semantics and modal effects. The scorer sees no registry, seed, journal,
capability, membership test over hidden decks, or raw rules authority.
Use current power, toughness, keywords, costs, controllers, stack targets
and relations to score the current menu. Track each surviving seat's
board, resources, life, poison and recent observed activity separately.
Activity is a decaying heuristic. It describes demonstrated behavior and
makes no claim about concealed cards or calibrated probabilities.

### Extending the policy without changing the baseline

Keep Strategist at level 4 for reproducible comparisons. The optional
Navigator scorer attaches small, typed forecasts to the same released
definitions. The trusted adapter separately summarizes the pilot's own
unordered submission by mechanic. It counts enablers, payoffs, mana costs
and the commander’s contribution. It sends aggregate numbers to that
seat only. Missing deck metadata falls back to the live observation.

Compare complete choices within the same action, including a different
mode, target, sacrifice or division of damage. Reuse the original form
solver on a restricted domain. Keep the initial completion and reserve
an independent portion of the decision budget for alternatives. Score
the resulting board changes, then compare short compatible sequences.
Bind X and payment-dependent magnitudes before estimating consequences.
Remember a useful selected card briefly. Recalculate the plan on every
actual decision, including after a rival responds.

A separate offline fit produces a small vector of coefficients for public
board features. A shared scoring function maps each live seat's row to a
number. Evaluate the fit by live seat count. Use the fitted weights
with two survivors only. Use an explicit public pressure estimate for
three or more. A fit on the development games performed worse than
a uniform prediction on validation frames with four live players. Neither
scorer can invent an offer, choose a legality result or delegate a choice
to a provider.

A limited continuation check borrows the idea of evaluating a move by
its completion from [Bertsekas, Tsitsiklis and Wu](https://www.mit.edu/~dimitrib/rollout.pdf).
Compare a few plans against a retained complete answer. Include the
cost of losing a blocker and which matching spells remain affordable
through the next untap. The forecasts are partial and the other hands
are unknown, so the improvement guarantees for particular rollout
algorithms do not apply here.

[Best-reply search](https://dke.maastrichtuniversity.nl/m.winands/documents/BestReplySearch.pdf)
studies a tradeoff between considering one rival response and assuming
a coalition in deterministic multiplayer games. Our attack estimate
uses one strong reply and a lower-weight check for two successive
attacks. It cannot infer a political agreement from a shared threat.

## Alternatives

The following are source observations and author reports. No upstream
implementation, models or training data are incorporated.

- [XMage simulation](https://github.com/magefree/mage/blob/3be7f624c3b3154d96cc4ba8433f24c8c4cf835e/Mage.Server.Plugins/Mage.Player.AI.MAD/src/mage/player/ai/ComputerPlayer6.java)
  and [decision dispatch](https://github.com/magefree/mage/blob/3be7f624c3b3154d96cc4ba8433f24c8c4cf835e/Mage.Server.Plugins/Mage.Player.AIMCTS/src/mage/player/ai/MCTSNextActionFactory.java)
  separate priority, attacks and blocks, bound simulation nodes and handle
  interruption. Reuse this separation and require a complete mandatory
  reply. A two-sided scalar search can misvalue help to a third player.
  The repository identifies MIT terms.
- [Forge's choice iterator](https://github.com/Card-Forge/forge/blob/master/forge-ai/src/main/java/forge/ai/simulation/SpellAbilityChoicesIterator.java)
  and [spell planner](https://github.com/Card-Forge/forge/blob/master/forge-ai/src/main/java/forge/ai/simulation/SpellAbilityPicker.java)
  compare choices within a spell and can defer a play to a later combat
  window. Keep the distinction between selecting a card and selecting a
  complete play. Exact copied game states would require separate visibility
  safeguards in this engine.
- [HexDek's deck analyzer](https://github.com/hexdek-labs/HexDek/blob/main/docs/architecture/Freya%20Strategy%20Analyzer.md)
  represents several roles per card and documents false positives in
  combo detection. A connection in the list provides a weak preference.
  Give stronger weight to a matching effect actually available this turn.
  The [options framework](https://arxiv.org/abs/1609.05140) separates
  starting, following and ending an extended action. Here those conditions
  are explicit, including expiry and interruption by a more urgent threat.
- The [Argentum model card](https://huggingface.co/chrismaghuhn/argentum-p1)
  describes training an action policy and evaluating it on held-out decks.
  Its author reports different transfer behavior across formats. No
  reported result is a comparison against Null Priority. A learned action
  head would still need to solve the legal arguments of every option.
- The [Hearthstone competition tutorial](https://hearthstoneai.github.io/tutorial.html)
  exposes legal options and partial views. [hearthstone-ai](https://github.com/peter1591/hearthstone-ai/tree/c868b2a532c23ec4ff77b4f88f2ae37208416e8a)
  describes multiple-observer MCTS and optional neural training. Hidden
  placeholders or a sampled two-player deck cannot represent three distinct
  histories. No repository-wide reuse license was confirmed.
- [MirrorForce's encoder](https://github.com/tommy85/MirrorForce/blob/45f4e0187f64660710c72e85ad5cbc59823b95c0/docs/model.md)
  connects cards, effects, observed events and variable legal actions.
  Adapt those relations to action targets and typed effects. Its
  [authors](https://github.com/tommy85/MirrorForce/tree/45f4e0187f64660710c72e85ad5cbc59823b95c0)
  report training on one mirror matchup using 32 H20 GPUs. Pool-wide
  encodings alone provide no cross-deck strength evidence. The repository
  has MIT terms and separately licensed GPL components.
- [ygo-agent](https://github.com/sbl1996/ygo-agent/tree/dbf5142d49aab2e6beb4150788d4fffec39ae3e5)
  separates recurrent training environments from inference. Its
  [environment](https://github.com/sbl1996/ygo-agent/blob/dbf5142d49aab2e6beb4150788d4fffec39ae3e5/ygoenv/ygoenv/ygopro/ygopro.h)
  has configured card, option and action history dimensions. Its supported
  card file, optional text embeddings, Linux build steps and GPU training
  do not transfer to the Windows demo. Keep variable lists and explicit
  expansion metrics. Its license includes MIT and Apache terms.
- [Scripts of Tribute](https://github.com/ScriptsOfTribute/ScriptsOfTribute-Core/blob/787fdf72b1810687bf0471fb15412dd2a1fb76ef/Engine/src/Serializers/GameState.cs)
  exposes a seeded step from a player view. Its [competition archive](https://github.com/ScriptsOfTribute/ScriptsOfTribute-CompetitionsArchive/tree/80cd1c0a1b54dfeabb40bd15ae6c27f1541bb090/competition-2026-09-COG)
  packages bots and match infrastructure. Both repositories identify MIT
  terms. Adopt reproducible trials, rotating seats and process limits.
  Their two-player results and Linux tournament environment are independent.
- [Quantized Opponent Models](https://papers.neurips.cc/paper_files/paper/2025/hash/24f10950306c98815e70ff2e41a9c5d1-Abstract-Conference.html)
  learns behavior types and updates beliefs online. This requires training
  histories and a validated opponent model. Track public evidence per seat
  now. Test its value by holding each board fixed and varying only public
  history before attempting learned types. This is a paper reference only.

## Consequences

Utility ranking needs no training. Its CPU cost is dominated by reading
the offered menu and constructing choices. Bounded target and declaration
search explores alternative assignments within the current information set.
The projection-only attack estimate can compare visible blockers, grants,
equipment and likely return damage. It can miss chained triggers, alternate
costs and more distant effects. Only the game actor resolves the action.
Validate forecasts against actual engine commands and resulting states.
Information-set search would add sampled worlds and observer policies.
Defer it until concealed-state permutation tests hold at every step,
including opponent actions, cache keys and randomness.

The fitted table scorer uses no training data or model file at runtime
beyond its bundled numeric constants. Small samples can overvalue what the
winner already had. Compare the same decision with and without those
constants, and test full games on unseen lists before claiming a gain.
Keep legal completion, decision latency and playing strength separate.
See [evaluation](../testing/strategy.md#navigator-experiments).
