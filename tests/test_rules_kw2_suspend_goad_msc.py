from __future__ import annotations

"""Tests for KW2: Variable Suspend X, external Suspend/time-counter hooks, Crew/Storm/Goad stragglers."""

import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase, CardRecord
from common import minimal_card_record
from quorune.compiler import p2_face_registry
from quorune.compiler.goad_templates import fixed_goad_effect_template
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.kw2_msc_helpers import (
    CAP_CREW_ONCE_EACH_TURN,
    CAP_GOAD_MULTI_TARGET_UP_TO,
    CAP_STORM_GRANTED,
    can_activate_crew_once_each_turn,
    compile_crew_once_each_turn,
    compile_up_to_goad,
    consume_next_instant_or_sorcery_storm,
    grant_next_instant_or_sorcery_storm,
    record_crew_once_each_turn_activation,
    static_storm_grant_applies,
)
from quorune.rules.suspend_external import (
    CAP_SUSPEND_EXTERNAL_GRANT,
    CAP_SUSPEND_TIME_COUNTER_MANIPULATION,
    alaundo_exile_trigger_marker,
    record_alaundo_exile_card,
)
from quorune.rules.variable_suspend import (
    VARIABLE_SUSPEND_CAPABILITY_ID,
    VARIABLE_SUSPEND_TEMPLATE_ID,
    VariableSuspendError,
    VariableSuspendSpec,
    compile_variable_suspend,
    variable_suspend_handler_dependencies,
)


def _card(
    name: str,
    oracle_text: str,
    *,
    mana_cost: str = "{3}{U}",
    type_line: str = "Creature — Human",
    keywords: tuple[str, ...] = (),
    power: str | None = "2",
    toughness: str | None = "2",
    oracle_id: str = "00000000-0000-0000-0000-000000000001",
) -> CardRecord:
    return minimal_card_record(
        oracle_id=oracle_id,
        name=name,
        mana_cost=mana_cost,
        mana_value=4.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power=power,
        toughness=toughness,
        keywords=keywords,
    )


def _db_if_configured() -> CardDatabase | None:
    db_path = os.environ.get("QUORUNE_PINNED_CARD_DB")
    if db_path and Path(db_path).exists():
        return CardDatabase(db_path)
    return None


SUSPEND_X_FIXTURES = (
    ("Benalish Commander", "Suspend X—{X}{W}{W}. X can't be 0.", {"GENERIC": 0, "W": 2, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}),
    ("Roiling Horror", "Suspend X—{X}{B}{B}{B}. X can't be 0.", {"GENERIC": 0, "W": 0, "U": 0, "B": 3, "R": 0, "G": 0, "C": 0}),
    ("Fungal Behemoth", "Suspend X—{X}{G}{G}. X can't be 0.", {"GENERIC": 0, "W": 0, "U": 0, "B": 0, "R": 0, "G": 2, "C": 0}),
    ("Aeon Chronicler", "Suspend X—{X}{3}{U}. X can't be 0.", {"GENERIC": 3, "W": 0, "U": 1, "B": 0, "R": 0, "G": 0, "C": 0}),
    ("Detritivore", "Suspend X—{X}{3}{R}. X can't be 0.", {"GENERIC": 3, "W": 0, "U": 0, "B": 0, "R": 1, "G": 0, "C": 0}),
)


