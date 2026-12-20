"""Stage B real CommanderEngine tests for P2 Batch 4 ``p2-sb-148`` (``p2-b4-28``).

Covers 2 cards:
1. Ever After (``86be501c-6f05-4ce0-adb0-7adb135bfb93``)
   - ``Return up to two target creature cards from your graveyard to the
     battlefield. Each of those creatures is a black Zombie in addition to its
     other colors and types. Put Ever After on the bottom of its owner's
     library.``
2. Nascent Metamorph (``68f34b1c-e06b-4859-b7c0-62148341e38c``)
   - ``Whenever this creature attacks or blocks, target opponent reveals cards
     from the top of their library until they reveal a creature card. This
     creature becomes a copy of that card until end of turn. Then that player
     puts all cards revealed this way on the bottom of their library in a
     random order.``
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
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_choices.p2_combat_triggers_12_choices import (
    EverAfterChoiceHandler,
    NascentMetamorphChoiceHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_combat_triggers_13_runtime import (
    EVER_AFTER_CAPABILITY,
    EVER_AFTER_EVENT,
    EVER_AFTER_HANDLER_ID,
    EVER_AFTER_NAME,
    EVER_AFTER_OP,
    EVER_AFTER_ORACLE_ID,
    EVER_AFTER_STATS_KEY,
    EVER_AFTER_TEMPLATE_ID,
    NASCENT_METAMORPH_CAPABILITY,
    NASCENT_METAMORPH_EVENT,
    NASCENT_METAMORPH_HANDLER_ID,
    NASCENT_METAMORPH_NAME,
    NASCENT_METAMORPH_OP,
    NASCENT_METAMORPH_ORACLE_ID,
    NASCENT_METAMORPH_STATS_KEY,
    NASCENT_METAMORPH_TEMPLATE_ID,
    P2_B4_28_INTENT_TYPES,
    P2_B4_28_OPS,
    EverAfterIntent,
    NascentMetamorphIntent,
    bind_p2_b4_28_effect,
    clear_expired_nascent_metamorph_riders,
    ever_after_effective_colors,
    ever_after_effective_subtypes,
    ever_after_riders_for_permanent,
    execute_p2_b4_28_intent,
    legal_ever_after_targets,
    legal_opponents,
    nascent_metamorph_copy_rider,
)


def _make_deck(name: str, commander: str, fillers: list[tuple[str, int]]) -> DeckDefinition:
    entries = [DeckEntry(name=commander, quantity=1, board="commander")]
    for card_name, qty in fillers:
        entries.append(DeckEntry(name=card_name, quantity=qty, board="mainboard"))
    return DeckDefinition(name=name, entries=tuple(entries), commanders=(commander,))


class TestP2Sb148(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.ever_after_rec = cls.db.lookup(EVER_AFTER_NAME)
        cls.nascent_rec = cls.db.lookup(NASCENT_METAMORPH_NAME)
        cls.grizzly_rec = cls.db.lookup("Grizzly Bears")
        cls.mulldrifter_rec = cls.db.lookup("Mulldrifter")
        cls.island_rec = cls.db.lookup("Island")
        cls.swamp_rec = cls.db.lookup("Swamp")

    def _create_engine(self, *, seed: int = 148) -> CommanderEngine:
        d1 = _make_deck(
            "P1",
            "Talrand, Sky Summoner",
            [
                ("Island", 96),
                (EVER_AFTER_NAME, 1),
                (NASCENT_METAMORPH_NAME, 1),
                ("Grizzly Bears", 1),
            ],
        )
        d2 = _make_deck(
            "P2",
            "Talrand, Sky Summoner",
            [("Island", 98), ("Mulldrifter", 1)],
        )
        return CommanderEngine.create(
            self.db,
            {"p1": d1, "p2": d2},
            first_player="p1",
            config=GameConfig(seed=seed),
        )

    def _place_card(
        self,
        engine: CommanderEngine,
        *,
        owner: str,
        controller: str | None = None,
        zone: str,
        ref: str,
        object_id: str,
        oracle_id: str,
        printed_name: str,
        type_line: str,
        colors: tuple[str, ...] = (),
        power: str | None = None,
        toughness: str | None = None,
        mana_cost: str = "",
        oracle_text: str = "",
        to_top_of_library: bool = False,
    ) -> CardInstance:
        ctrl = controller or owner
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=oracle_id,
            printed_name=printed_name,
            marked_damage=0,
            annotations={
                "type_line": type_line,
                "colors": list(colors),
                "power": power,
                "toughness": toughness,
                "mana_cost": mana_cost,
                "oracle_text": oracle_text,
            },
            zone=zone,
            owner=owner,
            controller=ctrl,
        )
        engine.state.cards[object_id] = card
        target_player = ctrl if zone == "battlefield" else owner
        zlist = engine.state.players[target_player].zones.setdefault(zone, [])
        if to_top_of_library and zone == "library":
            zlist.insert(0, object_id)
        else:
            zlist.append(object_id)
        return card

    # ------------------------------------------------------------------
    # Spec, compiler, and registry wiring
    # ------------------------------------------------------------------

    def test_wire_spec_and_oracle_ir_p2_sb_148(self) -> None:
        spec_path = (
            Path(__file__).resolve().parent.parent
            / "quorune"
            / "compiler"
            / "p2_wire_specs"
            / "p2_b4_28.json"
        )
        raw = json.loads(spec_path.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        self.assertEqual(len(raw["handlers"]), 2)
        for handler in raw["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)

        loaded = load_p2_wire_spec_handlers()
        loaded_faces = {f for h in loaded for f in h.face_names}
        self.assertIn(EVER_AFTER_NAME, loaded_faces)
        self.assertIn(NASCENT_METAMORPH_NAME, loaded_faces)

        self.assertEqual(self.ever_after_rec.oracle_id, EVER_AFTER_ORACLE_ID)
        self.assertEqual(self.nascent_rec.oracle_id, NASCENT_METAMORPH_ORACLE_ID)

        ea_ir = compile_oracle_card(self.ever_after_rec)
        nm_ir = compile_oracle_card(self.nascent_rec)
        self.assertEqual(len(ea_ir.faces[0].nodes), 1)
        self.assertEqual(len(nm_ir.faces[0].nodes), 1)

        ea_node = ea_ir.faces[0].nodes[0]
        self.assertEqual(ea_node.kind, "spell_ability")
        self.assertEqual(ea_node.active_zone, "stack")
        self.assertEqual(ea_node.template_id, EVER_AFTER_TEMPLATE_ID)
        self.assertTrue(ea_node.lowerable)
        self.assertIn(
            EVER_AFTER_CAPABILITY,
            raw["handlers"][0]["nodes"][0]["capability_deps"],
        )

        nm_node = nm_ir.faces[0].nodes[0]
        self.assertEqual(nm_node.kind, "triggered_ability")
        self.assertEqual(nm_node.active_zone, "battlefield")
        self.assertEqual(nm_node.event, "creature.attacks")
        self.assertEqual(nm_node.template_id, NASCENT_METAMORPH_TEMPLATE_ID)
        self.assertTrue(nm_node.lowerable)
        self.assertIn(
            NASCENT_METAMORPH_CAPABILITY,
            raw["handlers"][1]["nodes"][0]["capability_deps"],
        )

    def test_registry_and_intent_registration_p2_sb_148(self) -> None:
        registry = default_semantic_choice_registry()
        ea_handler = registry.handler_for_operation(EVER_AFTER_OP)
        nm_handler = registry.handler_for_operation(NASCENT_METAMORPH_OP)
        self.assertIsInstance(ea_handler, EverAfterChoiceHandler)
        self.assertIsInstance(nm_handler, NascentMetamorphChoiceHandler)
        self.assertEqual(ea_handler.handler_id, EVER_AFTER_HANDLER_ID)
        self.assertEqual(nm_handler.handler_id, NASCENT_METAMORPH_HANDLER_ID)
        self.assertEqual(P2_B4_28_OPS, frozenset({EVER_AFTER_OP, NASCENT_METAMORPH_OP}))
        for intent_cls in P2_B4_28_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    # ------------------------------------------------------------------
    # Ever After
    # ------------------------------------------------------------------

    def test_ever_after_prepare_and_complete_p2_sb_148(self) -> None:
        engine = self._create_engine()
        handler = EverAfterChoiceHandler()
        effect = {
            "op": EVER_AFTER_OP,
            "p2_b4_28_version": 1,
            "_actor": "p1",
            "_source_ref": "ea-src",
        }
        ctx = SimpleNamespace(state=engine.state, actor="p1")

        # Empty graveyard -> auto-continue with 0 targets.
        prep_empty = handler.prepare(effect, ctx)
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)
        self.assertEqual(len(prep_empty.preparation_intents), 1)
        self.assertEqual(prep_empty.preparation_intents[0].target_refs, ())

        # Add 3 creature cards + 1 noncreature card to graveyard.
        c1 = self._place_card(
            engine,
            owner="p1",
            zone="graveyard",
            ref="gy-bear-1",
            object_id="obj-gy-bear-1",
            oracle_id=self.grizzly_rec.oracle_id,
            printed_name="Grizzly Bears",
            type_line="Creature — Bear",
            colors=("G",),
            power="2",
            toughness="2",
        )
        c2 = self._place_card(
            engine,
            owner="p1",
            zone="graveyard",
            ref="gy-mull-2",
            object_id="obj-gy-mull-2",
            oracle_id=self.mulldrifter_rec.oracle_id,
            printed_name="Mulldrifter",
            type_line="Creature — Elemental",
            colors=("U",),
            power="2",
            toughness="2",
        )
        c3 = self._place_card(
            engine,
            owner="p1",
            zone="graveyard",
            ref="gy-bear-3",
            object_id="obj-gy-bear-3",
            oracle_id=self.grizzly_rec.oracle_id,
            printed_name="Grizzly Bears",
            type_line="Creature — Bear",
            colors=("G",),
            power="2",
            toughness="2",
        )
        self._place_card(
            engine,
            owner="p1",
            zone="graveyard",
            ref="gy-island",
            object_id="obj-gy-island",
            oracle_id=self.island_rec.oracle_id,
            printed_name="Island",
            type_line="Basic Land — Island",
        )

        legal = legal_ever_after_targets(engine, "p1")
        self.assertEqual({c.ref for c in legal}, {c1.ref, c2.ref, c3.ref})

        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 2)
        self.assertTrue(prep.request.choice.distinct)

        # Complete deduplicates and caps at 2.
        comp = handler.complete(
            prep.continuation_effect,
            {"target_refs": [c1.ref, c1.ref, c2.ref, c3.ref, "gy-island"]},
            ctx,
        )
        self.assertEqual(len(comp.intents), 1)
        self.assertEqual(comp.intents[0].target_refs, (c1.ref, c2.ref))

        with self.assertRaises(SemanticChoiceError):
            handler.prepare({"op": EVER_AFTER_OP, "p2_b4_28_version": 99}, ctx)
        with self.assertRaises(SemanticChoiceError):
            handler.complete({"op": EVER_AFTER_OP, "p2_b4_28_version": 99}, {}, ctx)

    def test_ever_after_execute_black_zombies_and_bottom_p2_sb_148(self) -> None:
        engine = self._create_engine()
        ea_card = self._place_card(
            engine,
            owner="p1",
            zone="stack",
            ref="ea-spell",
            object_id="obj-ea-spell",
            oracle_id=EVER_AFTER_ORACLE_ID,
            printed_name=EVER_AFTER_NAME,
            type_line="Sorcery",
        )
        bear = self._place_card(
            engine,
            owner="p1",
            zone="graveyard",
            ref="gy-bear",
            object_id="obj-gy-bear",
            oracle_id=self.grizzly_rec.oracle_id,
            printed_name="Grizzly Bears",
            type_line="Creature — Bear",
            colors=("G",),
            power="2",
            toughness="2",
        )
        mull = self._place_card(
            engine,
            owner="p1",
            zone="graveyard",
            ref="gy-mull",
            object_id="obj-gy-mull",
            oracle_id=self.mulldrifter_rec.oracle_id,
            printed_name="Mulldrifter",
            type_line="Creature — Elemental",
            colors=("U",),
            power="2",
            toughness="2",
        )
        already_exiled = self._place_card(
            engine,
            owner="p1",
            zone="exile",
            ref="ex-bear",
            object_id="obj-ex-bear",
            oracle_id=self.grizzly_rec.oracle_id,
            printed_name="Grizzly Bears",
            type_line="Creature — Bear",
            colors=("G",),
        )

        # Intent targets bear + already_exiled (skipped) -> only bear returned.
        intent = EverAfterIntent(
            actor="p1",
            source_ref=ea_card.ref,
            target_refs=(bear.ref, mull.ref),
            turn_sequence=1,
        )
        actor, details = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(set(details["returned_refs"]), {bear.ref, mull.ref})
        self.assertTrue(details["put_on_bottom"])

        # Both creatures are now on the battlefield under p1.
        self.assertEqual(bear.zone, "battlefield")
        self.assertEqual(mull.zone, "battlefield")
        self.assertEqual(already_exiled.zone, "exile")

        # Each is a black Zombie in addition to its other colors and types.
        self.assertIn("B", ever_after_effective_colors(engine, bear.ref))
        self.assertIn("G", ever_after_effective_colors(engine, bear.ref))
        self.assertIn("zombie", ever_after_effective_subtypes(engine, bear.ref))
        self.assertIn("bear", ever_after_effective_subtypes(engine, bear.ref))

        self.assertIn("B", ever_after_effective_colors(engine, mull.ref))
        self.assertIn("U", ever_after_effective_colors(engine, mull.ref))
        self.assertIn("zombie", ever_after_effective_subtypes(engine, mull.ref))
        self.assertIn("elemental", ever_after_effective_subtypes(engine, mull.ref))

        # Ever After is on the bottom (index -1) of its owner's library.
        p1_lib = engine.state.players["p1"].zones["library"]
        self.assertEqual(ea_card.zone, "library")
        self.assertEqual(p1_lib[-1], ea_card.object_id)

        # CR 400.7: leaving the battlefield invalidates the rider.
        self.assertEqual(len(ever_after_riders_for_permanent(engine, bear.ref)), 1)
        bear.zone = "graveyard"
        self.assertEqual(ever_after_riders_for_permanent(engine, bear.ref), ())
        self.assertTrue(
            any(e.code == EVER_AFTER_EVENT for e in engine.state.events)
        )
        self.assertIn(EVER_AFTER_STATS_KEY, engine.state.players["p1"].stats)

    def test_ever_after_bind_effect_p2_sb_148(self) -> None:
        item = SimpleNamespace(
            controller="p1",
            source_object_id="ea-src",
            ref="stack-ea",
            context={"target_refs": ["gy-1", "gy-2"]},
        )
        bound = bind_p2_b4_28_effect(
            None,
            item,
            {"op": EVER_AFTER_OP, "p2_b4_28_version": 1},
        )
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "ea-src")
        self.assertEqual(bound["target_refs"], ("gy-1", "gy-2"))
        with self.assertRaises(SemanticNodeError):
            bind_p2_b4_28_effect(
                None,
                item,
                {"op": EVER_AFTER_OP, "p2_b4_28_version": 2},
            )

    # ------------------------------------------------------------------
    # Nascent Metamorph
    # ------------------------------------------------------------------

    def test_nascent_metamorph_prepare_and_complete_p2_sb_148(self) -> None:
        engine = self._create_engine()
        handler = NascentMetamorphChoiceHandler()
        effect = {
            "op": NASCENT_METAMORPH_OP,
            "p2_b4_28_version": 1,
            "_actor": "p1",
            "_source_ref": "nm-src",
        }
        ctx = SimpleNamespace(state=engine.state, actor="p1")

        self.assertEqual(legal_opponents(engine, "p1"), ("p2",))
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        self.assertEqual(prep.request.choice.legal_values, ("p2",))

        comp = handler.complete(
            prep.continuation_effect,
            {"target_opponent": "p2"},
            ctx,
        )
        self.assertEqual(len(comp.intents), 1)
        self.assertEqual(comp.intents[0].target_opponent, "p2")

        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                prep.continuation_effect,
                {"target_opponent": "p1"},
                ctx,
            )

        # Pre-selected opponent auto-continues.
        prep_auto = handler.prepare({**effect, "target_opponent": "p2"}, ctx)
        self.assertIsNone(prep_auto.request)
        self.assertIsNotNone(prep_auto.auto_continue)
        self.assertEqual(prep_auto.preparation_intents[0].target_opponent, "p2")

        # No legal opponents auto-continues.
        engine.state.players["p2"].in_game = False
        prep_none = handler.prepare(effect, ctx)
        self.assertIsNone(prep_none.request)
        self.assertEqual(prep_none.preparation_intents[0].target_opponent, "")

    def test_nascent_metamorph_execute_reveal_copy_and_expire_p2_sb_148(self) -> None:
        engine = self._create_engine(seed=42)
        nm_card = self._place_card(
            engine,
            owner="p1",
            zone="battlefield",
            ref="nm-perm",
            object_id="obj-nm-perm",
            oracle_id=NASCENT_METAMORPH_ORACLE_ID,
            printed_name=NASCENT_METAMORPH_NAME,
            type_line="Creature — Shapeshifter",
            colors=("U",),
            power="1",
            toughness="1",
            mana_cost="{1}{U}",
        )

        # Stack top of p2's library: Island, Swamp, Mulldrifter (in that order from top).
        mull = self._place_card(
            engine,
            owner="p2",
            zone="library",
            ref="p2-top-mull",
            object_id="obj-p2-top-mull",
            oracle_id=self.mulldrifter_rec.oracle_id,
            printed_name="Mulldrifter",
            type_line="Creature — Elemental",
            colors=("U",),
            power="2",
            toughness="2",
            mana_cost="{4}{U}",
            oracle_text="Flying",
            to_top_of_library=True,
        )
        swamp = self._place_card(
            engine,
            owner="p2",
            zone="library",
            ref="p2-top-swamp",
            object_id="obj-p2-top-swamp",
            oracle_id=self.swamp_rec.oracle_id,
            printed_name="Swamp",
            type_line="Basic Land — Swamp",
            to_top_of_library=True,
        )
        island = self._place_card(
            engine,
            owner="p2",
            zone="library",
            ref="p2-top-island",
            object_id="obj-p2-top-island",
            oracle_id=self.island_rec.oracle_id,
            printed_name="Island",
            type_line="Basic Land — Island",
            to_top_of_library=True,
        )
        lib_len_before = len(engine.state.players["p2"].zones["library"])

        intent = NascentMetamorphIntent(
            actor="p1",
            source_ref=nm_card.ref,
            target_opponent="p2",
            turn_sequence=3,
        )
        actor, details = execute_p2_b4_28_intent(engine, intent)
        self.assertEqual(actor, "p1")
        self.assertEqual(
            details["revealed_refs"],
            (island.ref, swamp.ref, mull.ref),
        )
        self.assertEqual(details["copied_ref"], mull.ref)
        self.assertEqual(details["copied_name"], "Mulldrifter")

        # All revealed cards are now on the bottom of p2's library.
        p2_lib = engine.state.players["p2"].zones["library"]
        self.assertEqual(len(p2_lib), lib_len_before)
        self.assertEqual(
            set(p2_lib[-3:]),
            {island.object_id, swamp.object_id, mull.object_id},
        )

        # Copy rider matches on turn 3 and exact CR 400.7 object_id.
        rider = nascent_metamorph_copy_rider(engine, nm_card.ref, turn_sequence=3)
        self.assertIsNotNone(rider)
        self.assertEqual(rider["copied_name"], "Mulldrifter")
        self.assertEqual(rider["copied_oracle_id"], self.mulldrifter_rec.oracle_id)
        self.assertEqual(rider["copied_power"], "2")
        self.assertEqual(rider["copied_toughness"], "2")
        self.assertTrue(rider["until_end_of_turn"])

        # Does not apply on a different turn sequence.
        self.assertIsNone(
            nascent_metamorph_copy_rider(engine, nm_card.ref, turn_sequence=4)
        )

        # Cleanup removes expired riders.
        removed = clear_expired_nascent_metamorph_riders(
            engine.state,
            current_turn_sequence=4,
        )
        self.assertEqual(removed, 1)
        self.assertEqual(engine.state.players["p1"].stats[NASCENT_METAMORPH_STATS_KEY], [])
        self.assertTrue(
            any(e.code == NASCENT_METAMORPH_EVENT for e in engine.state.events)
        )

    def test_nascent_metamorph_no_creature_in_library_p2_sb_148(self) -> None:
        engine = self._create_engine()
        nm_card = self._place_card(
            engine,
            owner="p1",
            zone="battlefield",
            ref="nm-nocreat",
            object_id="obj-nm-nocreat",
            oracle_id=NASCENT_METAMORPH_ORACLE_ID,
            printed_name=NASCENT_METAMORPH_NAME,
            type_line="Creature — Shapeshifter",
            colors=("U",),
            power="1",
            toughness="1",
        )
        # Replace p2's library with only 2 lands.
        engine.state.players["p2"].zones["library"].clear()
        l1 = self._place_card(
            engine,
            owner="p2",
            zone="library",
            ref="p2-only-1",
            object_id="obj-p2-only-1",
            oracle_id=self.island_rec.oracle_id,
            printed_name="Island",
            type_line="Basic Land — Island",
        )
        l2 = self._place_card(
            engine,
            owner="p2",
            zone="library",
            ref="p2-only-2",
            object_id="obj-p2-only-2",
            oracle_id=self.swamp_rec.oracle_id,
            printed_name="Swamp",
            type_line="Basic Land — Swamp",
        )

        intent = NascentMetamorphIntent(
            actor="p1",
            source_ref=nm_card.ref,
            target_opponent="p2",
            turn_sequence=2,
        )
        _actor, details = execute_p2_b4_28_intent(engine, intent)
        self.assertEqual(details["copied_ref"], "")
        self.assertEqual(details["revealed_count"], 2)
        self.assertIsNone(
            nascent_metamorph_copy_rider(engine, nm_card.ref, turn_sequence=2)
        )
        self.assertEqual(
            set(engine.state.players["p2"].zones["library"]),
            {l1.object_id, l2.object_id},
        )

    def test_nascent_metamorph_bind_effect_p2_sb_148(self) -> None:
        item = SimpleNamespace(
            controller="p1",
            source_object_id="nm-src",
            ref="stack-nm",
            context={"target_opponent": "p2"},
        )
        bound = bind_p2_b4_28_effect(
            None,
            item,
            {"op": NASCENT_METAMORPH_OP, "p2_b4_28_version": 1},
        )
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["_source_ref"], "nm-src")
        self.assertEqual(bound["target_opponent"], "p2")
        with self.assertRaises(SemanticNodeError):
            bind_p2_b4_28_effect(
                None,
                item,
                {"op": NASCENT_METAMORPH_OP, "p2_b4_28_version": 0},
            )


if __name__ == "__main__":
    unittest.main()
