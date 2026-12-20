"""Stage B unit tests for P2 Batch 4 ``p2-sb-161`` (``p2-b4-41``).

Covers:
1. Gwafa Hazid, Profiteer (``7ba31f45-c178-4bac-ab7b-5ba4d050133c``)
2. Oath of Druids (``cf0dcb27-f02e-4065-81dc-75fbbb09ea3f``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase, resolve_pinned_card_db
from quorune.config import GameConfig
from quorune.deck import DeckDefinition, DeckEntry
from quorune.game import CommanderEngine
from quorune.model import CardInstance, StackItem
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.p2_b4_41_choices import (
    GwafaHazidBribeChoiceHandler,
    GwafaHazidRestrictionChoiceHandler,
    OathOfDruidsChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_b4_41_runtime import (
    BRIBERY_COUNTER_KIND,
    GWAFA_BRIBE_EVENT,
    GWAFA_BRIBE_FIZZLE_EVENT,
    GWAFA_BRIBE_OP,
    GWAFA_HAZID_NAME,
    GWAFA_HAZID_ORACLE_ID,
    GWAFA_RESTRICTION_EVENT,
    GWAFA_RESTRICTION_OP,
    GWAFA_RESTRICTION_STATS_KEY,
    OATH_OF_DRUIDS_DECLINE_EVENT,
    OATH_OF_DRUIDS_EVENT,
    OATH_OF_DRUIDS_FIZZLE_EVENT,
    OATH_OF_DRUIDS_NAME,
    OATH_OF_DRUIDS_OP,
    OATH_OF_DRUIDS_ORACLE_ID,
    P2_B4_41_INTENT_TYPES,
    GwafaHazidBribeIntent,
    GwafaHazidRestrictionIntent,
    OathOfDruidsIntent,
    bind_p2_b4_41_effect,
    can_declare_as_attacker,
    can_declare_as_blocker,
    gwafa_hazid_active_on_battlefield,
    gwafa_hazid_legal_target_refs,
    oath_of_druids_legal_targets,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b4_41.json"

FOREST_NAME = "Forest"
ISLAND_NAME = "Island"
GRIZZLY_BEARS_NAME = "Grizzly Bears"


def _make_engine(seed: int = 161) -> CommanderEngine:
    db = CardDatabase(resolve_pinned_card_db())
    deck_a = DeckDefinition(
        name="Deck A",
        entries=[DeckEntry(FOREST_NAME, 20, "mainboard"), DeckEntry(ISLAND_NAME, 20, "mainboard")],
        commanders=[DeckEntry(GWAFA_HAZID_NAME, 1, "commander")],
    )
    deck_b = DeckDefinition(
        name="Deck B",
        entries=[DeckEntry(FOREST_NAME, 40, "mainboard")],
        commanders=[DeckEntry(GRIZZLY_BEARS_NAME, 1, "commander")],
    )
    return CommanderEngine.create(
        db,
        {"p1": deck_a, "p2": deck_b},
        first_player="p1",
        config=GameConfig(seed=seed),
    )


def _add_card(
    engine: CommanderEngine,
    *,
    object_id: str,
    name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
) -> CardInstance:
    rec = engine.db.get(name)
    assert rec is not None, f"Card not found in pinned DB: {name}"
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=f"ref_{object_id}",
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        marked_damage=0,
        annotations={"type_line": rec.type_line},
        zone=zone,
        owner=owner,
        controller=ctrl,
    )
    engine.state.cards[object_id] = card
    zmap = engine.state.players[ctrl if zone == "battlefield" else owner].zones
    zmap.setdefault(zone, []).append(object_id)
    return card


def _context(engine: CommanderEngine, actor: str) -> SimpleNamespace:
    return SimpleNamespace(
        actor=actor,
        host=engine,
        query=SimpleNamespace(host=engine),
    )


class TestP2Sb161(unittest.TestCase):
    def test_wire_spec_and_registration_p2_sb_161(self) -> None:
        raw = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        handlers = {h["card_name"]: h for h in raw["handlers"]}
        self.assertIn(GWAFA_HAZID_NAME, handlers)
        self.assertIn(OATH_OF_DRUIDS_NAME, handlers)

        for card_name, entry in handlers.items():
            self.assertNotIn("oracle_id", entry)
            self.assertNotIn("oracle_text_hash", entry)
            self.assertEqual(entry["expected_node_count"], len(entry["nodes"]))
            for node in entry["nodes"]:
                self.assertTrue(node["lowerable"], card_name)
                self.assertTrue(node["capability_deps"], card_name)

        registry = default_semantic_choice_registry()
        for op in (GWAFA_BRIBE_OP, GWAFA_RESTRICTION_OP, OATH_OF_DRUIDS_OP):
            self.assertIsNotNone(registry.handler_for(op))

        for intent_cls in P2_B4_41_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        engine = _make_engine()
        gwafa = _add_card(engine, object_id="g1", name=GWAFA_HAZID_NAME, zone="battlefield", owner="p1")
        self.assertEqual(gwafa.oracle_id, GWAFA_HAZID_ORACLE_ID)
        item = StackItem(
            stack_id="1",
            kind="ability",
            controller="p1",
            source_object_id=gwafa.object_id,
            card_object_id=None,
            context={"effects": [{"op": GWAFA_BRIBE_OP, "p2_b4_41_version": 1, "player": "$controller"}]},
        )
        bound = bind_p2_b4_41_effect(engine, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], gwafa.ref)
        _, bound_via_hook = _bind_original_occurrence_result(engine, item, item.context["effects"][0])
        self.assertEqual(bound_via_hook["op"], GWAFA_BRIBE_OP)

    def test_gwafa_hazid_bribe_adds_counter_and_controller_draws_p2_sb_161(self) -> None:
        engine = _make_engine()
        gwafa = _add_card(engine, object_id="gwafa1", name=GWAFA_HAZID_NAME, zone="battlefield", owner="p1")
        own_bear = _add_card(engine, object_id="p1_bear", name=GRIZZLY_BEARS_NAME, zone="battlefield", owner="p1")
        opp_bear = _add_card(engine, object_id="p2_bear", name=GRIZZLY_BEARS_NAME, zone="battlefield", owner="p2")

        legal = gwafa_hazid_legal_target_refs(engine, "p1")
        self.assertIn(opp_bear.ref, legal)
        self.assertNotIn(own_bear.ref, legal)
        self.assertNotIn(gwafa.ref, legal)

        handler = GwafaHazidBribeChoiceHandler()
        ctx = _context(engine, "p1")
        effect = {
            "op": GWAFA_BRIBE_OP,
            "p2_b4_41_version": 1,
            "player": "p1",
            "_actor": "p1",
            "_source_ref": gwafa.ref,
            "_source_object_id": gwafa.object_id,
        }
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_ref": own_bear.ref}, ctx)

        completion = handler.complete(prep.continuation_effect, {"target_ref": opp_bear.ref}, ctx)
        self.assertEqual(len(completion.intents), 1)
        p2_hand_before = len(engine.state.players["p2"].zones.get("hand", []))

        _actor, details = execute_creation_intent(engine, completion.intents[0])
        self.assertEqual(opp_bear.counters.get(BRIBERY_COUNTER_KIND), 1)
        self.assertEqual(len(engine.state.players["p2"].zones.get("hand", [])), p2_hand_before + 1)
        self.assertEqual(details["target_controller"], "p2")
        self.assertTrue(any(ev.kind == GWAFA_BRIBE_EVENT for ev in engine.state.events))

    def test_gwafa_hazid_bribe_fizzles_on_illegal_resolution_and_no_targets_p2_sb_161(self) -> None:
        engine = _make_engine()
        gwafa = _add_card(engine, object_id="gwafa1", name=GWAFA_HAZID_NAME, zone="battlefield", owner="p1")
        handler = GwafaHazidBribeChoiceHandler()
        ctx = _context(engine, "p1")

        # No legal targets auto-continues with fizzle intent
        prep_empty = handler.prepare(
            {
                "op": GWAFA_BRIBE_OP,
                "p2_b4_41_version": 1,
                "player": "p1",
                "_actor": "p1",
                "_source_ref": gwafa.ref,
                "_source_object_id": gwafa.object_id,
            },
            ctx,
        )
        self.assertIsNone(prep_empty.request)
        self.assertEqual(len(prep_empty.preparation_intents), 1)
        execute_creation_intent(engine, prep_empty.preparation_intents[0])
        self.assertTrue(any(ev.kind == GWAFA_BRIBE_FIZZLE_EVENT for ev in engine.state.events))

        # Target changes controller to match Gwafa's controller before resolution -> fizzles
        opp_bear = _add_card(
            engine,
            object_id="p2_bear",
            name=GRIZZLY_BEARS_NAME,
            zone="battlefield",
            owner="p2",
            controller="p2",
        )
        intent = GwafaHazidBribeIntent(
            controller="p1",
            source_ref=gwafa.ref,
            source_object_id=gwafa.object_id,
            target_ref=opp_bear.ref,
        )
        opp_bear.controller = "p1"
        p1_hand_before = len(engine.state.players["p1"].zones.get("hand", []))
        _actor, details = execute_creation_intent(engine, intent)
        self.assertEqual(details["reason"], "target_illegal_on_resolution")
        self.assertEqual(opp_bear.counters.get(BRIBERY_COUNTER_KIND, 0), 0)
        self.assertEqual(len(engine.state.players["p1"].zones.get("hand", [])), p1_hand_before)

    def test_gwafa_hazid_static_restriction_and_reentry_p2_sb_161(self) -> None:
        engine = _make_engine()
        gwafa = _add_card(engine, object_id="gwafa1", name=GWAFA_HAZID_NAME, zone="battlefield", owner="p1")
        opp_bear = _add_card(engine, object_id="p2_bear", name=GRIZZLY_BEARS_NAME, zone="battlefield", owner="p2")

        # Without bribery counter, can attack and block
        self.assertTrue(can_declare_as_attacker(engine, opp_bear))
        self.assertTrue(can_declare_as_blocker(engine, opp_bear))

        # Add bribery counter -> cannot attack or block while Gwafa is on battlefield
        opp_bear.counters[BRIBERY_COUNTER_KIND] = 1
        self.assertTrue(gwafa_hazid_active_on_battlefield(engine))
        self.assertFalse(can_declare_as_attacker(engine, opp_bear))
        self.assertFalse(can_declare_as_blocker(engine, opp_bear))

        handler = GwafaHazidRestrictionChoiceHandler()
        prep = handler.prepare(
            {
                "op": GWAFA_RESTRICTION_OP,
                "p2_b4_41_version": 1,
                "player": "p1",
                "_actor": "p1",
                "_source_ref": gwafa.ref,
                "_source_object_id": gwafa.object_id,
            },
            _context(engine, "p1"),
        )
        self.assertIsNone(prep.request)
        execute_creation_intent(engine, prep.preparation_intents[0])
        records = engine.state.players["p1"].stats.get(GWAFA_RESTRICTION_STATS_KEY, [])
        self.assertTrue(records)
        self.assertIn(opp_bear.ref, records[-1]["affected_refs"])
        self.assertTrue(any(ev.kind == GWAFA_RESTRICTION_EVENT for ev in engine.state.events))

        # Ruling 39124: Gwafa leaves battlefield -> counter stays, creature can attack/block again
        engine.move_card(gwafa.object_id, "graveyard")
        self.assertFalse(gwafa_hazid_active_on_battlefield(engine))
        self.assertEqual(opp_bear.counters.get(BRIBERY_COUNTER_KIND), 1)
        self.assertTrue(can_declare_as_attacker(engine, opp_bear))
        self.assertTrue(can_declare_as_blocker(engine, opp_bear))

        # Another Gwafa enters -> existing bribery counter restricts creature again
        _add_card(engine, object_id="gwafa2", name=GWAFA_HAZID_NAME, zone="battlefield", owner="p2")
        self.assertTrue(gwafa_hazid_active_on_battlefield(engine))
        self.assertFalse(can_declare_as_attacker(engine, opp_bear))
        self.assertFalse(can_declare_as_blocker(engine, opp_bear))

    def test_oath_of_druids_reveal_creature_and_bin_rest_p2_sb_161(self) -> None:
        engine = _make_engine()
        oath = _add_card(engine, object_id="oath1", name=OATH_OF_DRUIDS_NAME, zone="battlefield", owner="p1")
        self.assertEqual(oath.oracle_id, OATH_OF_DRUIDS_ORACLE_ID)

        # Equal creatures -> no legal targets
        self.assertEqual(oath_of_druids_legal_targets(engine, "p1"), ())

        # p2 controls 1 creature, p1 controls 0 -> p2 is legal target for p1
        _add_card(engine, object_id="p2_bear", name=GRIZZLY_BEARS_NAME, zone="battlefield", owner="p2")
        self.assertEqual(oath_of_druids_legal_targets(engine, "p1"), ("p2",))
        self.assertEqual(oath_of_druids_legal_targets(engine, "p2"), ())

        # Stage top of p1's library (library[-1] is top): Forest, Forest, Grizzly Bears
        engine.state.players["p1"].zones["library"].clear()
        engine.state.players["p1"].zones["graveyard"].clear()
        bottom_land = _add_card(engine, object_id="lib_bot", name=FOREST_NAME, zone="library", owner="p1")
        creature = _add_card(engine, object_id="lib_cr", name=GRIZZLY_BEARS_NAME, zone="library", owner="p1")
        top_land2 = _add_card(engine, object_id="lib_t2", name=ISLAND_NAME, zone="library", owner="p1")
        top_land1 = _add_card(engine, object_id="lib_t1", name=FOREST_NAME, zone="library", owner="p1")

        handler = OathOfDruidsChoiceHandler()
        ctx = _context(engine, "p1")
        prep1 = handler.prepare(
            {
                "op": OATH_OF_DRUIDS_OP,
                "p2_b4_41_version": 1,
                "player": "p1",
                "_actor": "p1",
                "upkeep_player": "p1",
                "_source_ref": oath.ref,
                "_source_object_id": oath.object_id,
            },
            ctx,
        )
        self.assertIsNotNone(prep1.request)
        comp1 = handler.complete(prep1.continuation_effect, {"target_player": "p2"}, ctx)
        self.assertIsNotNone(comp1.follow_up_effect)

        prep2 = handler.prepare(comp1.follow_up_effect, ctx)
        self.assertIsNotNone(prep2.request)
        comp2 = handler.complete(prep2.continuation_effect, {"decision": "reveal"}, ctx)
        self.assertEqual(len(comp2.intents), 1)

        _actor, details = execute_creation_intent(engine, comp2.intents[0])
        self.assertEqual(creature.zone, "battlefield")
        self.assertEqual(creature.controller, "p1")
        self.assertEqual(top_land1.zone, "graveyard")
        self.assertEqual(top_land2.zone, "graveyard")
        self.assertEqual(bottom_land.zone, "library")
        self.assertEqual(details["creature_ref"], creature.ref)
        self.assertEqual(details["graveyard_refs"], [top_land1.ref, top_land2.ref])
        self.assertTrue(any(ev.kind == OATH_OF_DRUIDS_EVENT for ev in engine.state.events))

    def test_oath_of_druids_decline_and_fizzle_and_no_creature_p2_sb_161(self) -> None:
        engine = _make_engine()
        oath = _add_card(engine, object_id="oath1", name=OATH_OF_DRUIDS_NAME, zone="battlefield", owner="p1")
        _add_card(engine, object_id="p2_bear", name=GRIZZLY_BEARS_NAME, zone="battlefield", owner="p2")

        engine.state.players["p1"].zones["library"].clear()
        l1 = _add_card(engine, object_id="lib_l1", name=FOREST_NAME, zone="library", owner="p1")
        l2 = _add_card(engine, object_id="lib_l2", name=ISLAND_NAME, zone="library", owner="p1")

        # Decline leaves library untouched
        decline_intent = OathOfDruidsIntent(
            actor="p1",
            controller="p1",
            first_player="p1",
            target_player="p2",
            source_ref=oath.ref,
            source_object_id=oath.object_id,
            do_reveal=False,
        )
        execute_creation_intent(engine, decline_intent)
        self.assertEqual(l1.zone, "library")
        self.assertEqual(l2.zone, "library")
        self.assertTrue(any(ev.kind == OATH_OF_DRUIDS_DECLINE_EVENT for ev in engine.state.events))

        # No creature in library -> all revealed cards go to graveyard
        reveal_intent = OathOfDruidsIntent(
            actor="p1",
            controller="p1",
            first_player="p1",
            target_player="p2",
            source_ref=oath.ref,
            source_object_id=oath.object_id,
            do_reveal=True,
        )
        _actor, details = execute_creation_intent(engine, reveal_intent)
        self.assertIsNone(details["creature_ref"])
        self.assertEqual(l1.zone, "graveyard")
        self.assertEqual(l2.zone, "graveyard")

        # Ruling 65552: if p1 now controls >= creatures than p2 on resolution, trigger fizzles
        _add_card(engine, object_id="p1_bear", name=GRIZZLY_BEARS_NAME, zone="battlefield", owner="p1")
        _actor, fizzle_details = execute_creation_intent(engine, reveal_intent)
        self.assertEqual(fizzle_details["reason"], "target_illegal_on_resolution")
        self.assertTrue(any(ev.kind == OATH_OF_DRUIDS_FIZZLE_EVENT for ev in engine.state.events))


if __name__ == "__main__":
    unittest.main()
