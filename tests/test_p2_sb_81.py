"""Stage B tests for P2 Bundle ``p2-b3-21`` (``p2-sb-81``).

Cards:
- Emergent Woodwurm (``a74e41b4-6284-453c-a586-d575735dca65``)
- Excise the Imperfect (``d3264482-2a5a-45e8-987f-593b8aceac12``)
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice
from quorune.semantic_choices.tokens_counters_03_choices import WoodwurmAttackChoiceHandler
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES, execute_creation_intent
from quorune.semantic_runtime.tokens_counters_10_runtime import (
    EMERGENT_WOODWURM_NAME,
    EMERGENT_WOODWURM_ORACLE_ID,
    EXCISE_CAPABILITY,
    EXCISE_OP,
    EXCISE_THE_IMPERFECT_NAME,
    EXCISE_THE_IMPERFECT_ORACLE_ID,
    ExciseTheImperfectIntent,
    P2_B3_21_INTENT_TYPES,
    WOODWURM_ATTACK_CHOICE_HANDLER_ID,
    WOODWURM_ATTACK_OP,
    WOODWURM_BACKUP_OP,
    WoodwurmAttackCommitIntent,
    WoodwurmBackupIntent,
    bind_p2_b3_21_effect,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from stack_item_support import make_engine_stack_item as _build_engine_stack_item
from session_fixture_support import create_deck_spec_engine

PINNED_DB = Path(
    os.environ.get(
        "MTG_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)


def _db() -> CardDatabase:
    return CardDatabase(PINNED_DB)


def _make_engine(db: CardDatabase) -> CommanderEngine:
    return create_deck_spec_engine(
        db,
        [
            ("A", "DeckA", EMERGENT_WOODWURM_NAME, (("Forest", 40),)),
            ("B", "DeckB", "Isamaru, Hound of Konda", (("Plains", 40),)),
        ],
        seed=81,
        first_player="A",
    )


def _put_card_on_battlefield(
    engine: CommanderEngine,
    db: CardDatabase,
    seat: str,
    card_name: str,
    ref: str,
) -> CardInstance:
    record = db.lookup(card_name)
    oid = engine._stable_runtime_id("card", ref)
    inst = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone="battlefield",
        known_to=list(engine.seats),
        revealed_to=[],
    )
    engine.state.cards[inst.object_id] = inst
    player = engine.state.players[seat]
    if inst.object_id not in player.zones["battlefield"]:
        player.zones["battlefield"].append(inst.object_id)
    return inst


def _put_card_in_library_top(
    engine: CommanderEngine,
    db: CardDatabase,
    seat: str,
    card_name: str,
    ref: str,
) -> CardInstance:
    record = db.lookup(card_name)
    oid = engine._stable_runtime_id("card", ref)
    inst = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone="library",
        known_to=[],
        revealed_to=[],
    )
    engine.state.cards[inst.object_id] = inst
    engine.state.players[seat].zones["library"].append(inst.object_id)
    return inst


def _make_stack_item(
    engine: CommanderEngine,
    controller: str,
    ref: str,
    label: str,
    *,
    kind: str = "triggered_ability",
    targets: tuple[str, ...] = (),
    source_object_id: str | None = None,
) -> StackItem:
    return _build_engine_stack_item(
        engine, controller=controller, ref=ref, label=label, kind=kind,
        targets=list(targets), source_object_id=source_object_id,
    )


class TestP2Sb81(unittest.TestCase):
    """End-to-end Stage B tests for Emergent Woodwurm and Excise the Imperfect."""

    # ------------------------------------------------------------------
    # Wire spec & compiler tests
    # ------------------------------------------------------------------

    def test_wire_spec_loads_and_matches_real_db_p2_sb_81(self) -> None:
        db = _db()
        woodwurm = db.lookup(EMERGENT_WOODWURM_NAME)
        excise = db.lookup(EXCISE_THE_IMPERFECT_NAME)
        self.assertEqual(woodwurm.oracle_id, EMERGENT_WOODWURM_ORACLE_ID)
        self.assertEqual(excise.oracle_id, EXCISE_THE_IMPERFECT_ORACLE_ID)

        handlers = load_p2_wire_spec_handlers()
        all_faces = set().union(*(h.face_names for h in handlers))
        self.assertIn(EMERGENT_WOODWURM_NAME, all_faces)
        self.assertIn(EXCISE_THE_IMPERFECT_NAME, all_faces)

        for intent_cls in P2_B3_21_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)

    def test_compile_emergent_woodwurm_nodes_p2_sb_81(self) -> None:
        db = _db()
        ir = compile_oracle_card(
            db.lookup(EMERGENT_WOODWURM_NAME),
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact", ir.material_residuals)
        face, = ir.faces
        backup, attack, granted = face.nodes
        self.assertEqual(backup.kind, "triggered_ability")
        self.assertEqual(backup.event, "permanent.enter")
        self.assertEqual(backup.template_id, "printed-backup-ability-bundle-v1")
        self.assertIn("trigger.keyword.backup", backup.capability_dependencies)
        counters, grant = backup.effects
        self.assertEqual(("place_counters", "+1/+1", 3), (counters["op"], counters["counter"], counters["amount"]))
        self.assertEqual(grant["op"], "apply_source_characteristics_until_end_of_turn")
        self.assertTrue(grant["exclude_source"])
        self.assertEqual(attack.kind, "triggered_ability")
        self.assertEqual(granted.kind, "granted_triggered_ability")
        for node in (attack, granted):
            self.assertTrue(node.lowerable)
            self.assertEqual(node.event, "creature.attacks")
            self.assertEqual(node.effects[0]["op"], "attack_look_top_power_permanent")
            self.assertIn("library.select.variable_controller", node.capability_dependencies)

    def test_compile_excise_the_imperfect_node_p2_sb_81(self) -> None:
        db = _db()
        ir = compile_oracle_card(db.lookup(EXCISE_THE_IMPERFECT_NAME))
        self.assertEqual(len(ir.faces), 1)
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 1)

        node = face.nodes[0]
        self.assertEqual(node.kind, "spell_ability")
        self.assertEqual(node.event, "resolve")
        self.assertEqual(node.template_id, "p2-b3-21-excise-the-imperfect-v1")
        self.assertEqual(node.effects[0]["op"], EXCISE_OP)
        self.assertIn(EXCISE_CAPABILITY, node.capability_dependencies)
        self.assertIsNotNone(node.target_schema)
        self.assertIn(node.target_schema.get("exclude_types"), (("land",), ["land"]))

    def test_choice_registry_contains_woodwurm_handler_p2_sb_81(self) -> None:
        registry = default_semantic_choice_registry()
        desc = registry.describe(WOODWURM_ATTACK_OP)
        self.assertIsNotNone(desc)
        self.assertEqual(desc["handler_id"], WOODWURM_ATTACK_CHOICE_HANDLER_ID)
        self.assertEqual(desc["operation"], WOODWURM_ATTACK_OP)

    # ------------------------------------------------------------------
    # Emergent Woodwurm runtime tests
    # ------------------------------------------------------------------

    def test_woodwurm_backup_self_places_counters_without_grant_p2_sb_81(self) -> None:
        db = _db()
        engine = _make_engine(db)
        p1 = "A"

        wurm = _put_card_on_battlefield(engine, db, p1, EMERGENT_WOODWURM_NAME, "wurm-1")
        item = _make_stack_item(
            engine,
            p1,
            "stack-backup-self",
            "Emergent Woodwurm Backup 3",
            targets=(wurm.ref,),
            source_object_id=wurm.object_id,
        )
        intent = bind_p2_b3_21_effect(engine, item, {"op": WOODWURM_BACKUP_OP, "amount": 3})
        self.assertIsInstance(intent, WoodwurmBackupIntent)
        result = execute_creation_intent(engine, intent)
        self.assertEqual(result["counters_placed"], 3)
        self.assertFalse(result["granted"])
        self.assertEqual(wurm.counters.get("+1/+1"), 3)

    def test_woodwurm_backup_other_creature_places_counters_and_grants_p2_sb_81(self) -> None:
        db = _db()
        engine = _make_engine(db)
        p1 = "A"

        wurm = _put_card_on_battlefield(engine, db, p1, EMERGENT_WOODWURM_NAME, "wurm-1")
        bear = _put_card_on_battlefield(engine, db, p1, "Grizzly Bears", "bear-1")
        fake_attack_key = "emergent-woodwurm:front:n2"

        item = _make_stack_item(
            engine,
            p1,
            "stack-backup-other",
            "Emergent Woodwurm Backup 3",
            targets=(bear.ref,),
            source_object_id=wurm.object_id,
        )
        intent = bind_p2_b3_21_effect(engine, item, {"op": WOODWURM_BACKUP_OP, "amount": 3})
        self.assertIsInstance(intent, WoodwurmBackupIntent)
        intent = WoodwurmBackupIntent(
            actor=intent.actor,
            stack_ref=intent.stack_ref,
            target_ref=intent.target_ref,
            amount=intent.amount,
            source_object_id=intent.source_object_id,
            source_logical_object_id=intent.source_logical_object_id,
            source_ref=intent.source_ref,
            granted_semantic_key=fake_attack_key,
            reason=intent.reason,
        )
        result = execute_creation_intent(engine, intent)
        self.assertEqual(result["counters_placed"], 3)
        self.assertTrue(result["granted"])
        self.assertEqual(bear.counters.get("+1/+1"), 3)
        self.assertEqual(wurm.counters.get("+1/+1", 0), 0)

    def test_woodwurm_attack_choice_and_commit_puts_permanent_and_bottoms_rest_p2_sb_81(self) -> None:
        db = _db()
        engine = _make_engine(db)
        seats = list(engine.seats)
        p1 = "A"

        wurm = _put_card_on_battlefield(engine, db, p1, EMERGENT_WOODWURM_NAME, "wurm-atk")
        c_wurm = _put_card_in_library_top(engine, db, p1, EMERGENT_WOODWURM_NAME, "lib-wurm")
        c_forest = _put_card_in_library_top(engine, db, p1, "Forest", "lib-forest")
        c_bolt = _put_card_in_library_top(engine, db, p1, "Lightning Bolt", "lib-bolt")
        c_bear = _put_card_in_library_top(engine, db, p1, "Grizzly Bears", "lib-bear")

        item = _make_stack_item(
            engine,
            p1,
            "stack-atk-1",
            "Emergent Woodwurm attack trigger",
            source_object_id=wurm.object_id,
        )
        bound_item, effect = _bind_original_occurrence_result(engine, item, {"op": WOODWURM_ATTACK_OP})
        self.assertIs(bound_item, item)
        self.assertEqual(effect["max_mana_value"], 4)
        self.assertEqual(set(effect["looked_refs"]), {c_bear.ref, c_bolt.ref, c_forest.ref, c_wurm.ref})
        self.assertEqual(set(effect["eligible_refs"]), {c_bear.ref, c_forest.ref})

        handler = WoodwurmAttackChoiceHandler()
        ctx = SimpleNamespace(
            actor=p1,
            stack_controller=p1,
            query=SimpleNamespace(active_seats=tuple(seats)),
        )
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertIsInstance(prep.request.choice, ObjectChoice)
        self.assertEqual(prep.request.choice.visibility, "actor_private")
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.choice.maximum, 1)

        continuation = SimpleNamespace(effect=prep.continuation_effect)
        completion = handler.complete(continuation, {"chosen_refs": [c_bear.ref]}, ctx)
        self.assertEqual(len(completion.intents), 1)
        commit = completion.intents[0]
        self.assertIsInstance(commit, WoodwurmAttackCommitIntent)

        res = execute_creation_intent(engine, commit)
        self.assertEqual(res["put_onto_battlefield"], c_bear.ref)
        self.assertEqual(res["bottomed_count"], 3)
        self.assertEqual(c_bear.zone, "battlefield")
        self.assertEqual(c_bear.controller, p1)

        bottom_three = set(engine.state.players[p1].zones["library"][:3])
        self.assertEqual(bottom_three, {c_bolt.object_id, c_forest.object_id, c_wurm.object_id})

    def test_woodwurm_attack_decline_bottoms_all_looked_cards_p2_sb_81(self) -> None:
        db = _db()
        engine = _make_engine(db)
        seats = list(engine.seats)
        p1 = "A"

        wurm = _put_card_on_battlefield(engine, db, p1, EMERGENT_WOODWURM_NAME, "wurm-atk-2")
        c_bear = _put_card_in_library_top(engine, db, p1, "Grizzly Bears", "lib-bear-2")
        c_forest = _put_card_in_library_top(engine, db, p1, "Forest", "lib-forest-2")

        item = _make_stack_item(
            engine,
            p1,
            "stack-atk-2",
            "Emergent Woodwurm attack trigger",
            source_object_id=wurm.object_id,
        )
        effect = bind_p2_b3_21_effect(engine, item, {"op": WOODWURM_ATTACK_OP})
        handler = WoodwurmAttackChoiceHandler()
        ctx = SimpleNamespace(
            actor=p1,
            stack_controller=p1,
            query=SimpleNamespace(active_seats=tuple(seats)),
        )
        prep = handler.prepare(effect, ctx)
        completion = handler.complete(SimpleNamespace(effect=prep.continuation_effect), {"chosen_refs": []}, ctx)
        res = execute_creation_intent(engine, completion.intents[0])
        self.assertIsNone(res["put_onto_battlefield"])
        self.assertEqual(c_bear.zone, "library")
        self.assertEqual(c_forest.zone, "library")
        self.assertEqual(res["bottomed_count"], 4)

    # ------------------------------------------------------------------
    # Excise the Imperfect runtime tests
    # ------------------------------------------------------------------

    def test_excise_the_imperfect_exiles_and_opponent_incubates_mv_p2_sb_81(self) -> None:
        db = _db()
        engine = _make_engine(db)
        p1, p2 = "A", "B"

        target = _put_card_on_battlefield(engine, db, p2, "Hill Giant", "p2-giant")
        item = _make_stack_item(
            engine,
            p1,
            "stack-excise-1",
            EXCISE_THE_IMPERFECT_NAME,
            kind="spell",
            targets=(target.ref,),
        )
        bound_item, intent = _bind_original_occurrence_result(engine, item, {"op": EXCISE_OP})
        self.assertIs(bound_item, item)
        self.assertIsInstance(intent, ExciseTheImperfectIntent)

        res = execute_creation_intent(engine, intent)
        self.assertEqual(res["exiled"], target.ref)
        self.assertEqual(res["incubate_controller"], p2)
        self.assertEqual(res["incubated"], 4)
        self.assertEqual(target.zone, "exile")
        self.assertEqual(len(res["tokens"]), 1)

        token_ref = res["tokens"][0]
        token = next(c for c in engine.state.cards.values() if c.ref == token_ref)
        self.assertEqual(token.controller, p2)
        self.assertEqual(token.zone, "battlefield")
        self.assertEqual(token.counters.get("+1/+1"), 4)

    def test_excise_the_imperfect_skips_land_target_p2_sb_81(self) -> None:
        db = _db()
        engine = _make_engine(db)
        p1, p2 = "A", "B"

        land = _put_card_on_battlefield(engine, db, p2, "Plains", "p2-plains")
        item = _make_stack_item(
            engine,
            p1,
            "stack-excise-land",
            EXCISE_THE_IMPERFECT_NAME,
            kind="spell",
            targets=(land.ref,),
        )
        intent = bind_p2_b3_21_effect(engine, item, {"op": EXCISE_OP})
        res = execute_creation_intent(engine, intent)
        self.assertIsNone(res["exiled"])
        self.assertEqual(res["skipped"], "target_not_nonland_permanent")
        self.assertEqual(land.zone, "battlefield")


if __name__ == "__main__":
    unittest.main()
