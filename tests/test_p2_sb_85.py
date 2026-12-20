"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b3-25`` (``p2-sb-85``).

Covers 2 single-card bundles:
1. Norn's Decree (``92c43ee1-0f7d-4993-8d3a-689cc87d7480``, ``{2}{W}``)
   - Whenever one or more creatures an opponent controls deal combat damage to
     you, that opponent gets a poison counter (batched per opponent).
   - Whenever a player attacks, if one or more players being attacked are
     poisoned, the attacking player draws a card (CR 603.4 intervening-if,
     deduplicated per attack declaration in multiplayer).
2. Noxious Assault (``95c0611a-b6f1-4cb8-8b47-73aa9c2a7d2c``, ``{3}{G}{G}``)
   - Creatures you control get +2/+2 until end of turn (locked at resolution).
   - Whenever a creature blocks this turn, its controller gets a poison counter
     (repeating delayed trigger expiring after the current turn).
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
from quorune.counter_state import CounterChange, commit_counter_changes, plan_counter_changes
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_combat_triggers_07_runtime import (
    NORNS_DECREE_ATTACK_DRAW_OP,
    NORNS_DECREE_COMBAT_DAMAGE_OP,
    NORNS_DECREE_NAME,
    NORNS_DECREE_ORACLE_ID,
    NOXIOUS_ASSAULT_BLOCK_POISON_OP,
    NOXIOUS_ASSAULT_DT_FIELD,
    NOXIOUS_ASSAULT_NAME,
    NOXIOUS_ASSAULT_OP,
    NOXIOUS_ASSAULT_ORACLE_ID,
    NornsDecreeAttackDrawIntent,
    NornsDecreeCombatDamagePoisonIntent,
    NoxiousAssaultBlockPoisonIntent,
    NoxiousAssaultIntent,
    P2_B3_25_INTENT_TYPES,
    P2_B3_25_OPS,
    bind_p2_b3_25_effect,
    collect_noxious_assault_block_triggers,
    execute_p2_b3_25_intent,
)

_ROOT = Path(__file__).resolve().parents[1]
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_25.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_85.json"


def _make_deck(name: str, commander_name: str, fill_name: str) -> DeckDefinition:
    return DeckDefinition(
        name,
        [DeckEntry(commander_name, 1, "commander"), DeckEntry(fill_name, 40)],
        [commander_name],
    )


def _make_3p_engine(card_db: CardDatabase) -> CommanderEngine:
    decks = {
        "A": _make_deck("A", "Isamaru, Hound of Konda", "Plains"),
        "B": _make_deck("B", "Isamaru, Hound of Konda", "Forest"),
        "C": _make_deck("C", "Isamaru, Hound of Konda", "Mountain"),
    }
    config = GameConfig(seed=85)
    return CommanderEngine.create(card_db, decks, first_player="A", config=config)


def _put_permanent(
    engine: CommanderEngine,
    owner: str,
    name: str,
) -> CardInstance:
    rec = engine.card_db.lookup(name)
    ref = engine._next_ref("C")
    oid = engine._stable_runtime_id("card", ref)
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=owner,
        zone="battlefield",
        known_to=list(engine.seats),
        revealed_to=[],
    )
    engine.state.cards[oid] = card
    engine.state.players[owner].zones["battlefield"].append(oid)
    return card


def _give_poison(engine: CommanderEngine, seat: str, amount: int) -> None:
    commit_counter_changes(
        engine,
        plan_counter_changes(engine, (CounterChange("player", seat, "poison", amount),)),
    )


def _make_stack_item(
    engine: CommanderEngine,
    *,
    controller: str,
    label: str,
    kind: str = "triggered_ability",
    source: CardInstance | None = None,
    context: dict | None = None,
) -> StackItem:
    ref = engine._next_ref("S")
    return StackItem(
        ref=ref,
        stack_id=engine._stable_runtime_id("stack", ref),
        kind=kind,
        controller=controller,
        label=label,
        visibility=list(engine.seats),
        source_object_id=source.object_id if source is not None else None,
        context=dict(context or {}),
    )


