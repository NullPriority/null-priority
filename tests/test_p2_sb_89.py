"""Stage B real CommanderEngine tests for P2 Bundle ``p2-b3-29`` (``p2-sb-89``).

Covers 2 cards:
1. Unbreathing Horde (``e6cd9203-e4d3-4d9f-b59f-4e454fc5a477``, ``{2}{B}``)
   - Enters with a +1/+1 counter for each other Zombie you control and each
     Zombie card in your graveyard.
   - If this creature would be dealt damage, prevent that damage and remove a
     +1/+1 counter from it (prevents even at 0 counters; removes at most 1
     counter per damage event; unpreventable damage still removes 1 counter).
2. Unlicensed Disintegration (``eaa2ff39-c3cf-428b-a2f1-a6a99a2c806b``, ``{1}{B}{R}``)
   - Destroy target creature. If you control an artifact, Unlicensed
     Disintegration deals 3 damage to that creature's controller.
   - Captures controller before destruction (CR 608.2h): indestructible targets
     still trigger the 3 damage when caster controls an artifact.
"""

from __future__ import annotations

import json
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices.p2_static_control_01_choices import P2_B3_29_CHOICE_HANDLERS
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.p2_static_control_03_runtime import (
    P2_B3_29_INTENT_TYPES,
    P2_B3_29_OPS,
    UNBREATHING_HORDE_ETB_OP,
    UNBREATHING_HORDE_NAME,
    UNBREATHING_HORDE_ORACLE_ID,
    UNBREATHING_HORDE_PREVENT_OP,
    UNLICENSED_DISINTEGRATION_NAME,
    UNLICENSED_DISINTEGRATION_ORACLE_ID,
    UNLICENSED_DISINTEGRATION_OP,
    UnbreathingHordeEntryCountersIntent,
    UnbreathingHordePreventDamageIntent,
    UnlicensedDisintegrationIntent,
    apply_unbreathing_horde_entry_counters,
    bind_p2_b3_29_effect,
    compute_unbreathing_horde_entry_counters,
    execute_p2_b3_29_intent,
    resolve_unbreathing_horde_damage_prevention,
)

_ROOT = Path(__file__).resolve().parents[1]
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_29.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_89.json"


def _make_deck(name: str, commander_name: str, fill_name: str) -> DeckDefinition:
    return DeckDefinition(
        name,
        [DeckEntry(commander_name, 1, "commander"), DeckEntry(fill_name, 40)],
        [commander_name],
    )


def _make_2p_engine(card_db: CardDatabase) -> CommanderEngine:
    decks = {
        "A": _make_deck("A", "Isamaru, Hound of Konda", "Swamp"),
        "B": _make_deck("B", "Isamaru, Hound of Konda", "Plains"),
    }
    config = GameConfig(seed=89)
    return CommanderEngine.create(card_db, decks, first_player="A", config=config)


def _place_card(
    engine: CommanderEngine,
    card_db: CardDatabase,
    *,
    name: str,
    owner: str,
    controller: str,
    zone: str,
    ref: str,
    is_token: bool = False,
    phased_out: bool = False,
    counters: dict[str, int] | None = None,
) -> CardInstance:
    rec = card_db.lookup(name)
    inst = CardInstance(
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=controller,
        zone=zone,
        object_id=ref,
        is_token=is_token,
        phased_out=phased_out,
        counters=dict(counters or {}),
    )
    engine.state.cards[ref] = inst
    if zone in engine.state.players[owner].zones and ref not in engine.state.players[owner].zones[zone]:
        engine.state.players[owner].zones[zone].append(ref)
    return inst


def _make_stack_item(
    *,
    ref: str,
    controller: str,
    label: str,
    targets: tuple[str, ...] = (),
    source_object_id: str | None = None,
) -> StackItem:
    return StackItem(
        ref=ref,
        stack_id=ref,
        label=label,
        controller=controller,
        kind="spell",
        targets=targets,
        source_object_id=source_object_id,
    )


