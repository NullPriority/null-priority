from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from capability_registry_support import registry_without_cap, build_wired_capability_registry
from card_setup_support import compile_exact_card_and_programs
# Inlined from declarative spec p2_wire_specs/sa_01_14.json
AREX_CAPABILITY = 'trigger.etb.draw_three_optional_put_up_to_three_lands_tapped'
AREX_CAPS = ('quantity_expression.distinct_public_names', 'trigger.etb.draw_three_optional_put_up_to_three_lands_tapped', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
CHEKOV_CAPABILITY = 'replacement.draw.optional_choose_land_or_nonland_reveal_bottom_random'
CHEKOV_CAPS = (CHEKOV_CAPABILITY, "zone.draw.result_generated_ordering",
               "library.select.reveal_until_controller", "zone.change.destination_replacement")
PLANET_KILLER_CAPABILITY = 'trigger.combat_damage.player_self_plus_one_counters_per_land_controlled'
PLANET_KILLER_CAPS = ('counter.producer.fixed_effect', 'trigger.combat_damage.player_self_plus_one_counters_per_land_controlled', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
UHURA_CAPABILITY = 'activated.exile.opponent_top_distinct_lands_free_instant_sorcery_cast_bottom_random'
UHURA_CAPS = ('activated.exile.opponent_top_distinct_lands_free_instant_sorcery_cast_bottom_random', 'activation.mana_cost.static_generic', 'casting.alternative_cost.conditional_zero_mana', 'quantity_expression.distinct_public_names')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_07 import (
    ALREADY_EXACT_CARDS,
    WIRED_FAMILY_CARDS,
    UhuraCastDecision,
    count_differently_named_lands,
    planet_killer_must_attack,
    project_arex_power_toughness,
    resolve_arex_etb,
    resolve_chekov_multidraw,
    resolve_chekov_single_draw,
    resolve_planet_killer_combat_damage_trigger,
    resolve_uhura_activation,
    validate_uhura_free_cast,
)
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Lieutenant Nyota Uhura",
        UHURA_CAPABILITY,
        tuple(c for c in UHURA_CAPS if c != UHURA_CAPABILITY),
    ),
    (
        "Lt. Arex, Ever-Adapting",
        AREX_CAPABILITY,
        tuple(c for c in AREX_CAPS if c != AREX_CAPABILITY),
    ),
    (
        "Pavel Chekov, First Posting",
        CHEKOV_CAPABILITY,
        tuple(c for c in CHEKOV_CAPS if c != CHEKOV_CAPABILITY),
    ),
    (
        "Planet Killer",
        PLANET_KILLER_CAPABILITY,
        tuple(c for c in PLANET_KILLER_CAPS if c != PLANET_KILLER_CAPABILITY),
    ),
)

_WIRED_NODE_IDS: dict[str, tuple[str, ...]] = {
    "Lieutenant Nyota Uhura": ("front:n1",),
    "Lt. Arex, Ever-Adapting": ("front:n3",),
    "Pavel Chekov, First Posting": ("front:n1",),
    "Planet Killer": ("front:n3",),
}


def _registry_with_fragment_caps() -> CapabilityRegistry:
    return build_wired_capability_registry(
        _DEFAULT_REGISTRY_PATH,
        _WIRED_CAP_SPECS,
        official_rules=['602.2', '603.2', '608.2', '614.1'],
        implementation_components=['quorune/compiler/p2_wire_specs/sa_01_14.json', 'quorune.rules.p2_sa_07'],
        summary_template='Dedicated sa-07 lowering for {card_name}.',
        inputs=['oracle text matching canonical sa-07 clause'],
        positive_tests=['test_p2_wire_sa_07_all_wired_cards_exact_with_caps'],
        negative_tests=['test_p2_wire_sa_07_fail_closed_without_cap_or_none'],
        interaction_tests=['test_p2_wire_sa_07_preserves_exact_nodes_and_non_lowerable'],
        multiplayer_tests=['test_p2_wire_sa_07_ruling_uhura_distinct_lands_and_free_cast'],
        privacy_tests=['test_p2_wire_sa_07_ruling_chekov_multidraw_empty_and_no_match'],
        replay_tests=['test_p2_wire_sa_07_all_wired_cards_exact_with_caps'],
        dependency_fail_closed_rationale='Verified by explicit_capabilities_gate in p2_wire_specs/sa_01_14.json.',
    )