class Kw2VariableSuspendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_kw2_variable_suspend_spec_and_validation(self) -> None:
        for name, line, tail in SUSPEND_X_FIXTURES:
            with self.subTest(card=name):
                spec = compile_variable_suspend(material_line=line, oracle_line=line, line_index=1)
                self.assertIsNotNone(spec)
                assert spec is not None
                self.assertEqual(spec.ability_id, "ab2")
                self.assertEqual(VariableSuspendSpec.from_dict(spec.to_dict()), spec)
                self.assertIn(VARIABLE_SUSPEND_CAPABILITY_ID, variable_suspend_handler_dependencies(spec.handler_descriptor()))
                reqs = spec.requirements_for_x(4)
                expected = dict(tail)
                expected["GENERIC"] += 4
                self.assertEqual(reqs, expected)
                for bad_x in (0, -1, True, "2", None):
                    with self.assertRaises(VariableSuspendError):
                        spec.requirements_for_x(bad_x)

        # Bare Suspend X without "X can't be 0." stays rejected (test_suspend_rules.py:209).
        self.assertIsNone(
            compile_variable_suspend(material_line="Suspend X—{X}{U}", oracle_line="Suspend X—{X}{U}", line_index=0)
        )
        # Hybrid / Phyrexian / snow rejected.
        self.assertIsNone(
            compile_variable_suspend(
                material_line="Suspend X—{X}{W/U}. X can't be 0.",
                oracle_line="Suspend X—{X}{W/U}. X can't be 0.",
                line_index=0,
            )
        )

    def test_kw2_variable_suspend_lowers_with_gate_and_rejects_land(self) -> None:
        for name, line, _ in SUSPEND_X_FIXTURES:
            with self.subTest(card=name):
                card = _card(name, line, keywords=("Suspend",))
                ir = compile_oracle_card(
                    card,
                    capability_registry=self.registry,
                    capability_profile="commander_review",
                )
                node = ir.faces[0].nodes[0]
                self.assertFalse(node.lowerable)
                self.assertIn("requires_effect_lowering", node.runtime_coverage)
                self.assertEqual(node.template_id, VARIABLE_SUSPEND_TEMPLATE_ID)
                self.assertIn(VARIABLE_SUSPEND_CAPABILITY_ID, node.capability_dependencies)

        land = _card(
            "Suspend Land",
            "Suspend X—{X}{W}{W}. X can't be 0.",
            type_line="Land",
            keywords=("Suspend",),
            power=None,
            toughness=None,
        )
        land_ir = compile_oracle_card(
            land,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertNotEqual(land_ir.status, "exact")
        self.assertFalse(land_ir.faces[0].nodes[0].lowerable)


class Kw2SuspendExternalAndMscTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_kw2_p2_registry_has_zero_duplicate_handlers(self) -> None:
        handlers = p2_face_registry.discover_p2_face_handlers()
        self.assertTrue(len(handlers) > 0)
        names = [name for handler in handlers for name in handler.face_names]
        self.assertEqual(len(set(names)), len(names))
        self.assertNotIn("The Tenth Doctor", names)

    def test_kw2_alaundo_marker_does_not_grant_keyword_suspend(self) -> None:
        card = SimpleNamespace(zone="exile", object_kind="card", logical_object_id="obj-1", annotations={})
        record_alaundo_exile_card(card, source_ref="S1")
        marker = alaundo_exile_trigger_marker(card)
        self.assertIsNotNone(marker)
        assert marker is not None
        self.assertFalse(marker["grants_keyword_suspend"])
        self.assertTrue(marker["casts_on_last_time_counter"])
        card.logical_object_id = "obj-2"
        self.assertIsNone(alaundo_exile_trigger_marker(card))

    def test_kw2_crew_once_each_turn_helper(self) -> None:
        self.assertEqual(compile_crew_once_each_turn("Crew 1. Activate only once each turn."), 1)
        self.assertIsNone(compile_crew_once_each_turn("Crew 1"))
        card = SimpleNamespace(logical_object_id="loco-1", annotations={})
        self.assertTrue(can_activate_crew_once_each_turn(card, turn_sequence=1))
        record_crew_once_each_turn_activation(card, turn_sequence=1)
        self.assertFalse(can_activate_crew_once_each_turn(card, turn_sequence=1))
        with self.assertRaises(GameRuleError):
            record_crew_once_each_turn_activation(card, turn_sequence=1)
        self.assertTrue(can_activate_crew_once_each_turn(card, turn_sequence=2))
        card.logical_object_id = "loco-2"
        self.assertTrue(can_activate_crew_once_each_turn(card, turn_sequence=1))

    def test_kw2_storm_grant_helpers(self) -> None:
        store: dict[str, list[dict]] = {}
        grant_next_instant_or_sorcery_storm(store, seat="p1", turn_sequence=3, source_ref="storm-1")
        grant_next_instant_or_sorcery_storm(store, seat="p1", turn_sequence=3, source_ref="spellslinger-1")
        self.assertEqual(consume_next_instant_or_sorcery_storm(store, seat="p1", turn_sequence=3, spell_types=frozenset({"Creature"})), 0)
        self.assertEqual(consume_next_instant_or_sorcery_storm(store, seat="p1", turn_sequence=3, spell_types=frozenset({"Instant"})), 2)
        self.assertEqual(consume_next_instant_or_sorcery_storm(store, seat="p1", turn_sequence=3, spell_types=frozenset({"Sorcery"})), 0)
        grant_next_instant_or_sorcery_storm(store, seat="p1", turn_sequence=3, source_ref="storm-1")
        self.assertEqual(consume_next_instant_or_sorcery_storm(store, seat="p1", turn_sequence=4, spell_types=frozenset({"Sorcery"})), 0)
        self.assertEqual(static_storm_grant_applies(frozenset({"Sorcery"}), grantor_count=1), 1)
        self.assertEqual(static_storm_grant_applies(frozenset({"Artifact"}), grantor_count=1), 0)

    def test_kw2_up_to_goad_parser(self) -> None:
        self.assertEqual(compile_up_to_goad("Goad up to two target creatures."), 2)
        self.assertEqual(compile_up_to_goad("Goad up to 3 target creatures."), 3)
        self.assertIsNone(compile_up_to_goad("Goad target creature."))
        # Existing negative test invariant preserved in fixed_goad_effect_template.
        self.assertIsNone(fixed_goad_effect_template("Goad up to two target creatures."))

    def test_kw2_catalog_nodes_lowered_and_stage_a_cards_exact(self) -> None:
        db = _db_if_configured()
        if db is None:
            self.skipTest("QUORUNE_PINNED_CARD_DB not configured")
        try:
            # Already-exact Stage A cards remain exact with zero duplicate registrations.
            for name in ("Kang Prime", "Doom's Time Platform", "Lux Artillery", "Solar Array"):
                with self.subTest(card=name):
                    rec = db.lookup(name)
                    self.assertIsNotNone(rec)
                    ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
                    self.assertEqual(ir.status, "exact", ir.material_residuals)

            # The controller's library scan now lowers alongside its independent activated ability.
            doctor = db.lookup("The Tenth Doctor", fuzzy=False)
            ir = compile_oracle_card(doctor, capability_registry=self.registry, capability_profile="commander_review")
            self.assertEqual("exact", ir.status, ir.material_residuals)
            attack, travel = ir.faces[0].nodes
            self.assertTrue(attack.lowerable and travel.lowerable)
            self.assertIn("trigger.attack.exile_until_nonland_suspend_three", attack.capability_dependencies)
            self.assertEqual(3, attack.effects[0]["then_time_counters"])
            self.assertEqual("time-travel-3-v1", travel.template_id)
            self.assertFalse(compile_oracle_card(doctor, capability_registry=None).faces[0].nodes[0].exact)

            reveal = db.lookup("Sibylline Soothsayer", fuzzy=False)
            ir = compile_oracle_card(reveal, capability_registry=self.registry, capability_profile="commander_review")
            self.assertEqual("exact", ir.status, ir.material_residuals)
            node, = ir.faces[0].nodes
            self.assertTrue(node.exact and node.lowerable)
            self.assertEqual("permanent.enter.self", node.event)
            self.assertEqual(3, node.effects[0]["with_time_counters"])
            self.assertIn("trigger.enter.reveal_nonland_mana_value_three_suspend", node.capability_dependencies)
            self.assertNotIn(CAP_SUSPEND_EXTERNAL_GRANT, node.capability_dependencies)
            self.assertFalse(compile_oracle_card(reveal, capability_registry=None).faces[0].nodes[0].exact)

            for name, operation, count in (
                ("Clockspinning", "adjust_time_counter_choice", 1),
                ("Jhoira's Timebug", "adjust_time_counter_choice", 1),
                ("Fury Charm", "adjust_time_counters", 1),
                ("Dust of Moments", "adjust_time_counters", 2),
                ("Timecrafting", "adjust_time_counters", 2),
                ("Timebender", "adjust_time_counters", 2),
                ("Amy Pond", "combat_damage_remove_time_counters", 1),
                ("Venser's Diffusion", "return_nonland_or_suspended", 1),
            ):
                with self.subTest(card=name):
                    rec = db.lookup(name, fuzzy=False)
                    self.assertIsNotNone(rec)
                    ir = compile_oracle_card(
                        rec, capability_registry=self.registry, capability_profile="commander_review"
                    )
                    self.assertEqual("exact", ir.status, ir.material_residuals)
                    owners = []
                    for node in ir.faces[0].nodes:
                        self.assertFalse((node.template_id or "").startswith("kw2-suspend-"))
                        self.assertNotIn(CAP_SUSPEND_TIME_COUNTER_MANIPULATION, node.capability_dependencies)
                        effects = list(node.effects)
                        for mode in (node.target_schema or {}).get("modes", {}).values():
                            effects.extend(mode["effects"])
                        owners.extend(node for effect in effects if effect.get("op") == operation)
                    self.assertEqual(count, len(owners), operation)
                    self.assertTrue(all(node.exact and node.lowerable for node in owners))

            # Staged external grants still require their authority.
            for name in (
                "Jhoira of the Ghitu", "The Face of Boe", "Rory Williams",
                "Sinister Concierge", "Alaundo the Seer",
                "The Eleventh Doctor",
            ):
                with self.subTest(card=name):
                    rec = db.lookup(name)
                    self.assertIsNotNone(rec)
                    ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
                    kw_nodes = [n for n in ir.faces[0].nodes if n.template_id and n.template_id.startswith("kw2-suspend-")]
                    self.assertTrue(kw_nodes, f"{name} missing kw2-suspend-* node")
                    self.assertTrue(all(not n.lowerable and not n.exact and CAP_SUSPEND_EXTERNAL_GRANT in n.capability_dependencies for n in kw_nodes))

            # Crew / Storm / Goad stragglers lower cleanly with staged caps.
            for name, expected_prefix, expected_cap in (
                ("Prismari, the Inspiration", "kw2-storm-", CAP_STORM_GRANTED),
                ("Storm, Force of Nature", "kw2-storm-", CAP_STORM_GRANTED),
                ("Sifa Grent", "kw2-goad-", CAP_GOAD_MULTI_TARGET_UP_TO),
            ):
                with self.subTest(card=name):
                    rec = db.lookup(name)
                    self.assertIsNotNone(rec)
                    ir = compile_oracle_card(rec, capability_registry=self.registry, capability_profile="commander_review")
                    kw_nodes = [n for n in ir.faces[0].nodes if n.template_id and n.template_id.startswith(expected_prefix)]
                    self.assertTrue(kw_nodes, f"{name} missing {expected_prefix}* node")
                    self.assertTrue(all(
                        (n.exact if expected_cap == CAP_CREW_ONCE_EACH_TURN else not n.lowerable)
                        and expected_cap in n.capability_dependencies
                        for n in kw_nodes
                    ))
        finally:
            db.close()


if __name__ == "__main__":
    unittest.main()
