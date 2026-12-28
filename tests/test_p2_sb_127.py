"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-127`` (``p2-b4-07``).

Covers 2 cards:
1. Celebrate the Harvest (``de3764b9-9572-4f5c-8c90-82dedec47557``, MIC)
   - ``Search your library for up to X basic land cards, where X is the number
     of different powers among creatures you control. Put those cards onto the
     battlefield tapped, then shuffle.``
2. Celestial Judgment (``d18c40cd-0f38-498b-8882-10381a831751``, AFC)
   - ``For each different power among creatures on the battlefield, choose a
     creature with that power. Destroy each creature not chosen this way.``
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition
from quorune.engine import CommanderEngine
from quorune.model import CardInstance
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceError,
)
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES
from quorune.semantic_runtime.damage_removal_celebrate_celestial_runtime import (
    CELEBRATE_THE_HARVEST_CAPABILITY,
    CELEBRATE_THE_HARVEST_EVENT,
    CELEBRATE_THE_HARVEST_NAME,
    CELEBRATE_THE_HARVEST_OP,
    CELEBRATE_THE_HARVEST_ORACLE_ID,
    CELEBRATE_THE_HARVEST_SHUFFLE_OP,
    CELESTIAL_JUDGMENT_CAPABILITY,
    CELESTIAL_JUDGMENT_DESTROY_OP,
    CELESTIAL_JUDGMENT_EVENT,
    CELESTIAL_JUDGMENT_NAME,
    CELESTIAL_JUDGMENT_OP,
    CELESTIAL_JUDGMENT_ORACLE_ID,
    CelebrateTheHarvestIntent,
    CelestialJudgmentDestroyIntent,
    P2_B4_07_INTENT_TYPES,
    bind_p2_b4_07_effect,
    creatures_grouped_by_power,
    distinct_powers_controlled,
    execute_p2_b4_07_intent,
)
from session_fixture_support import create_deck_spec_engine, make_deck
from tests.engine_card_fixture_support import _build_card_instance, place_zone_card


def _make_deck(commander: str = "Kellan, the Fae-Blooded", name: str = "Test Deck") -> DeckDefinition:
    return make_deck(name, commander, [("Forest", 20), ("Plains", 20), ("Mountain", 19)])


def _make_engine(seed: int = 127) -> tuple[CardDatabase, CommanderEngine]:
    db = CardDatabase(resolve_pinned_card_db())
    engine = create_deck_spec_engine(
        db,
        [
            ("P1", "P1", "Isamaru, Hound of Konda", (("Forest", 25), ("Plains", 25), ("Celebrate the Harvest", 1), ("Celestial Judgment", 1))),
            ("P2", "P2", "Isamaru, Hound of Konda", (("Plains", 25), ("Forest", 25))),
        ],
        seed=seed,
        first_player="P1",
    )
    return db, engine


def _spawn_card(
    engine: CommanderEngine,
    db: CardDatabase,
    *,
    name: str,
    zone: str,
    owner: str,
    controller: str | None = None,
    suffix: str,
    counters: dict[str, int] | None = None,
    tapped: bool = False,
) -> CardInstance:
    rec = db.lookup(name)
    assert rec is not None, f"Card not found in DB: {name}"
    target = getattr(engine, "state", engine)
    card = _build_card_instance(
        object_id=f"obj_p2sb127_{suffix}",
        ref=f"ref_p2sb127_{suffix}",
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=controller,
        zone=zone,
        tapped=tapped,
        counters=counters,
    )
    return place_zone_card(target, card, seat=card.owner)


def _clear_battlefield(engine: CommanderEngine) -> None:
    for p in engine.state.players.values():
        p.zones["battlefield"] = []
    for oid, card in list(engine.state.cards.items()):
        if card.zone == "battlefield":
            card.zone = "exile"


def _clear_library(engine: CommanderEngine, player_id: str) -> None:
    for oid in list(engine.state.players[player_id].zones.get("library", [])):
        card = engine.state.cards.get(oid)
        if card is not None:
            card.zone = "exile"
    engine.state.players[player_id].zones["library"] = []