class P2WireSA07CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()
        cls.default_reg = load_default_capability_registry()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_p2_wire_sa_07_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source.startswith("p2_wire_specs.sa_01_14:sa-07-")
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(WIRED_FAMILY_CARDS) - {"Lt. Arex, Ever-Adapting", "Pavel Chekov, First Posting"})
        for exact_card in ALREADY_EXACT_CARDS:
            self.assertNotIn(exact_card, claimed)

    def test_p2_wire_sa_07_already_exact_cards_untouched(self) -> None:
        opt = self.db.lookup("Optimization Annex")
        for prof in ("traditional", "commander_duel", "commander_review"):
            ir = compile_oracle_card(opt, capability_registry=self.default_reg, capability_profile=prof)
            self.assertEqual(ir.status, "exact")
            self.assertEqual(ir.material_residuals, ())

        own = self.db.lookup("Own the Day")
        ir_cmd = compile_oracle_card(
            own,
            capability_registry=self.default_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(ir_cmd.status, "exact")
        self.assertEqual(ir_cmd.material_residuals, ())

    def test_p2_wire_sa_07_all_wired_cards_exact_with_caps(self) -> None:
        for card_name in _WIRED_NODE_IDS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                ir, programs = compile_exact_card_and_programs(
                    self, record, registry=self.reg_with_caps,
                    compile_fn=compile_oracle_card, programs_fn=generated_programs,
                )
                self.assertIsInstance(programs, list)
                for prog in programs:
                    self.assertTrue(prog.key)
                    self.assertTrue(prog.oracle_id)
                for face in ir.faces:
                    for node in face.nodes:
                        self.assertTrue(node.exact)
                        self.assertEqual(node.residual_ids, ())

    def test_p2_wire_sa_07_preserves_exact_nodes_and_non_lowerable(self) -> None:
        from quorune.private_hand_entry_model import decode_private_hand_collection
        from quorune.rules.private_hand_entry_shapes import DRAW_THEN_LAND_ENTRY_TEMPLATE

        for card_name, wired_ids in _WIRED_NODE_IDS.items():
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=(self.default_reg if card_name in {"Lt. Arex, Ever-Adapting", "Pavel Chekov, First Posting"}
                                         else self.reg_with_caps),
                    capability_profile="commander_review",
                )
                nodes_by_id = {n.node_id: n for face in ir.faces for n in face.nodes}
                for nid in wired_ids:
                    node = nodes_by_id[nid]
                    if card_name == "Lt. Arex, Ever-Adapting":
                        self.assertEqual("exact", ir.status, ir.material_residuals)
                        self.assertTrue(node.lowerable)
                        self.assertEqual(DRAW_THEN_LAND_ENTRY_TEMPLATE, node.template_id)
                        self.assertEqual("permanent.enter.self", node.event)
                        self.assertEqual(node.text, record.oracle_text[node.span.start:node.span.end])
                        self.assertTrue({AREX_CAPABILITY, "zone.move.private_hand_collection",
                                         "zone.draw.library_to_hand", "trigger.event.normalized_zone_change",
                                         "trigger.placement.apnap"} <= set(node.capability_dependencies))
                        draw, entry = node.effects
                        self.assertEqual({"op": "draw", "player": "$controller", "count": 3, "private": True}, draw)
                        spec = decode_private_hand_collection(entry)
                        self.assertEqual((3, True, ("land",)), (spec.maximum, spec.tapped, spec.query.types_all))
                    elif card_name == "Pavel Chekov, First Posting":
                        self.assertEqual("exact", ir.status, ir.material_residuals)
                        self.assertTrue(node.lowerable)
                        self.assertEqual(("replacement_effect", "battlefield", "draw"),
                                         (node.kind, node.active_zone, node.event))
                        self.assertEqual(record.oracle_text, node.text)
                        self.assertTrue(set(CHEKOV_CAPS) <= set(node.capability_dependencies))
                        program, = generated_programs(self.db, record, capability_registry=self.default_reg,
                                                      capability_profile="commander_review")
                        descriptor, = program.handlers
                        self.assertEqual("replacement.draw.controller_library_random_bottom.v2", descriptor["handler_id"])
                        self.assertEqual("random", descriptor["modification"]["remainder_order"])
                    elif card_name == "Lieutenant Nyota Uhura":
                        self.assertTrue(node.lowerable)
                        self.assertEqual(node.template_id, "opponent-distinct-land-prefix-one-spell-v1")
                        self.assertIn(UHURA_CAPABILITY, node.capability_dependencies)
                    elif card_name == "Planet Killer":
                        self.assertTrue(node.lowerable)
                        self.assertEqual(node.template_id, "fixed-counter-source-combat-damage-player-trigger-v1")
                        self.assertIn(PLANET_KILLER_CAPABILITY, node.capability_dependencies)
                    else:
                        self.assertFalse(node.lowerable)
                if card_name == "Lt. Arex, Ever-Adapting":
                    self.assertTrue(nodes_by_id["front:n1"].lowerable)
                    self.assertTrue(nodes_by_id["front:n2"].lowerable)
                if card_name == "Planet Killer":
                    self.assertTrue(nodes_by_id["front:n1"].lowerable)
                    self.assertTrue(nodes_by_id["front:n2"].lowerable)

    def test_p2_wire_sa_07_fail_closed_without_cap_or_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=registry_without_cap(_DEFAULT_REGISTRY_PATH, cap_id),
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_missing.status, "exact")
                missing_blockers = {
                    b for r in ir_missing.material_residuals for b in r.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", missing_blockers)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                none_blockers = {
                    b for r in ir_none.material_residuals for b in r.blockers
                }
                if card_name == "Lt. Arex, Ever-Adapting":
                    # The generic grammar reports missing mechanics when there is no registry.
                    self.assertTrue(none_blockers)
                else:
                    self.assertIn(f"capability:{cap_id}", none_blockers)


