"""Stage B E2E tests for P2 Batch ``p2-b3-39`` (``p2-sb-99``).

Covers:
1. Mana Cannons (``26d28b68-e03b-4367-ae4b-5e54f42f8a88``)
2. Archpriest of Iona (``a8730922-3f47-4c07-bdd5-4a0f557a3d3d``)
"""

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import AutoContinue, SemanticChoiceError
from quorune.semantic_choices.p2_b3_39_choices import (
    ArchpriestOfIonaCombatChoiceHandler,
    ManaCannonsTargetChoiceHandler,
)
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.p2_b3_39_runtime import (
    ARCHPRIEST_COMBAT_OP,
    ARCHPRIEST_NAME,
    ARCHPRIEST_ORACLE_ID,
    ARCHPRIEST_POWER_OP,
    ArchpriestCombatBuffIntent,
    ArchpriestPartyPowerIntent,
    MANA_CANNONS_NAME,
    MANA_CANNONS_ORACLE_ID,
    MANA_CANNONS_TRIGGER_OP,
    ManaCannonsDamageIntent,
    P2_B3_39_ORACLE_IDS,
    archpriest_party_size_p2_b3_39,
    bind_p2_b3_39_effect,
    clear_archpriest_of_iona_eot_buffs,
    execute_p2_b3_39_intent,
    has_full_party_p2_b3_39,
    is_multicolored_spell_p2_b3_39,
    spell_color_count_p2_b3_39,
    spell_colors_p2_b3_39,
    sync_archpriest_of_iona_power,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_39.json"


def _db_path() -> str:
    env_path = os.environ.get("MTG_CARD_DB")
    if env_path and Path(env_path).exists():
        return env_path
    pinned = Path(r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3")
    if pinned.exists():
        return str(pinned)
    raise unittest.SkipTest("MTG_CARD_DB not configured and pinned catalog not found")


def _make_engine(db: CardDatabase, seed: int = 99) -> CommanderEngine:
    decks = {
        "P1": DeckDefinition(
            name="P1",
            entries=(
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry(MANA_CANNONS_NAME, 1, "main"),
                DeckEntry(ARCHPRIEST_NAME, 1, "main"),
                DeckEntry("Mountain", 20, "main"),
                DeckEntry("Plains", 20, "main"),
            ),
            commanders=("Isamaru, Hound of Konda",),
        ),
        "P2": DeckDefinition(
            name="P2",
            entries=(
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Mountain", 20, "main"),
                DeckEntry("Plains", 20, "main"),
            ),
            commanders=("Isamaru, Hound of Konda",),
        ),
    }
    return CommanderEngine.create(db, decks, first_player="P1", config=GameConfig(seed=seed))


def _place_card(
    engine: CommanderEngine,
    *,
    object_id: str,
    printed_name: str,
    owner: str = "P1",
    controller: str | None = None,
    oracle_id: str = "00000000-0000-0000-0000-000000000000",
    annotations: dict | None = None,
    counters: dict | None = None,
    phased_out: bool = False,
) -> CardInstance:
    ctrl = controller or owner
    card = CardInstance(
        object_id=object_id,
        ref=object_id,
        oracle_id=oracle_id,
        printed_name=printed_name,
        owner=owner,
        controller=ctrl,
        zone="battlefield",
        zone_timestamp=1,
        entered_battlefield_turn_sequence=1,
        known_to=list(engine.state.turn_order),
        revealed_to=list(engine.state.turn_order),
        annotations=dict(annotations or {}),
        counters=dict(counters or {}),
        phased_out=phased_out,
    )
    engine.state.cards[object_id] = card
    engine.state.players[ctrl].zones["battlefield"].append(object_id)
    return card


def _choice_context(engine: CommanderEngine, actor: str = "P1", stack_ref: str = "S1"):
    active_seats = tuple(engine.state.turn_order)
    return SimpleNamespace(
        actor=actor,
        stack_controller=actor,
        stack_ref=stack_ref,
        query=SimpleNamespace(active_seats=active_seats),
    )


class TestP2Sb99WireSpecAndRegistry(unittest.TestCase):
    def test_wire_spec_loads_and_matches_real_oracle_ids(self):
        self.assertTrue(SPEC_PATH.exists())
        raw = json.loads(SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(raw["schema_version"], 1)
        handler_ids = {h["handler_id"] for h in raw["handlers"]}
        self.assertEqual(
            handler_ids,
            {"p2-b3-39-mana-cannons", "p2-b3-39-archpriest-of-iona"},
        )

        handlers = load_p2_wire_spec_handlers()
        loaded_by_face = {
            name: h for h in handlers for name in h.face_names
        }
        self.assertIn(MANA_CANNONS_NAME, loaded_by_face)
        self.assertIn(ARCHPRIEST_NAME, loaded_by_face)

        db = CardDatabase(_db_path())
        for name, expected_oid in P2_B3_39_ORACLE_IDS.items():
            rec = db.lookup(name)
            self.assertIsNotNone(rec)
            self.assertEqual(rec.oracle_id, expected_oid)

    def test_compile_oracle_card_lowers_both_cards(self):
        db = CardDatabase(_db_path())

        mc = db.lookup(MANA_CANNONS_NAME)
        mc_ir = compile_oracle_card(mc)
        self.assertEqual(len(mc_ir.faces), 1)
        self.assertEqual(len(mc_ir.faces[0].nodes), 1)
        mc_node = mc_ir.faces[0].nodes[0]
        self.assertTrue(mc_node.lowerable)
        self.assertEqual(mc_node.event, "spell.cast")
        self.assertIsNotNone(mc_node.event_condition)
        self.assertEqual(mc_node.effects[0]["op"], MANA_CANNONS_TRIGGER_OP)

        ap = db.lookup(ARCHPRIEST_NAME)
        ap_ir = compile_oracle_card(ap)
        self.assertEqual(len(ap_ir.faces), 1)
        self.assertEqual(len(ap_ir.faces[0].nodes), 2)
        ap_static, ap_trig = ap_ir.faces[0].nodes
        self.assertTrue(ap_static.lowerable)
        self.assertEqual(ap_static.kind, "static_ability")
        self.assertEqual(ap_static.effects[0]["op"], ARCHPRIEST_POWER_OP)
        self.assertTrue(ap_trig.lowerable)
        self.assertEqual(ap_trig.event, "step.beginning_of_combat")
        self.assertEqual(ap_trig.effects[0]["op"], ARCHPRIEST_COMBAT_OP)

    def test_choice_handlers_registered_in_defaults(self):
        registry = default_semantic_choice_registry()
        self.assertIsInstance(
            registry.handler_for_operation(MANA_CANNONS_TRIGGER_OP),
            ManaCannonsTargetChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(ARCHPRIEST_COMBAT_OP),
            ArchpriestOfIonaCombatChoiceHandler,
        )


class TestManaCannonsP2Sb99(unittest.TestCase):
    def setUp(self):
        self.db = CardDatabase(_db_path())
        self.engine = _make_engine(self.db, seed=101)

    def test_spell_color_detection(self):
        self.assertEqual(spell_colors_p2_b3_39(self.db, {"colors": []}), ())
        self.assertFalse(is_multicolored_spell_p2_b3_39(self.db, {"colors": ["R"]}))
        self.assertEqual(spell_color_count_p2_b3_39(self.db, {"colors": ["R", "G"]}), 2)
        self.assertTrue(is_multicolored_spell_p2_b3_39(self.db, {"colors": ["U", "B", "R"]}))
        self.assertEqual(spell_color_count_p2_b3_39(self.db, {"mana_cost": "{W/U}{B}{R}{G}"}), 5)
        # Devoid overrides mana cost colors
        self.assertEqual(
            spell_colors_p2_b3_39(self.db, {"mana_cost": "{U}{R}", "keywords": ["Devoid"]}),
            (),
        )

    def test_choice_and_damage_player_and_permanents(self):
        _place_card(
            self.engine,
            object_id="mc1",
            printed_name=MANA_CANNONS_NAME,
            oracle_id=MANA_CANNONS_ORACLE_ID,
            annotations={"type_line": "Enchantment"},
        )
        creature = _place_card(
            self.engine,
            object_id="cr1",
            printed_name="Grizzly Bears",
            owner="P2",
            annotations={"type_line": "Creature — Bear", "power": "2", "toughness": "2"},
        )
        pw = _place_card(
            self.engine,
            object_id="pw1",
            printed_name="Test Planeswalker",
            owner="P2",
            annotations={"type_line": "Legendary Planeswalker — Test"},
            counters={"loyalty": 5},
        )
        battle = _place_card(
            self.engine,
            object_id="bt1",
            printed_name="Test Battle",
            owner="P2",
            annotations={"type_line": "Battle — Siege"},
            counters={"defense": 4},
        )

        # Bind effect from 3-color spell
        item = StackItem(ref="S1", stack_id="S1", label=MANA_CANNONS_NAME, kind="trigger")
        item.controller = "P1"
        bound = bind_p2_b3_39_effect(
            self.engine,
            item,
            {
                "op": MANA_CANNONS_TRIGGER_OP,
                "player": "$controller",
                "source_object_id": "mc1",
                "source_ref": "mc1",
                "spell": {"name": "Three-Color Spell", "colors": ["W", "U", "B"]},
            },
        )
        self.assertIsNotNone(bound)
        self.assertEqual(bound["damage_amount"], 3)
        self.assertIn("cr1", bound["eligible_refs"])
        self.assertIn("pw1", bound["eligible_refs"])
        self.assertIn("bt1", bound["eligible_refs"])
        self.assertIn("P2", bound["eligible_players"])

        handler = ManaCannonsTargetChoiceHandler()
        ctx = _choice_context(self.engine, actor="P1", stack_ref="S1")

        # Reject illegal target
        prep = handler.prepare(bound, ctx)
        self.assertIsNotNone(prep.request)
        with self.assertRaises(SemanticChoiceError):
            handler.complete(prep.continuation_effect, {"target_ref": "illegal"}, ctx)

        # Player target
        p2_before = self.engine.state.players["P2"].life
        comp = handler.complete(prep.continuation_effect, {"target_ref": "P2"}, ctx)
        self.assertIsInstance(comp.intents[0], ManaCannonsDamageIntent)
        execute_creation_intent(self.engine, comp.intents[0])
        self.assertEqual(self.engine.state.players["P2"].life, p2_before - 3)

        # Creature target
        comp_cr = handler.complete(prep.continuation_effect, {"target_ref": "cr1"}, ctx)
        execute_p2_b3_39_intent(self.engine, comp_cr.intents[0])
        self.assertEqual(creature.marked_damage, 3)

        # Planeswalker target
        comp_pw = handler.complete(prep.continuation_effect, {"target_ref": "pw1"}, ctx)
        execute_p2_b3_39_intent(self.engine, comp_pw.intents[0])
        self.assertEqual(pw.counters["loyalty"], 2)

        # Battle target
        comp_bt = handler.complete(prep.continuation_effect, {"target_ref": "bt1"}, ctx)
        execute_p2_b3_39_intent(self.engine, comp_bt.intents[0])
        self.assertEqual(battle.counters["defense"], 1)

        # Zero damage auto-continues
        zero_bound = dict(bound, damage_amount=0)
        prep_zero = handler.prepare(zero_bound, ctx)
        self.assertIsInstance(prep_zero.auto_continue, AutoContinue)


class TestArchpriestOfIonaP2Sb99(unittest.TestCase):
    def setUp(self):
        self.db = CardDatabase(_db_path())
        self.engine = _make_engine(self.db, seed=202)

    def test_party_size_exact_matching_and_cda_power(self):
        ap = _place_card(
            self.engine,
            object_id="ap1",
            printed_name=ARCHPRIEST_NAME,
            oracle_id=ARCHPRIEST_ORACLE_ID,
            annotations={"type_line": "Creature — Human Cleric", "power": "*", "toughness": "2"},
        )
        # Alone: Archpriest is a Cleric -> party size 1
        self.assertEqual(archpriest_party_size_p2_b3_39(self.engine.state, self.db, "P1"), 1)
        self.assertEqual(sync_archpriest_of_iona_power(self.engine.state, self.db, ap), 1)
        self.assertEqual(ap.annotations["base_power"], 1)
        self.assertFalse(has_full_party_p2_b3_39(self.engine.state, self.db, "P1"))

        # Add a Cleric Rogue: party size 2 (Archpriest=Cleric, new=Rogue)
        _place_card(
            self.engine,
            object_id="cr_rog",
            printed_name="Cleric Rogue",
            annotations={"type_line": "Creature — Human Cleric Rogue"},
        )
        self.assertEqual(archpriest_party_size_p2_b3_39(self.engine.state, self.db, "P1"), 2)

        # Add a phased-out Warrior (must not count)
        _place_card(
            self.engine,
            object_id="war_phased",
            printed_name="Phased Warrior",
            annotations={"type_line": "Creature — Warrior"},
            phased_out=True,
        )
        self.assertEqual(archpriest_party_size_p2_b3_39(self.engine.state, self.db, "P1"), 2)

        # Add an opponent's Wizard (must not count)
        _place_card(
            self.engine,
            object_id="opp_wiz",
            printed_name="Opponent Wizard",
            owner="P2",
            annotations={"type_line": "Creature — Wizard"},
        )
        self.assertEqual(archpriest_party_size_p2_b3_39(self.engine.state, self.db, "P1"), 2)

        # Add a Warrior and a Changeling (fills Wizard) -> full party (4)
        _place_card(
            self.engine,
            object_id="war1",
            printed_name="Human Warrior",
            annotations={"type_line": "Creature — Human Warrior"},
        )
        _place_card(
            self.engine,
            object_id="ch1",
            printed_name="Shapeshifter",
            annotations={"type_line": "Creature — Shapeshifter", "keywords": ["Changeling"]},
        )
        self.assertEqual(archpriest_party_size_p2_b3_39(self.engine.state, self.db, "P1"), 4)
        self.assertTrue(has_full_party_p2_b3_39(self.engine.state, self.db, "P1"))
        power_intent = ArchpriestPartyPowerIntent(actor="P1", source_object_id="ap1", source_ref="ap1")
        _actor, res = execute_creation_intent(self.engine, power_intent)
        self.assertEqual(res["party_size"], 4)
        self.assertEqual(ap.annotations["base_power"], 4)

    def test_combat_trigger_intervening_if_buff_and_eot_cleanup(self):
        ap = _place_card(
            self.engine,
            object_id="ap1",
            printed_name=ARCHPRIEST_NAME,
            oracle_id=ARCHPRIEST_ORACLE_ID,
            annotations={"type_line": "Creature — Human Cleric", "power": "*", "toughness": "2"},
        )
        handler = ArchpriestOfIonaCombatChoiceHandler()
        ctx = _choice_context(self.engine, actor="P1", stack_ref="S2")

        # Without full party: intervening-if fails and auto-continues
        self.engine.state.active_player = "P1"
        item = StackItem(ref="S2", stack_id="S2", label=ARCHPRIEST_NAME, kind="trigger")
        item.controller = "P1"
        bound_no_party = bind_p2_b3_39_effect(
            self.engine,
            item,
            {"op": ARCHPRIEST_COMBAT_OP, "player": "$controller", "source_object_id": "ap1", "source_ref": "ap1"},
        )
        self.assertFalse(bound_no_party["has_full_party"])
        prep_no = handler.prepare(bound_no_party, ctx)
        self.assertIsInstance(prep_no.auto_continue, AutoContinue)

        # Complete the party
        _place_card(self.engine, object_id="r1", printed_name="Rogue", annotations={"type_line": "Creature — Rogue"})
        _place_card(self.engine, object_id="w1", printed_name="Warrior", annotations={"type_line": "Creature — Warrior"})
        wiz = _place_card(self.engine, object_id="z1", printed_name="Wizard", annotations={"type_line": "Creature — Wizard"})

        bound_full = bind_p2_b3_39_effect(
            self.engine,
            item,
            {"op": ARCHPRIEST_COMBAT_OP, "player": "$controller", "source_object_id": "ap1", "source_ref": "ap1"},
        )
        self.assertTrue(bound_full["has_full_party"])
        prep_full = handler.prepare(bound_full, ctx)
        self.assertIsNotNone(prep_full.request)

        comp = handler.complete(prep_full.continuation_effect, {"target_ref": "ap1"}, ctx)
        self.assertIsInstance(comp.intents[0], ArchpriestCombatBuffIntent)
        _actor, res = execute_creation_intent(self.engine, comp.intents[0])
        self.assertTrue(res["buffed"])
        self.assertEqual(ap.annotations["temp_power_bonus"], 1)
        self.assertEqual(ap.annotations["temp_toughness_bonus"], 1)
        self.assertIn("flying", ap.annotations["keywords"])

        # EOT cleanup removes bonus and granted flying
        turn_seq = int(self.engine.state.turn_sequence)
        cleared = clear_archpriest_of_iona_eot_buffs(self.engine.state, turn_seq)
        self.assertEqual(cleared, 1)
        self.assertEqual(ap.annotations["temp_power_bonus"], 0)
        self.assertEqual(ap.annotations["temp_toughness_bonus"], 0)
        self.assertNotIn("flying", ap.annotations["keywords"])

        # If party breaks before resolution, intervening-if prevents buff
        self.engine.state.players["P1"].zones["battlefield"].remove("z1")
        wiz.zone = "graveyard"
        _actor, res_fail = execute_p2_b3_39_intent(self.engine, comp.intents[0])
        self.assertFalse(res_fail["buffed"])
        self.assertEqual(res_fail["reason"], "no_full_party")


if __name__ == "__main__":
    unittest.main()
