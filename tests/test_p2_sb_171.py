"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-171`` (``p2-b4-51``).

Covers 2 cards:
1. From the Ashes (``3e229329-65e4-4240-959a-b97b26908c0e``)
   - ``Destroy all nonbasic lands. For each land destroyed this way, its
     controller may search their library for a basic land card and put it
     onto the battlefield. Then each player who searched their library this
     way shuffles.``
2. Magus of the Arena (``44865261-16f8-42d2-a388-a57173142eb0``)
   - ``{3}, {T}: Tap target creature you control and target creature of an
     opponent's choice they control. Those creatures fight each other.``
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    ObjectChoice,
    SemanticChoiceError,
)
from quorune.semantic_choices.damage_removal_06_choices import (
    FromTheAshesChoiceHandler,
    FromTheAshesSearchChoiceHandler,
    FromTheAshesShuffleChoiceHandler,
    MagusOfTheArenaChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.damage_removal_ashes_magus_runtime import (
    FROM_THE_ASHES_CAPABILITY,
    FROM_THE_ASHES_DESTROY_STATS_KEY,
    FROM_THE_ASHES_NAME,
    FROM_THE_ASHES_OP,
    FROM_THE_ASHES_ORACLE_ID,
    FROM_THE_ASHES_SEARCH_OP,
    FROM_THE_ASHES_SEARCH_STATS_KEY,
    FROM_THE_ASHES_SHUFFLE_OP,
    FROM_THE_ASHES_SHUFFLE_STATS_KEY,
    FROM_THE_ASHES_TEMPLATE_ID,
    FromTheAshesDestroyIntent,
    FromTheAshesSearchIntent,
    FromTheAshesShuffleIntent,
    MAGUS_OF_THE_ARENA_CAPABILITY,
    MAGUS_OF_THE_ARENA_NAME,
    MAGUS_OF_THE_ARENA_OP,
    MAGUS_OF_THE_ARENA_ORACLE_ID,
    MAGUS_OF_THE_ARENA_STATS_KEY,
    MAGUS_OF_THE_ARENA_TEMPLATE_ID,
    MagusOfTheArenaFightIntent,
    P2_B4_51_INTENT_TYPES,
    P2_B4_51_OPS,
    basic_land_refs_in_library,
    bind_p2_b4_51_effect,
    destroyable_nonbasic_lands_by_controller,
    execute_p2_b4_51_intent,
    legal_creatures_controlled_by,
)


def _make_deck(name: str, commander: str, fillers: list[tuple[str, int]]) -> DeckDefinition:
    entries = [DeckEntry(name=commander, quantity=1, board="commander")]
    for card_name, qty in fillers:
        entries.append(DeckEntry(name=card_name, quantity=qty, board="mainboard"))
    return DeckDefinition(name=name, entries=tuple(entries), commanders=(commander,))


class TestP2Sb171(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _create_engine(self) -> CommanderEngine:
        d1 = _make_deck(
            "P1",
            "Godo, Bandit Warlord",
            [
                ("Mountain", 97),
                (FROM_THE_ASHES_NAME, 1),
                (MAGUS_OF_THE_ARENA_NAME, 1),
            ],
        )
        d2 = _make_deck(
            "P2",
            "Talrand, Sky Summoner",
            [
                ("Island", 98),
                ("Grizzly Bears", 1),
            ],
        )
        return CommanderEngine.create(
            self.db,
            {"p1": d1, "p2": d2},
            first_player="p1",
            config=GameConfig(seed=171),
        )

    def _put_card(
        self,
        engine: CommanderEngine,
        *,
        object_id: str,
        name: str,
        owner: str,
        controller: str,
        zone: str,
        annotations: dict | None = None,
        tapped: bool = False,
    ) -> CardInstance:
        rec = self.db.lookup(name)
        card = CardInstance(
            object_id=object_id,
            ref=f"ref_{object_id}",
            oracle_id=rec.oracle_id,
            printed_name=rec.name,
            zone=zone,
            owner=owner,
            controller=controller,
            tapped=tapped,
            marked_damage=0,
            annotations=dict(annotations or {}),
        )
        engine.state.cards[object_id] = card
        zlist = engine.state.players[owner].zones.setdefault(zone, [])
        if object_id not in zlist:
            zlist.append(object_id)
        return card

    def _make_nonbasic_land(
        self,
        engine: CommanderEngine,
        *,
        object_id: str,
        name: str,
        owner: str,
        controller: str,
        indestructible: bool = False,
    ) -> CardInstance:
        rec = self.db.lookup(name)
        anns: dict = {"type_line": rec.type_line or "Land"}
        if indestructible:
            anns["indestructible"] = True
        card = CardInstance(
            object_id=object_id,
            ref=f"ref_{object_id}",
            oracle_id=rec.oracle_id,
            printed_name=rec.name,
            zone="battlefield",
            owner=owner,
            controller=controller,
            tapped=False,
            marked_damage=0,
            annotations=anns,
        )
        engine.state.cards[object_id] = card
        zlist = engine.state.players[owner].zones.setdefault("battlefield", [])
        if object_id not in zlist:
            zlist.append(object_id)
        return card

    def test_wire_spec_registry_and_fragment_p2_sb_171(self) -> None:
        face_handlers = load_p2_wire_spec_handlers()
        all_face_names: set[str] = set()
        for fh in face_handlers:
            all_face_names.update(fh.face_names)
        self.assertIn(FROM_THE_ASHES_NAME, all_face_names)
        self.assertIn(MAGUS_OF_THE_ARENA_NAME, all_face_names)

        spec_path = Path("quorune/compiler/p2_wire_specs/p2_b4_51.json")
        spec = json.loads(spec_path.read_text(encoding="utf-8"))
        by_name = {h["card_name"]: h for h in spec["handlers"]}
        self.assertEqual(set(by_name.keys()), {FROM_THE_ASHES_NAME, MAGUS_OF_THE_ARENA_NAME})

        for card_name, oid, template_id, op, cap in (
            (
                FROM_THE_ASHES_NAME,
                FROM_THE_ASHES_ORACLE_ID,
                FROM_THE_ASHES_TEMPLATE_ID,
                FROM_THE_ASHES_OP,
                FROM_THE_ASHES_CAPABILITY,
            ),
            (
                MAGUS_OF_THE_ARENA_NAME,
                MAGUS_OF_THE_ARENA_ORACLE_ID,
                MAGUS_OF_THE_ARENA_TEMPLATE_ID,
                MAGUS_OF_THE_ARENA_OP,
                MAGUS_OF_THE_ARENA_CAPABILITY,
            ),
        ):
            rec = self.db.lookup(card_name)
            self.assertEqual(rec.oracle_id, oid)
            h = by_name[card_name]
            self.assertNotIn("oracle_id", h)
            self.assertNotIn("oracle_text_hash", h)
            node = h["nodes"][0]
            self.assertEqual(node["template_id"], template_id)
            self.assertEqual(node["effects"][0]["op"], op)
            self.assertIn(cap, node["capability_deps"])
            compiled = compile_oracle_card(rec)
            self.assertIsNotNone(compiled)

        registry = default_semantic_choice_registry()
        for op in P2_B4_51_OPS:
            self.assertIn(op, registry.operations)
            self.assertIsNotNone(registry.handler_for_operation(op))

        for intent_cls in P2_B4_51_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

        frag_path = Path("local/cap-fragments/p2_sb_171.json")
        if frag_path.exists():
            frag = json.loads(frag_path.read_text(encoding="utf-8"))
            self.assertNotIn("test_modules", frag)
            self.assertEqual(frag["batch_id"], "p2-sb-171")

    def test_from_the_ashes_destroy_search_and_shuffle_p2_sb_171(self) -> None:
        engine = self._create_engine()
        fta = self._put_card(
            engine,
            object_id="9001",
            name=FROM_THE_ASHES_NAME,
            owner="p1",
            controller="p1",
            zone="stack",
        )
        nb_p1 = self._make_nonbasic_land(
            engine, object_id="9010", name="Reliquary Tower", owner="p1", controller="p1"
        )
        nb_p2_a = self._make_nonbasic_land(
            engine, object_id="9011", name="Command Tower", owner="p2", controller="p2"
        )
        nb_p2_b = self._make_nonbasic_land(
            engine, object_id="9012", name="Evolving Wilds", owner="p2", controller="p2"
        )
        nb_ind = self._make_nonbasic_land(
            engine,
            object_id="9013",
            name="Darksteel Citadel",
            owner="p2",
            controller="p2",
            indestructible=True,
        )
        basic_bf = self._put_card(
            engine, object_id="9014", name="Mountain", owner="p1", controller="p1", zone="battlefield"
        )

        grouped = destroyable_nonbasic_lands_by_controller(engine)
        self.assertEqual(set(grouped["p1"]), {nb_p1.object_id})
        self.assertEqual(set(grouped["p2"]), {nb_p2_a.object_id, nb_p2_b.object_id})
        self.assertNotIn(nb_ind.object_id, grouped.get("p2", ()))

        ctx = SimpleNamespace(state=engine.state, card_db=self.db, actor="p1")
        handler = FromTheAshesChoiceHandler()
        prep = handler.prepare(
            {
                "op": FROM_THE_ASHES_OP,
                "p2_b4_51_version": 1,
                "player": "p1",
                "_source_object_id": fta.object_id,
                "_source_ref": fta.ref,
            },
            ctx,
        )
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)
        res = execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertEqual(res["status"], "destroyed")
        self.assertEqual(engine.state.cards[nb_p1.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[nb_p2_a.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[nb_p2_b.object_id].zone, "graveyard")
        self.assertEqual(engine.state.cards[nb_ind.object_id].zone, "battlefield")
        self.assertEqual(engine.state.cards[basic_bf.object_id].zone, "battlefield")

        self.assertEqual(
            engine.state.players["p1"].stats[FROM_THE_ASHES_DESTROY_STATS_KEY][0]["destroyed_count"], 1
        )
        self.assertEqual(
            engine.state.players["p2"].stats[FROM_THE_ASHES_DESTROY_STATS_KEY][0]["destroyed_count"], 2
        )

        prepend = prep.auto_continue.prepend_effects
        # APNAP order: p1 search (1), p2 search (2), final shuffle
        self.assertEqual(prepend[0]["op"], FROM_THE_ASHES_SEARCH_OP)
        self.assertEqual(prepend[0]["player"], "p1")
        self.assertEqual(prepend[0]["max_search"], 1)
        self.assertEqual(prepend[1]["op"], FROM_THE_ASHES_SEARCH_OP)
        self.assertEqual(prepend[1]["player"], "p2")
        self.assertEqual(prepend[1]["max_search"], 2)
        self.assertEqual(prepend[2]["op"], FROM_THE_ASHES_SHUFFLE_OP)

        # P1 searches and finds 1 basic Mountain; P2 declines to search.
        p1_basics = basic_land_refs_in_library(engine, "p1")
        self.assertTrue(len(p1_basics) >= 1)
        search_handler = FromTheAshesSearchChoiceHandler()

        p1_search_prep = search_handler.prepare(prepend[0], SimpleNamespace(state=engine.state, card_db=self.db, actor="p1"))
        self.assertIsInstance(p1_search_prep.request.choice, ObjectChoice)
        self.assertEqual(p1_search_prep.request.choice.visibility, "actor_private")
        p1_comp = search_handler.complete(
            p1_search_prep.continuation_effect,
            {"selected_refs": [p1_basics[0]]},
            SimpleNamespace(state=engine.state, card_db=self.db, actor="p1"),
        )
        p1_search_res = execute_creation_intent(engine, p1_comp.intents[0])
        self.assertTrue(p1_search_res["did_search"])
        self.assertEqual(len(p1_search_res["found_object_ids"]), 1)
        self.assertEqual(engine.state.cards[p1_search_res["found_object_ids"][0]].zone, "battlefield")

        p2_search_prep = search_handler.prepare(prepend[1], SimpleNamespace(state=engine.state, card_db=self.db, actor="p2"))
        p2_comp = search_handler.complete(
            p2_search_prep.continuation_effect,
            {"decline": True},
            SimpleNamespace(state=engine.state, card_db=self.db, actor="p2"),
        )
        p2_search_res = execute_creation_intent(engine, p2_comp.intents[0])
        self.assertFalse(p2_search_res["did_search"])
        self.assertEqual(p2_search_res["found_object_ids"], [])

        # Shuffle phase shuffles ONLY p1 (who searched), NOT p2 (who declined).
        shuffle_handler = FromTheAshesShuffleChoiceHandler()
        shuf_prep = shuffle_handler.prepare(prepend[2], ctx)
        shuf_res = execute_creation_intent(engine, shuf_prep.preparation_intents[0])
        self.assertEqual(shuf_res["shuffled_players"], ["p1"])
        self.assertEqual(len(engine.state.players["p1"].stats[FROM_THE_ASHES_SHUFFLE_STATS_KEY]), 1)
        self.assertNotIn(FROM_THE_ASHES_SHUFFLE_STATS_KEY, engine.state.players["p2"].stats)

    def test_from_the_ashes_fail_to_find_still_shuffles_p2_sb_171(self) -> None:
        engine = self._create_engine()
        search_handler = FromTheAshesSearchChoiceHandler()
        ctx = SimpleNamespace(state=engine.state, card_db=self.db, actor="p1")
        effect = {
            "op": FROM_THE_ASHES_SEARCH_OP,
            "p2_b4_51_version": 1,
            "player": "p1",
            "_source_object_id": "9002",
            "_source_ref": "ref_9002",
            "max_search": 1,
        }
        prep = search_handler.prepare(effect, ctx)
        comp = search_handler.complete(
            prep.continuation_effect,
            {"selected_refs": [], "did_search": True},
            ctx,
        )
        res = execute_creation_intent(engine, comp.intents[0])
        self.assertTrue(res["did_search"])
        self.assertEqual(res["found_object_ids"], [])
        self.assertEqual(len(engine.state.players["p1"].stats[FROM_THE_ASHES_SEARCH_STATS_KEY]), 1)

        shuf_intent = FromTheAshesShuffleIntent(
            controller="p1",
            source_ref="ref_9002",
            source_object_id="9002",
            affected_players=("p1",),
        )
        shuf_res = execute_p2_b4_51_intent(engine, shuf_intent)
        self.assertEqual(shuf_res["shuffled_players"], ["p1"])

    def test_magus_of_the_arena_two_step_choice_and_fight_p2_sb_171(self) -> None:
        engine = self._create_engine()
        magus = self._put_card(
            engine,
            object_id="9100",
            name=MAGUS_OF_THE_ARENA_NAME,
            owner="p1",
            controller="p1",
            zone="battlefield",
            tapped=True,  # Ruling 2007-02-01: tapped creatures are legal targets!
        )
        bears = self._put_card(
            engine,
            object_id="9101",
            name="Grizzly Bears",
            owner="p2",
            controller="p2",
            zone="battlefield",
            tapped=False,
        )
        self.assertIn(magus.ref, legal_creatures_controlled_by(engine, "p1"))
        self.assertIn(bears.ref, legal_creatures_controlled_by(engine, "p2"))

        handler = MagusOfTheArenaChoiceHandler()
        ctx_p1 = SimpleNamespace(state=engine.state, card_db=self.db, actor="p1")
        step1 = handler.prepare(
            {
                "op": MAGUS_OF_THE_ARENA_OP,
                "p2_b4_51_version": 1,
                "player": "p1",
                "_source_object_id": magus.object_id,
                "_source_ref": magus.ref,
            },
            ctx_p1,
        )
        self.assertIsNotNone(step1.request)
        self.assertEqual(step1.request.choice.field_name, "own_target_ref")
        comp1 = handler.complete(step1.continuation_effect, {"own_target_ref": magus.ref}, ctx_p1)
        self.assertEqual(len(comp1.prepend_effects), 1)

        # Reject illegal target for opponent choice
        step2 = handler.prepare(comp1.prepend_effects[0], ctx_p1)
        self.assertIsNotNone(step2.request)
        self.assertEqual(step2.request.choice.field_name, "opponent_target_ref")
        with self.assertRaises(SemanticChoiceError):
            handler.complete(step2.continuation_effect, {"opponent_target_ref": magus.ref}, ctx_p1)

        comp2 = handler.complete(step2.continuation_effect, {"opponent_target_ref": bears.ref}, ctx_p1)
        res = execute_creation_intent(engine, comp2.intents[0])
        self.assertEqual(res["status"], "fought")
        self.assertTrue(res["fought"])
        self.assertTrue(engine.state.cards[magus.object_id].tapped)
        self.assertTrue(engine.state.cards[bears.object_id].tapped)
        # Magus (5/5) deals 5 to Bears (2/2), Bears deals 2 to Magus.
        self.assertEqual(engine.state.cards[bears.object_id].marked_damage, 5)
        self.assertEqual(engine.state.cards[magus.object_id].marked_damage, 2)
        self.assertEqual(len(engine.state.players["p1"].stats[MAGUS_OF_THE_ARENA_STATS_KEY]), 1)

    def test_magus_of_the_arena_partial_tap_and_fizzle_p2_sb_171(self) -> None:
        engine = self._create_engine()
        magus = self._put_card(
            engine,
            object_id="9200",
            name=MAGUS_OF_THE_ARENA_NAME,
            owner="p1",
            controller="p1",
            zone="battlefield",
            tapped=False,
        )
        bears = self._put_card(
            engine,
            object_id="9201",
            name="Grizzly Bears",
            owner="p2",
            controller="p2",
            zone="graveyard",  # left the battlefield before resolution!
        )
        intent_partial = MagusOfTheArenaFightIntent(
            controller="p1",
            source_ref=magus.ref,
            source_object_id=magus.object_id,
            own_target_ref=magus.ref,
            own_target_object_id=magus.object_id,
            opponent_seat="p2",
            opponent_target_ref=bears.ref,
            opponent_target_object_id=bears.object_id,
        )
        res_partial = execute_p2_b4_51_intent(engine, intent_partial)
        self.assertEqual(res_partial["status"], "partial_tap_only")
        self.assertFalse(res_partial["fought"])
        self.assertTrue(engine.state.cards[magus.object_id].tapped)
        self.assertEqual(engine.state.cards[magus.object_id].marked_damage, 0)

        # Now both left the battlefield -> fizzle.
        engine.state.cards[magus.object_id].zone = "graveyard"
        res_fizzle = execute_p2_b4_51_intent(engine, intent_partial)
        self.assertEqual(res_fizzle["status"], "fizzled")
        self.assertFalse(res_fizzle["fought"])

    def test_stack_effect_binding_p2_sb_171(self) -> None:
        engine = self._create_engine()
        item = SimpleNamespace(
            controller="p1",
            source_object_id="9300",
            context={"max_search": 2},
        )
        bound = bind_p2_b4_51_effect(
            engine,
            item,
            {"op": FROM_THE_ASHES_SEARCH_OP, "p2_b4_51_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["player"], "p1")
        self.assertEqual(bound["_source_object_id"], "9300")
        self.assertEqual(bound["max_search"], 2)


if __name__ == "__main__":
    unittest.main()