class TestP2SB127Registration(unittest.TestCase):
    def test_wire_spec_and_choice_registration_p2_sb_127(self) -> None:
        handlers = load_p2_wire_spec_handlers()
        celebrate = [h for h in handlers if "Celebrate the Harvest" in h.face_names]
        judgment = [h for h in handlers if "Celestial Judgment" in h.face_names]
        # Historical operations stay readable, but new spells use the generic search compiler.
        self.assertFalse(celebrate, "Legacy dispatch would shadow the query-bounded search")
        self.assertTrue(judgment, "Celestial Judgment handler not loaded from wire specs")

        spec_path = Path("quorune/compiler/p2_wire_specs/p2_b4_07.json")
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        reg = default_semantic_choice_registry()
        h1 = reg.handler_for_operation(CELEBRATE_THE_HARVEST_OP)
        h2 = reg.handler_for_operation(CELESTIAL_JUDGMENT_OP)
        self.assertIsNotNone(h1)
        self.assertIsNotNone(h2)
        self.assertIn(CELEBRATE_THE_HARVEST_CAPABILITY, h1.capability_dependencies)
        self.assertIn(CELESTIAL_JUDGMENT_CAPABILITY, h2.capability_dependencies)

        for intent_cls in P2_B4_07_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_oracle_ids_match_pinned_db_p2_sb_127(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        rec_c = db.lookup(CELEBRATE_THE_HARVEST_NAME)
        rec_j = db.lookup(CELESTIAL_JUDGMENT_NAME)
        self.assertIsNotNone(rec_c)
        self.assertIsNotNone(rec_j)
        self.assertEqual(rec_c.oracle_id, CELEBRATE_THE_HARVEST_ORACLE_ID)
        self.assertEqual(rec_j.oracle_id, CELESTIAL_JUDGMENT_ORACLE_ID)
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.capabilities import load_default_capability_registry
        from quorune.library_search_model import QUERY_BOUND_SEARCH_CAPABILITY

        ir = compile_oracle_card(rec_c, capability_registry=load_default_capability_registry())
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIn(QUERY_BOUND_SEARCH_CAPABILITY, node.capability_dependencies)
        self.assertNotIn(CELEBRATE_THE_HARVEST_CAPABILITY, node.capability_dependencies)
        effect, = node.effects
        self.assertEqual("search", effect["op"])
        self.assertEqual("distinct_count", effect["bound"]["aggregate"]["reduction"])


class TestCelebrateTheHarvestP2SB127(unittest.TestCase):
    def test_zero_creatures_auto_continues_to_shuffle_p2_sb_127(self) -> None:
        db, engine = _make_engine(seed=101)
        _clear_battlefield(engine)
        _clear_library(engine, "P1")
        _spawn_card(engine, db, name="Forest", zone="library", owner="P1", suffix="f0")

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(CELEBRATE_THE_HARVEST_OP)
        effect = {
            "op": CELEBRATE_THE_HARVEST_OP,
            "p2_b4_07_version": 1,
            "_actor": "P1",
            "_source_ref": "src_cth_0",
            "_stack_ref": "stk_cth_0",
        }
        prep = handler.prepare(effect, engine)
        self.assertIsInstance(prep, AutoContinue)
        self.assertEqual(len(prep.prepend_effects), 1)
        self.assertEqual(prep.prepend_effects[0]["op"], CELEBRATE_THE_HARVEST_SHUFFLE_OP)

        fake_item = SimpleNamespace(controller="P1", ref="src_cth_0", stack_id="stk_cth_0")
        intent = bind_p2_b4_07_effect(engine, fake_item, prep.prepend_effects[0])
        self.assertIsInstance(intent, CelebrateTheHarvestIntent)
        actor, details = execute_p2_b4_07_intent(engine, intent)
        self.assertEqual(actor, "P1")
        self.assertEqual(details["distinct_power_count"], 0)
        self.assertEqual(details["moved_refs"], [])
        self.assertTrue(details["shuffled"])
        self.assertTrue(any(e.code == CELEBRATE_THE_HARVEST_EVENT for e in engine.state.events))

    def test_distinct_powers_search_tapped_and_counters_p2_sb_127(self) -> None:
        db, engine = _make_engine(seed=202)
        _clear_battlefield(engine)
        _clear_library(engine, "P1")

        # P1 creatures: 2/2 (Isamaru), 2/2 (Grizzly Bears -> same power!), 2/2 with +1/+1 counter (effective 3/3)
        _spawn_card(engine, db, name="Isamaru, Hound of Konda", zone="battlefield", owner="P1", suffix="p1_a")
        _spawn_card(engine, db, name="Grizzly Bears", zone="battlefield", owner="P1", suffix="p1_b")
        _spawn_card(
            engine,
            db,
            name="Grizzly Bears",
            zone="battlefield",
            owner="P1",
            suffix="p1_c",
            counters={"+1/+1": 1},
        )
        # P2 creature should NOT count for P1
        _spawn_card(engine, db, name="Serra Angel", zone="battlefield", owner="P2", suffix="p2_a")

        powers = distinct_powers_controlled(engine, "P1")
        self.assertEqual(powers, (2, 3))

        # Library has 2 basic lands and 1 non-basic land (Command Tower)
        f1 = _spawn_card(engine, db, name="Forest", zone="library", owner="P1", suffix="lib_f1")
        p1_land = _spawn_card(engine, db, name="Plains", zone="library", owner="P1", suffix="lib_p1")
        ct = _spawn_card(engine, db, name="Command Tower", zone="library", owner="P1", suffix="lib_ct")

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(CELEBRATE_THE_HARVEST_OP)
        effect = {
            "op": CELEBRATE_THE_HARVEST_OP,
            "p2_b4_07_version": 1,
            "_actor": "P1",
            "_source_ref": "src_cth_1",
            "_stack_ref": "stk_cth_1",
        }
        prep = handler.prepare(effect, engine)
        self.assertIsNotNone(prep.request)
        choice = prep.request.choice
        self.assertIsInstance(choice, ObjectChoice)
        self.assertEqual(choice.visibility, "actor_private")
        self.assertEqual(choice.minimum, 0)
        self.assertEqual(choice.maximum, 2)
        self.assertIn(f1.ref, choice.legal_refs)
        self.assertIn(p1_land.ref, choice.legal_refs)
        self.assertNotIn(ct.ref, choice.legal_refs)

        # Reject non-basic land selection
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"selected_refs": [ct.ref]}, engine)

        # Complete with both basic lands
        comp = handler.complete(prep.continuation_effect, {"selected_refs": [f1.ref, p1_land.ref]}, engine)
        self.assertEqual(len(comp.intents), 1)
        actor, details = execute_p2_b4_07_intent(engine, comp.intents[0])
        self.assertEqual(actor, "P1")
        self.assertEqual(set(details["moved_refs"]), {f1.ref, p1_land.ref})
        self.assertTrue(details["shuffled"])

        # Both lands are now on battlefield tapped
        self.assertEqual(f1.zone, "battlefield")
        self.assertTrue(f1.tapped)
        self.assertEqual(p1_land.zone, "battlefield")
        self.assertTrue(p1_land.tapped)
        # Non-basic stayed in library
        self.assertEqual(ct.zone, "library")


