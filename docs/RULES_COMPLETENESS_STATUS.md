---
title: "Rules completeness status"
status: "current"
authoritative_source: "pinned rules, generated coverage, capability evidence, and CardProgram census"
verified: "2026-08-07"
audience: "rules, compiler, engine, and product contributors"
maintenance: "hand-maintained"
---

# Rules completeness status

Null Priority currently provides a deterministic, replayable **partial** implementation
of Magic: The Gathering and Commander rules. It does not implement every Comprehensive Rule or Oracle
interaction. Unsupported material behavior fails trusted preflight or stops the
game before mutation.

This page defines the claim boundary. Exact current counts and fingerprints are
generated in [compiler coverage](development/ci-pipeline.md#generated-reports),
[rules coverage](../coverage/rules-coverage.md),
[mechanics coverage](../coverage/mechanics-coverage.md), and the
[reusable-piece matrix](development/ci-pipeline.md#generated-reports).

## Implemented foundation

The current runtime provides:

- pinned rules, Oracle, rulings, compiler, capability, mechanic and semantic
  identities;
- CardProgram V2 with source spans, residual preservation and trust closure;
- deterministic multiplayer turn, priority, zone, stack, combat, Commander and
  state-action foundations;
- typed proposal and transaction owners for a growing set of casting,
  activation, mana, continuous, replacement, trigger, draw, life, counter,
  damage and attachment families;
- principal-scoped projections, transactional rejection and exact Game Record
  v3 command replay;
- conformance, dependency, interaction, property, privacy and mutation gates.

These foundations are reusable but bounded. A registered type or passing witness
does not imply complete coverage of its numbered rule.

## Principal incomplete areas

Material gaps remain in:

- complete continuous-effect layers, dependencies, timestamps and
  characteristic-defining abilities;
- universal replacement/prevention participation and simultaneous affected
  player/object ordering;
- alternate/additional costs, restricted mana and complete cost modification;
- unusual casting zones, special actions, face-down/merged objects, copies and
  linked abilities;
- broad target, search, trigger, loop and shortcut grammar;
- complete combat assignment, evasion, prevention and damage-result variants;
- comprehensive Oracle lowering and ambient cross-card interaction closure.

The generated dependency queue and card-unlock frontier state the exact current
blockers. Do not copy their counts or “next” selection into living prose.

## Promotion rule

A card or rule becomes trusted only when every material span lowers, every
required capability resolves, reachable interactions close for the selected
profile, and required assurance passes. Unknown, partial and reviewed
compatibility bases remain visibly distinct.

Do not add printed-name behavior to the core engine, infer support from a deck
fixture, or preserve a coverage promotion disproved by a correctness fix. Rules
work follows the family acceptance process in
the [rules assurance model](rules/assurance-model.md).

## Commander Spellbook coverage

Use [Commander Spellbook's bulk export](https://json.commanderspellbook.com/variants.json.gz)
and the generated Commander card index to build an offline combo inventory.

```powershell
curl.exe --fail --location https://json.commanderspellbook.com/variants.json.gz -o spellbook-variants.json.gz
python scripts/index_commander_spellbook.py spellbook-variants.json.gz spellbook-catalog.sqlite3
```

The index keeps variant links, named cards, unresolved card templates, source
outcomes, and reusable card program blockers. Outcome groups overlap. Use them
to pick representative fixtures and prioritize common blockers. The summary
shortlists repeat-labeled variants from distinct editorial combos in each
outcome group. A trusted card program establishes card coverage only. Verify a combo through native play,
including its response windows and exact replay, before measuring 100 approved
iterations. One-time wins and loops that cross a required choice have different
playback requirements. The export and index stay outside live rules processing.

Run the local shortcut benchmarks against a pinned card database using
`MTG_CARD_DB`. By default the runner measures 100 approved repeats per case
against a 30-second execution budget. Run the whole set or select cases with
repeated `--case` arguments.

```powershell
python scripts/benchmark_loop_shortcuts.py
python scripts/benchmark_loop_shortcuts.py --case linked-spell --case mill
python scripts/benchmark_loop_shortcuts.py --execution-path actor
```

Actor mode measures from the last approval through durable persistence and
the first projected result. Offline replay verification is timed separately.
The default engine mode reports ballot, execution, and save-and-replay timings separately.
Each case verifies the final record hash. The mill and draw-damage fixtures use
extended libraries for the 100-repeat stress test. A linked-spell repeat contains two
casts. The damage case uses the native endgame regression witness and has no
Spellbook variant ID.

Local timings for 100 approved repeats are listed below. Each recorded result
passed exact replay verification. The counter-recharge fixture uses a warmed
journal and the closed interval record.

| Case | Witness | Execution (s) | Save and replay (s) | Command rows |
| --- | --- | ---: | ---: | ---: |
| `damage` | Mikaeus, Carrion Feeder, and Walking Ballista | 1.236 | 6.037 | 1 |
| `mana` | [Devoted Druid and Vizier of Remedies](https://commanderspellbook.com/combo/978-4762/) | 13.892 | 23.422 | 200 |
| `paid-mana-copy` | [Rings of Brighthearth and Basalt Monolith](https://commanderspellbook.com/combo/4131-4235/) | 2.399 | 5.389 | 1 |
| `paid-mana-copy-auto-pass` | Rings of Brighthearth and Basalt Monolith with mixed manual and automatic passes | 2.304 | 5.336 | 1 |
| `blink` | [Deadeye Navigator and Peregrine Drake](https://commanderspellbook.com/combo/1409-3821/) | 2.603 | 7.712 | 1 |
| `recast` | [Gravecrawler and Phyrexian Altar](https://commanderspellbook.com/combo/2577-4050/) | 20.406 | 34.576 | 200 |
| `bounce-recast` | [Hullbreaker Horror and Mox Amber](https://commanderspellbook.com/combo/513-3682/) with Ornithopter and a blue legendary creature | 3.408 | 7.352 | 1 |
| `life` | [Exquisite Blood and Sanguine Bond](https://commanderspellbook.com/combo/690-3966/) | 1.341 | 3.848 | 1 |
| `life-auto-pass` | Exquisite Blood and Sanguine Bond with empty priority auto-passed | 1.231 | 3.131 | 1 |
| `tokens` | [Kiki-Jiki and Pestermite](https://commanderspellbook.com/combo/618-2905/) | 1.496 | 4.593 | 1 |
| `token-spell-copy` | [Dualcaster Mage and Twinflame](https://commanderspellbook.com/combo/147-1235/) | 5.142 | 8.284 | 1 |
| `token-spell-copy-follow-source` | Dualcaster Mage and Twinflame copying the creature that produced each trigger | 5.042 | 8.255 | 1 |
| `counter-recharge` | [Heliod and Walking Ballista](https://commanderspellbook.com/combo/1274-3693/) | 2.091 | 5.899 | 1 |
| `counter-tokens` | [Ivy Lane Denizen and Scurry Oak](https://commanderspellbook.com/combo/2850-4186/) | 2.864 | 5.665 | 1 |
| `combat` | [Najeela and Nature’s Will](https://commanderspellbook.com/combo/2011-3732/) | 4.403 | 10.724 | 1 |
| `extra-turn-copy` | Nivix Guildmage and Time Warp with a finite mana reserve | 2.400 | 4.616 | 1 |
| `sacrifice` | [Chatterfang and Pitiless Plunderer](https://commanderspellbook.com/combo/3000-4871/) | 2.110 | 6.029 | 1 |
| `linked-spell` | [Isochron Scepter and Dramatic Reversal](https://commanderspellbook.com/combo/4821-5261/) | 4.450 | 9.693 | 1 |
| `mill` | [Bloodchief Ascension and Mindcrank](https://commanderspellbook.com/combo/936-1290/) | 2.863 | 5.996 | 1 |
| `draw-damage` | [Curiosity and Niv-Mizzet, Parun](https://commanderspellbook.com/combo/1089-2353/) | 1.752 | 4.600 | 1 |
| `draw-native-tail` | Curiosity and Niv-Mizzet, Parun with an unverified hand ability on draw 91 | 5.598 | 9.103 | 21 |

The combat timing uses Najeela outside the commander role so the defender can
survive 100 repeats. The commander-damage limit has separate regression coverage.
The recast fixture primes its journal with a save before timing execution,
matching an active table that has already recorded the demonstrated actions.

The [known-top extra-turn fixture](https://commanderspellbook.com/combo/1987-2493-4423-4872/)
uses Ghostly Flicker, Archaeomancer, Mystic Sanctuary, and Time Warp. It
records two matching native turns and verifies, from public events, that the
spell placed on top is the one expected for the next turn-based draw. The
witness reads the public draw count without using the private draw identity.
The compact record uses native opening and closing repeats and projects the
clock and journals of the intervening turns when the turn rules are closed.
The indexed card set identifies the fixture. Its recorded native draws and
votes determine what the shortcut can execute. The draw-damage fixture
uses the same warm journal. Its closed interval executes two native repeats
and records the intervening private draws in the drawing seat's trace. The
mixed-library fixture compacts the first 90 approved repeats and executes the
last 10 natively.
