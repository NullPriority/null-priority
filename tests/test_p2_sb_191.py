"""Unit tests for P2 Stage B batch ``p2-sb-191`` (bundle ``p2-b5-11``):
1. Shadow of the Enemy
2. Galion, Elvenking's Butler
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, Event, GameConfig, PlayerState, StackItem
from tests.common import resolve_pinned_card_db
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_mana_casting_03_runtime import (
    GALION_ANNOTATION,
    GALION_EVENT,
    GALION_NAME,
    GALION_OP,
    GALION_ORACLE_ID,
    GALION_STATS_KEY,
    SHADOW_OF_THE_ENEMY_ANNOTATION,
    SHADOW_OF_THE_ENEMY_CAST_EVENT,
    SHADOW_OF_THE_ENEMY_EVENT,
    SHADOW_OF_THE_ENEMY_NAME,
    SHADOW_OF_THE_ENEMY_OP,
    SHADOW_OF_THE_ENEMY_ORACLE_ID,
    SHADOW_OF_THE_ENEMY_STATS_KEY,
    GalionElvenkingsButlerIntent,
    ShadowOfTheEnemyIntent,
    bind_p2_b5_11_effect,
    can_cast_with_shadow_of_the_enemy,
    clear_galion_base_pt_effects,
    effective_galion_target_pt,
    execute_p2_b5_11_intent,
    legal_galion_targets,
    legal_shadow_of_the_enemy_targets,
    mark_shadow_of_the_enemy_card_cast,
    shadow_of_the_enemy_castable_cards,
)


REPO_ROOT = Path(__file__).resolve().parents[1]
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_11.json"


class _FakeSink:
    def __init__(
        self,
        *,
        db: CardDatabase,
        seats: tuple[str, ...] = ("p1", "p2", "p3"),
        turn_sequence: int = 1,
    ) -> None:
        self.card_db = db
        players = {
            seat: PlayerState(seat=seat, name=seat, in_game=True)
            for seat in seats
        }
        self.state = SimpleNamespace(
            players=players,
            turn_order=list(seats),
            turn_sequence=turn_sequence,
            turn_number=turn_sequence,
            revision=1,
            active_player=seats[0],
            phase="main1",
            step="main1",
            cards={},
            events=[],
            annotations=[],
        )
        self.logged: list[Event] = []

    def add_card(
        self,
        *,
        object_id: str,
        ref: str,
        name: str,
        zone: str,
        owner: str,
        controller: str | None = None,
        annotations: dict | None = None,
        counters: dict | None = None,
    ) -> CardInstance:
        rec = self.card_db.lookup(name)
        card = CardInstance(
            object_id=str(object_id),
            ref=ref,
            oracle_id=rec.oracle_id,
            printed_name=rec.name,
            marked_damage=0,
            annotations=dict(annotations or {}),
            zone=zone,
            owner=owner,
            controller=controller if controller is not None else owner,
        )
        if counters:
            card.counters.update(counters)
        self.state.cards[card.object_id] = card
        zone_list = self.state.players[owner].zones.setdefault(zone, [])
        if card.object_id not in zone_list:
            zone_list.append(card.object_id)
        return card

    def move_card(
        self,
        object_id: str,
        destination: str,
        *,
        controller: str | None = None,
        tapped: bool | None = None,
    ) -> CardInstance:
        card = self.state.cards[str(object_id)]
        old_zone = card.zone
        owner_zones = self.state.players[card.owner].zones
        if old_zone in owner_zones and card.object_id in owner_zones[old_zone]:
            owner_zones[old_zone].remove(card.object_id)
        card.zone = destination
        if controller is not None:
            card.controller = controller
        if tapped is not None:
            card.tapped = tapped
        owner_zones.setdefault(destination, []).append(card.object_id)
        return card

    def _log(self, actor: str, code: str, summary: str, details: dict) -> None:
        self.state.revision += 1
        ev = Event(
            event_id=len(self.state.events) + 1,
            revision=self.state.revision,
            turn_sequence=self.state.turn_sequence,
            active_player=self.state.active_player,
            phase=self.state.phase,
            step=self.state.step,
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
        self.state.events.append(ev)
        self.logged.append(ev)


class TestP2Sb191(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _make_sink(self, seats: tuple[str, ...] = ("p1", "p2", "p3")) -> _FakeSink:
        return _FakeSink(db=self.db, seats=seats, turn_sequence=3)

    def test_wire_spec_matches_db_p2_sb_191(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        expected = {
            SHADOW_OF_THE_ENEMY_NAME: SHADOW_OF_THE_ENEMY_ORACLE_ID,
            GALION_NAME: GALION_ORACLE_ID,
        }
        seen = set()
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            name = handler["card_name"]
            seen.add(name)
            rec = self.db.lookup(name)
            self.assertEqual(rec.oracle_id, expected[name])
            self.assertEqual(
                handler["nodes"][0]["match"]["exact_material"],
                rec.oracle_text.strip(),
            )
        self.assertEqual(seen, set(expected.keys()))

    def test_registry_registers_handlers_p2_sb_191(self) -> None:
        reg = default_semantic_choice_registry()
        self.assertIn(SHADOW_OF_THE_ENEMY_OP, reg.operations)
        self.assertIn(GALION_OP, reg.operations)

        shadow_handler = reg.handler_for_operation(SHADOW_OF_THE_ENEMY_OP)
        galion_handler = reg.handler_for_operation(GALION_OP)
        self.assertEqual(shadow_handler.face_names, frozenset({SHADOW_OF_THE_ENEMY_NAME}))
        self.assertEqual(galion_handler.face_names, frozenset({GALION_NAME}))

    def _make_engine(self, seed: int = 191) -> CommanderEngine:
        deck = DeckDefinition(
            name="Test Deck",
            entries=(
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 99, "mainboard"),
            ),
            commanders=("Isamaru, Hound of Konda",),
        )
        return CommanderEngine.create(
            self.db,
            {"p1": deck, "p2": deck, "p3": deck},
            first_player="p1",
            config=GameConfig(seed=seed),
        )

    def _add_engine_card(
        self,
        engine: CommanderEngine,
        *,
        object_id: str,
        ref: str,
        name: str,
        zone: str,
        owner: str,
    ) -> CardInstance:
        rec = engine.card_db.lookup(name)
        card = CardInstance(
            object_id=str(object_id),
            ref=ref,
            oracle_id=rec.oracle_id,
            printed_name=rec.name,
            marked_damage=0,
            annotations={},
            zone=zone,
            owner=owner,
            controller=owner,
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[owner].zones.setdefault(zone, []).append(card.object_id)
        return card

    def test_shadow_of_the_enemy_exiles_creatures_and_grants_cast_p2_sb_191(self) -> None:
        engine = self._make_engine()
        shadow = self._add_engine_card(
            engine,
            object_id="9001",
            ref="obj_shadow",
            name=SHADOW_OF_THE_ENEMY_NAME,
            zone="stack",
            owner="p1",
        )
        bear = self._add_engine_card(
            engine,
            object_id="9002",
            ref="obj_bear",
            name="Grizzly Bears",
            zone="graveyard",
            owner="p2",
        )
        elf = self._add_engine_card(
            engine,
            object_id="9003",
            ref="obj_elf",
            name="Llanowar Elves",
            zone="graveyard",
            owner="p2",
        )
        bolt = self._add_engine_card(
            engine,
            object_id="9004",
            ref="obj_bolt",
            name="Lightning Bolt",
            zone="graveyard",
            owner="p2",
        )

        # Hexproof opponent cannot be targeted; shroud player cannot be targeted.
        engine.state.players["p3"].stats["hexproof"] = True
        engine.state.players["p1"].stats["hexproof"] = True
        legal = legal_shadow_of_the_enemy_targets(engine, "p1")
        self.assertIn("p1", legal)
        self.assertIn("p2", legal)
        self.assertNotIn("p3", legal)

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(SHADOW_OF_THE_ENEMY_OP)
        item = StackItem(
            ref="stack_shadow",
            stack_id="10",
            label=SHADOW_OF_THE_ENEMY_NAME,
            kind="spell",
            controller="p1",
            source_object_id=shadow.object_id,
            context={"effects": [{"op": SHADOW_OF_THE_ENEMY_OP, "p2_b5_11_version": 1}]},
        )
        bound = bind_p2_b5_11_effect(engine, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        prep = handler.prepare(bound, engine)
        self.assertIsNotNone(prep.request)
        comp = handler.complete(prep.continuation_effect, {"target_player": "p2"}, engine)
        self.assertEqual(len(comp.intents), 1)

        code, details = execute_creation_intent(engine, comp.intents[0])
        self.assertEqual(code, SHADOW_OF_THE_ENEMY_EVENT)
        self.assertEqual(details["exiled_count"], 2)
        self.assertTrue(details["mana_of_any_type"])

        # Creatures moved to exile; noncreature stays in graveyard.
        self.assertEqual(bear.zone, "exile")
        self.assertEqual(elf.zone, "exile")
        self.assertEqual(bolt.zone, "graveyard")

        # Cast permission active for exiled cards.
        castable = shadow_of_the_enemy_castable_cards(engine, "p1")
        self.assertEqual(set(castable), {bear.ref, elf.ref})
        self.assertTrue(can_cast_with_shadow_of_the_enemy(engine, "p1", bear.ref))
        self.assertFalse(can_cast_with_shadow_of_the_enemy(engine, "p1", bolt.ref))

        # Consuming cast permission marks rider cast and logs event.
        cast_info = mark_shadow_of_the_enemy_card_cast(engine, "p1", bear.ref)
        self.assertIsNotNone(cast_info)
        self.assertTrue(cast_info["mana_of_any_type"])
        self.assertEqual(engine.state.events[-1].code, SHADOW_OF_THE_ENEMY_CAST_EVENT)
        self.assertFalse(can_cast_with_shadow_of_the_enemy(engine, "p1", bear.ref))

        # CR 400.7: re-exiling elf without matching marker invalidates permission.
        elf.annotations.pop(SHADOW_OF_THE_ENEMY_ANNOTATION, None)
        self.assertFalse(can_cast_with_shadow_of_the_enemy(engine, "p1", elf.ref))
        self.assertEqual(shadow_of_the_enemy_castable_cards(engine, "p1"), ())

        # Stats recorded on caster.
        riders = engine.state.players["p1"].stats[SHADOW_OF_THE_ENEMY_STATS_KEY]
        self.assertEqual(len(riders), 2)

    def test_shadow_of_the_enemy_empty_graveyard_p2_sb_191(self) -> None:
        sink = self._make_sink()
        intent = ShadowOfTheEnemyIntent(
            actor="p1",
            source_ref="obj_shadow",
            target_player="p2",
            turn_sequence=3,
        )
        code, details = execute_p2_b5_11_intent(sink, intent)
        self.assertEqual(code, SHADOW_OF_THE_ENEMY_EVENT)
        self.assertEqual(details["exiled_count"], 0)

    def test_galion_base_pt_locking_layer_7c_and_cleanup_p2_sb_191(self) -> None:
        sink = self._make_sink()
        galion = sink.add_card(
            object_id="10",
            ref="obj_galion",
            name=GALION_NAME,
            zone="battlefield",
            owner="p1",
            counters={"+1/+1": 2},
        )
        elf = sink.add_card(
            object_id="11",
            ref="obj_elf",
            name="Llanowar Elves",
            zone="battlefield",
            owner="p1",
            counters={"+1/+1": 1},
            annotations={"keywords": ["hexproof"]},
        )
        shroud_ally = sink.add_card(
            object_id="12",
            ref="obj_shroud",
            name="Grizzly Bears",
            zone="battlefield",
            owner="p1",
            annotations={"keywords": ["shroud"]},
        )
        opp_bear = sink.add_card(
            object_id="13",
            ref="obj_opp_bear",
            name="Grizzly Bears",
            zone="battlefield",
            owner="p2",
        )

        legal = legal_galion_targets(sink, "p1", galion.ref)
        self.assertEqual(legal, (elf.ref,))
        self.assertNotIn(galion.ref, legal)
        self.assertNotIn(shroud_ally.ref, legal)
        self.assertNotIn(opp_bear.ref, legal)

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(GALION_OP)
        item = StackItem(
            ref="stack_galion",
            stack_id="20",
            label=GALION_NAME,
            kind="trigger",
            controller="p1",
            source_object_id=galion.object_id,
            card_object_id=None,
            context={"effects": [{"op": GALION_OP, "p2_b5_11_version": 1}]},
        )
        bound = bind_p2_b5_11_effect(sink, item, item.context["effects"][0])
        prep = handler.prepare(bound, sink)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.minimum, 0)
        comp = handler.complete(prep.continuation_effect, {"target_ref": elf.ref}, sink)

        code, details = execute_creation_intent(sink, comp.intents[0])
        self.assertEqual(code, GALION_EVENT)
        self.assertTrue(details["applied"])
        # Galion is 4/4 with two +1/+1 counters => 6/6 at resolution.
        self.assertEqual(details["base_power"], 6)
        self.assertEqual(details["base_toughness"], 6)
        self.assertEqual(details["layer"], "7b")

        # Target's own +1/+1 counter stacks on top of new base P/T 6/6 => 7/7.
        self.assertEqual(effective_galion_target_pt(sink, elf.ref), (7, 7))
        self.assertTrue(elf.annotations[GALION_ANNOTATION]["active"])

        # Changing Galion's P/T after resolution does NOT affect locked-in base P/T.
        galion.counters["+1/+1"] = 5
        self.assertEqual(effective_galion_target_pt(sink, elf.ref), (7, 7))

        # Cleanup at end of turn restores target's original base P/T (1/1 + 1 counter = 2/2).
        cleared = clear_galion_base_pt_effects(sink, turn_sequence=3)
        self.assertEqual(cleared, 1)
        self.assertEqual(effective_galion_target_pt(sink, elf.ref), (2, 2))
        self.assertFalse(elf.annotations[GALION_ANNOTATION]["active"])
        self.assertEqual(len(sink.state.players["p1"].stats[GALION_STATS_KEY]), 1)

    def test_galion_optional_decline_and_fizzle_p2_sb_191(self) -> None:
        sink = self._make_sink()
        galion = sink.add_card(
            object_id="10",
            ref="obj_galion",
            name=GALION_NAME,
            zone="battlefield",
            owner="p1",
        )
        elf = sink.add_card(
            object_id="11",
            ref="obj_elf",
            name="Llanowar Elves",
            zone="battlefield",
            owner="p1",
        )

        # Decline optional target.
        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(GALION_OP)
        effect = {
            "op": GALION_OP,
            "p2_b5_11_version": 1,
            "_actor": "p1",
            "_source_ref": galion.ref,
        }
        prep = handler.prepare(effect, sink)
        comp = handler.complete(prep.continuation_effect, {"decline": True}, sink)
        code, details = execute_p2_b5_11_intent(sink, comp.intents[0])
        self.assertEqual(code, GALION_EVENT)
        self.assertFalse(details["applied"])
        self.assertEqual(details["reason"], "no_target_chosen")

        # Target leaves battlefield before resolution => fizzles cleanly.
        intent = GalionElvenkingsButlerIntent(
            actor="p1",
            source_ref=galion.ref,
            target_ref=elf.ref,
            turn_sequence=3,
        )
        sink.move_card(elf.object_id, "graveyard")
        code, details = execute_p2_b5_11_intent(sink, intent)
        self.assertEqual(code, GALION_EVENT)
        self.assertFalse(details["applied"])
        self.assertEqual(details["reason"], "target_no_longer_legal")


if __name__ == "__main__":
    unittest.main()
