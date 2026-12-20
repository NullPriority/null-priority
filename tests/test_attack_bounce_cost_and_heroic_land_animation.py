"""Unit tests for Floodtide Serpent (attack declaration bounce cost) and
Anthousa, Setessan Hero (Heroic land animation).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import unittest

from quorune.characteristic_evaluation import type_parts
from quorune.semantic_choices.attack_bounce_cost_and_heroic_land_animation import (
    ATTACK_BOUNCE_COST_AND_HEROIC_LAND_ANIMATION_CHOICE_HANDLERS,
    AnthousaHeroicChoiceHandler,
    FloodtideSerpentAttackCostChoiceHandler,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.attack_bounce_cost_and_heroic_land_animation import (
    ANTHOUSA_ANIMATION_KEY,
    ANTHOUSA_HANDLER_ID,
    ANTHOUSA_NAME,
    ANTHOUSA_OP,
    AnthousaHeroicIntent,
    FLOODTIDE_SERPENT_HANDLER_ID,
    FLOODTIDE_SERPENT_NAME,
    FLOODTIDE_SERPENT_OP,
    FloodtideSerpentAttackCostIntent,
    anthousa_animated_land_characteristics,
    can_anthousa_land_attack_or_tap,
    can_declare_floodtide_serpent_attack,
    controlled_enchantment_refs_for,
    execute_attack_bounce_cost_and_heroic_land_animation_intent,
    has_paid_floodtide_attack_cost,
    heroic_resolves_before_triggering_spell,
    heroic_spell_triggers_anthousa,
    is_land_animated_by_anthousa,
    legal_anthousa_land_refs_for,
)
from quorune.semantic_runtime.context import SemanticNodeError


@dataclass
class _StubCardData:
    name: str
    type_line: str
    keywords: tuple[str, ...] = ()


@dataclass
class _StubCard:
    ref: str
    name: str
    type_line: str
    owner: str
    controller: str
    zone: str = "battlefield"
    tapped: bool = False
    phased_out: bool = False
    summoning_sick: bool = False
    keywords: tuple[str, ...] = ()
    annotations: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubPlayer:
    seat: str
    hand: list[str] = field(default_factory=list)
    battlefield: list[str] = field(default_factory=list)


@dataclass
class _StubStackItem:
    ref: str
    controller: str
    mana_spent_counts: Any = None


@dataclass
class _StubState:
    cards: dict[str, _StubCard]
    players: dict[str, _StubPlayer]
    turn_sequence: int = 1
    combat_index: int = 1
    stats: dict[str, Any] = field(default_factory=dict)
    events: list[dict[str, Any]] = field(default_factory=list)

    def _effective_card_data(self, card: _StubCard) -> _StubCardData:
        return _StubCardData(
            name=card.name,
            type_line=card.type_line,
            keywords=card.keywords,
        )

    def _type_parts(self, type_line: str) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
        return type_parts(type_line)


def _make_floodtide_state() -> _StubState:
    cards = {
        "serpent-1": _StubCard(
            ref="serpent-1",
            name=FLOODTIDE_SERPENT_NAME,
            type_line="Creature — Serpent",
            owner="seat_a",
            controller="seat_a",
        ),
        "ench-own": _StubCard(
            ref="ench-own",
            name="Omens",
            type_line="Enchantment",
            owner="seat_a",
            controller="seat_a",
        ),
        "ench-stolen": _StubCard(
            ref="ench-stolen",
            name="Borrowed Rune",
            type_line="Enchantment Creature — Human",
            owner="seat_b",
            controller="seat_a",
        ),
        "ench-opp": _StubCard(
            ref="ench-opp",
            name="Opponent Ward",
            type_line="Enchantment",
            owner="seat_b",
            controller="seat_b",
        ),
        "ench-phased": _StubCard(
            ref="ench-phased",
            name="Phased Veil",
            type_line="Enchantment",
            owner="seat_a",
            controller="seat_a",
            phased_out=True,
        ),
        "bear-1": _StubCard(
            ref="bear-1",
            name="Grizzly Bears",
            type_line="Creature — Bear",
            owner="seat_a",
            controller="seat_a",
        ),
    }
    players = {
        "seat_a": _StubPlayer(
            seat="seat_a",
            battlefield=["serpent-1", "ench-own", "ench-stolen", "ench-phased", "bear-1"],
        ),
        "seat_b": _StubPlayer(
            seat="seat_b",
            battlefield=["ench-opp"],
        ),
    }
    return _StubState(cards=cards, players=players, turn_sequence=3, combat_index=1)


def _make_anthousa_state() -> _StubState:
    cards = {
        "anthousa-1": _StubCard(
            ref="anthousa-1",
            name=ANTHOUSA_NAME,
            type_line="Legendary Creature — Human Warrior",
            owner="seat_a",
            controller="seat_a",
        ),
        "forest-1": _StubCard(
            ref="forest-1",
            name="Forest",
            type_line="Basic Land — Forest",
            owner="seat_a",
            controller="seat_a",
            annotations={"entered_turn": 1},
        ),
        "forest-2": _StubCard(
            ref="forest-2",
            name="Forest",
            type_line="Basic Land — Forest",
            owner="seat_a",
            controller="seat_a",
            annotations={"entered_turn": 1},
        ),
        "forest-3": _StubCard(
            ref="forest-3",
            name="Forest",
            type_line="Basic Land — Forest",
            owner="seat_a",
            controller="seat_a",
            annotations={"entered_turn": 3, "entered_this_turn": True},
        ),
        "forest-4": _StubCard(
            ref="forest-4",
            name="Forest",
            type_line="Basic Land — Forest",
            owner="seat_a",
            controller="seat_a",
            annotations={"entered_turn": 1},
        ),
        "land-shroud": _StubCard(
            ref="land-shroud",
            name="Calciform Pools",
            type_line="Land",
            owner="seat_a",
            controller="seat_a",
            keywords=("Shroud",),
        ),
        "land-opp": _StubCard(
            ref="land-opp",
            name="Plains",
            type_line="Basic Land — Plains",
            owner="seat_b",
            controller="seat_b",
        ),
        "land-phased": _StubCard(
            ref="land-phased",
            name="Island",
            type_line="Basic Land — Island",
            owner="seat_a",
            controller="seat_a",
            phased_out=True,
        ),
        "bear-1": _StubCard(
            ref="bear-1",
            name="Grizzly Bears",
            type_line="Creature — Bear",
            owner="seat_a",
            controller="seat_a",
        ),
    }
    players = {
        "seat_a": _StubPlayer(
            seat="seat_a",
            battlefield=[
                "anthousa-1",
                "forest-1",
                "forest-2",
                "forest-3",
                "forest-4",
                "land-shroud",
                "land-phased",
                "bear-1",
            ],
        ),
        "seat_b": _StubPlayer(
            seat="seat_b",
            battlefield=["land-opp"],
        ),
    }
    return _StubState(cards=cards, players=players, turn_sequence=3, combat_index=1)


class AttackBounceCostAndHeroicLandAnimationTests(unittest.TestCase):
    def test_wire_spec_and_choice_registry_registration(self) -> None:
        registry = SemanticChoiceRegistry(())
        for handler in ATTACK_BOUNCE_COST_AND_HEROIC_LAND_ANIMATION_CHOICE_HANDLERS:
            registry.register(handler)
        serpent_handler = registry.handler_for_operation(FLOODTIDE_SERPENT_OP)
        anthousa_handler = registry.handler_for_operation(ANTHOUSA_OP)
        self.assertEqual(serpent_handler.handler_id, FLOODTIDE_SERPENT_HANDLER_ID)
        self.assertEqual(anthousa_handler.handler_id, ANTHOUSA_HANDLER_ID)

    # --- Floodtide Serpent tests ---

    def test_floodtide_bounces_enchantment_and_allows_attack(self) -> None:
        state = _make_floodtide_state()
        self.assertEqual(
            controlled_enchantment_refs_for(state, "seat_a"),
            ("ench-own", "ench-stolen"),
        )
        res = execute_attack_bounce_cost_and_heroic_land_animation_intent(
            state,
            FloodtideSerpentAttackCostIntent(
                controller="seat_a",
                source_ref="serpent-1",
                enchantment_ref="ench-own",
                turn_sequence=3,
                combat_index=1,
            ),
        )
        self.assertTrue(res["attack_allowed"])
        self.assertEqual(res["returned_ref"], "ench-own")
        self.assertEqual(res["owner"], "seat_a")
        self.assertEqual(state.cards["ench-own"].zone, "hand")
        self.assertIn("ench-own", state.players["seat_a"].hand)
        self.assertNotIn("ench-own", state.players["seat_a"].battlefield)
        self.assertTrue(
            has_paid_floodtide_attack_cost(
                state, "serpent-1", turn_sequence=3, combat_index=1
            )
        )

    def test_floodtide_returns_stolen_enchantment_to_owners_hand(self) -> None:
        state = _make_floodtide_state()
        res = execute_attack_bounce_cost_and_heroic_land_animation_intent(
            state,
            FloodtideSerpentAttackCostIntent(
                controller="seat_a",
                source_ref="serpent-1",
                enchantment_ref="ench-stolen",
                turn_sequence=3,
                combat_index=1,
            ),
        )
        self.assertTrue(res["attack_allowed"])
        self.assertEqual(res["owner"], "seat_b")
        self.assertEqual(state.cards["ench-stolen"].zone, "hand")
        self.assertIn("ench-stolen", state.players["seat_b"].hand)
        self.assertNotIn("ench-stolen", state.players["seat_a"].hand)

    def test_floodtide_requires_payment_each_combat(self) -> None:
        state = _make_floodtide_state()
        execute_attack_bounce_cost_and_heroic_land_animation_intent(
            state,
            FloodtideSerpentAttackCostIntent(
                controller="seat_a",
                source_ref="serpent-1",
                enchantment_ref="ench-own",
                turn_sequence=3,
                combat_index=1,
            ),
        )
        self.assertTrue(
            has_paid_floodtide_attack_cost(
                state, "serpent-1", turn_sequence=3, combat_index=1
            )
        )
        # Second combat in the same turn requires paying again (Ruling 2014-02-01).
        self.assertFalse(
            has_paid_floodtide_attack_cost(
                state, "serpent-1", turn_sequence=3, combat_index=2
            )
        )
        # Still can attack combat 2 only because ench-stolen remains on battlefield.
        self.assertTrue(
            can_declare_floodtide_serpent_attack(
                state, "serpent-1", "seat_a", turn_sequence=3, combat_index=2
            )
        )
        # Next turn also requires paying again.
        self.assertFalse(
            has_paid_floodtide_attack_cost(
                state, "serpent-1", turn_sequence=4, combat_index=1
            )
        )

    def test_floodtide_cannot_attack_without_enchantment(self) -> None:
        state = _make_floodtide_state()
        state.cards["ench-own"].zone = "hand"
        state.cards["ench-stolen"].zone = "graveyard"
        self.assertEqual(controlled_enchantment_refs_for(state, "seat_a"), ())
        self.assertFalse(
            can_declare_floodtide_serpent_attack(
                state, "serpent-1", "seat_a", turn_sequence=3, combat_index=1
            )
        )
        handler = FloodtideSerpentAttackCostChoiceHandler()
        item = _StubStackItem(ref="serpent-1", controller="seat_a")
        prep = handler.prepare(state, item, {"controller": "seat_a", "source_ref": "serpent-1"})
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        res = execute_attack_bounce_cost_and_heroic_land_animation_intent(
            state, prep.preparation_intents[0]
        )
        self.assertFalse(res["attack_allowed"])
        self.assertTrue(res["declined"])

    def test_floodtide_rejects_non_enchantment_and_phased_out(self) -> None:
        state = _make_floodtide_state()
        for bad_ref in ("bear-1", "ench-phased", "ench-opp"):
            with self.assertRaises(SemanticNodeError):
                execute_attack_bounce_cost_and_heroic_land_animation_intent(
                    state,
                    FloodtideSerpentAttackCostIntent(
                        controller="seat_a",
                        source_ref="serpent-1",
                        enchantment_ref=bad_ref,
                    ),
                )

    def test_floodtide_interactive_prepare_and_complete(self) -> None:
        state = _make_floodtide_state()
        handler = FloodtideSerpentAttackCostChoiceHandler()
        item = _StubStackItem(ref="serpent-1", controller="seat_a")
        prep = handler.prepare(state, item, {"controller": "seat_a", "source_ref": "serpent-1"})
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, ("ench-own", "ench-stolen"))
        self.assertEqual(prep.request.choice.zones, ("battlefield",))
        comp = handler.complete(state, item, prep.continuation_effect, {"enchantment_ref": "ench-own"})
        self.assertEqual(len(comp.intents), 1)
        res = execute_attack_bounce_cost_and_heroic_land_animation_intent(state, comp.intents[0])
        self.assertTrue(res["attack_allowed"])
        with self.assertRaises(SemanticChoiceError):
            handler.complete(state, item, prep.continuation_effect, {"enchantment_ref": "bear-1"})

    # --- Anthousa, Setessan Hero tests ---

    def test_anthousa_animates_up_to_three_lands_as_2_2_warriors(self) -> None:
        state = _make_anthousa_state()
        self.assertTrue(heroic_resolves_before_triggering_spell())
        self.assertEqual(
            legal_anthousa_land_refs_for(state, "seat_a"),
            ("forest-1", "forest-2", "forest-3", "forest-4"),
        )
        res = execute_attack_bounce_cost_and_heroic_land_animation_intent(
            state,
            AnthousaHeroicIntent(
                controller="seat_a",
                source_ref="anthousa-1",
                target_refs=("forest-1", "forest-2", "forest-3"),
                spell_ref="spell-1",
                turn_sequence=3,
            ),
        )
        self.assertTrue(res["triggered"])
        self.assertTrue(res["resolves_before_spell"])
        self.assertEqual(res["animated_refs"], ("forest-1", "forest-2", "forest-3"))
        for ref in ("forest-1", "forest-2", "forest-3"):
            chars = anthousa_animated_land_characteristics(state, state.cards[ref], turn_sequence=3)
            self.assertIsNotNone(chars)
            self.assertEqual(chars["power"], 2)
            self.assertEqual(chars["toughness"], 2)
            self.assertIn("creature", chars["types"])
            self.assertIn("land", chars["types"])
            self.assertIn("warrior", chars["subtypes"])
            self.assertTrue(chars["still_land"])
        self.assertFalse(is_land_animated_by_anthousa(state, state.cards["forest-4"], turn_sequence=3))

    def test_anthousa_summoning_sickness_and_eot_expiry(self) -> None:
        state = _make_anthousa_state()
        execute_attack_bounce_cost_and_heroic_land_animation_intent(
            state,
            AnthousaHeroicIntent(
                controller="seat_a",
                source_ref="anthousa-1",
                target_refs=("forest-1", "forest-3"),
                spell_ref="spell-2",
                turn_sequence=3,
            ),
        )
        # forest-1 entered turn 1 -> no summoning sickness.
        self.assertTrue(can_anthousa_land_attack_or_tap(state, state.cards["forest-1"], turn_sequence=3))
        # forest-3 entered this turn (turn 3) -> cannot attack or tap for mana (Ruling 2013-09-15).
        self.assertFalse(can_anthousa_land_attack_or_tap(state, state.cards["forest-3"], turn_sequence=3))
        # End-of-turn expiry: on turn 4 animation no longer applies.
        self.assertFalse(is_land_animated_by_anthousa(state, state.cards["forest-1"], turn_sequence=4))
        self.assertIsNone(anthousa_animated_land_characteristics(state, state.cards["forest-1"], turn_sequence=4))

    def test_anthousa_deduplicates_multi_target_and_ignores_copies_and_retarget(self) -> None:
        self.assertTrue(
            heroic_spell_triggers_anthousa(
                source_ref="anthousa-1",
                source_controller="seat_a",
                spell_controller="seat_a",
                targets=("anthousa-1", "anthousa-1"),
                spell_ref="spell-multi",
            )
        )
        self.assertFalse(
            heroic_spell_triggers_anthousa(
                source_ref="anthousa-1",
                source_controller="seat_a",
                spell_controller="seat_a",
                targets=("anthousa-1",),
                spell_ref="spell-multi",
                seen_spell_refs=("spell-multi",),
            )
        )
        self.assertFalse(
            heroic_spell_triggers_anthousa(
                source_ref="anthousa-1",
                source_controller="seat_a",
                spell_controller="seat_a",
                targets=("anthousa-1",),
                spell_ref="spell-copy",
                is_copy=True,
            )
        )
        self.assertFalse(
            heroic_spell_triggers_anthousa(
                source_ref="anthousa-1",
                source_controller="seat_a",
                spell_controller="seat_a",
                targets=("anthousa-1",),
                spell_ref="spell-retarget",
                targets_changed=True,
            )
        )

        state = _make_anthousa_state()
        first = execute_attack_bounce_cost_and_heroic_land_animation_intent(
            state,
            AnthousaHeroicIntent(
                controller="seat_a",
                source_ref="anthousa-1",
                target_refs=("forest-1",),
                spell_ref="spell-multi",
                turn_sequence=3,
            ),
        )
        self.assertTrue(first["triggered"])
        second = execute_attack_bounce_cost_and_heroic_land_animation_intent(
            state,
            AnthousaHeroicIntent(
                controller="seat_a",
                source_ref="anthousa-1",
                target_refs=("forest-2",),
                spell_ref="spell-multi",
                turn_sequence=3,
            ),
        )
        self.assertFalse(second["triggered"])
        self.assertTrue(second["deduplicated"])
        self.assertNotIn(ANTHOUSA_ANIMATION_KEY, state.cards["forest-2"].annotations)

    def test_anthousa_ignores_opponent_spell_and_opponent_lands(self) -> None:
        self.assertFalse(
            heroic_spell_triggers_anthousa(
                source_ref="anthousa-1",
                source_controller="seat_a",
                spell_controller="seat_b",
                targets=("anthousa-1",),
                spell_ref="opp-spell",
            )
        )
        state = _make_anthousa_state()
        res = execute_attack_bounce_cost_and_heroic_land_animation_intent(
            state,
            AnthousaHeroicIntent(
                controller="seat_a",
                source_ref="anthousa-1",
                target_refs=("forest-1", "land-opp"),
                spell_ref="spell-3",
                turn_sequence=3,
            ),
        )
        self.assertEqual(res["animated_refs"], ("forest-1",))
        self.assertEqual(res["skipped_refs"], ("land-opp",))

    def test_anthousa_rejects_excess_and_illegal_targets(self) -> None:
        state = _make_anthousa_state()
        with self.assertRaises(SemanticNodeError):
            execute_attack_bounce_cost_and_heroic_land_animation_intent(
                state,
                AnthousaHeroicIntent(
                    controller="seat_a",
                    source_ref="anthousa-1",
                    target_refs=("forest-1", "forest-2", "forest-3", "forest-4"),
                    spell_ref="spell-too-many",
                ),
            )
        handler = AnthousaHeroicChoiceHandler()
        item = _StubStackItem(ref="anthousa-1", controller="seat_a")
        for bad_target in ("land-shroud", "land-opp", "land-phased", "bear-1"):
            with self.assertRaises(SemanticChoiceError):
                handler.prepare(
                    state,
                    item,
                    {
                        "controller": "seat_a",
                        "source_ref": "anthousa-1",
                        "target_refs": (bad_target,),
                    },
                )

    def test_anthousa_interactive_prepare_and_complete(self) -> None:
        state = _make_anthousa_state()
        handler = AnthousaHeroicChoiceHandler()
        item = _StubStackItem(ref="anthousa-1", controller="seat_a")
        prep = handler.prepare(
            state,
            item,
            {"controller": "seat_a", "source_ref": "anthousa-1", "spell_ref": "spell-ui"},
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 3)
        self.assertEqual(prep.request.choice.zones, ("battlefield",))
        comp = handler.complete(
            state,
            item,
            prep.continuation_effect,
            {"target_refs": ["forest-1", "forest-2"]},
        )
        res = execute_attack_bounce_cost_and_heroic_land_animation_intent(state, comp.intents[0])
        self.assertEqual(res["animated_refs"], ("forest-1", "forest-2"))


if __name__ == "__main__":
    unittest.main()
