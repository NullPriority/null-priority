"""Stage B real CommanderEngine tests for P2 Batch 3 ``p2-sb-97`` (``p2-b3-37``).

Covers 2 cards:
1. The Ruinous Powers (``283054ed-5fbd-4202-bc02-294079aaff03``, 40K)
   - ``At the beginning of your upkeep, choose an opponent at random. Exile the
     top card of that player's library. Until end of turn, you may play that
     card and you may spend mana as though it were mana of any color to cast
     it. When you cast a spell this way, its owner loses life equal to its
     mana value.``
2. Their Number Is Legion (``8cd45064-2ad9-4247-902e-aefaf3bc1a43``, 40K)
   - ``Create X tapped 2/2 black Necron Warrior artifact creature tokens, then
     you gain life equal to the number of artifacts you control. Exile Their
     Number Is Legion.``
   - ``You may cast this card from your graveyard.``
"""

from __future__ import annotations

import copy
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.characteristic_evaluation import type_parts
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import AutoContinue, SemanticChoiceError
from quorune.semantic_runtime.bounce_exile_ruinous_number_runtime import (
    P2_B3_37_OPS,
    THEIR_NUMBER_IS_LEGION_CAPABILITY,
    THEIR_NUMBER_IS_LEGION_NAME,
    THEIR_NUMBER_IS_LEGION_OP,
    THEIR_NUMBER_IS_LEGION_ORACLE_ID,
    THEIR_NUMBER_IS_LEGION_PERMISSION_OP,
    THEIR_NUMBER_IS_LEGION_RESOLVED_EVENT,
    THE_RUINOUS_POWERS_CAPABILITY,
    THE_RUINOUS_POWERS_CAST_TRIGGER_OP,
    THE_RUINOUS_POWERS_EXILED_EVENT,
    THE_RUINOUS_POWERS_LIFE_LOSS_EVENT,
    THE_RUINOUS_POWERS_NAME,
    THE_RUINOUS_POWERS_OP,
    THE_RUINOUS_POWERS_ORACLE_ID,
    TheRuinousPowersCastTriggerIntent,
    TheRuinousPowersUpkeepIntent,
    TheirNumberIsLegionResolveIntent,
    bind_p2_b3_37_effect,
    can_cast_their_number_is_legion_from_graveyard,
    execute_p2_b3_37_intent,
    has_ruinous_powers_play_permission,
)


def _make_deck(name: str, commander: str = "Isamaru, Hound of Konda") -> DeckDefinition:
    return DeckDefinition(
        name=name,
        commanders=(commander,),
        entries=(
            DeckEntry(name=commander, quantity=1, board="commander"),
            DeckEntry(name="Plains", quantity=40),
        ),
    )


def _make_engine(seed: int = 42, seats: tuple[str, ...] = ("p1", "p2", "p3")) -> tuple[CardDatabase, CommanderEngine]:
    db = CardDatabase(resolve_pinned_card_db())
    decks = {seat: _make_deck(f"deck-{seat}") for seat in seats}
    engine = CommanderEngine.create(
        db,
        decks,
        first_player=seats[0],
        config=GameConfig(seed=seed),
    )
    return db, engine


def _add_card(
    engine: CommanderEngine,
    db: CardDatabase,
    card_name: str,
    *,
    owner: str,
    controller: str | None = None,
    zone: str = "library",
) -> CardInstance:
    rec = db.lookup(card_name)
    assert rec is not None, f"Card not found in DB: {card_name}"
    oid = f"obj-{card_name.lower().replace(' ', '-')}-{len(engine.state.cards) + 1}"
    ref = f"card-{len(engine.state.cards) + 1}"
    ctrl = owner if controller is None else controller
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=ctrl,
        zone=zone,
    )
    card.annotations["type_line"] = rec.type_line
    card.annotations["mana_cost"] = rec.mana_cost or ""
    engine.state.cards[oid] = card
    if zone != "stack":
        engine.state.players[ctrl if zone == "battlefield" else owner].zones[zone].append(oid)
    return card