class P2Sb85WireAndFragmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_and_registry_registration_p2_sb_85(self) -> None:
        self.assertTrue(_SPEC_PATH.is_file())
        spec = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handler_ids = {h["handler_id"] for h in spec["handlers"]}
        self.assertEqual(
            handler_ids,
            {"p2-b3-25-norns-decree", "p2-b3-25-noxious-assault"},
        )

        # Ensure discovery succeeds cleanly without collisions.
        discovered = discover_p2_face_handlers()
        self.assertTrue(len(discovered) > 0)

        # Verify both cards compile cleanly with our wire spec.
        for name, oid in (
            (NORNS_DECREE_NAME, NORNS_DECREE_ORACLE_ID),
            (NOXIOUS_ASSAULT_NAME, NOXIOUS_ASSAULT_ORACLE_ID),
        ):
            rec = self.card_db.lookup(name)
            self.assertEqual(rec.oracle_id, oid)
            compiled = compile_oracle_card(rec)
            self.assertTrue(len(compiled.faces) >= 1)

        # Verify intent types are registered in creation_execution.
        for intent_cls in P2_B3_25_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)
        self.assertIn(NORNS_DECREE_COMBAT_DAMAGE_OP, P2_B3_25_OPS)
        self.assertIn(NORNS_DECREE_ATTACK_DRAW_OP, P2_B3_25_OPS)
        self.assertIn(NOXIOUS_ASSAULT_OP, P2_B3_25_OPS)
        self.assertIn(NOXIOUS_ASSAULT_BLOCK_POISON_OP, P2_B3_25_OPS)

        # Fragment sanity (if present locally).
        if _FRAGMENT_PATH.is_file():
            frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertNotIn("test_modules", frag)


