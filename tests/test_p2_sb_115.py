"""Tests for P2 Stage B batch ``p2-sb-115`` (``p2-b3-55``).

Cards covered:
1. Impulsive Maneuvers (``39a9323d-dddc-42ac-929d-3f4fa7c87567``)
2. Karplusan Minotaur (``b3122a15-c7ab-40f1-9632-f5fbc4484c59``)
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
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceError,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_damage_removal_02_runtime import (
    IMPULSIVE_MANEUVERS_NAME,
    IMPULSIVE_MANEUVERS_OP,
    IMPULSIVE_MANEUVERS_ORACLE_ID,
    KARPLUSAN_LOSE_OP,
    KARPLUSAN_MINOTAUR_NAME,
    KARPLUSAN_MINOTAUR_ORACLE_ID,
    KARPLUSAN_UPKEEP_OP,
    KARPLUSAN_WIN_OP,
    ImpulsiveManeuversAttackIntent,
    KarplusanMinotaurLoseDamageIntent,
    KarplusanMinotaurUpkeepIntent,
    KarplusanMinotaurWinDamageIntent,
    apply_impulsive_maneuvers_combat_damage,
    bind_p2_b3_55_effect,
)
from quorune.semantic_runtime.stack_effect_binding import (
    _bind_original_occurrence_result,
)

_REPO_ROOT = Path(__file__).resolve().parent.parent
_WIRE_SPEC_PATH = _REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_55.json"


def _make_engine(seed: int = 115) -> tuple[CardDatabase, CommanderEngine]:
    db = CardDatabase(resolve_pinned_card_db())
    deck = DeckDefinition(
        "P2 SB115 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ("Isamaru, Hound of Konda",),
    )
    decks = {"p1": deck, "p2": deck}
    engine = CommanderEngine.create(
        db,
        decks,
        first_player="p1",
        config=GameConfig(seed=seed),
    )
    return db, engine


def _place_card(
    engine: CommanderEngine,
    db: CardDatabase,
    name: str,
    *,
    owner: str,
    controller: str | None = None,
    zone: str = "battlefield",
    ref: str,
    oid: int,
) -> CardInstance:
    del oid
    rec = db.lookup(name)
    ctrl = controller or owner
    inst = CardInstance(
        object_id=ref,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=ctrl,
        zone=zone,
    )
    inst.annotations = {"type_line": rec.type_line}
    engine.state.cards[inst.object_id] = inst
    p_zones = engine.state.players[ctrl].zones
    if zone in p_zones and inst.object_id not in p_zones[zone]:
        p_zones[zone].append(inst.object_id)
    return inst


class TestP2Sb115(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_115(self) -> None:
        raw_text = _WIRE_SPEC_PATH.read_text(encoding="utf-8")
        self.assertNotIn("oracle_id", raw_text)
        self.assertNotIn("oracle_text_hash", raw_text)
        parsed = json.loads(raw_text)
        self.assertEqual(parsed["schema_version"], 1)

        handlers = load_p2_wire_spec_handlers()
        covered = {fn for h in handlers for fn in h.face_names}
        self.assertIn(IMPULSIVE_MANEUVERS_NAME, covered)
        self.assertIn(KARPLUSAN_MINOTAUR_NAME, covered)

        registry = default_semantic_choice_registry()
        for op in (
            IMPULSIVE_MANEUVERS_OP,
            KARPLUSAN_UPKEEP_OP,
            KARPLUSAN_WIN_OP,
            KARPLUSAN_LOSE_OP,
        ):
            self.assertIsNotNone(registry.handler_for_operation(op), f"Missing handler for {op}")

    def test_real_db_oracle_ids_p2_sb_115(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        im = db.by_oracle_id(IMPULSIVE_MANEUVERS_ORACLE_ID)
        km = db.by_oracle_id(KARPLUSAN_MINOTAUR_ORACLE_ID)
        self.assertIsNotNone(im)
        self.assertIsNotNone(km)
        self.assertEqual(im.name, IMPULSIVE_MANEUVERS_NAME)
        self.assertEqual(km.name, KARPLUSAN_MINOTAUR_NAME)

    def test_impulsive_maneuvers_win_doubles_once_p2_sb_115(self) -> None:
        db, engine = _make_engine(seed=11501)
        im = _place_card(engine, db, IMPULSIVE_MANEUVERS_NAME, owner="p1", ref="im-1", oid=9001)
        attacker = _place_card(engine, db, "Grizzly Bears", owner="p1", ref="bear-1", oid=9002)

        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(IMPULSIVE_MANEUVERS_OP)
        bound = bind_p2_b3_55_effect(
            engine,
            SimpleNamespace(
                controller="p1",
                source_ref=im.ref,
                event_details={"attacker_ref": attacker.ref},
            ),
            {"op": IMPULSIVE_MANEUVERS_OP, "p2_b3_55_version": 1, "player": "$controller"},
        )
        assert bound is not None
        prep = handler.prepare(bound, SimpleNamespace(actor="p1"))
        self.assertIsInstance(prep.request.choice, AutoContinue)
        comp = handler.complete(
            SimpleNamespace(effect=prep.continuation_effect),
            {"forced_won": True},
            None,
        )
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], ImpulsiveManeuversAttackIntent)
        _actor, res = execute_creation_intent(engine, comp.intents[0])
        self.assertTrue(res["won"])
        self.assertEqual(res["effect"], "double")

        # Noncombat damage must not consume the shield.
        self.assertEqual(
            apply_impulsive_maneuvers_combat_damage(engine, attacker.ref, 3, is_combat=False),
            3,
        )
        # First combat damage is doubled (2 -> 4).
        self.assertEqual(
            apply_impulsive_maneuvers_combat_damage(engine, attacker.ref, 2, is_combat=True),
            4,
        )
        # Shield is consumed; subsequent combat damage is unmodified.
        self.assertEqual(
            apply_impulsive_maneuvers_combat_damage(engine, attacker.ref, 2, is_combat=True),
            2,
        )

    def test_impulsive_maneuvers_lose_prevents_once_and_expires_p2_sb_115(self) -> None:
        db, engine = _make_engine(seed=11502)
        im = _place_card(engine, db, IMPULSIVE_MANEUVERS_NAME, owner="p1", ref="im-1", oid=9011)
        attacker = _place_card(engine, db, "Grizzly Bears", owner="p2", ref="bear-2", oid=9012)

        intent = ImpulsiveManeuversAttackIntent(
            actor="p1",
            source_ref=im.ref,
            attacking_creature_ref=attacker.ref,
            reason=IMPULSIVE_MANEUVERS_NAME,
            forced_won=False,
        )
        _actor, res = execute_creation_intent(engine, intent)
        self.assertFalse(res["won"])
        self.assertEqual(res["effect"], "prevent")

        # If turn advances before combat damage, shield expires.
        current_turn = engine.state.turn_sequence
        self.assertEqual(
            apply_impulsive_maneuvers_combat_damage(
                engine, attacker.ref, 5, is_combat=True, turn_sequence=current_turn + 1
            ),
            5,
        )
        # On the same turn, combat damage is prevented to 0 and consumed.
        self.assertEqual(
            apply_impulsive_maneuvers_combat_damage(
                engine, attacker.ref, 5, is_combat=True, turn_sequence=current_turn
            ),
            0,
        )
        self.assertEqual(
            apply_impulsive_maneuvers_combat_damage(
                engine, attacker.ref, 5, is_combat=True, turn_sequence=current_turn
            ),
            5,
        )

    def test_impulsive_maneuvers_stacks_and_triggers_minotaur_p2_sb_115(self) -> None:
        db, engine = _make_engine(seed=11503)
        im = _place_card(engine, db, IMPULSIVE_MANEUVERS_NAME, owner="p1", ref="im-1", oid=9021)
        km = _place_card(engine, db, KARPLUSAN_MINOTAUR_NAME, owner="p1", ref="km-1", oid=9022)
        attacker = _place_card(engine, db, "Grizzly Bears", owner="p1", ref="bear-3", oid=9023)

        _, r1 = execute_creation_intent(
            engine,
            ImpulsiveManeuversAttackIntent(
                actor="p1",
                source_ref=im.ref,
                attacking_creature_ref=attacker.ref,
                reason=IMPULSIVE_MANEUVERS_NAME,
                forced_won=True,
            ),
        )
        self.assertEqual(len(r1["minotaur_triggers"]), 1)
        self.assertEqual(r1["minotaur_triggers"][0]["source_ref"], km.ref)
        self.assertEqual(r1["minotaur_triggers"][0]["op"], KARPLUSAN_WIN_OP)

        _, r2 = execute_creation_intent(
            engine,
            ImpulsiveManeuversAttackIntent(
                actor="p1",
                source_ref=im.ref,
                attacking_creature_ref=attacker.ref,
                reason=IMPULSIVE_MANEUVERS_NAME,
                forced_won=True,
            ),
        )
        self.assertEqual(len(r2["minotaur_triggers"]), 1)
        # Two double shields stack to 4x.
        self.assertEqual(
            apply_impulsive_maneuvers_combat_damage(engine, attacker.ref, 3, is_combat=True),
            12,
        )

    def test_karplusan_upkeep_decline_sacrifices_p2_sb_115(self) -> None:
        db, engine = _make_engine(seed=11504)
        km = _place_card(engine, db, KARPLUSAN_MINOTAUR_NAME, owner="p1", ref="km-1", oid=9031)
        registry = default_semantic_choice_registry()
        handler = registry.handler_for_operation(KARPLUSAN_UPKEEP_OP)
        prep = handler.prepare(
            {"op": KARPLUSAN_UPKEEP_OP, "p2_b3_55_version": 1, "_actor": "p1", "_source_ref": km.ref},
            SimpleNamespace(actor="p1"),
        )
        self.assertIsInstance(prep.request.choice, ScalarChoice)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(
                SimpleNamespace(effect=prep.continuation_effect),
                {"pay_upkeep": "invalid"},
                None,
            )
        comp = handler.complete(
            SimpleNamespace(effect=prep.continuation_effect),
            {"pay_upkeep": "sacrifice"},
            None,
        )
        self.assertIsInstance(comp.intents[0], KarplusanMinotaurUpkeepIntent)
        _actor, res = execute_creation_intent(engine, comp.intents[0])
        self.assertTrue(res["sacrificed"])
        self.assertEqual(res["age_counters"], 1)
        self.assertEqual(res["flips"], ())
        self.assertEqual(engine.state.cards[km.object_id].zone, "graveyard")

    def test_karplusan_upkeep_pay_flips_per_age_counter_p2_sb_115(self) -> None:
        db, engine = _make_engine(seed=11505)
        km = _place_card(engine, db, KARPLUSAN_MINOTAUR_NAME, owner="p1", ref="km-1", oid=9041)

        # Turn 1: 1 age counter -> 1 flip (win).
        _actor, r1 = execute_creation_intent(
            engine,
            KarplusanMinotaurUpkeepIntent(
                actor="p1",
                source_ref=km.ref,
                pay_upkeep=True,
                reason=KARPLUSAN_MINOTAUR_NAME,
                forced_outcomes=(True,),
            ),
        )
        self.assertEqual(r1["age_counters"], 1)
        self.assertEqual(r1["flips"], (True,))
        self.assertEqual(len(r1["minotaur_triggers"]), 1)
        self.assertEqual(r1["minotaur_triggers"][0]["op"], KARPLUSAN_WIN_OP)

        # Turn 2: 2 age counters -> 2 flips (win, lose).
        _actor, r2 = execute_creation_intent(
            engine,
            KarplusanMinotaurUpkeepIntent(
                actor="p1",
                source_ref=km.ref,
                pay_upkeep=True,
                reason=KARPLUSAN_MINOTAUR_NAME,
                forced_outcomes=(True, False),
            ),
        )
        self.assertEqual(r2["age_counters"], 2)
        self.assertEqual(r2["flips"], (True, False))
        self.assertEqual(
            [t["op"] for t in r2["minotaur_triggers"]],
            [KARPLUSAN_WIN_OP, KARPLUSAN_LOSE_OP],
        )

    def test_karplusan_win_and_lose_damage_and_fizzle_p2_sb_115(self) -> None:
        db, engine = _make_engine(seed=11506)
        km = _place_card(engine, db, KARPLUSAN_MINOTAUR_NAME, owner="p1", ref="km-1", oid=9051)
        bear = _place_card(engine, db, "Grizzly Bears", owner="p2", ref="bear-9", oid=9052)

        p2_life_before = engine.state.players["p2"].life
        registry = default_semantic_choice_registry()

        # Win trigger -> controller chooses p2.
        win_h = registry.handler_for_operation(KARPLUSAN_WIN_OP)
        win_prep = win_h.prepare(
            {
                "op": KARPLUSAN_WIN_OP,
                "p2_b3_55_version": 1,
                "_actor": "p1",
                "_source_ref": km.ref,
            },
            SimpleNamespace(actor="p1", query=engine),
        )
        win_comp = win_h.complete(
            SimpleNamespace(effect=win_prep.continuation_effect),
            {"target_ref": "p2"},
            None,
        )
        self.assertIsInstance(win_comp.intents[0], KarplusanMinotaurWinDamageIntent)
        _actor, win_res = execute_creation_intent(engine, win_comp.intents[0])
        self.assertTrue(win_res["dealt"])
        self.assertEqual(engine.state.players["p2"].life, p2_life_before - 1)

        # Lose trigger -> opponent (p2) chooses creature; stack binder picks opponent.
        _item, lose_bound = _bind_original_occurrence_result(
            engine,
            SimpleNamespace(controller="p1", source_ref=km.ref, ref=km.ref),
            {"op": KARPLUSAN_LOSE_OP, "p2_b3_55_version": 1, "player": "$controller"},
        )
        self.assertEqual(lose_bound["_opponent_chooser"], "p2")
        lose_h = registry.handler_for_operation(KARPLUSAN_LOSE_OP)
        lose_prep = lose_h.prepare(lose_bound, SimpleNamespace(actor="p1", query=engine))
        lose_comp = lose_h.complete(
            SimpleNamespace(effect=lose_prep.continuation_effect),
            {"target_ref": bear.ref},
            None,
        )
        self.assertIsInstance(lose_comp.intents[0], KarplusanMinotaurLoseDamageIntent)
        self.assertEqual(lose_comp.intents[0].opponent_chooser, "p2")
        _actor, lose_res = execute_creation_intent(engine, lose_comp.intents[0])
        self.assertTrue(lose_res["dealt"])
        self.assertEqual(engine.state.cards[bear.object_id].marked_damage, 1)

        # Opponent chooser validation rejects controller as chooser.
        with self.assertRaises(SemanticNodeError):
            KarplusanMinotaurLoseDamageIntent(
                actor="p1",
                opponent_chooser="p1",
                source_ref=km.ref,
                target_ref="p2",
                reason=KARPLUSAN_MINOTAUR_NAME,
            )

        # Fizzle when target creature left the battlefield before resolution.
        bear.zone = "graveyard"
        _actor, fizzle_res = execute_creation_intent(
            engine,
            KarplusanMinotaurWinDamageIntent(
                actor="p1",
                source_ref=km.ref,
                target_ref=bear.ref,
                reason=KARPLUSAN_MINOTAUR_NAME,
            ),
        )
        self.assertFalse(fizzle_res["dealt"])
        self.assertTrue(fizzle_res.get("fizzled"))