class P2WireSA07RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_07_ruling_uhura_distinct_lands_and_free_cast(self) -> None:
        # Ruling 67564: exact English name uniqueness for lands.
        perms = [
            {"name": "Island", "type_line": "Basic Land — Island"},
            {"name": "Island", "type_line": "Basic Land — Island"},
            {"name": "Breeding Pool", "type_line": "Land — Forest Island"},
            {"name": "Sol Ring", "type_line": "Artifact"},
            {"name": "", "type_line": "Land"},
        ]
        self.assertEqual(count_differently_named_lands(perms), 2)

        # Rulings 67565 & 67566: free cast forbids alt cost, requires mandatory add'l cost, X=0.
        x_spell = {"id": "s1", "name": "Pull from Tomorrow", "type_line": "Instant", "mana_cost": "{X}{U}{U}"}
        self.assertEqual(validate_uhura_free_cast(x_spell, x_value=0), (True, "ok"))
        self.assertEqual(
            validate_uhura_free_cast(x_spell, x_value=3),
            (False, "x_must_be_zero_without_paying_mana_cost"),
        )
        self.assertEqual(
            validate_uhura_free_cast(x_spell, alternative_cost_chosen=True),
            (False, "alternative_cost_forbidden_with_free_cast"),
        )
        self.assertEqual(
            validate_uhura_free_cast(x_spell, mandatory_additional_costs_paid=False),
            (False, "mandatory_additional_cost_required"),
        )

        lib = [
            {"id": "c1", "name": "Lightning Bolt", "type_line": "Instant", "mana_cost": "{R}"},
            {"id": "c2", "name": "Mountain", "type_line": "Basic Land — Mountain"},
            {"id": "c3", "name": "Opt", "type_line": "Instant", "mana_cost": "{U}"},
        ]
        res = resolve_uhura_activation(
            controller="p1",
            target_opponent="p2",
            controller_permanents=perms,
            opponent_library=lib,
            cast_decision=UhuraCastDecision(card_id="c1", optional_additional_costs=("kicker",)),
            seed="seed-1",
        )
        self.assertEqual(res.distinct_land_count, 2)
        self.assertEqual(res.exiled_card_ids, ("c1", "c2"))
        self.assertEqual(res.cast_card_id, "c1")
        self.assertEqual(res.bottom_random_order_ids, ("c2",))
        self.assertEqual(res.remaining_library_ids, ("c3", "c2"))
        self.assertFalse(res.mana_cost_paid)

    def test_p2_wire_sa_07_ruling_arex_cda_all_zones_and_etb(self) -> None:
        # Rulings 26041 & 26042: P/T CDA applies in all zones using exact English land names.
        perms = [
            {"name": "Forest", "type_line": "Basic Land — Forest"},
            {"name": "Forest", "type_line": "Basic Land — Forest"},
            {"name": "Island", "type_line": "Basic Land — Island"},
            {"name": "Command Tower", "type_line": "Land"},
        ]
        for zone in ("battlefield", "hand", "graveyard", "library", "exile", "command"):
            self.assertEqual(project_arex_power_toughness(perms, zone=zone), (3, 3))

        lib = [
            {"id": "d1", "name": "Plains", "type_line": "Basic Land — Plains"},
            {"id": "d2", "name": "Swamp", "type_line": "Basic Land — Swamp"},
            {"id": "d3", "name": "Brainstorm", "type_line": "Instant"},
            {"id": "d4", "name": "Counterspell", "type_line": "Instant"},
        ]
        hand = [
            {"id": "h1", "name": "Forest", "type_line": "Basic Land — Forest"},
        ]
        out = resolve_arex_etb(
            controller="p1",
            library=lib,
            hand=hand,
            chosen_land_ids=("h1", "d1", "d2"),
        )
        self.assertEqual(out.drawn_card_ids, ("d1", "d2", "d3"))
        self.assertEqual(out.lands_put_tapped_ids, ("h1", "d1", "d2"))
        self.assertEqual(out.remaining_hand_ids, ("d3",))
        self.assertEqual(out.remaining_library_ids, ("d4",))
        self.assertTrue(out.enters_tapped)

    def test_p2_wire_sa_07_ruling_chekov_multidraw_empty_and_no_match(self) -> None:
        # Ruling 22611: empty library replacement puts no card in hand and avoids loss.
        empty_replaced = resolve_chekov_single_draw(
            controller="p1", library=(), replace=True, choice="land"
        )
        self.assertTrue(empty_replaced.replaced)
        self.assertIsNone(empty_replaced.card_to_hand_id)
        self.assertFalse(empty_replaced.drew_from_empty_library_loss)

        empty_unreplaced = resolve_chekov_single_draw(
            controller="p1", library=(), replace=False
        )
        self.assertTrue(empty_unreplaced.drew_from_empty_library_loss)

        # Ruling 22612: no card of chosen kind -> no card to hand, library randomized.
        nonland_only = [
            {"id": "n1", "name": "Opt", "type_line": "Instant"},
            {"id": "n2", "name": "Ponder", "type_line": "Sorcery"},
        ]
        no_match = resolve_chekov_single_draw(
            controller="p1", library=nonland_only, replace=True, choice="land", seed="s"
        )
        self.assertIsNone(no_match.card_to_hand_id)
        self.assertTrue(no_match.library_randomized_no_match)
        self.assertEqual(set(no_match.remaining_library_ids), {"n1", "n2"})

        # Ruling 22610: multi-draw applies independently to each draw.
        mixed_lib = [
            {"id": "a", "name": "Opt", "type_line": "Instant"},
            {"id": "b", "name": "Island", "type_line": "Basic Land — Island"},
            {"id": "c", "name": "Forest", "type_line": "Basic Land — Forest"},
            {"id": "d", "name": "Sol Ring", "type_line": "Artifact"},
        ]
        outcomes = resolve_chekov_multidraw(
            controller="p1",
            library=mixed_lib,
            choices=("land", None, "nonland"),
            seed="m",
        )
        self.assertEqual(outcomes[0].card_to_hand_id, "b")
        self.assertEqual(outcomes[0].revealed_ids, ("a", "b"))
        self.assertEqual(outcomes[1].card_to_hand_id, "c")
        self.assertFalse(outcomes[1].replaced)
        self.assertEqual(outcomes[2].card_to_hand_id, "d")

    def test_p2_wire_sa_07_ruling_planet_killer_attack_req_and_counters(self) -> None:
        # Ruling 24117: not forced to attack if tapped, summoning sick, or requires cost.
        self.assertTrue(planet_killer_must_attack())
        self.assertFalse(planet_killer_must_attack(tapped=True))
        self.assertFalse(planet_killer_must_attack(summoning_sick=True))
        self.assertTrue(planet_killer_must_attack(summoning_sick=True, has_haste=True))
        self.assertFalse(planet_killer_must_attack(requires_attack_cost=True))
        self.assertTrue(planet_killer_must_attack(requires_attack_cost=True, cost_already_paid=True))

        res = resolve_planet_killer_combat_damage_trigger(
            damaged_player="p2",
            damaged_player_permanents=[
                {"name": "Plains", "type_line": "Basic Land — Plains"},
                {"name": "Mountain", "type_line": "Basic Land — Mountain"},
                {"name": "Plains", "type_line": "Basic Land — Plains"},
                {"name": "Sol Ring", "type_line": "Artifact"},
            ],
        )
        self.assertEqual(res.damaged_player, "p2")
        self.assertEqual(res.land_count, 3)
        self.assertEqual(res.counters_added, 3)
        self.assertEqual(res.counter_type, "+1/+1")


if __name__ == "__main__":
    unittest.main()