class P2Sb85NornsDecreeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_norns_decree_combat_damage_gives_one_poison_per_opponent_p2_sb_85(self) -> None:
        engine = _make_3p_engine(self.card_db)
        decree = _put_permanent(engine, "A", NORNS_DECREE_NAME)
        attacker_1 = _put_permanent(engine, "B", "Isamaru, Hound of Konda")
        attacker_2 = _put_permanent(engine, "B", "Grizzly Bears")
        engine.state.combat.attackers[attacker_1.object_id] = "A"
        engine.state.combat.attackers[attacker_2.object_id] = "A"

        item = _make_stack_item(
            engine,
            controller="A",
            label="Norn's Decree — combat damage",
            source=decree,
            context={"player": "A", "target_kind": "player", "event_id": "evt-cd-1"},
        )
        intent = bind_p2_b3_25_effect(
            engine,
            item,
            {"op": NORNS_DECREE_COMBAT_DAMAGE_OP, "p2_b3_25_version": 1},
        )
        self.assertIsInstance(intent, NornsDecreeCombatDamagePoisonIntent)
        self.assertEqual(intent.opponents, ("B",))

        actor, result = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "A")
        self.assertEqual(result["poisoned"], ("B",))
        # Multiple creatures from B in the same combat damage event grant ONE poison counter.
        self.assertEqual(engine.state.players["B"].poison, 1)
        self.assertEqual(engine.state.players["A"].poison, 0)
        self.assertEqual(engine.state.players["C"].poison, 0)

    def test_norns_decree_attack_poisoned_player_draws_card_p2_sb_85(self) -> None:
        engine = _make_3p_engine(self.card_db)
        decree = _put_permanent(engine, "A", NORNS_DECREE_NAME)
        _give_poison(engine, "B", 1)
        hand_before = len(engine.state.players["A"].zones["hand"])

        item = _make_stack_item(
            engine,
            controller="A",
            label="Norn's Decree — attack poisoned",
            source=decree,
            context={"player": "A", "defender": "B"},
        )
        intent = bind_p2_b3_25_effect(
            engine,
            item,
            {"op": NORNS_DECREE_ATTACK_DRAW_OP, "p2_b3_25_version": 1},
        )
        self.assertIsInstance(intent, NornsDecreeAttackDrawIntent)
        actor, result = execute_p2_b3_25_intent(engine, intent)
        self.assertEqual(actor, "A")
        self.assertEqual(result["drew"], 1)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 1)

    def test_norns_decree_attack_unpoisoned_draws_nothing_p2_sb_85(self) -> None:
        engine = _make_3p_engine(self.card_db)
        decree = _put_permanent(engine, "A", NORNS_DECREE_NAME)
        hand_before = len(engine.state.players["B"].zones["hand"])

        item = _make_stack_item(
            engine,
            controller="A",
            label="Norn's Decree — attack unpoisoned",
            source=decree,
            context={"player": "B", "defender": "C"},
        )
        intent = bind_p2_b3_25_effect(
            engine,
            item,
            {"op": NORNS_DECREE_ATTACK_DRAW_OP, "p2_b3_25_version": 1},
        )
        _, result = execute_p2_b3_25_intent(engine, intent)
        self.assertEqual(result["drew"], 0)
        self.assertEqual(result["skipped"], "no_poisoned_defender")
        self.assertEqual(len(engine.state.players["B"].zones["hand"]), hand_before)

    def test_norns_decree_multiplayer_attack_deduplicates_single_draw_p2_sb_85(self) -> None:
        engine = _make_3p_engine(self.card_db)
        decree = _put_permanent(engine, "A", NORNS_DECREE_NAME)
        _give_poison(engine, "B", 1)
        _give_poison(engine, "C", 2)
        hand_before = len(engine.state.players["A"].zones["hand"])

        item_b = _make_stack_item(
            engine,
            controller="A",
            label="Norn's Decree — attack B",
            source=decree,
            context={"player": "A", "defender": "B"},
        )
        item_c = _make_stack_item(
            engine,
            controller="A",
            label="Norn's Decree — attack C",
            source=decree,
            context={"player": "A", "defender": "C"},
        )
        intent_b = bind_p2_b3_25_effect(engine, item_b, {"op": NORNS_DECREE_ATTACK_DRAW_OP, "p2_b3_25_version": 1})
        intent_c = bind_p2_b3_25_effect(engine, item_c, {"op": NORNS_DECREE_ATTACK_DRAW_OP, "p2_b3_25_version": 1})

        _, res_b = execute_p2_b3_25_intent(engine, intent_b)
        _, res_c = execute_p2_b3_25_intent(engine, intent_c)
        self.assertEqual(res_b["drew"], 1)
        self.assertEqual(res_c["drew"], 0)
        self.assertEqual(res_c["skipped"], "duplicate_declaration")
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 1)