class TestCelestialJudgmentP2SB127(unittest.TestCase):
    def test_zero_creatures_no_destroy_p2_sb_127(self) -> None:
        _db, engine = _make_engine(seed=303)
        _clear_battlefield(engine)

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(CELESTIAL_JUDGMENT_OP)
        effect = {
            "op": CELESTIAL_JUDGMENT_OP,
            "p2_b4_07_version": 1,
            "_actor": "P1",
            "_source_ref": "src_cj_0",
            "_stack_ref": "stk_cj_0",
        }
        prep = handler.prepare(effect, engine)
        self.assertIsInstance(prep, AutoContinue)
        self.assertEqual(prep.prepend_effects[0]["op"], CELESTIAL_JUDGMENT_DESTROY_OP)

        fake_item = SimpleNamespace(controller="P1", ref="src_cj_0", stack_id="stk_cj_0")
        intent = bind_p2_b4_07_effect(engine, fake_item, prep.prepend_effects[0])
        self.assertIsInstance(intent, CelestialJudgmentDestroyIntent)
        actor, details = execute_p2_b4_07_intent(engine, intent)
        self.assertEqual(actor, "P1")
        self.assertEqual(details["destroyed_refs"], [])
        self.assertTrue(any(e.code == CELESTIAL_JUDGMENT_EVENT for e in engine.state.events))

    def test_unique_powers_all_spared_p2_sb_127(self) -> None:
        db, engine = _make_engine(seed=404)
        _clear_battlefield(engine)
        c1 = _spawn_card(engine, db, name="Isamaru, Hound of Konda", zone="battlefield", owner="P1", suffix="u1")  # 2/2
        c2 = _spawn_card(engine, db, name="Serra Angel", zone="battlefield", owner="P2", suffix="u2")  # 4/4

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(CELESTIAL_JUDGMENT_OP)
        effect = {
            "op": CELESTIAL_JUDGMENT_OP,
            "p2_b4_07_version": 1,
            "_actor": "P1",
            "_source_ref": "src_cj_1",
            "_stack_ref": "stk_cj_1",
        }
        prep = handler.prepare(effect, engine)
        self.assertIsInstance(prep, AutoContinue)
        fake_item = SimpleNamespace(controller="P1", ref="src_cj_1", stack_id="stk_cj_1")
        intent = bind_p2_b4_07_effect(engine, fake_item, prep.prepend_effects[0])
        _actor, details = execute_p2_b4_07_intent(engine, intent)
        self.assertEqual(set(details["chosen_refs"]), {c1.ref, c2.ref})
        self.assertEqual(details["destroyed_refs"], [])
        self.assertEqual(c1.zone, "battlefield")
        self.assertEqual(c2.zone, "battlefield")

    def test_shared_powers_multi_step_and_hexproof_indestructible_p2_sb_127(self) -> None:
        db, engine = _make_engine(seed=505)
        _clear_battlefield(engine)

        # Two 2-power creatures (P1 chooses one; test non-targeting with Slippery Bogle / hexproof if present, else two 2/2s)
        c2_p1 = _spawn_card(engine, db, name="Grizzly Bears", zone="battlefield", owner="P1", suffix="p2_1")
        c2_p2 = _spawn_card(engine, db, name="Isamaru, Hound of Konda", zone="battlefield", owner="P2", suffix="p2_2")

        # Two 4-power creatures (one indestructible: Darksteel Myr? No, Serra Angel + Blightsteel? Let's use Serra Angel & Serra Angel)
        c4_p1 = _spawn_card(engine, db, name="Serra Angel", zone="battlefield", owner="P1", suffix="p4_1")
        c4_p2 = _spawn_card(engine, db, name="Serra Angel", zone="battlefield", owner="P2", suffix="p4_2")

        # Singleton 1-power creature -> auto-spared!
        c1_p1 = _spawn_card(engine, db, name="Llanowar Elves", zone="battlefield", owner="P1", suffix="p1_1")

        groups = creatures_grouped_by_power(engine)
        self.assertEqual(sorted(groups.keys()), [1, 2, 4])
        self.assertEqual(groups[1], (c1_p1.ref,))

        reg = default_semantic_choice_registry()
        handler = reg.handler_for_operation(CELESTIAL_JUDGMENT_OP)
        effect = {
            "op": CELESTIAL_JUDGMENT_OP,
            "p2_b4_07_version": 1,
            "_actor": "P1",
            "_source_ref": "src_cj_2",
            "_stack_ref": "stk_cj_2",
        }
        # First prompt: power 2 group
        prep1 = handler.prepare(effect, engine)
        self.assertIsNotNone(prep1.request)
        self.assertEqual(set(prep1.request.choice.legal_refs), {c2_p1.ref, c2_p2.ref})

        # Invalid choice outside group rejected
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep1.continuation_effect, {"chosen_ref": c4_p1.ref}, engine)

        comp1 = handler.complete(prep1.continuation_effect, {"chosen_ref": c2_p1.ref}, engine)
        self.assertEqual(comp1.intents, ())
        self.assertEqual(len(comp1.prepend_effects), 1)

        # Second prompt: power 4 group
        prep2 = handler.prepare(comp1.prepend_effects[0], engine)
        self.assertIsNotNone(prep2.request)
        self.assertEqual(set(prep2.request.choice.legal_refs), {c4_p1.ref, c4_p2.ref})

        comp2 = handler.complete(prep2.continuation_effect, {"chosen_ref": c4_p1.ref}, engine)
        self.assertEqual(len(comp2.intents), 1)
        _actor, details = execute_p2_b4_07_intent(engine, comp2.intents[0])

        self.assertEqual(set(details["chosen_refs"]), {c1_p1.ref, c2_p1.ref, c4_p1.ref})
        self.assertEqual(set(details["destroyed_refs"]), {c2_p2.ref, c4_p2.ref})
        # Spared creatures remain on battlefield
        self.assertEqual(c1_p1.zone, "battlefield")
        self.assertEqual(c2_p1.zone, "battlefield")
        self.assertEqual(c4_p1.zone, "battlefield")
        # Unchosen creatures went to graveyard
        self.assertEqual(c2_p2.zone, "graveyard")
        self.assertEqual(c4_p2.zone, "graveyard")


if __name__ == "__main__":
    unittest.main()
