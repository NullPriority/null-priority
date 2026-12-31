---
title: "ADR 0183: Freeze Commander Campaign encounters and settle each result once"
status: "ADR"
authoritative_source: "CampaignService, campaign_state, the private room roster and Game Record v3"
verified: "2026-12-29"
audience: "game, web and server contributors"
maintenance: "hand-maintained"
adr_id: "0183"
decision_status: "accepted"
date: "2026-12-29"
---

# ADR 0183 — Freeze Commander Campaign encounters and settle each result once

## Context

The first chapter needs consequences that carry from one Commander match
into the next. A guest can leave while a match is being created, after the
last move or during an animation. These three failures require different
recovery actions. The system already has private rooms, account identities,
validated deck submission, a serialized game owner and durable records.

The [original adventure manual, pp. 30–31](https://www.filfre.net/misc/magic_manual.pdf)
connects settlement services, card acquisition and quests. The
[designer's account](https://www.reddit.com/r/Shandalar/comments/1oaa8ah/cool_as_f_shandalar_is_still_around/)
credits Sid Meier with the AI but qualifies the explanation of search. The
historical example motivates the adventure loop without specifying the
algorithm or the modern Commander rules.

At Forge revision `62b4a1e896e85b92e0dd9db8fed3facf89a50e4b`,
[DuelScene](https://github.com/Card-Forge/forge/blob/62b4a1e896e85b92e0dd9db8fed3facf89a50e4b/forge-gui-mobile/src/forge/adventure/scene/DuelScene.java)
assembles the participants and decks for a shared match.
[Quests](https://github.com/Card-Forge/forge/wiki/Create-Quests) are staged data.
[FlatMonteCarloPicker](https://github.com/Card-Forge/forge/blob/62b4a1e896e85b92e0dd9db8fed3facf89a50e4b/forge-ai/src/main/java/forge/ai/simulation/FlatMonteCarloPicker.java)
compares proposed plays within bounds and can retain an earlier heuristic.
[HiddenInfoShuffler](https://github.com/Card-Forge/forge/blob/62b4a1e896e85b92e0dd9db8fed3facf89a50e4b/forge-ai/src/main/java/forge/ai/simulation/HiddenInfoShuffler.java)
pools concealed slots in a copy. The contents of that pool can themselves
convey information. We exclude opponent submissions and hidden zones from
planning. These are engineering references. No Forge implementation,
assets or [GPL code](https://github.com/Card-Forge/forge/blob/master/LICENSE)
are incorporated.

## Decision

The [campaign service](../../server/campaign_service.py) coordinates three owners.

1. [Chapter state](../../server/campaign_state.py) reduces a versioned,
   private save in response to a closed set of choices. Separate deterministic
   random streams choose fronts, duel seeds and rewards. The chapter does no
   work while the player is away. Each crisis announces two different towns.
   Losing an opportunity to a garrison stays recoverable at the next one.
2. [Room creation](../../server/campaign_match.py) submits complete decks
   and a named configuration to the existing game server. The campaign
   stores the lock before launch, including the exact two decks, reward
   contract, teams, doctrine slots and seed. A match has one system seat
   and the guest. The private practice association excludes it from ordinary
   public results. The shared Navigator pilot runs through the normal local
   roster. The match record supplies full duel recovery.
3. [Campaign storage](../../server/campaign_store.py) links a lock to a room.
   The room supplies the durable game ID, even if the HTTP response was lost.
   The commit that records a terminal revision in the game index records its
   result identity and outcome. Reconciliation applies rewards, territory and
   progression in one immediate SQLite transaction. The server rechecks
   authentication, campaign revision, active room and terminal identity.
   A retry after acknowledgement cannot pay twice. Reopening an already
   presented pack has no economic effect. A pending card choice is a
   separate claim against the same save.

The preset `frontier-duel-v1` uses the engine's two-player Commander profile.
The guest plays first, skips the first draw and starts with seven cards.
Both players have 40 life. London mulligans have no free redraw.
Construction, color identity, command-zone casting and commander damage use
the existing rules owners. See the [pinned rules index](../../rules/rule-index.json)
at 103.5, 103.8a, 903.5–8 and 903.10a, and the
[Commander overview](https://magic.wizards.com/en/formats/commander).
This is an authored campaign preset. It makes no claim to use the competitive
Duel Commander ban list. The first chapter offers single commanders.

The [decision boundary](0182-local-commander-pilot.md) remains in force.
Navigator can request a native ranking of up to twelve completed cast
offers and compare orders up to five steps deep. Only numeric prices,
color masks, conflicts, scores and directed rewards cross that boundary.
Python verifies the retained lines against actual targets, taps and
sacrifices. The mana planner sees detached projected sources. For selected
combat exchanges, typed snapshots reuse the engine's evasion, strike-step
and damage assignment owners. These are partial forecasts. The search
cannot consume a live capability, move a card, discover an unobserved
choice or advance the rules RNG. Only the current grant is executable.

The renderer has no settlement authority. A browser enters at
`/campaign` or `/#/campaign` and reuses the guest API, deck editor and
table. Three.js r187 renders the location markers and pack. Use
[renderer diagnostics](https://threejs.org/docs/pages/WebGLRenderer.html)
to check resource reuse under repeated opens. Keyboard, immediate reveal
and text fallback must work even if the renderer cannot start.

## Alternatives

Putting progression inside a card effect would couple a territorial decision
to combat, replay and the rules compiler. A client-only save would make a dropped
frame or repeated browser request a potential second payout. Giving the
pilot a cloned session would retain concealed information and future RNG.
The private save, immutable roster and projected planner keep those
responsibilities with their existing owners.

We considered giving players access to a new color as a free deck-building
exception. Instead, a leader with both colors can join after the second
expedition. Each leader retains three loadouts. Choosing one ally closes
the remaining offers. The player can keep the original commander, share
owned cards across legal loadouts and switch freely before commitment.
Recruitment supplies missing cards for the kit without duplicate gold.
The initial list remains separate from the larger set of recruitable leaders.

## Consequences

- A content change must preserve existing card identities, locked
  encounters and pending grants. An incompatible content or schema version
  needs a reviewed migration. A catalog-only restart revalidates the
  original definitions. The first chapter has a finite schedule and keeps
  the refuge and a disclosed assisted finale available at zero gold.
- Campaign ownership follows the existing guest identity. Account linking
  must retain that identity. A link to the campaign entry supplies no
  access to another guest's save.
- New durable tables require an offline storage compatibility review
  before [managed cutover](../operations/local-app.md#stable-local-releases-on-windows).
  A local preview cannot establish web hosting or migration approval.
- Rules admission for a roster establishes a supported starting point.
  It cannot certify every interaction in every position. Keep
  [structural trials and real gameplay](../testing/strategy.md#local-ai-evaluation)
  separate, and retain all interruptions and policy failures.
