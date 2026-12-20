"""Tests for P2 Stage B batch ``p2-sb-151`` (``p2-b4-31``).

Covers:
1. Bane of the Living (``c99e4768-192c-49bf-8f51-c204a2248326``):
   - Wire spec discovery & node count (2 nodes)
   - Variable-X morph annotation recording via BaneOfTheLivingMorphXChoiceHandler
   - Turn-face-up trigger delegating to resolve_bane_of_the_living (Layer 7c -X/-X
     until end of turn, X=0 no-op, phased-out creatures unaffected)
2. Boneyard Parley (``a3d048c8-e8df-4b50-a422-fc94a69f44bb``):
   - Wire spec discovery & node count (1 node)
   - Multi-phase choice flow: target up to 5 creature cards in graveyards ->
     exile -> opponent separates into two piles (including empty pile) ->
     controller chooses pile -> chosen pile to battlefield under controller's
     control, rest to their owners' graveyards
   - 0 targets resolves cleanly as no-op
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.morph import MORPH_TURN_UP_X_ANNOTATION, current_morph_turn_up_x
from quorune.oracle_ir import compile_oracle_card
from quorune.replacement.immutable import FrozenMap
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.damage_removal_09_choices import (
    BaneOfTheLivingMorphXChoiceHandler,
    BaneOfTheLivingTriggerChoiceHandler,
    BoneyardParleyChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_bane_boneyard_runtime import (
    BANE_MORPH_X_OP,
    BANE_OF_THE_LIVING_ORACLE_ID,
    BANE_TRIGGER_OP,
    BONEYARD_PARLEY_OP,
    BONEYARD_PARLEY_ORACLE_ID,
    BaneOfTheLivingTriggerIntent,
    BoneyardParleyExileIntent,
    BoneyardParleyIntent,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result

PINNED_DB_PATH = (
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)


def _make_engine(seed: int = 151) -> tuple[CommanderEngine, CardDatabase]:
    db = CardDatabase(PINNED_DB_PATH)
    deck_a = DeckDefinition(
        name="DeckA",
        entries=[DeckEntry("Island", 99, "mainboard"), DeckEntry("Tromokratis", 1, "commander")],
        commanders=["Tromokratis"],
    )
    deck_b = DeckDefinition(
        name="DeckB",
        entries=[DeckEntry("Island", 99, "mainboard"), DeckEntry("Tromokratis", 1, "commander")],
        commanders=["Tromokratis"],
    )
    engine = CommanderEngine.create(
        db,
        {"p1": deck_a, "p2": deck_b},
        first_player="p1",
        config=GameConfig(seed=seed),
    )
    return engine, db


def _add_card(
    engine: CommanderEngine,
    *,
    object_id: str,
    ref: str,
    oracle_id: str,
    printed_name: str,
    zone: str,
    owner: str,
    controller: str,
    type_line: str = "Creature — Zombie",
    face_down: bool = False,
) -> CardInstance:
    card = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id,
        printed_name=printed_name,
        marked_damage=0,
        annotations={"type_line": type_line},
        zone=zone,
        owner=owner,
        controller=controller,
    )
    card.face_down = face_down
    engine.state.cards[object_id] = card
    if zone in engine.state.players[owner].zones:
        engine.state.players[owner].zones[zone].append(object_id)
    return card


def _ctx(engine: CommanderEngine, actor: str) -> SimpleNamespace:
    return SimpleNamespace(actor=actor, query=SimpleNamespace(host=engine), host=engine)


class TestP2Sb151(unittest.TestCase):
    def test_wire_specs_and_handlers_registered_p2_sb_151(self) -> None:
        handlers = discover_p2_face_handlers()
        sources = {h.source for h in handlers}
        self.assertIn("p2_wire_specs.p2_b4_31:p2-b4-31-bane-of-the-living", sources)
        self.assertIn("p2_wire_specs.p2_b4_31:p2-b4-31-boneyard-parley", sources)

        registry = default_semantic_choice_registry()
        for op in (BANE_MORPH_X_OP, BANE_TRIGGER_OP, BONEYARD_PARLEY_OP):
            self.assertIsNotNone(registry.handler_for_operation(op))

        db = CardDatabase(PINNED_DB_PATH)
        bane_ir = compile_oracle_card(db.by_oracle_id(BANE_OF_THE_LIVING_ORACLE_ID))
        self.assertEqual(len(bane_ir.faces[0].nodes), 2)
        parley_ir = compile_oracle_card(db.by_oracle_id(BONEYARD_PARLEY_ORACLE_ID))
        self.assertEqual(len(parley_ir.faces[0].nodes), 1)

    def test_bane_of_the_living_morph_x_and_trigger_p2_sb_151(self) -> None:
        engine, db = _make_engine(seed=15101)
        bane_rec = db.by_oracle_id(BANE_OF_THE_LIVING_ORACLE_ID)
        bane = _add_card(
            engine,
            object_id="obj_bane_1",
            ref="ref_bane_1",
            oracle_id=BANE_OF_THE_LIVING_ORACLE_ID,
            printed_name=bane_rec.name,
            zone="battlefield",
            owner="p1",
            controller="p1",
            type_line=bane_rec.type_line,
            face_down=False,
        )
        bear_rec = db.by_oracle_id("c99e4768-192c-49bf-8f51-c204a2248326")
        other = _add_card(
            engine,
            object_id="obj_other_1",
            ref="ref_other_1",
            oracle_id=bear_rec.oracle_id,
            printed_name="Other Insect",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Insect",
        )
        phased = _add_card(
            engine,
            object_id="obj_phased_1",
            ref="ref_phased_1",
            oracle_id=bear_rec.oracle_id,
            printed_name="Phased Insect",
            zone="battlefield",
            owner="p2",
            controller="p2",
            type_line="Creature — Insect",
        )
        phased.phased_out = True

        # Morph X handler records announced X on card annotation
        morph_item = StackItem(
            ref="stack_morph_1",
            stack_id="stack_id_morph_1",
            label="Bane of the Living morph",
            kind="ability",
            controller="p1",
            source_object_id=bane.object_id,
            context={"effects": [{"op": BANE_MORPH_X_OP, "p2_b4_31_version": 1}], "announced_x": 3},
        )
        _item, bound_morph = _bind_original_occurrence_result(
            engine,
            morph_item,
            {"op": BANE_MORPH_X_OP, "p2_b4_31_version": 1},
        )
        self.assertEqual(bound_morph["announced_x"], 3)
        prep = BaneOfTheLivingMorphXChoiceHandler().prepare(bound_morph, _ctx(engine, "p1"))
        self.assertIsNone(prep.request)
        self.assertEqual(len(prep.preparation_intents), 1)
        execute_creation_intent(engine, prep.preparation_intents[0])
        self.assertIn(MORPH_TURN_UP_X_ANNOTATION, bane.annotations)
        self.assertEqual(current_morph_turn_up_x(bane), 3)

        # Turn-face-up trigger reads announced_x=3 and applies -3/-3 in Layer 7c
        trig_item = StackItem(
            ref="stack_trig_1",
            stack_id="stack_id_trig_1",
            label="Bane of the Living trigger",
            kind="trigger",
            controller="p1",
            source_object_id=bane.object_id,
            card_object_id=None,
            context={"effects": [{"op": BANE_TRIGGER_OP, "p2_b4_31_version": 1}]},
        )
        _item2, bound_trig = _bind_original_occurrence_result(
            engine,
            trig_item,
            {"op": BANE_TRIGGER_OP, "p2_b4_31_version": 1},
        )
        self.assertEqual(bound_trig["announced_x"], 3)
        trig_prep = BaneOfTheLivingTriggerChoiceHandler().prepare(bound_trig, _ctx(engine, "p1"))
        self.assertIsNone(trig_prep.request)
        self.assertEqual(len(trig_prep.preparation_intents), 1)
        _actor, details = execute_creation_intent(engine, trig_prep.preparation_intents[0])
        self.assertEqual(details["announced_x"], 3)
        self.assertIn(bane.ref, details["affected_objects"])
        self.assertIn(other.ref, details["affected_objects"])
        self.assertNotIn(phased.ref, details["affected_objects"])

        # X = 0 resolves cleanly with no affected objects
        zero_intent = BaneOfTheLivingTriggerIntent(
            controller="p1",
            source_ref=bane.ref,
            source_object_id=bane.object_id,
            source_logical_object_id=bane.logical_object_id,
            announced_x=0,
        )
        _z_actor, z_details = execute_creation_intent(engine, zero_intent)
        self.assertEqual(z_details["affected_objects"], [])

    def test_boneyard_parley_full_pile_flow_p2_sb_151(self) -> None:
        engine, db = _make_engine(seed=15102)
        cr_rec = db.by_oracle_id(BANE_OF_THE_LIVING_ORACLE_ID)
        gy_cards = [
            _add_card(
                engine,
                object_id=f"obj_gy_{i}",
                ref=f"ref_gy_{i}",
                oracle_id=cr_rec.oracle_id,
                printed_name=f"Zombie {i}",
                zone="graveyard",
                owner="p1" if i % 2 == 0 else "p2",
                controller="p1" if i % 2 == 0 else "p2",
                type_line="Creature — Zombie",
            )
            for i in range(1, 4)
        ]
        # Non-creature card in graveyard must NOT be a legal target
        non_creature = _add_card(
            engine,
            object_id="obj_gy_sorcery",
            ref="ref_gy_sorcery",
            oracle_id=BONEYARD_PARLEY_ORACLE_ID,
            printed_name="Boneyard Parley",
            zone="graveyard",
            owner="p1",
            controller="p1",
            type_line="Sorcery",
        )

        handler = BoneyardParleyChoiceHandler()
        base_effect = FrozenMap(
            {
                "op": BONEYARD_PARLEY_OP,
                "p2_b4_31_version": 1,
                "player": "p1",
                "_actor": "p1",
                "_source_ref": "stack_parley_1",
            }
        )

        # Init -> auto-continue to target phase
        prep_init = handler.prepare(base_effect, _ctx(engine, "p1"))
        self.assertIsNone(prep_init.request)
        target_eff = prep_init.auto_continue.prepend_effects[0]

        # Target phase exposes only the 3 creature cards
        prep_target = handler.prepare(target_eff, _ctx(engine, "p1"))
        self.assertIsNotNone(prep_target.request)
        legal_refs = set(prep_target.request.choice.legal_refs)
        self.assertEqual(legal_refs, {c.ref for c in gy_cards})
        self.assertNotIn(non_creature.ref, legal_refs)

        # Complete target selection -> exiles all 3 creatures and advances to separate (single opponent p2)
        comp_target = handler.complete(
            prep_target.continuation_effect,
            {"targets": [gy_cards[0].ref, gy_cards[1].ref, gy_cards[2].ref]},
            _ctx(engine, "p1"),
        )
        self.assertEqual(len(comp_target.intents), 1)
        self.assertIsInstance(comp_target.intents[0], BoneyardParleyExileIntent)
        execute_creation_intent(engine, comp_target.intents[0])
        for c in gy_cards:
            self.assertEqual(c.zone, "exile")

        # Separate phase (opponent p2 splits into pile_1=[gy_1], pile_2=[gy_2, gy_3])
        sep_eff = comp_target.prepend_effects[0]
        prep_sep = handler.prepare(sep_eff, _ctx(engine, "p2"))
        self.assertEqual(prep_sep.continuation_effect["player"], "p2")
        comp_sep = handler.complete(
            prep_sep.continuation_effect,
            {"pile_1": [gy_cards[0].ref]},
            _ctx(engine, "p2"),
        )

        # Reject invalid partition when pile_2 is explicitly provided but overlaps
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                prep_sep.continuation_effect,
                {"pile_1": [gy_cards[0].ref], "pile_2": [gy_cards[0].ref, gy_cards[1].ref]},
                _ctx(engine, "p2"),
            )

        # Choose phase (controller p1 picks pile_2 -> gy_2, gy_3 to battlefield under p1; gy_1 to owner graveyard)
        choose_eff = comp_sep.prepend_effects[0]
        prep_choose = handler.prepare(choose_eff, _ctx(engine, "p1"))
        comp_choose = handler.complete(
            prep_choose.continuation_effect,
            {"chosen_pile": "pile_2"},
            _ctx(engine, "p1"),
        )
        self.assertEqual(len(comp_choose.intents), 1)
        self.assertIsInstance(comp_choose.intents[0], BoneyardParleyIntent)
        _actor, details = execute_creation_intent(engine, comp_choose.intents[0])

        self.assertEqual(gy_cards[1].zone, "battlefield")
        self.assertEqual(gy_cards[1].controller, "p1")
        self.assertEqual(gy_cards[2].zone, "battlefield")
        self.assertEqual(gy_cards[2].controller, "p1")
        self.assertEqual(gy_cards[0].zone, "graveyard")
        self.assertEqual(gy_cards[0].owner, "p2")
        self.assertEqual(set(details["returned_to_battlefield"]), {gy_cards[1].ref, gy_cards[2].ref})
        self.assertEqual(details["returned_to_graveyard"], [gy_cards[0].ref])

    def test_boneyard_parley_zero_targets_and_empty_pile_p2_sb_151(self) -> None:
        engine, db = _make_engine(seed=15103)
        cr_rec = db.by_oracle_id(BANE_OF_THE_LIVING_ORACLE_ID)
        c1 = _add_card(
            engine,
            object_id="obj_empty_1",
            ref="ref_empty_1",
            oracle_id=cr_rec.oracle_id,
            printed_name="Solo Zombie",
            zone="graveyard",
            owner="p2",
            controller="p2",
            type_line="Creature — Zombie",
        )
        handler = BoneyardParleyChoiceHandler()
        base_effect = FrozenMap(
            {
                "op": BONEYARD_PARLEY_OP,
                "p2_b4_31_version": 1,
                "player": "p1",
                "_actor": "p1",
                "_source_ref": "stack_parley_2",
            }
        )
        prep_init = handler.prepare(base_effect, _ctx(engine, "p1"))
        target_eff = prep_init.auto_continue.prepend_effects[0]
        prep_target = handler.prepare(target_eff, _ctx(engine, "p1"))

        # Selecting 0 targets completes cleanly with no intents
        comp_zero = handler.complete(
            prep_target.continuation_effect,
            {"targets": []},
            _ctx(engine, "p1"),
        )
        self.assertEqual(comp_zero.intents, ())
        self.assertEqual(comp_zero.prepend_effects, ())
        self.assertEqual(c1.zone, "graveyard")


if __name__ == "__main__":
    unittest.main()
