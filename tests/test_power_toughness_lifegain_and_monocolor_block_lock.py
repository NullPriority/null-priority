"""Tests for Predator's Rapport and Awe for the Guilds semantic handlers,
rulings, wire specs, and binding.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import unittest

from quorune.characteristic_evaluation import type_parts
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.power_toughness_lifegain_and_monocolor_block_lock import (
    AweForTheGuildsChoiceHandler,
    POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_CHOICE_HANDLERS,
    PredatorsRapportChoiceHandler,
    register_power_toughness_lifegain_and_monocolor_block_lock_choices,
)
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.power_toughness_lifegain_and_monocolor_block_lock import (
    AWE_FOR_THE_GUILDS_CAPABILITY,
    AWE_FOR_THE_GUILDS_EVENT,
    AWE_FOR_THE_GUILDS_OP,
    AWE_FOR_THE_GUILDS_RESTRICTION_KIND,
    AWE_FOR_THE_GUILDS_STATS_KEY,
    AweForTheGuildsIntent,
    POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_INTENT_TYPES,
    POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_OPS,
    PREDATORS_RAPPORT_CAPABILITY,
    PREDATORS_RAPPORT_EVENT,
    PREDATORS_RAPPORT_OP,
    PREDATORS_RAPPORT_STATS_KEY,
    PredatorsRapportIntent,
    bind_power_toughness_lifegain_and_monocolor_block_lock_effect,
    can_block_under_monocolor_lock,
    execute_power_toughness_lifegain_and_monocolor_block_lock_intent,
    is_monocolor_block_lock_active,
    is_monocolored_creature,
)


@dataclass
class _StubCard:
    ref: str
    object_id: str
    name: str
    owner: str
    controller: str
    zone: str = "battlefield"
    type_line: str = "Creature — Beast"
    power: int | str | None = 2
    toughness: int | str | None = 2
    colors: tuple[str, ...] | list[str] = ()
    counters: dict[str, int] = field(default_factory=dict)
    annotations: dict[str, Any] = field(default_factory=dict)
    phased_out: bool = False


@dataclass
class _StubPlayer:
    seat: str
    life: int = 20
    stats: dict[str, Any] = field(default_factory=dict)
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {
            "hand": [],
            "graveyard": [],
            "exile": [],
            "library": [],
        }
    )


@dataclass
class _StubItem:
    ref: str
    controller: str
    targets: tuple[str, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)


class _StubState:
    def __init__(self, players: dict[str, _StubPlayer], cards: list[_StubCard], turn: int = 1) -> None:
        self.players = players
        self.cards = {c.object_id: c for c in cards}
        self.turn_sequence = turn
        self.annotations: list[dict[str, Any]] = []
        self.events: list[tuple[str, str, str, dict[str, Any]]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.events.append((actor, code, summary, details))


class _StubHost:
    def __init__(self, state: _StubState) -> None:
        self.state = state

    def _effective_card_data(self, card: _StubCard) -> dict[str, Any]:
        return {
            "name": card.name,
            "type_line": card.type_line,
            "power": card.power,
            "toughness": card.toughness,
            "colors": list(card.colors),
        }

    def _type_parts(self, type_line: str) -> tuple[set[str], set[str], set[str]]:
        return type_parts(type_line)

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.state._log(actor, code, summary, details)


class PowerToughnessLifegainAndMonocolorBlockLockTests(unittest.TestCase):
    def test_registry_and_wire_specs_register_cleanly(self) -> None:
        reg = SemanticChoiceRegistry(())
        register_power_toughness_lifegain_and_monocolor_block_lock_choices(reg)
        self.assertEqual(len(POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_CHOICE_HANDLERS), 2)
        self.assertIn(PREDATORS_RAPPORT_OP, POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_OPS)
        self.assertIn(AWE_FOR_THE_GUILDS_OP, POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_OPS)
        self.assertEqual(
            POWER_TOUGHNESS_LIFEGAIN_AND_MONOCOLOR_BLOCK_LOCK_INTENT_TYPES,
            (PredatorsRapportIntent, AweForTheGuildsIntent),
        )
        handlers = load_p2_wire_spec_handlers()
        sources = {h.source for h in handlers}
        self.assertIn(
            "p2_wire_specs.power_toughness_lifegain_and_monocolor_block_lock:power-toughness-lifegain-predators-rapport",
            sources,
        )
        self.assertIn(
            "p2_wire_specs.power_toughness_lifegain_and_monocolor_block_lock:monocolor-block-lock-awe-for-the-guilds",
            sources,
        )

    def test_predators_rapport_gains_life_from_resolution_power_and_toughness(self) -> None:
        p1 = _StubPlayer("p1", life=15)
        p2 = _StubPlayer("p2", life=20)
        beast = _StubCard(
            ref="obj_beast",
            object_id="1",
            name="Leatherback Baloth",
            owner="p1",
            controller="p1",
            power=4,
            toughness=5,
            colors=("G",),
        )
        opp_creature = _StubCard(
            ref="obj_opp",
            object_id="2",
            name="Grizzly Bears",
            owner="p2",
            controller="p2",
            power=2,
            toughness=2,
            colors=("G",),
        )
        state = _StubState({"p1": p1, "p2": p2}, [beast, opp_creature], turn=3)
        host = _StubHost(state)
        item = _StubItem(ref="spell_rapport", controller="p1")
        handler = PredatorsRapportChoiceHandler()

        raw = {"op": PREDATORS_RAPPORT_OP, "version": 1}
        bound = bind_power_toughness_lifegain_and_monocolor_block_lock_effect(host, item, raw)
        self.assertIsNotNone(bound)
        prep = handler.prepare(host, item, bound)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("obj_beast",))

        comp = handler.complete(host, prep.request, prep.continuation_effect, {"target_ref": "obj_beast"})
        self.assertEqual(len(comp.intents), 1)
        intent = comp.intents[0]
        self.assertIsInstance(intent, PredatorsRapportIntent)

        # Ruling (2013-01-24): modify power/toughness BEFORE resolution.
        beast.counters["+1/+1"] = 2
        state.annotations.append(
            {
                "target_ref": "obj_beast",
                "power_delta": 3,
                "toughness_delta": 3,
                "expires": "end_of_turn",
                "turn_sequence": 3,
            }
        )
        # Effective P/T = (4 + 2 + 3) / (5 + 2 + 3) = 9/10 -> gain 19 life.
        actor, details = execute_power_toughness_lifegain_and_monocolor_block_lock_intent(host, intent)
        self.assertEqual(actor, "p1")
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["power_at_resolution"], 9)
        self.assertEqual(details["toughness_at_resolution"], 10)
        self.assertEqual(details["life_gained"], 19)
        self.assertEqual(p1.life, 34)
        self.assertEqual(len(p1.stats[PREDATORS_RAPPORT_STATS_KEY]), 1)
        self.assertEqual(state.events[-1][1], PREDATORS_RAPPORT_EVENT)

    def test_predators_rapport_rejects_opponent_creature_and_handles_negative_total(self) -> None:
        p1 = _StubPlayer("p1", life=10)
        p2 = _StubPlayer("p2", life=20)
        tiny = _StubCard(
            ref="obj_tiny",
            object_id="1",
            name="Weakling",
            owner="p1",
            controller="p1",
            power=1,
            toughness=1,
            colors=("G",),
            counters={"-1/-1": 2},
        )
        opp = _StubCard(
            ref="obj_opp",
            object_id="2",
            name="Hill Giant",
            owner="p2",
            controller="p2",
            power=3,
            toughness=3,
            colors=("R",),
        )
        state = _StubState({"p1": p1, "p2": p2}, [tiny, opp], turn=1)
        host = _StubHost(state)
        handler = PredatorsRapportChoiceHandler()
        item = _StubItem(ref="spell_rapport", controller="p1")

        with self.assertRaises(SemanticChoiceError):
            handler.prepare(host, item, {"op": PREDATORS_RAPPORT_OP, "controller": "p1", "target_ref": "obj_opp"})

        # CR 107.1b / 119.4b: negative P+T (-1 + -1 = -2) gains 0 life, never loses life.
        intent = PredatorsRapportIntent(controller="p1", source_ref="spell_rapport", target_ref="obj_tiny", had_target=True)
        _actor, details = execute_power_toughness_lifegain_and_monocolor_block_lock_intent(host, intent)
        self.assertFalse(details["fizzled"])
        self.assertEqual(details["raw_total"], -2)
        self.assertEqual(details["life_gained"], 0)
        self.assertEqual(p1.life, 10)

    def test_predators_rapport_fizzles_if_target_leaves_or_changes_control(self) -> None:
        p1 = _StubPlayer("p1", life=12)
        p2 = _StubPlayer("p2", life=20)
        bear = _StubCard(
            ref="obj_bear",
            object_id="1",
            name="Runeclaw Bear",
            owner="p1",
            controller="p1",
            power=2,
            toughness=2,
            colors=("G",),
        )
        state = _StubState({"p1": p1, "p2": p2}, [bear], turn=1)
        host = _StubHost(state)

        # Target changes controller before resolution -> illegal target -> fizzle.
        bear.controller = "p2"
        intent = PredatorsRapportIntent(controller="p1", source_ref="spell_rapport", target_ref="obj_bear", had_target=True)
        _actor, details = execute_power_toughness_lifegain_and_monocolor_block_lock_intent(host, intent)
        self.assertTrue(details["fizzled"])
        self.assertEqual(details["life_gained"], 0)
        self.assertEqual(p1.life, 12)

        # Target leaves battlefield -> fizzle.
        bear.controller = "p1"
        bear.zone = "graveyard"
        _actor, details = execute_power_toughness_lifegain_and_monocolor_block_lock_intent(host, intent)
        self.assertTrue(details["fizzled"])
        self.assertEqual(p1.life, 12)

    def test_awe_for_the_guilds_enforces_dynamic_monocolor_block_lock_and_color_rulings(self) -> None:
        p1 = _StubPlayer("p1", life=20)
        p2 = _StubPlayer("p2", life=20)
        mono = _StubCard(
            ref="obj_mono",
            object_id="1",
            name="Savannah Lions",
            owner="p2",
            controller="p2",
            power=2,
            toughness=1,
            colors=("W",),
        )
        multi = _StubCard(
            ref="obj_multi",
            object_id="2",
            name="Boros Elite",
            owner="p2",
            controller="p2",
            power=2,
            toughness=2,
            colors=("R", "W"),
        )
        colorless = _StubCard(
            ref="obj_colorless",
            object_id="3",
            name="Ornithopter",
            owner="p2",
            controller="p2",
            type_line="Artifact Creature — Thopter",
            power=0,
            toughness=2,
            colors=(),
        )
        state = _StubState({"p1": p1, "p2": p2}, [mono, multi, colorless], turn=2)
        host = _StubHost(state)
        handler = AweForTheGuildsChoiceHandler()
        item = _StubItem(ref="spell_awe", controller="p1")

        bound = bind_power_toughness_lifegain_and_monocolor_block_lock_effect(
            host, item, {"op": AWE_FOR_THE_GUILDS_OP, "version": 1}
        )
        self.assertIsNotNone(bound)
        prep = handler.prepare(host, item, bound)
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)
        actor, details = execute_power_toughness_lifegain_and_monocolor_block_lock_intent(
            host, prep.preparation_intents[0]
        )
        self.assertEqual(actor, "p1")
        self.assertEqual(details["restriction_kind"], AWE_FOR_THE_GUILDS_RESTRICTION_KIND)
        self.assertTrue(details["dynamic_evaluation"])
        self.assertEqual(state.events[-1][1], AWE_FOR_THE_GUILDS_EVENT)
        self.assertEqual(len(p1.stats[AWE_FOR_THE_GUILDS_STATS_KEY]), 1)

        # Lock active on turn 2: mono can't block, multi and colorless can block.
        self.assertTrue(is_monocolor_block_lock_active(host))
        self.assertTrue(is_monocolored_creature(host, mono))
        self.assertFalse(is_monocolored_creature(host, multi))
        self.assertFalse(is_monocolored_creature(host, colorless))
        self.assertFalse(can_block_under_monocolor_lock(host, mono))
        self.assertTrue(can_block_under_monocolor_lock(host, multi))
        self.assertTrue(can_block_under_monocolor_lock(host, colorless))

        # Ruling: monocolored creature entering AFTER resolution still can't block.
        late_mono = _StubCard(
            ref="obj_late_mono",
            object_id="4",
            name="Raise the Alarm Token",
            owner="p2",
            controller="p2",
            power=1,
            toughness=1,
            colors=("W",),
        )
        state.cards[late_mono.object_id] = late_mono
        self.assertFalse(can_block_under_monocolor_lock(host, late_mono))

        # Ruling: monocolored creature that becomes multicolored before blockers CAN block.
        state.annotations.append(
            {
                "target_ref": "obj_mono",
                "add_colors": ["R"],
                "expires": "end_of_turn",
                "turn_sequence": 2,
            }
        )
        self.assertFalse(is_monocolored_creature(host, mono))
        self.assertTrue(can_block_under_monocolor_lock(host, mono))

        # Next turn: lock expires, late_mono can block again.
        state.turn_sequence = 3
        self.assertFalse(is_monocolor_block_lock_active(host))
        self.assertTrue(can_block_under_monocolor_lock(host, late_mono))

    def test_awe_for_the_guilds_rejects_unexpected_complete_call(self) -> None:
        handler = AweForTheGuildsChoiceHandler()
        with self.assertRaises(SemanticChoiceError):
            handler.complete(None, None, {}, {})

    def test_capability_constants_match_expected_ids(self) -> None:
        self.assertEqual(
            PREDATORS_RAPPORT_CAPABILITY,
            "spell.gain_life.target_creature_power_plus_toughness",
        )
        self.assertEqual(
            AWE_FOR_THE_GUILDS_CAPABILITY,
            "spell.cant_block.monocolored_creatures_this_turn",
        )


if __name__ == "__main__":
    unittest.main()