class TestP2Sb89SpecAndRegistration(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_spec_file_and_handler_discovery(self) -> None:
        spec = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        handler_ids = {h["handler_id"] for h in spec["handlers"]}
        self.assertEqual(
            handler_ids,
            {"p2-b3-29-unbreathing-horde", "p2-b3-29-unlicensed-disintegration"},
        )
        discovered = discover_p2_face_handlers()
        discovered_names = {
            name for h in discovered for name in getattr(h, "face_names", ())
        }
        self.assertIn(UNBREATHING_HORDE_NAME, discovered_names)
        self.assertIn(UNLICENSED_DISINTEGRATION_NAME, discovered_names)

    def test_oracle_ids_match_pinned_db(self) -> None:
        horde = self.card_db.lookup(UNBREATHING_HORDE_NAME)
        disint = self.card_db.lookup(UNLICENSED_DISINTEGRATION_NAME)
        self.assertEqual(horde.oracle_id, UNBREATHING_HORDE_ORACLE_ID)
        self.assertEqual(disint.oracle_id, UNLICENSED_DISINTEGRATION_ORACLE_ID)

    def test_oracle_ir_compiles_for_both_cards(self) -> None:
        horde = self.card_db.lookup(UNBREATHING_HORDE_NAME)
        disint = self.card_db.lookup(UNLICENSED_DISINTEGRATION_NAME)
        horde_ir = compile_oracle_card(horde)
        disint_ir = compile_oracle_card(disint)
        self.assertEqual(len(horde_ir.faces[0].nodes), 2)
        self.assertEqual(len(disint_ir.faces[0].nodes), 1)

    def test_runtime_registration_surfaces(self) -> None:
        for intent_cls in P2_B3_29_INTENT_TYPES:
            self.assertIn(intent_cls, CREATION_INTENT_TYPES)
        self.assertEqual(
            P2_B3_29_OPS,
            frozenset({
                UNBREATHING_HORDE_ETB_OP,
                UNBREATHING_HORDE_PREVENT_OP,
                UNLICENSED_DISINTEGRATION_OP,
            }),
        )
        self.assertEqual(P2_B3_29_CHOICE_HANDLERS, ())

    def test_cap_fragment_has_no_test_modules_p2_sb_89(self) -> None:
        if _FRAGMENT_PATH.exists():
            data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
            self.assertNotIn("test_modules", data)


class TestUnbreathingHordeP2Sb89(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_etb_counts_other_zombies_and_graveyard_zombie_cards(self) -> None:
        engine = _make_2p_engine(self.card_db)
        horde = _place_card(
            engine, self.card_db, name=UNBREATHING_HORDE_NAME,
            owner="A", controller="A", zone="battlefield", ref="uh_1",
        )
        # Should count:
        _place_card(
            engine, self.card_db, name="Gravecrawler",
            owner="A", controller="A", zone="battlefield", ref="z_bf_1",
        )
        _place_card(
            engine, self.card_db, name="Diregraf Ghoul",
            owner="A", controller="A", zone="battlefield", ref="z_bf_2",
        )
        _place_card(
            engine, self.card_db, name="Gravecrawler",
            owner="A", controller="A", zone="graveyard", ref="z_gy_1",
        )
        # Should NOT count: phased-out zombie, opponent zombie, non-zombie, graveyard token, opponent graveyard zombie
        _place_card(
            engine, self.card_db, name="Diregraf Ghoul",
            owner="A", controller="A", zone="battlefield", ref="z_bf_phased", phased_out=True,
        )
        _place_card(
            engine, self.card_db, name="Gravecrawler",
            owner="B", controller="B", zone="battlefield", ref="z_opp_bf",
        )
        _place_card(
            engine, self.card_db, name="Grizzly Bears",
            owner="A", controller="A", zone="battlefield", ref="non_z_bf",
        )
        _place_card(
            engine, self.card_db, name="Gravecrawler",
            owner="A", controller="A", zone="graveyard", ref="z_gy_token", is_token=True,
        )
        _place_card(
            engine, self.card_db, name="Gravecrawler",
            owner="B", controller="B", zone="graveyard", ref="z_opp_gy",
        )

        self.assertEqual(compute_unbreathing_horde_entry_counters(engine, horde, "A"), 3)
        added = apply_unbreathing_horde_entry_counters(engine, horde, "A")
        self.assertEqual(added, 3)
        self.assertEqual(horde.counters.get("+1/+1"), 3)

    def test_etb_zero_zombies(self) -> None:
        engine = _make_2p_engine(self.card_db)
        horde = _place_card(
            engine, self.card_db, name=UNBREATHING_HORDE_NAME,
            owner="A", controller="A", zone="battlefield", ref="uh_0",
        )
        self.assertEqual(apply_unbreathing_horde_entry_counters(engine, horde, "A"), 0)
        self.assertEqual(horde.counters.get("+1/+1", 0), 0)

    def test_damage_prevention_removes_single_counter_for_large_damage(self) -> None:
        engine = _make_2p_engine(self.card_db)
        horde = _place_card(
            engine, self.card_db, name=UNBREATHING_HORDE_NAME,
            owner="A", controller="A", zone="battlefield", ref="uh_dmg",
            counters={"+1/+1": 3},
        )
        res = resolve_unbreathing_horde_damage_prevention(engine, horde, 5, preventable=True)
        self.assertEqual(res["damage_prevented"], 5)
        self.assertEqual(res["damage_remaining"], 0)
        self.assertTrue(res["counter_removed"])
        self.assertEqual(res["counters_remaining"], 2)
        self.assertEqual(horde.counters.get("+1/+1"), 2)

    def test_damage_prevention_at_zero_counters_still_prevents(self) -> None:
        engine = _make_2p_engine(self.card_db)
        horde = _place_card(
            engine, self.card_db, name=UNBREATHING_HORDE_NAME,
            owner="A", controller="A", zone="battlefield", ref="uh_zero",
            counters={},
        )
        res = resolve_unbreathing_horde_damage_prevention(engine, horde, 4, preventable=True)
        self.assertEqual(res["damage_prevented"], 4)
        self.assertEqual(res["damage_remaining"], 0)
        self.assertFalse(res["counter_removed"])
        self.assertEqual(res["counters_remaining"], 0)

    def test_unpreventable_damage_still_removes_one_counter(self) -> None:
        engine = _make_2p_engine(self.card_db)
        horde = _place_card(
            engine, self.card_db, name=UNBREATHING_HORDE_NAME,
            owner="A", controller="A", zone="battlefield", ref="uh_unprev",
            counters={"+1/+1": 2},
        )
        res = resolve_unbreathing_horde_damage_prevention(engine, horde, 3, preventable=False)
        self.assertEqual(res["damage_prevented"], 0)
        self.assertEqual(res["damage_remaining"], 3)
        self.assertTrue(res["counter_removed"])
        self.assertEqual(horde.counters.get("+1/+1"), 1)

    def test_bind_and_execute_unbreathing_horde_intents(self) -> None:
        engine = _make_2p_engine(self.card_db)
        horde = _place_card(
            engine, self.card_db, name=UNBREATHING_HORDE_NAME,
            owner="A", controller="A", zone="battlefield", ref="uh_bind",
        )
        _place_card(
            engine, self.card_db, name="Gravecrawler",
            owner="A", controller="A", zone="graveyard", ref="z_gy_bind",
        )
        item = _make_stack_item(ref="stk_uh_1", controller="A", label=UNBREATHING_HORDE_NAME, source_object_id="uh_bind")
        etb_intent = bind_p2_b3_29_effect(engine, item, {"op": UNBREATHING_HORDE_ETB_OP})
        self.assertIsInstance(etb_intent, UnbreathingHordeEntryCountersIntent)
        etb_res = execute_p2_b3_29_intent(engine, etb_intent)
        self.assertEqual(etb_res["counters_added"], 1)

        prev_intent = bind_p2_b3_29_effect(
            engine, item,
            {"op": UNBREATHING_HORDE_PREVENT_OP, "object_ref": horde.ref, "damage_amount": 2},
        )
        self.assertIsInstance(prev_intent, UnbreathingHordePreventDamageIntent)
        prev_res = execute_creation_intent(engine, prev_intent)
        self.assertEqual(prev_res["damage_prevented"], 2)
        self.assertEqual(prev_res["counters_remaining"], 0)


class TestUnlicensedDisintegrationP2Sb89(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.card_db = CardDatabase(resolve_pinned_card_db())

    def test_destroy_without_artifact_deals_no_damage(self) -> None:
        engine = _make_2p_engine(self.card_db)
        target = _place_card(
            engine, self.card_db, name="Grizzly Bears",
            owner="B", controller="B", zone="battlefield", ref="bears_1",
        )
        start_life = engine.state.players["B"].life
        item = _make_stack_item(
            ref="stk_ud_1", controller="A", label=UNLICENSED_DISINTEGRATION_NAME,
            targets=(target.ref,),
        )
        intent = bind_p2_b3_29_effect(engine, item, {"op": UNLICENSED_DISINTEGRATION_OP})
        self.assertIsInstance(intent, UnlicensedDisintegrationIntent)
        res = execute_creation_intent(engine, intent)
        self.assertTrue(res["destroyed"])
        self.assertEqual(res["damage_dealt"], 0)
        self.assertEqual(target.zone, "graveyard")
        self.assertEqual(engine.state.players["B"].life, start_life)

    def test_destroy_with_artifact_deals_3_damage(self) -> None:
        engine = _make_2p_engine(self.card_db)
        _place_card(
            engine, self.card_db, name="Sol Ring",
            owner="A", controller="A", zone="battlefield", ref="sol_ring_a",
        )
        target = _place_card(
            engine, self.card_db, name="Grizzly Bears",
            owner="B", controller="B", zone="battlefield", ref="bears_2",
        )
        start_life = engine.state.players["B"].life
        item = _make_stack_item(
            ref="stk_ud_2", controller="A", label=UNLICENSED_DISINTEGRATION_NAME,
            targets=(target.ref,),
        )
        intent = bind_p2_b3_29_effect(engine, item, {"op": UNLICENSED_DISINTEGRATION_OP})
        res = execute_p2_b3_29_intent(engine, intent)
        self.assertTrue(res["destroyed"])
        self.assertEqual(res["damage_dealt"], 3)
        self.assertEqual(target.zone, "graveyard")
        self.assertEqual(engine.state.players["B"].life, start_life - 3)

    def test_opponent_artifact_does_not_enable_damage(self) -> None:
        engine = _make_2p_engine(self.card_db)
        _place_card(
            engine, self.card_db, name="Sol Ring",
            owner="B", controller="B", zone="battlefield", ref="sol_ring_b",
        )
        target = _place_card(
            engine, self.card_db, name="Grizzly Bears",
            owner="B", controller="B", zone="battlefield", ref="bears_3",
        )
        start_life = engine.state.players["B"].life
        item = _make_stack_item(
            ref="stk_ud_3", controller="A", label=UNLICENSED_DISINTEGRATION_NAME,
            targets=(target.ref,),
        )
        intent = bind_p2_b3_29_effect(engine, item, {"op": UNLICENSED_DISINTEGRATION_OP})
        res = execute_p2_b3_29_intent(engine, intent)
        self.assertTrue(res["destroyed"])
        self.assertEqual(res["damage_dealt"], 0)
        self.assertEqual(engine.state.players["B"].life, start_life)

    def test_indestructible_target_still_deals_3_damage_with_artifact(self) -> None:
        engine = _make_2p_engine(self.card_db)
        _place_card(
            engine, self.card_db, name="Sol Ring",
            owner="A", controller="A", zone="battlefield", ref="sol_ring_ind",
        )
        target = _place_card(
            engine, self.card_db, name="Darksteel Myr",
            owner="B", controller="B", zone="battlefield", ref="darksteel_myr",
        )
        start_life = engine.state.players["B"].life
        item = _make_stack_item(
            ref="stk_ud_4", controller="A", label=UNLICENSED_DISINTEGRATION_NAME,
            targets=(target.ref,),
        )
        intent = bind_p2_b3_29_effect(engine, item, {"op": UNLICENSED_DISINTEGRATION_OP})
        res = execute_p2_b3_29_intent(engine, intent)
        self.assertFalse(res["destroyed"])
        self.assertEqual(target.zone, "battlefield")
        self.assertEqual(res["damage_dealt"], 3)
        self.assertEqual(engine.state.players["B"].life, start_life - 3)

    def test_illegal_target_fizzles(self) -> None:
        engine = _make_2p_engine(self.card_db)
        _place_card(
            engine, self.card_db, name="Sol Ring",
            owner="A", controller="A", zone="battlefield", ref="sol_ring_fiz",
        )
        target = _place_card(
            engine, self.card_db, name="Grizzly Bears",
            owner="B", controller="B", zone="graveyard", ref="bears_gy",
        )
        start_life = engine.state.players["B"].life
        item = _make_stack_item(
            ref="stk_ud_5", controller="A", label=UNLICENSED_DISINTEGRATION_NAME,
            targets=(target.ref,),
        )
        intent = bind_p2_b3_29_effect(engine, item, {"op": UNLICENSED_DISINTEGRATION_OP})
        res = execute_p2_b3_29_intent(engine, intent)
        self.assertFalse(res["destroyed"])
        self.assertEqual(res["damage_dealt"], 0)
        self.assertEqual(engine.state.players["B"].life, start_life)


if __name__ == "__main__":
    unittest.main()
