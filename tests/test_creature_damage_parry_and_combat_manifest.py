"""Unit tests for Soul Parry and Arashin War Beast."""

from __future__ import annotations

import unittest
from dataclasses import dataclass, field
from typing import Any

from quorune.manifest import MANIFEST_MARKER
from quorune.semantic_choices.creature_damage_parry_and_combat_manifest import (
    CREATURE_DAMAGE_PARRY_AND_COMBAT_MANIFEST_HANDLERS,
    ArashinWarBeastChoiceHandler,
    SoulParryChoiceHandler,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.creature_damage_parry_and_combat_manifest import (
    ARASHIN_WAR_BEAST_CAPABILITY,
    ARASHIN_WAR_BEAST_NAME,
    ARASHIN_WAR_BEAST_OP,
    ARASHIN_WAR_BEAST_STATS_KEY,
    SOUL_PARRY_CAPABILITY,
    SOUL_PARRY_NAME,
    SOUL_PARRY_OP,
    SOUL_PARRY_STATS_KEY,
    ArashinWarBeastManifestIntent,
    SoulParryIntent,
    execute_creature_damage_parry_and_combat_manifest_intent,
    is_damage_dealt_prevented_this_turn,
    manifested_card_owner_view,
    prevent_damage_dealt_amount,
)


@dataclass
class _StubCard:
    object_id: str
    ref: str
    name: str
    type_line: str
    zone: str = "battlefield"
    controller: str = "p1"
    owner: str = "p1"
    mana_cost: str = ""
    printed_name: str = ""
    face_down: bool = False
    tapped: bool = False
    summoning_sick: bool = False
    marked_damage: int = 0
    annotations: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.printed_name:
            self.printed_name = self.name


@dataclass
class _StubPlayer:
    seat: str
    in_game: bool = True
    zones: dict[str, list[str]] = field(default_factory=dict)
    stats: dict[str, Any] = field(default_factory=dict)


@dataclass
class _StubState:
    players: dict[str, _StubPlayer]
    cards: dict[str, _StubCard]
    turn_order: tuple[str, ...] = ("p1", "p2", "p3", "p4")
    turn_sequence: int = 1


class _StubSink:
    def __init__(self, state: _StubState) -> None:
        self.state = state
        self.logs: list[tuple[str, str, str, dict[str, Any]]] = []

    def _log(self, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
        self.logs.append((actor, code, summary, dict(details)))


@dataclass
class _StubItem:
    controller: str
    ref: str


def _make_world() -> tuple[_StubSink, _StubState]:
    p1 = _StubPlayer("p1", zones={"battlefield": ["c1", "beast1"], "library": ["lib1", "lib2"]})
    p2 = _StubPlayer("p2", zones={"battlefield": ["c2", "c3"], "library": []})
    p3 = _StubPlayer("p3", zones={"battlefield": ["c4"], "library": []})
    cards = {
        "c1": _StubCard("c1", "c1", "Hill Giant", "Creature \u2014 Giant", controller="p1", owner="p1"),
        "beast1": _StubCard(
            "beast1",
            "beast1",
            ARASHIN_WAR_BEAST_NAME,
            "Creature \u2014 Beast",
            controller="p1",
            owner="p1",
        ),
        "c2": _StubCard("c2", "c2", "Grizzly Bears", "Creature \u2014 Bear", controller="p2", owner="p2"),
        "c3": _StubCard(
            "c3",
            "c3",
            "Hexproof Elf",
            "Creature \u2014 Elf",
            controller="p2",
            owner="p2",
            annotations={"hexproof": True},
        ),
        "c4": _StubCard("c4", "c4", "Savannah Lions", "Creature \u2014 Cat", controller="p3", owner="p3"),
        "lib1": _StubCard(
            "lib1",
            "lib1",
            "Secret Dragon",
            "Creature \u2014 Dragon",
            zone="library",
            controller="p1",
            owner="p1",
            mana_cost="{4}{R}{R}",
        ),
        "lib2": _StubCard(
            "lib2",
            "lib2",
            "Hidden Plains",
            "Basic Land \u2014 Plains",
            zone="library",
            controller="p1",
            owner="p1",
        ),
    }
    state = _StubState(players={"p1": p1, "p2": p2, "p3": p3}, cards=cards)
    return _StubSink(state), state


class SoulParryTests(unittest.TestCase):
    def test_registry_registers_handlers(self) -> None:
        reg = SemanticChoiceRegistry(())
        for handler in CREATURE_DAMAGE_PARRY_AND_COMBAT_MANIFEST_HANDLERS:
            reg.register(handler)
        self.assertIsNotNone(reg.handler_for_operation(SOUL_PARRY_OP))
        self.assertIsNotNone(reg.handler_for_operation(ARASHIN_WAR_BEAST_OP))

    def test_soul_parry_prevents_combat_and_noncombat_damage_one_target(self) -> None:
        sink, state = _make_world()
        handler = SoulParryChoiceHandler()
        item = _StubItem(controller="p1", ref="spell_sp_1")
        prep = handler.prepare(sink, item, {"op": SOUL_PARRY_OP, "player": "$controller"})
        self.assertIsNotNone(prep.request)
        assert prep.request is not None
        self.assertNotIn("c3", prep.request.choice.legal_refs)  # hexproof opponent creature excluded

        comp = handler.complete(
            sink,
            item,
            prep.continuation_effect,
            prep.request,
            {"target_refs": ["c2"]},
        )
        self.assertEqual(len(comp.intents), 1)
        self.assertTrue(execute_creature_damage_parry_and_combat_manifest_intent(sink, comp.intents[0]))

        target = state.cards["c2"]
        self.assertTrue(is_damage_dealt_prevented_this_turn(target, turn_seq=1))
        self.assertEqual(prevent_damage_dealt_amount(target, 5, is_combat=True, turn_seq=1), 0)
        self.assertEqual(prevent_damage_dealt_amount(target, 3, is_combat=False, turn_seq=1), 0)
        # Different turn is not prevented.
        self.assertEqual(prevent_damage_dealt_amount(target, 3, is_combat=True, turn_seq=2), 3)
        self.assertEqual(len(state.players["p1"].stats[SOUL_PARRY_STATS_KEY]), 1)

    def test_soul_parry_targets_two_creatures_across_players(self) -> None:
        sink, state = _make_world()
        handler = SoulParryChoiceHandler()
        item = _StubItem(controller="p1", ref="spell_sp_2")
        prep = handler.prepare(sink, item, {"op": SOUL_PARRY_OP, "player": "$controller"})
        assert prep.request is not None
        self.assertEqual(prep.request.choice.minimum, 1)
        self.assertEqual(prep.request.choice.maximum, 2)

        comp = handler.complete(
            sink,
            item,
            prep.continuation_effect,
            prep.request,
            {"target_refs": ["c2", "c4"]},
        )
        execute_creature_damage_parry_and_combat_manifest_intent(sink, comp.intents[0])
        self.assertTrue(is_damage_dealt_prevented_this_turn(state.cards["c2"], turn_seq=1))
        self.assertTrue(is_damage_dealt_prevented_this_turn(state.cards["c4"], turn_seq=1))
        self.assertFalse(is_damage_dealt_prevented_this_turn(state.cards["c1"], turn_seq=1))

    def test_soul_parry_partial_fizzle_still_prevents_remaining_legal_target(self) -> None:
        sink, state = _make_world()
        intent = SoulParryIntent(
            controller="p1",
            source_ref="spell_sp_3",
            target_refs=("c2", "c4"),
            capability=SOUL_PARRY_CAPABILITY,
        )
        # c2 leaves battlefield before resolution.
        state.cards["c2"].zone = "graveyard"
        execute_creature_damage_parry_and_combat_manifest_intent(sink, intent)

        rec = state.players["p1"].stats[SOUL_PARRY_STATS_KEY][-1]
        self.assertFalse(rec["fizzled"])
        self.assertEqual(rec["prevented_target_refs"], ("c4",))
        self.assertEqual(rec["illegal_target_refs"], ("c2",))
        self.assertTrue(is_damage_dealt_prevented_this_turn(state.cards["c4"], turn_seq=1))
        self.assertFalse(is_damage_dealt_prevented_this_turn(state.cards["c2"], turn_seq=1))

    def test_soul_parry_fizzles_when_all_targets_illegal(self) -> None:
        sink, state = _make_world()
        intent = SoulParryIntent(controller="p1", source_ref="spell_sp_4", target_refs=("c2",))
        state.cards["c2"].zone = "exile"
        execute_creature_damage_parry_and_combat_manifest_intent(sink, intent)

        rec = state.players["p1"].stats[SOUL_PARRY_STATS_KEY][-1]
        self.assertTrue(rec["fizzled"])
        self.assertEqual(rec["prevented_target_refs"], ())

    def test_soul_parry_rejects_duplicate_and_illegal_and_excess_targets(self) -> None:
        sink, _state = _make_world()
        handler = SoulParryChoiceHandler()
        item = _StubItem(controller="p1", ref="spell_sp_5")
        prep = handler.prepare(sink, item, {"op": SOUL_PARRY_OP, "player": "$controller"})
        assert prep.request is not None

        for bad in (
            {"target_refs": []},
            {"target_refs": ["c2", "c2"]},
            {"target_refs": ["c3"]},  # hexproof opponent creature
            {"target_refs": ["c1", "c2", "c4"]},  # 3 targets exceeds max 2
        ):
            with self.assertRaises(SemanticChoiceError):
                handler.complete(sink, item, prep.continuation_effect, prep.request, bad)


class ArashinWarBeastTests(unittest.TestCase):
    def test_arashin_war_beast_manifests_top_card_face_down_2_2(self) -> None:
        sink, state = _make_world()
        handler = ArashinWarBeastChoiceHandler()
        item = _StubItem(controller="p1", ref="beast1")
        prep = handler.prepare(
            sink,
            item,
            {
                "op": ARASHIN_WAR_BEAST_OP,
                "player": "$controller",
                "combat_damage_step_id": "combat_damage_1",
                "blocking_creature_refs": ["c2"],
            },
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.preparation_intents), 1)
        execute_creature_damage_parry_and_combat_manifest_intent(sink, prep.preparation_intents[0])

        manifested = state.cards["lib1"]
        self.assertEqual(manifested.zone, "battlefield")
        self.assertEqual(manifested.controller, "p1")
        self.assertTrue(manifested.face_down)
        self.assertIn(MANIFEST_MARKER, manifested.annotations)
        self.assertEqual(manifested.annotations["face_down_power"], 2)
        self.assertEqual(manifested.annotations["face_down_toughness"], 2)
        self.assertEqual(state.players["p1"].zones["library"], ["lib2"])

    def test_arashin_war_beast_triggers_once_for_multiple_blockers(self) -> None:
        sink, state = _make_world()
        first = ArashinWarBeastManifestIntent(
            controller="p1",
            source_ref="beast1",
            combat_damage_step_id="combat_damage_1",
            blocking_creature_refs=("c2", "c4"),
            capability=ARASHIN_WAR_BEAST_CAPABILITY,
        )
        second = ArashinWarBeastManifestIntent(
            controller="p1",
            source_ref="beast1",
            combat_damage_step_id="combat_damage_1",
            blocking_creature_refs=("c4",),
            capability=ARASHIN_WAR_BEAST_CAPABILITY,
        )
        execute_creature_damage_parry_and_combat_manifest_intent(sink, first)
        execute_creature_damage_parry_and_combat_manifest_intent(sink, second)

        self.assertEqual(state.cards["lib1"].zone, "battlefield")
        self.assertEqual(state.cards["lib2"].zone, "library")
        records = state.players["p1"].stats[ARASHIN_WAR_BEAST_STATS_KEY]
        self.assertEqual(len(records), 2)
        self.assertTrue(records[0]["manifested"])
        self.assertFalse(records[1]["manifested"])
        self.assertEqual(records[1]["reason"], "already_triggered_this_combat_damage_step")

    def test_arashin_war_beast_triggers_again_in_second_combat_damage_step(self) -> None:
        sink, state = _make_world()
        step1 = ArashinWarBeastManifestIntent(
            controller="p1",
            source_ref="beast1",
            combat_damage_step_id="combat_damage_first_strike",
            blocking_creature_refs=("c2",),
        )
        step2 = ArashinWarBeastManifestIntent(
            controller="p1",
            source_ref="beast1",
            combat_damage_step_id="combat_damage_regular",
            blocking_creature_refs=("c2",),
        )
        execute_creature_damage_parry_and_combat_manifest_intent(sink, step1)
        execute_creature_damage_parry_and_combat_manifest_intent(sink, step2)

        self.assertEqual(state.cards["lib1"].zone, "battlefield")
        self.assertEqual(state.cards["lib2"].zone, "battlefield")
        self.assertEqual(state.cards["lib1"].annotations["manifest_sequence"], 1)
        self.assertEqual(state.cards["lib2"].annotations["manifest_sequence"], 2)

    def test_arashin_war_beast_privacy_hides_manifested_identity_from_opponents(self) -> None:
        sink, state = _make_world()
        intent = ArashinWarBeastManifestIntent(
            controller="p1",
            source_ref="beast1",
            combat_damage_step_id="combat_damage_1",
            blocking_creature_refs=("c2",),
        )
        execute_creature_damage_parry_and_combat_manifest_intent(sink, intent)

        # Public log must never leak the hidden card name or mana cost.
        _actor, _code, summary, details = sink.logs[-1]
        self.assertNotIn("Secret Dragon", summary)
        self.assertNotIn("Secret Dragon", str(details))
        self.assertNotIn("{4}{R}{R}", str(details))

        card = state.cards["lib1"]
        owner_view = manifested_card_owner_view(card, "p1")
        opponent_view = manifested_card_owner_view(card, "p2")
        self.assertEqual(owner_view["hidden_name"], "Secret Dragon")
        self.assertNotIn("hidden_name", opponent_view)
        self.assertEqual(opponent_view["power"], 2)
        self.assertEqual(opponent_view["toughness"], 2)
        self.assertEqual(opponent_view["name"], "")

    def test_arashin_war_beast_no_manifest_when_no_combat_damage_dealt(self) -> None:
        sink, state = _make_world()
        intent = ArashinWarBeastManifestIntent(
            controller="p1",
            source_ref="beast1",
            combat_damage_step_id="combat_damage_1",
            blocking_creature_refs=("c2",),
            combat_damage_dealt=False,
        )
        execute_creature_damage_parry_and_combat_manifest_intent(sink, intent)
        self.assertEqual(state.cards["lib1"].zone, "library")
        self.assertFalse(state.players["p1"].stats[ARASHIN_WAR_BEAST_STATS_KEY][-1]["manifested"])

    def test_arashin_war_beast_empty_library_is_safe(self) -> None:
        sink, state = _make_world()
        state.players["p1"].zones["library"].clear()
        intent = ArashinWarBeastManifestIntent(
            controller="p1",
            source_ref="beast1",
            combat_damage_step_id="combat_damage_1",
            blocking_creature_refs=("c2",),
        )
        execute_creature_damage_parry_and_combat_manifest_intent(sink, intent)
        rec = state.players["p1"].stats[ARASHIN_WAR_BEAST_STATS_KEY][-1]
        self.assertTrue(rec["triggered"])
        self.assertFalse(rec["manifested"])
        self.assertEqual(rec["reason"], "empty_library")


if __name__ == "__main__":
    unittest.main()
