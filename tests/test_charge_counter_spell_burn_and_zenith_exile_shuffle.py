"""Tests for Sphinx-Bone Wand and Red Sun's Zenith semantic runtime,
choice handlers, and wire-spec compilation.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any
import unittest

from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.semantic_choices.charge_counter_spell_burn_and_zenith_exile_shuffle import (
    CHARGE_COUNTER_SPELL_BURN_AND_ZENITH_EXILE_SHUFFLE_CHOICE_HANDLERS,
    RedSunsZenithChoiceHandler,
    SphinxBoneWandChoiceHandler,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.charge_counter_spell_burn_and_zenith_exile_shuffle import (
    CHARGE_COUNTER_NAME,
    RED_SUNS_ZENITH_EXILE_MARKS_KEY,
    RED_SUNS_ZENITH_NAME,
    RED_SUNS_ZENITH_OP,
    RED_SUNS_ZENITH_STATS_KEY,
    SPHINX_BONE_WAND_NAME,
    SPHINX_BONE_WAND_OP,
    SPHINX_BONE_WAND_STATS_KEY,
    RedSunsZenithIntent,
    SphinxBoneWandIntent,
    bind_charge_counter_spell_burn_and_zenith_exile_shuffle_effect,
    execute_charge_counter_spell_burn_and_zenith_exile_shuffle_intent,
    has_red_suns_zenith_exile_mark,
    resolve_red_suns_zenith_death_replacement,
    should_trigger_sphinx_bone_wand,
)


@dataclass
class _StubPlayer:
    seat: str
    life: int = 20
    lost: bool = False
    zones: dict[str, list[str]] = field(
        default_factory=lambda: {
            "hand": [],
            "graveyard": [],
            "exile": [],
            "library": [],
        }
    )
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubCard:
    object_id: str
    ref: str
    printed_name: str
    type_line: str
    owner: str
    controller: str
    zone: str = "battlefield"
    marked_damage: int = 0
    tapped: bool = False
    phased_out: bool = False
    entered_battlefield_turn_sequence: int = 1
    counters: dict[str, int] = field(default_factory=dict)


@dataclass
class _StubStackItem:
    stack_id: str
    ref: str
    kind: str
    controller: str
    label: str
    card_object_id: str = ""
    source_object_id: str = ""
    targets: tuple[str, ...] = ()
    context: dict[str, Any] = field(default_factory=dict)
    mana_spent_counts: Any = None
    type_line: str = ""


@dataclass
class _StubState:
    players: dict[str, _StubPlayer]
    cards: dict[str, _StubCard]
    turn_sequence: int = 1
    seed: str = "replay-seed-1"
    annotations: list[dict[str, Any]] = field(default_factory=list)


class _StubHost:
    def __init__(self, state: _StubState) -> None:
        self.state = state
        self.events: list[tuple[str, str, str, dict[str, Any]]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.events.append((actor, code, summary, dict(details)))

    def _effective_card_data(self, card: _StubCard) -> dict[str, Any]:
        return {"type_line": card.type_line, "name": card.printed_name}

    def _type_parts(self, type_line: str) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
        from quorune.characteristic_evaluation import type_parts

        types, subtypes, supertypes = type_parts(type_line)
        return frozenset(types), frozenset(subtypes), frozenset(supertypes)


def _make_base_host() -> _StubHost:
    p1 = _StubPlayer(seat="p1", life=20, zones={"hand": [], "graveyard": [], "exile": [], "library": ["l1", "l2", "l3"]})
    p2 = _StubPlayer(seat="p2", life=20, zones={"hand": [], "graveyard": [], "exile": [], "library": ["m1", "m2", "m3"]})
    wand = _StubCard(
        object_id="wand-1",
        ref="wand-1",
        printed_name=SPHINX_BONE_WAND_NAME,
        type_line="Artifact",
        owner="p1",
        controller="p1",
        zone="battlefield",
    )
    creature = _StubCard(
        object_id="c-1",
        ref="c-1",
        printed_name="Grizzly Bears",
        type_line="Creature — Bear",
        owner="p2",
        controller="p2",
        zone="battlefield",
    )
    pw = _StubCard(
        object_id="pw-1",
        ref="pw-1",
        printed_name="Jace Beleren",
        type_line="Legendary Planeswalker — Jace",
        owner="p2",
        controller="p2",
        zone="battlefield",
        counters={"loyalty": 3},
    )
    zenith = _StubCard(
        object_id="zen-1",
        ref="zen-1",
        printed_name=RED_SUNS_ZENITH_NAME,
        type_line="Sorcery",
        owner="p1",
        controller="p1",
        zone="stack",
    )
    objects = {
        wand.object_id: wand,
        creature.object_id: creature,
        pw.object_id: pw,
        zenith.object_id: zenith,
    }
    for lib_id, owner in (("l1", "p1"), ("l2", "p1"), ("l3", "p1"), ("m1", "p2"), ("m2", "p2"), ("m3", "p2")):
        objects[lib_id] = _StubCard(
            object_id=lib_id,
            ref=lib_id,
            printed_name="Mountain",
            type_line="Basic Land — Mountain",
            owner=owner,
            controller=owner,
            zone="library",
        )
    return _StubHost(_StubState(players={"p1": p1, "p2": p2}, cards=objects))


class SphinxBoneWandAndRedSunsZenithTests(unittest.TestCase):
    # --- Sphinx-Bone Wand ---

    def test_wand_adds_charge_counter_and_deals_damage_to_player(self) -> None:
        host = _make_base_host()
        result = execute_charge_counter_spell_burn_and_zenith_exile_shuffle_intent(
            host,
            SphinxBoneWandIntent(
                controller="p1",
                source_ref="wand-1",
                target_ref="p2",
                put_counter=True,
            ),
        )
        self.assertTrue(result["counter_added"])
        self.assertEqual(result["charge_counters"], 1)
        self.assertEqual(result["damage_dealt"], 1)
        self.assertEqual(host.state.cards["wand-1"].counters[CHARGE_COUNTER_NAME], 1)
        self.assertEqual(host.state.players["p2"].life, 19)

    def test_wand_accumulates_charge_counters_across_multiple_triggers(self) -> None:
        host = _make_base_host()
        for expected in (1, 2, 3):
            res = execute_charge_counter_spell_burn_and_zenith_exile_shuffle_intent(
                host,
                SphinxBoneWandIntent(
                    controller="p1",
                    source_ref="wand-1",
                    target_ref="p2",
                    put_counter=True,
                ),
            )
            self.assertEqual(res["charge_counters"], expected)
            self.assertEqual(res["damage_dealt"], expected)
        # 1 + 2 + 3 = 6 total damage
        self.assertEqual(host.state.players["p2"].life, 14)

    def test_wand_deals_damage_to_creature_and_planeswalker(self) -> None:
        host = _make_base_host()
        execute_charge_counter_spell_burn_and_zenith_exile_shuffle_intent(
            host,
            SphinxBoneWandIntent(
                controller="p1",
                source_ref="wand-1",
                target_ref="c-1",
                put_counter=True,
            ),
        )
        self.assertEqual(host.state.cards["c-1"].marked_damage, 1)
        execute_charge_counter_spell_burn_and_zenith_exile_shuffle_intent(
            host,
            SphinxBoneWandIntent(
                controller="p1",
                source_ref="wand-1",
                target_ref="pw-1",
                put_counter=True,
            ),
        )
        self.assertEqual(host.state.cards["pw-1"].counters["loyalty"], 1)

    def test_wand_decline_places_no_counter_and_deals_no_damage(self) -> None:
        host = _make_base_host()
        res = execute_charge_counter_spell_burn_and_zenith_exile_shuffle_intent(
            host,
            SphinxBoneWandIntent(
                controller="p1",
                source_ref="wand-1",
                target_ref="p2",
                put_counter=False,
            ),
        )
        self.assertFalse(res["counter_added"])
        self.assertEqual(res["reason"], "declined")
        self.assertEqual(host.state.cards["wand-1"].counters.get(CHARGE_COUNTER_NAME, 0), 0)
        self.assertEqual(host.state.players["p2"].life, 20)

    def test_wand_no_damage_when_source_leaves_battlefield(self) -> None:
        host = _make_base_host()
        host.state.cards["wand-1"].zone = "graveyard"
        res = execute_charge_counter_spell_burn_and_zenith_exile_shuffle_intent(
            host,
            SphinxBoneWandIntent(
                controller="p1",
                source_ref="wand-1",
                target_ref="p2",
                put_counter=True,
            ),
        )
        self.assertFalse(res["counter_added"])
        self.assertEqual(res["reason"], "source_left_battlefield")
        self.assertEqual(res["damage_dealt"], 0)
        self.assertEqual(host.state.players["p2"].life, 20)

    def test_wand_fizzles_on_illegal_target_without_counter_or_damage(self) -> None:
        host = _make_base_host()
        host.state.cards["c-1"].zone = "graveyard"
        res = execute_charge_counter_spell_burn_and_zenith_exile_shuffle_intent(
            host,
            SphinxBoneWandIntent(
                controller="p1",
                source_ref="wand-1",
                target_ref="c-1",
                put_counter=True,
            ),
        )
        self.assertFalse(res["counter_added"])
        self.assertEqual(res["reason"], "illegal_target")
        self.assertEqual(res["damage_dealt"], 0)
        self.assertEqual(host.state.cards["wand-1"].counters.get(CHARGE_COUNTER_NAME, 0), 0)

    def test_wand_triggers_only_for_controller_instant_or_sorcery(self) -> None:
        host = _make_base_host()
        wand = host.state.cards["wand-1"]
        instant = _StubStackItem("s1", "s1", "spell", "p1", "Bolt", type_line="Instant")
        sorcery = _StubStackItem("s2", "s2", "spell", "p1", "Opt", type_line="Sorcery")
        creature = _StubStackItem("s3", "s3", "spell", "p1", "Bear", type_line="Creature — Bear")
        opp_instant = _StubStackItem("s4", "s4", "spell", "p2", "Bolt", type_line="Instant")
        self.assertTrue(should_trigger_sphinx_bone_wand(host, wand, instant))
        self.assertTrue(should_trigger_sphinx_bone_wand(host, wand, sorcery))
        self.assertFalse(should_trigger_sphinx_bone_wand(host, wand, creature))
        self.assertFalse(should_trigger_sphinx_bone_wand(host, wand, opp_instant))

    def test_wand_ignores_opponent_spell_casts_and_targets_any_player(self) -> None:
        host = _make_base_host()
        wand = host.state.cards["wand-1"]
        opp_sorcery = _StubStackItem("s5", "s5", "spell", "p2", "Divination", type_line="Sorcery")
        self.assertFalse(should_trigger_sphinx_bone_wand(host, wand, opp_sorcery))
        res = execute_charge_counter_spell_burn_and_zenith_exile_shuffle_intent(
            host,
            SphinxBoneWandIntent(
                controller="p1",
                source_ref="wand-1",
                target_ref="p1",
                put_counter=True,
            ),
        )
        self.assertEqual(res["damage_dealt"], 1)
        self.assertEqual(host.state.players["p1"].life, 19)

    def test_wand_choice_request_uses_public_visibility(self) -> None:
        host = _make_base_host()
        handler = SphinxBoneWandChoiceHandler()
        item = _StubStackItem("st-1", "st-1", "trigger", "p1", SPHINX_BONE_WAND_NAME, source_object_id="wand-1")
        bound = bind_charge_counter_spell_burn_and_zenith_exile_shuffle_effect(
            host, item, {"op": SPHINX_BONE_WAND_OP}
        )
        assert bound is not None
        prep = handler.prepare(host, item, bound)
        assert prep.request is not None
        self.assertEqual(prep.request.choice.visibility, "public")

    def test_wand_records_resolution_on_player_stats(self) -> None:
        host = _make_base_host()
        execute_charge_counter_spell_burn_and_zenith_exile_shuffle_intent(
            host,
            SphinxBoneWandIntent(controller="p1", source_ref="wand-1", target_ref="p2", put_counter=True),
        )
        records = host.state.players["p1"].stats[SPHINX_BONE_WAND_STATS_KEY]
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0]["charge_counters"], 1)
        self.assertEqual(len(host.events), 1)

    def test_wand_wire_spec_and_choice_round_trip(self) -> None:
        registry = SemanticChoiceRegistry(())
        for h in CHARGE_COUNTER_SPELL_BURN_AND_ZENITH_EXILE_SHUFFLE_CHOICE_HANDLERS:
            registry.register(h)
        self.assertIsNotNone(registry.handler_for_operation(SPHINX_BONE_WAND_OP))

        host = _make_base_host()
        handler = SphinxBoneWandChoiceHandler()
        item = _StubStackItem("st-1", "st-1", "trigger", "p1", SPHINX_BONE_WAND_NAME, source_object_id="wand-1")
        prep1 = handler.prepare(host, item, {"op": SPHINX_BONE_WAND_OP, "controller": "p1", "source_ref": "wand-1"})
        comp1 = handler.complete(host, item, prep1.continuation_effect, {"target_ref": "p2"})
        prep2 = handler.prepare(host, item, comp1.prepend_effects[0])
        comp2 = handler.complete(host, item, prep2.continuation_effect, {"put_counter": "yes"})
        self.assertEqual(len(comp2.intents), 1)
        self.assertIsInstance(comp2.intents[0], SphinxBoneWandIntent)
        self.assertTrue(comp2.intents[0].put_counter)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(host, item, prep2.continuation_effect, {"put_counter": "maybe"})

        handlers = load_p2_wire_spec_handlers()
        self.assertTrue(any(SPHINX_BONE_WAND_NAME in h.face_names for h in handlers))

    # --- Red Sun's Zenith ---

    def test_zenith_deals_x_damage_to_player_and_shuffles_into_library(self) -> None:
        host = _make_base_host()
        res = execute_charge_counter_spell_burn_and_zenith_exile_shuffle_intent(
            host,
            RedSunsZenithIntent(
                controller="p1",
                source_ref="zen-1",
                target_ref="p2",
                x_value=4,
            ),
        )
        self.assertEqual(res["damage_dealt"], 4)
        self.assertEqual(res["destination"], "library")
        self.assertFalse(res["exile_mark_added"])
        self.assertEqual(host.state.players["p2"].life, 16)
        self.assertIn("zen-1", host.state.players["p1"].zones["library"])
        self.assertEqual(host.state.cards["zen-1"].zone, "library")

    def test_zenith_deals_x_damage_to_creature_and_marks_exile(self) -> None:
        host = _make_base_host()
        res = execute_charge_counter_spell_burn_and_zenith_exile_shuffle_intent(
            host,
            RedSunsZenithIntent(
                controller="p1",
                source_ref="zen-1",
                target_ref="c-1",
                x_value=2,
            ),
        )
        self.assertEqual(res["damage_dealt"], 2)
        self.assertTrue(res["exile_mark_added"])
        self.assertEqual(host.state.cards["c-1"].marked_damage, 2)
        self.assertTrue(has_red_suns_zenith_exile_mark(host, host.state.cards["c-1"]))
        self.assertEqual(len(host.state.players["p1"].stats[RED_SUNS_ZENITH_EXILE_MARKS_KEY]), 1)

    def test_zenith_death_replacement_exiles_creature_this_turn_only(self) -> None:
        host = _make_base_host()
        execute_charge_counter_spell_burn_and_zenith_exile_shuffle_intent(
            host,
            RedSunsZenithIntent(
                controller="p1",
                source_ref="zen-1",
                target_ref="c-1",
                x_value=2,
                turn_sequence=1,
            ),
        )
        # Next turn: mark does NOT apply.
        self.assertFalse(
            resolve_red_suns_zenith_death_replacement(host, host.state.cards["c-1"], turn_sequence=2)
        )
        self.assertEqual(host.state.cards["c-1"].zone, "battlefield")
        # Same turn: creature is exiled instead of dying.
        self.assertTrue(
            resolve_red_suns_zenith_death_replacement(host, host.state.cards["c-1"], turn_sequence=1)
        )
        self.assertEqual(host.state.cards["c-1"].zone, "exile")
        self.assertIn("c-1", host.state.players["p2"].zones["exile"])

    def test_zenith_x_zero_still_shuffles_without_exile_mark(self) -> None:
        host = _make_base_host()
        res = execute_charge_counter_spell_burn_and_zenith_exile_shuffle_intent(
            host,
            RedSunsZenithIntent(
                controller="p1",
                source_ref="zen-1",
                target_ref="c-1",
                x_value=0,
            ),
        )
        self.assertEqual(res["damage_dealt"], 0)
        self.assertFalse(res["exile_mark_added"])
        self.assertEqual(res["destination"], "library")
        self.assertFalse(has_red_suns_zenith_exile_mark(host, host.state.cards["c-1"]))
        self.assertIn("zen-1", host.state.players["p1"].zones["library"])

    def test_zenith_fizzles_to_owner_graveyard_without_damage_or_shuffle(self) -> None:
        host = _make_base_host()
        host.state.cards["c-1"].zone = "graveyard"
        res = execute_charge_counter_spell_burn_and_zenith_exile_shuffle_intent(
            host,
            RedSunsZenithIntent(
                controller="p1",
                source_ref="zen-1",
                target_ref="c-1",
                x_value=5,
            ),
        )
        self.assertEqual(res["reason"], "illegal_target")
        self.assertEqual(res["damage_dealt"], 0)
        self.assertFalse(res["exile_mark_added"])
        self.assertEqual(res["destination"], "graveyard")
        self.assertIn("zen-1", host.state.players["p1"].zones["graveyard"])
        self.assertNotIn("zen-1", host.state.players["p1"].zones["library"])

    def test_zenith_shuffles_into_owner_library_when_controlled_by_opponent(self) -> None:
        host = _make_base_host()
        host.state.cards["zen-1"].owner = "p1"
        host.state.cards["zen-1"].controller = "p2"
        res = execute_charge_counter_spell_burn_and_zenith_exile_shuffle_intent(
            host,
            RedSunsZenithIntent(
                controller="p2",
                source_ref="zen-1",
                target_ref="p1",
                x_value=3,
            ),
        )
        self.assertEqual(res["owner"], "p1")
        self.assertEqual(host.state.players["p1"].life, 17)
        self.assertIn("zen-1", host.state.players["p1"].zones["library"])
        self.assertNotIn("zen-1", host.state.players["p2"].zones["library"])

    def test_zenith_choice_request_uses_public_visibility(self) -> None:
        host = _make_base_host()
        handler = RedSunsZenithChoiceHandler()
        item = _StubStackItem(
            "st-2",
            "st-2",
            "spell",
            "p1",
            RED_SUNS_ZENITH_NAME,
            card_object_id="zen-1",
            context={"x_value": 3},
        )
        bound = bind_charge_counter_spell_burn_and_zenith_exile_shuffle_effect(
            host, item, {"op": RED_SUNS_ZENITH_OP}
        )
        assert bound is not None
        prep = handler.prepare(host, item, bound)
        assert prep.request is not None
        self.assertEqual(prep.request.choice.visibility, "public")

    def test_zenith_shuffle_is_deterministic_across_replays(self) -> None:
        host_a = _make_base_host()
        host_b = _make_base_host()
        for host in (host_a, host_b):
            execute_charge_counter_spell_burn_and_zenith_exile_shuffle_intent(
                host,
                RedSunsZenithIntent(controller="p1", source_ref="zen-1", target_ref="p2", x_value=2),
            )
        self.assertEqual(
            host_a.state.players["p1"].zones["library"],
            host_b.state.players["p1"].zones["library"],
        )
        self.assertEqual(len(host_a.state.players["p1"].stats[RED_SUNS_ZENITH_STATS_KEY]), 1)

    def test_zenith_wire_spec_and_choice_round_trip(self) -> None:
        registry = SemanticChoiceRegistry(())
        for h in CHARGE_COUNTER_SPELL_BURN_AND_ZENITH_EXILE_SHUFFLE_CHOICE_HANDLERS:
            registry.register(h)
        self.assertIsNotNone(registry.handler_for_operation(RED_SUNS_ZENITH_OP))

        host = _make_base_host()
        handler = RedSunsZenithChoiceHandler()
        item = _StubStackItem("st-2", "st-2", "spell", "p1", RED_SUNS_ZENITH_NAME, card_object_id="zen-1")
        prep = handler.prepare(
            host, item, {"op": RED_SUNS_ZENITH_OP, "controller": "p1", "source_ref": "zen-1", "x_value": 3}
        )
        comp = handler.complete(host, item, prep.continuation_effect, {"target_ref": "p2"})
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], RedSunsZenithIntent)
        self.assertEqual(comp.intents[0].x_value, 3)

        handlers = load_p2_wire_spec_handlers()
        self.assertTrue(any(RED_SUNS_ZENITH_NAME in h.face_names for h in handlers))


if __name__ == "__main__":
    unittest.main()
