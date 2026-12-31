from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from capability_registry_support import registry_without_cap, build_wired_capability_registry
from wire_assertion_support import assert_p2_handlers_discovered
BATROC_ENTRY_COUNTERS_CAPABILITY = 'replacement.etb.batroc_multikicker_plus_one_counters'
BATROC_ENTRY_COUNTERS_CAPS: tuple[str, ...] = ('casting.multikicker.fixed_mana', 'quantity_expression.multikicker_count', 'replacement.etb.batroc_multikicker_plus_one_counters', 'replacement.multikicker.named_entry_counters')
BATROC_ETB_DAMAGE_CAPABILITY = 'trigger.etb.batroc_damage_power_up_to_x_kicked_targets'
BATROC_ETB_DAMAGE_CAPS: tuple[str, ...] = ('casting.multikicker.fixed_mana', 'quantity_expression.multikicker_count', 'target.cardinality.multikicker_distinct', 'trigger.etb.batroc_damage_power_up_to_x_kicked_targets', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
BLACK_BOLT_LETHAL_VOICE_CAPABILITY = 'trigger.becomes_target.opponent_destroy_nonland_permanent'
BLACK_BOLT_LETHAL_VOICE_CAPS: tuple[str, ...] = ('trigger.becomes_target.opponent_destroy_nonland_permanent', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
CAPTAIN_AMERICA_HERO_ETB_CAPABILITY = 'trigger.etb.other_hero_vigilance_haste_and_plus_one_counters'
CAPTAIN_AMERICA_HERO_ETB_CAPS: tuple[str, ...] = ('continuous.resolution.fixed_characteristics_until_end_of_turn', 'trigger.etb.other_hero_vigilance_haste_and_plus_one_counters', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
CAPTAIN_MARVEL_COPY_COUNTERS_CAPABILITY = 'trigger.counters.copy_non_kree_creature_counters_optional'
CAPTAIN_MARVEL_COPY_COUNTERS_CAPS: tuple[str, ...] = ('counter.placement.mixed_controlled_recipients_plus_one', 'trigger.counters.copy_non_kree_creature_counters_optional', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
CRYSTAL_NONCREATURE_DAMAGE_CAPABILITY = 'trigger.cast.noncreature_damage_each_opponent_spell_colors'
CRYSTAL_NONCREATURE_DAMAGE_CAPS: tuple[str, ...] = ('trigger.cast.noncreature_damage_each_opponent_spell_colors', 'trigger.event.normalized_spell_cast', 'trigger.placement.apnap')
DAMOCLES_BASE_VILLAINOUS_CHOICE_CAPABILITY = 'trigger.combat_damage.villainous_choice_sac_nontoken_or_drain_draw'
DAMOCLES_BASE_VILLAINOUS_CHOICE_CAPS: tuple[str, ...] = ('trigger.combat_damage.villainous_choice_sac_nontoken_or_drain_draw', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_19 import (
    FAMILY_CARDS,
    batroc_entry_plus_one_counters,
    count_spell_colors,
    resolve_batroc_etb_damage,
    resolve_black_bolt_lethal_voice,
    resolve_captain_america_hero_etb,
    resolve_captain_marvel_counter_copy,
    resolve_crystal_noncreature_trigger,
    resolve_damocles_base_villainous_choice,
)
from p2_wire_compiler_assertions import assert_wire_card_exact
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Batroc the Leaper",
        BATROC_ENTRY_COUNTERS_CAPABILITY,
        tuple(c for c in BATROC_ENTRY_COUNTERS_CAPS if c != BATROC_ENTRY_COUNTERS_CAPABILITY),
    ),
    (
        "Batroc the Leaper",
        BATROC_ETB_DAMAGE_CAPABILITY,
        tuple(c for c in BATROC_ETB_DAMAGE_CAPS if c != BATROC_ETB_DAMAGE_CAPABILITY),
    ),
    (
        "Black Bolt, Inhuman King",
        BLACK_BOLT_LETHAL_VOICE_CAPABILITY,
        tuple(c for c in BLACK_BOLT_LETHAL_VOICE_CAPS if c != BLACK_BOLT_LETHAL_VOICE_CAPABILITY),
    ),
    (
        "Captain America, Team Leader",
        CAPTAIN_AMERICA_HERO_ETB_CAPABILITY,
        tuple(c for c in CAPTAIN_AMERICA_HERO_ETB_CAPS if c != CAPTAIN_AMERICA_HERO_ETB_CAPABILITY),
    ),
    (
        "Captain Marvel, Apex Avenger",
        CAPTAIN_MARVEL_COPY_COUNTERS_CAPABILITY,
        tuple(c for c in CAPTAIN_MARVEL_COPY_COUNTERS_CAPS if c != CAPTAIN_MARVEL_COPY_COUNTERS_CAPABILITY),
    ),
    (
        "Crystal, Inhuman Princess",
        CRYSTAL_NONCREATURE_DAMAGE_CAPABILITY,
        tuple(c for c in CRYSTAL_NONCREATURE_DAMAGE_CAPS if c != CRYSTAL_NONCREATURE_DAMAGE_CAPABILITY),
    ),
    (
        "Damocles Base, Sword of Kang",
        DAMOCLES_BASE_VILLAINOUS_CHOICE_CAPABILITY,
        tuple(
            c
            for c in DAMOCLES_BASE_VILLAINOUS_CHOICE_CAPS
            if c != DAMOCLES_BASE_VILLAINOUS_CHOICE_CAPABILITY
        ),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    return build_wired_capability_registry(
        _DEFAULT_REGISTRY_PATH,
        (row for row in _WIRED_CAP_SPECS if row[1] not in {CAPTAIN_AMERICA_HERO_ETB_CAPABILITY, BLACK_BOLT_LETHAL_VOICE_CAPABILITY, CAPTAIN_MARVEL_COPY_COUNTERS_CAPABILITY}),
        official_rules=['603.2', '608.2c', '613.1f'],
        implementation_components=['quorune.compiler.p2_wire_sa_19', 'quorune.rules.p2_sa_19'],
        summary_template='Dedicated sa-19 lowering for {card_name}.',
        inputs=['oracle text matching canonical sa-19 clause'],
        positive_tests=['test_p2_wire_sa_19_all_cards_exact_with_caps'],
        negative_tests=['test_p2_wire_sa_19_fail_closed_without_caps_or_none'],
        interaction_tests=['test_p2_wire_sa_19_preserves_exact_nodes_untouched'],
        multiplayer_tests=['test_p2_wire_sa_19_damocles_and_crystal'],
        privacy_tests=['test_p2_wire_sa_19_batroc_and_black_bolt'],
        replay_tests=['test_p2_wire_sa_19_all_cards_exact_with_caps'],
        dependency_fail_closed_rationale='Verified by explicit_capabilities_gate in p2_wire_sa_19.',
    )


class P2WireSA19CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_p2_wire_sa_19_handlers_discovered(self) -> None:
        assert_p2_handlers_discovered(
            self, discover_p2_face_handlers, "p2_wire_sa_19",
            set(FAMILY_CARDS) - {"Captain America, Team Leader", "Black Bolt, Inhuman King", "Captain Marvel, Apex Avenger"},
        )

    def test_p2_wire_sa_19_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                assert_wire_card_exact(
                    self, record, lambda: compile_oracle_card, lambda: generated_programs,
                )

                if card_name == "Captain America, Team Leader":
                    self._assert_entrant_reward(record)

    def _assert_entrant_reward(self, record) -> None:
        from quorune.replacement.immutable import thaw_value

        self.assertEqual("916cf34a-fd2c-47fe-bebb-f7b52b3dabed", record.oracle_id)
        registry = load_default_capability_registry()
        ir = compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
        node, = ir.faces[0].nodes
        self.assertEqual(("front:n1", 0, 162, 1), (node.node_id, node.span.start, node.span.end, node.span.line))
        self.assertEqual(record.oracle_text, node.text)
        self.assertTrue(node.exact and node.lowerable)
        self.assertEqual("fixed-counter-subtype-entry-trigger-v1", node.template_id)
        program, = generated_programs(
            self.db, record, capability_registry=registry, capability_profile="commander_review",
        )
        condition = {"all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "subtypes", "op": "contains_any", "value": ["hero"]},
            {"field": "card", "op": "ne", "value": "$source.ref"},
        ]}
        expected = [
            {"op": "grant_keyword_until_end_of_turn", "card": "$event.entry_object", "keyword": "Vigilance"},
            {"op": "grant_keyword_until_end_of_turn", "card": "$event.entry_object", "keyword": "Haste"},
            {"op": "place_counters", "source": "$source", "card": "$event.entry_object",
             "counter": "+1/+1", "amount": 1},
            {"op": "place_counters", "source": "$source", "card": "$source.zone_object",
             "counter": "+1/+1", "amount": 1},
        ]
        for row in (node, program):
            self.assertEqual(("permanent.enter", "battlefield"), (row.event, row.active_zone))
            self.assertIn(CAPTAIN_AMERICA_HERO_ETB_CAPABILITY, row.capability_dependencies)
            self.assertIsNone(row.target_schema)
            self.assertEqual(condition, thaw_value(row.event_condition))
            self.assertEqual(expected, [thaw_value(effect) for effect in row.effects])
        self.assertIsNone(program.cost_schema)
        self.assertFalse(program.handlers)

    def test_p2_wire_sa_19_preserves_exact_nodes_untouched(self) -> None:
        batroc_nodes = {
            n.node_id: n
            for n in compile_oracle_card(
                self.db.lookup("Batroc the Leaper"),
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            ).faces[0].nodes
        }
        self.assertEqual(batroc_nodes["front:n1"].template_id, "fixed-mana-multikicker-v1")
        self.assertTrue(batroc_nodes["front:n1"].lowerable)
        self.assertEqual(batroc_nodes["front:n2"].template_id, "p2-sa-19-batroc-entry-counters-v1")
        self.assertFalse(batroc_nodes["front:n2"].lowerable)
        self.assertEqual(batroc_nodes["front:n3"].template_id, "p2-sa-19-batroc-etb-damage-v1")
        self.assertFalse(batroc_nodes["front:n3"].lowerable)

        black_bolt_nodes = {
            n.node_id: n
            for n in compile_oracle_card(
                self.db.lookup("Black Bolt, Inhuman King"),
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            ).faces[0].nodes
        }
        self.assertEqual(black_bolt_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(black_bolt_nodes["front:n1"].lowerable)
        self.assertEqual(
            black_bolt_nodes["front:n2"].template_id,
            "fixed-typed-effect-controller-spell-cast-trigger-v1",
        )
        self.assertTrue(black_bolt_nodes["front:n2"].lowerable)
        self.assertEqual(
            black_bolt_nodes["front:n3"].template_id,
            "opposing-announcement-controller-nonland-destroy-v1",
        )
        self.assertTrue(black_bolt_nodes["front:n3"].lowerable)
        self.assertEqual("object.became_target", black_bolt_nodes["front:n3"].event)
        self.assertEqual("$context.stack_controller", black_bolt_nodes["front:n3"].target_schema["controller_seat"])

        cap_marvel_nodes = {
            n.node_id: n
            for n in compile_oracle_card(
                self.db.lookup("Captain Marvel, Apex Avenger"),
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            ).faces[0].nodes
        }
        self.assertEqual(cap_marvel_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(cap_marvel_nodes["front:n1"].lowerable)
        self.assertEqual(
            cap_marvel_nodes["front:n2"].template_id,
            "fixed-counter-placement-copy-optional-v1",
        )
        self.assertTrue(cap_marvel_nodes["front:n2"].lowerable)
        self.assertEqual("counter.put", cap_marvel_nodes["front:n2"].event)

        crystal_nodes = {
            n.node_id: n
            for n in compile_oracle_card(
                self.db.lookup("Crystal, Inhuman Princess"),
                capability_registry=self.reg_with_caps,
                capability_profile="traditional",
            ).faces[0].nodes
        }
        self.assertEqual(crystal_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(crystal_nodes["front:n1"].lowerable)
        self.assertEqual(crystal_nodes["front:n3"].template_id, "activated-mana-fixed-output-v1")
        self.assertTrue(crystal_nodes["front:n3"].lowerable)
        self.assertEqual(
            crystal_nodes["front:n2"].template_id,
            "p2-sa-19-crystal-noncreature-damage-v1",
        )
        self.assertFalse(crystal_nodes["front:n2"].lowerable)

        damocles_nodes = {
            n.node_id: n
            for n in compile_oracle_card(
                self.db.lookup("Damocles Base, Sword of Kang"),
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            ).faces[0].nodes
        }
        self.assertEqual(damocles_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(damocles_nodes["front:n1"].lowerable)
        self.assertEqual(damocles_nodes["front:n3"].template_id, "ordinary-crew-activation-v1")
        self.assertTrue(damocles_nodes["front:n3"].lowerable)
        self.assertEqual(
            damocles_nodes["front:n2"].template_id,
            "p2-sa-19-damocles-base-villainous-choice-v1",
        )
        self.assertFalse(damocles_nodes["front:n2"].lowerable)

    def test_p2_wire_sa_19_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, cap_id=cap_id):
                record = self.db.lookup(card_name)
                reg_missing = registry_without_cap(_DEFAULT_REGISTRY_PATH, cap_id)
                profile = "traditional" if cap_id == CRYSTAL_NONCREATURE_DAMAGE_CAPABILITY else "commander_review"
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=reg_missing,
                    capability_profile=profile,
                )
                self.assertNotEqual(ir_missing.status, "exact")
                missing_blockers = {
                    b for r in ir_missing.material_residuals for b in r.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", missing_blockers)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile=profile,
                )
                self.assertNotEqual(ir_none.status, "exact")
                none_blockers = {
                    b for r in ir_none.material_residuals for b in r.blockers
                }
                self.assertIn(f"capability:{cap_id}", none_blockers)


class P2WireSA19RulesTests(unittest.TestCase):
    def test_p2_wire_sa_19_batroc_and_black_bolt(self) -> None:
        self.assertEqual(batroc_entry_plus_one_counters(0), 0)
        self.assertEqual(batroc_entry_plus_one_counters(3), 3)
        res = resolve_batroc_etb_damage(times_kicked=2, power=4, target_ids=["p2", "c1"])
        self.assertEqual(res.damage_per_target, 4)
        self.assertEqual(res.targets, ("p2", "c1"))
        with self.assertRaises(ValueError):
            resolve_batroc_etb_damage(times_kicked=1, power=3, target_ids=["p2", "c1"])

        self_target = resolve_black_bolt_lethal_voice(
            source_controller="p1",
            black_bolt_controller="p1",
        )
        self.assertFalse(self_target.triggered)
        opp_target = resolve_black_bolt_lethal_voice(
            source_controller="p2",
            black_bolt_controller="p1",
            target_permanent={"object_id": "sol", "controller": "p2", "type_line": "Artifact"},
        )
        self.assertTrue(opp_target.triggered)
        self.assertEqual(opp_target.destroyed_id, "sol")
        with self.assertRaises(ValueError):
            resolve_black_bolt_lethal_voice(
                source_controller="p2",
                black_bolt_controller="p1",
                target_permanent={"object_id": "island", "controller": "p2", "type_line": "Basic Land — Island"},
            )

    def test_p2_wire_sa_19_captain_america_and_captain_marvel(self) -> None:
        self_etb = resolve_captain_america_hero_etb(
            entering_permanent={"object_id": "cap", "controller": "p1", "type_line": "Legendary Creature — Human Soldier Hero"},
            captain_america_id="cap",
            controller="p1",
        )
        self.assertFalse(self_etb.triggered)
        hero_etb = resolve_captain_america_hero_etb(
            entering_permanent={"object_id": "spidey", "controller": "p1", "type_line": "Creature — Spider Hero"},
            captain_america_id="cap",
            controller="p1",
        )
        self.assertTrue(hero_etb.triggered)
        self.assertEqual(hero_etb.granted_keywords_eot, ("vigilance", "haste"))
        self.assertEqual(hero_etb.counters_on_hero, 1)
        self.assertEqual(hero_etb.counters_on_captain_america, 1)

        kree_res = resolve_captain_marvel_counter_copy(
            actor="p1",
            controller="p1",
            target_creature={"object_id": "kree1", "type_line": "Creature — Kree Soldier"},
            captain_marvel_id="cm",
            counters_put={"+1/+1": 2},
        )
        self.assertFalse(kree_res.triggered)
        non_kree_res = resolve_captain_marvel_counter_copy(
            actor="p1",
            controller="p1",
            target_creature={"object_id": "hero1", "type_line": "Creature — Human Hero"},
            captain_marvel_id="cm",
            counters_put={"+1/+1": 2, "shield": 1},
        )
        self.assertTrue(non_kree_res.triggered)
        self.assertEqual(non_kree_res.copied_counters, (("+1/+1", 2), ("shield", 1)))

    def test_p2_wire_sa_19_damocles_and_crystal(self) -> None:
        self.assertEqual(count_spell_colors(["R", "G", "U", "r"]), 3)
        creature_cast = resolve_crystal_noncreature_trigger(
            spell_card_types=["Creature"],
            spell_colors=["R", "G"],
            opponents=["p2", "p3"],
        )
        self.assertFalse(creature_cast.triggered)
        noncreature_cast = resolve_crystal_noncreature_trigger(
            spell_card_types=["Instant"],
            spell_colors=["R", "U", "W"],
            opponents=["p2", "p3"],
        )
        self.assertTrue(noncreature_cast.triggered)
        self.assertEqual(noncreature_cast.damage_per_opponent, 3)
        self.assertEqual(noncreature_cast.damage_by_opponent, (("p2", 3), ("p3", 3)))

        sac_res = resolve_damocles_base_villainous_choice(
            choice="sacrifice",
            defender="p2",
            battlefield=[
                {"object_id": "tok", "controller": "p2", "type_line": "Creature — Servo", "is_token": True},
                {"object_id": "real", "controller": "p2", "type_line": "Creature — Human", "is_token": False},
            ],
            sacrifice_id="real",
        )
        self.assertEqual(sac_res.sacrificed_id, "real")
        self.assertEqual(sac_res.defender_life_loss, 0)
        self.assertEqual(sac_res.controller_cards_drawn, 0)

        empty_sac = resolve_damocles_base_villainous_choice(
            choice="sacrifice",
            defender="p2",
            battlefield=[
                {"object_id": "tok", "controller": "p2", "type_line": "Creature — Servo", "is_token": True},
            ],
            sacrifice_id=None,
        )
        self.assertIsNone(empty_sac.sacrificed_id)

        drain_res = resolve_damocles_base_villainous_choice(
            choice="lose_life_draw",
            defender="p2",
            battlefield=[],
        )
        self.assertEqual(drain_res.defender_life_loss, 2)
        self.assertEqual(drain_res.controller_cards_drawn, 2)