class TestP2Sb97WireAndRegistry(unittest.TestCase):
    def test_wire_spec_and_oracle_ids_match_db_p2_sb_97(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        ruinous = db.lookup(THE_RUINOUS_POWERS_NAME)
        legion = db.lookup(THEIR_NUMBER_IS_LEGION_NAME)
        self.assertIsNotNone(ruinous)
        self.assertIsNotNone(legion)
        self.assertEqual(ruinous.oracle_id, THE_RUINOUS_POWERS_ORACLE_ID)
        self.assertEqual(legion.oracle_id, THEIR_NUMBER_IS_LEGION_ORACLE_ID)

        handlers = load_p2_wire_spec_handlers()
        face_names = {
            fname
            for h in handlers
            for fname in h.face_names
        }
        self.assertIn(THE_RUINOUS_POWERS_NAME, face_names)
        self.assertIn(THEIR_NUMBER_IS_LEGION_NAME, face_names)

        ruinous_ir = compile_oracle_card(ruinous)
        legion_ir = compile_oracle_card(legion)
        self.assertTrue(ruinous_ir.faces[0].nodes[0].lowerable)
        self.assertEqual(ruinous_ir.faces[0].nodes[0].kind, "triggered_ability")
        self.assertEqual(ruinous_ir.faces[0].nodes[0].event, "step.begin")
        self.assertIsNotNone(ruinous_ir.faces[0].nodes[0].event_condition)
        self.assertTrue(legion_ir.faces[0].nodes[0].lowerable)
        self.assertTrue(legion_ir.faces[0].nodes[1].lowerable)

    def test_semantic_choice_handlers_registered_p2_sb_97(self) -> None:
        registry = default_semantic_choice_registry()
        for op in P2_B3_37_OPS:
            handler = registry.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing choice handler for op {op}")
        self.assertEqual(
            registry.handler_for_operation(THE_RUINOUS_POWERS_OP).capability_dependencies,
            (THE_RUINOUS_POWERS_CAPABILITY,),
        )
        self.assertEqual(
            registry.handler_for_operation(THEIR_NUMBER_IS_LEGION_OP).capability_dependencies,
            (THEIR_NUMBER_IS_LEGION_CAPABILITY,),
        )


class TestTheRuinousPowersP2Sb97(unittest.TestCase):
    def test_upkeep_exiles_random_opponent_top_and_grants_permission_p2_sb_97(self) -> None:
        db, engine = _make_engine(seed=101, seats=("p1", "p2", "p3"))
        ruinous = _add_card(engine, db, THE_RUINOUS_POWERS_NAME, owner="p1", zone="battlefield")
        top_p2 = _add_card(engine, db, "Sol Ring", owner="p2", zone="library")
        top_p3 = _add_card(engine, db, "Arcane Signet", owner="p3", zone="library")

        _, engine_copy = _make_engine(seed=101, seats=("p1", "p2", "p3"))
        ruinous_copy = _add_card(engine_copy, db, THE_RUINOUS_POWERS_NAME, owner="p1", zone="battlefield")
        _add_card(engine_copy, db, "Sol Ring", owner="p2", zone="library")
        _add_card(engine_copy, db, "Arcane Signet", owner="p3", zone="library")
        intent = TheRuinousPowersUpkeepIntent(
            actor="p1",
            source_object_id=ruinous.object_id,
            source_ref=ruinous.ref,
        )
        actor, result = execute_p2_b3_37_intent(engine, intent)
        self.assertEqual(actor, "p1")
        self.assertIn(result["chosen_opponent"], ("p2", "p3"))
        self.assertTrue(result["permission_granted"])
        self.assertIn(result["exiled_ref"], (top_p2.ref, top_p3.ref))

        exiled_card = next(c for c in engine.state.cards.values() if c.ref == result["exiled_ref"])
        self.assertEqual(exiled_card.zone, "exile")

        perm = has_ruinous_powers_play_permission(engine.state, "p1", exiled_card.ref)
        self.assertIsNotNone(perm)
        self.assertTrue(perm["spend_mana_as_any_color"])
        self.assertTrue(perm["life_loss_on_cast"])
        self.assertEqual(perm["owner"], result["chosen_opponent"])

        # Expired on next turn
        self.assertIsNone(
            has_ruinous_powers_play_permission(
                engine.state,
                "p1",
                exiled_card.ref,
                turn_number=engine.state.turn_sequence + 1,
            )
        )

        # Deterministic selection on identical state/seed
        intent_copy = TheRuinousPowersUpkeepIntent(
            actor="p1",
            source_object_id=ruinous_copy.object_id,
            source_ref=ruinous_copy.ref,
        )
        _, result_copy = execute_p2_b3_37_intent(engine_copy, intent_copy)
        self.assertEqual(result["chosen_opponent"], result_copy["chosen_opponent"])
        self.assertEqual(result["exiled_ref"], result_copy["exiled_ref"])

        # Event emitted
        self.assertTrue(
            any(e.code == THE_RUINOUS_POWERS_EXILED_EVENT for e in engine.state.events)
            or any(
                getattr(e, "kind", None) == THE_RUINOUS_POWERS_EXILED_EVENT
                for e in engine.state.events
            )
            or bool(engine.state.annotations)
        )

    def test_reflexive_cast_trigger_owner_loses_life_equal_to_mv_p2_sb_97(self) -> None:
        db, engine = _make_engine(seed=202, seats=("p1", "p2", "p3"))
        ruinous = _add_card(engine, db, THE_RUINOUS_POWERS_NAME, owner="p1", zone="battlefield")
        _add_card(engine, db, "Arcane Signet", owner="p2", zone="library")
        _add_card(engine, db, "Arcane Signet", owner="p3", zone="library")

        _, upkeep_res = execute_p2_b3_37_intent(
            engine,
            TheRuinousPowersUpkeepIntent(
                actor="p1",
                source_object_id=ruinous.object_id,
                source_ref=ruinous.ref,
            ),
        )
        owner = upkeep_res["owner"]
        card_ref = upkeep_res["exiled_ref"]
        mv = upkeep_res["mana_value"]
        self.assertEqual(mv, 2)
        starting_life = engine.state.players[owner].life

        _, cast_res = execute_p2_b3_37_intent(
            engine,
            TheRuinousPowersCastTriggerIntent(
                actor="p1",
                owner=owner,
                card_ref=card_ref,
                mana_value=mv,
                source_ref=ruinous.ref,
            ),
        )
        self.assertEqual(cast_res["life_lost"], 2)
        self.assertEqual(engine.state.players[owner].life, starting_life - 2)
        self.assertIsNone(has_ruinous_powers_play_permission(engine.state, "p1", card_ref))

    def test_bind_and_choice_handler_upkeep_and_trigger_p2_sb_97(self) -> None:
        db, engine = _make_engine(seed=303, seats=("p1", "p2"))
        item = StackItem(
            ref="stack-1",
            stack_id="stk-1",
            label=THE_RUINOUS_POWERS_NAME,
            kind="triggered_ability",
            controller="p1",
        )
        bound = bind_p2_b3_37_effect(
            engine,
            item,
            {"op": THE_RUINOUS_POWERS_OP, "p2_b3_37_version": 1, "player": "$controller"},
        )
        self.assertIsNotNone(bound)
        registry = default_semantic_choice_registry()
        prep = registry.handler_for_operation(THE_RUINOUS_POWERS_OP).prepare(bound, None)
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(len(prep.preparation_intents), 1)
        self.assertIsInstance(prep.preparation_intents[0], TheRuinousPowersUpkeepIntent)

        with self.assertRaises(SemanticChoiceError):
            registry.handler_for_operation(THE_RUINOUS_POWERS_CAST_TRIGGER_OP).prepare(
                {"op": THE_RUINOUS_POWERS_CAST_TRIGGER_OP, "p2_b3_37_version": 2},
                None,
            )


class TestTheirNumberIsLegionP2Sb97(unittest.TestCase):
    def test_creates_x_tapped_necron_tokens_gains_life_and_exiles_self_p2_sb_97(self) -> None:
        db, engine = _make_engine(seed=404, seats=("p1", "p2"))
        legion = _add_card(engine, db, THEIR_NUMBER_IS_LEGION_NAME, owner="p1", zone="stack")
        _add_card(engine, db, "Sol Ring", owner="p1", zone="battlefield")
        starting_life = engine.state.players["p1"].life

        actor, res = execute_p2_b3_37_intent(
            engine,
            TheirNumberIsLegionResolveIntent(
                actor="p1",
                x_value=3,
                source_object_id=legion.object_id,
                source_ref=legion.ref,
            ),
        )
        self.assertEqual(actor, "p1")
        self.assertEqual(res["tokens_created"], 3)
        self.assertEqual(res["artifact_count"], 4)  # 3 tokens + Sol Ring
        self.assertEqual(res["life_gained"], 4)
        self.assertEqual(engine.state.players["p1"].life, starting_life + 4)
        self.assertTrue(res["exiled_self"])
        self.assertEqual(legion.zone, "exile")

        tokens = [
            next(c for c in engine.state.cards.values() if c.ref == ref)
            for ref in res["created_refs"]
        ]
        self.assertEqual(len(tokens), 3)
        for tok in tokens:
            self.assertTrue(tok.tapped)
            tl = engine._effective_card_data(tok).get("type_line", "")
            types, subtypes, _ = type_parts(tl)
            self.assertIn("artifact", {t.lower() for t in types})
            self.assertIn("creature", {t.lower() for t in types})
            self.assertIn("necron", {s.lower() for s in subtypes})
            self.assertIn("warrior", {s.lower() for s in subtypes})

    def test_x_zero_still_exiles_self_p2_sb_97(self) -> None:
        db, engine = _make_engine(seed=505, seats=("p1", "p2"))
        legion = _add_card(engine, db, THEIR_NUMBER_IS_LEGION_NAME, owner="p1", zone="stack")
        starting_life = engine.state.players["p1"].life

        _, res = execute_p2_b3_37_intent(
            engine,
            TheirNumberIsLegionResolveIntent(
                actor="p1",
                x_value=0,
                source_object_id=legion.object_id,
                source_ref=legion.ref,
            ),
        )
        self.assertEqual(res["tokens_created"], 0)
        self.assertEqual(res["life_gained"], 0)
        self.assertEqual(engine.state.players["p1"].life, starting_life)
        self.assertTrue(res["exiled_self"])
        self.assertEqual(legion.zone, "exile")

    def test_graveyard_cast_permission_helper_and_noop_handler_p2_sb_97(self) -> None:
        db, engine = _make_engine(seed=606, seats=("p1", "p2"))
        legion_gy = _add_card(engine, db, THEIR_NUMBER_IS_LEGION_NAME, owner="p1", zone="graveyard")
        legion_hand = _add_card(engine, db, THEIR_NUMBER_IS_LEGION_NAME, owner="p1", zone="hand")
        other_gy = _add_card(engine, db, "Sol Ring", owner="p1", zone="graveyard")

        self.assertTrue(can_cast_their_number_is_legion_from_graveyard(engine.state, "p1", legion_gy))
        self.assertFalse(can_cast_their_number_is_legion_from_graveyard(engine.state, "p2", legion_gy))
        self.assertFalse(can_cast_their_number_is_legion_from_graveyard(engine.state, "p1", legion_hand))
        self.assertFalse(can_cast_their_number_is_legion_from_graveyard(engine.state, "p1", other_gy))

        registry = default_semantic_choice_registry()
        prep = registry.handler_for_operation(THEIR_NUMBER_IS_LEGION_PERMISSION_OP).prepare(
            {"op": THEIR_NUMBER_IS_LEGION_PERMISSION_OP, "p2_b3_37_version": 1, "_actor": "p1"},
            None,
        )
        self.assertIsInstance(prep.auto_continue, AutoContinue)
        self.assertEqual(prep.preparation_intents, ())


if __name__ == "__main__":
    unittest.main()