class P2Sb85NoxiousAssaultTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_noxious_assault_anthem_locks_creatures_and_expires_p2_sb_85(self) -> None:
        engine = _make_3p_engine(self.card_db)
        bear_a = _put_permanent(engine, "A", "Grizzly Bears")
        bear_b = _put_permanent(engine, "B", "Grizzly Bears")

        item = _make_stack_item(engine, controller="A", label=NOXIOUS_ASSAULT_NAME)
        intent = bind_p2_b3_25_effect(
            engine,
            item,
            {"op": NOXIOUS_ASSAULT_OP, "p2_b3_25_version": 1},
        )
        self.assertIsInstance(intent, NoxiousAssaultIntent)
        actor, result = execute_creation_intent(engine, intent)
        self.assertEqual(actor, "A")
        self.assertEqual(result["buffed"], (bear_a.ref,))
        self.assertIsNotNone(result["delayed_trigger"])

        # Locked set: a creature entering after resolution does NOT get +2/+2.
        late_bear = _put_permanent(engine, "A", "Grizzly Bears")
        self.assertEqual(engine._public_object_query_result(bear_a, _maximum_layer=None).effective_power, 4)
        self.assertEqual(engine._public_object_query_result(bear_a, _maximum_layer=None).effective_toughness, 4)
        self.assertEqual(engine._public_object_query_result(bear_b, _maximum_layer=None).effective_power, 2)
        self.assertEqual(engine._public_object_query_result(late_bear, _maximum_layer=None).effective_power, 2)

        # Expires at end-of-turn cleanup.
        expire_end_of_turn_continuous_effects(engine.state)
        self.assertEqual(engine._public_object_query_result(bear_a, _maximum_layer=None).effective_power, 2)
        self.assertEqual(engine._public_object_query_result(bear_a, _maximum_layer=None).effective_toughness, 2)

    def test_noxious_assault_block_triggers_poison_per_blocker_p2_sb_85(self) -> None:
        engine = _make_3p_engine(self.card_db)
        item = _make_stack_item(engine, controller="A", label=NOXIOUS_ASSAULT_NAME)
        intent = bind_p2_b3_25_effect(engine, item, {"op": NOXIOUS_ASSAULT_OP, "p2_b3_25_version": 1})
        execute_p2_b3_25_intent(engine, intent)

        dt = [d for d in engine.state.delayed_triggers if NOXIOUS_ASSAULT_DT_FIELD in d.condition][0]
        self.assertTrue(dt.active)
        self.assertFalse(dt.once)

        blocker_b1 = _put_permanent(engine, "B", "Grizzly Bears")
        blocker_b2 = _put_permanent(engine, "B", "Isamaru, Hound of Konda")
        batch: list[StackItem] = []

        refs_1 = collect_noxious_assault_block_triggers(
            engine,
            "creature.blocks",
            {"controller": "B", "card": blocker_b1.ref},
            trigger_batch=batch,
        )
        refs_2 = collect_noxious_assault_block_triggers(
            engine,
            "creature.blocks",
            {"controller": "B", "card": blocker_b2.ref},
            trigger_batch=batch,
        )
        self.assertEqual(len(refs_1), 1)
        self.assertEqual(len(refs_2), 1)
        self.assertEqual(len(batch), 2)

        for trigger_item in batch:
            dyn_effect = trigger_item.context["dynamic_effects"][0]
            poison_intent = bind_p2_b3_25_effect(engine, trigger_item, dyn_effect)
            self.assertIsInstance(poison_intent, NoxiousAssaultBlockPoisonIntent)
            execute_p2_b3_25_intent(engine, poison_intent)

        # Two blocking creatures from B grant TWO poison counters.
        self.assertEqual(engine.state.players["B"].poison, 2)
        self.assertEqual(engine.state.players["A"].poison, 0)

    def test_noxious_assault_delayed_trigger_does_not_fire_next_turn_p2_sb_85(self) -> None:
        engine = _make_3p_engine(self.card_db)
        item = _make_stack_item(engine, controller="A", label=NOXIOUS_ASSAULT_NAME)
        intent = bind_p2_b3_25_effect(engine, item, {"op": NOXIOUS_ASSAULT_OP, "p2_b3_25_version": 1})
        execute_p2_b3_25_intent(engine, intent)

        # Advance turn sequence.
        engine.state.turn_sequence += 1
        blocker_b = _put_permanent(engine, "B", "Grizzly Bears")
        batch: list[StackItem] = []
        refs = collect_noxious_assault_block_triggers(
            engine,
            "creature.blocks",
            {"controller": "B", "card": blocker_b.ref},
            trigger_batch=batch,
        )
        self.assertEqual(refs, [])
        self.assertEqual(batch, [])
        self.assertEqual(engine.state.players["B"].poison, 0)


if __name__ == "__main__":
    unittest.main()
