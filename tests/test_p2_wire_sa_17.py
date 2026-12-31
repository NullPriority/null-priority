from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from capability_registry_support import registry_without_cap_transitive, build_wired_capability_registry
ANCIENT_CORNUCOPIA_CAPABILITY = 'trigger.spell_cast.colored_gain_life_per_color_once_each_turn'
ANCIENT_CORNUCOPIA_CAPS: tuple[str, ...] = ('life.gain.fixed_public_scope', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'trigger.spell_cast.colored_gain_life_per_color_once_each_turn')
GRUFF_TRIPLETS_CAPABILITY = 'trigger.etb_nontoken_copy_two_and_dies_counters_named'
GRUFF_TRIPLETS_CAPS: tuple[str, ...] = ('counter.placement.mixed_controlled_recipients_plus_one', 'token.copy.optional_controlled_set', 'token.creation.fixed_definition', 'trigger.etb_nontoken_copy_two_and_dies_counters_named', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
SPACE_BELEREN_CAPABILITY = 'planeswalker.space_sculptor.sector_abilities'
SPACE_BELEREN_CAPS: tuple[str, ...] = ('activation.loyalty.committed_usage', 'activation.loyalty.positive_counter_cost', 'combat.block.bounded_as_though', 'counter.placement.mixed_controlled_recipients_plus_one', 'permanent.destroy.chosen_type_set', 'planeswalker.space_sculptor.sector_abilities')
VESUVAN_DRIFTER_CAPABILITY = 'trigger.combat_begin.reveal_top_copy_until_eot_with_flying'
VESUVAN_DRIFTER_CAPS: tuple[str, ...] = ('combat.block.flying', 'copy.card.retained_snapshot', 'trigger.combat_begin.reveal_top_copy_until_eot_with_flying', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_17 import (
    ALREADY_EXACT_CARDS,
    FAMILY_CARDS,
    WIRED_CARDS,
    SpaceBelerenState,
    activate_space_beleren_plus_one,
    assign_sectors_sba,
    resolve_ancient_cornucopia_cast,
    resolve_gruff_triplets_dies,
    resolve_gruff_triplets_etb,
    resolve_space_beleren_minus_five,
    resolve_space_beleren_minus_one,
    resolve_vesuvan_drifter_combat_trigger,
    space_beleren_can_block,
    space_beleren_change_controller,
    spell_color_count,
    vesuvan_drifter_can_look_at_top,
)
from p2_wire_compiler_assertions import assert_wire_card_exact
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = (Path(__file__).resolve().parent / "fixtures" / "cap-fragments" / "P2_wire_sa_17_capabilities.json")

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Space Beleren",
        SPACE_BELEREN_CAPABILITY,
        tuple(c for c in SPACE_BELEREN_CAPS if c != SPACE_BELEREN_CAPABILITY),
    ),
    (
        "Vesuvan Drifter",
        VESUVAN_DRIFTER_CAPABILITY,
        tuple(c for c in VESUVAN_DRIFTER_CAPS if c != VESUVAN_DRIFTER_CAPABILITY),
    ),
    (
        "Ancient Cornucopia",
        ANCIENT_CORNUCOPIA_CAPABILITY,
        tuple(c for c in ANCIENT_CORNUCOPIA_CAPS if c != ANCIENT_CORNUCOPIA_CAPABILITY),
    ),
    (
        "Gruff Triplets",
        GRUFF_TRIPLETS_CAPABILITY,
        tuple(c for c in GRUFF_TRIPLETS_CAPS if c != GRUFF_TRIPLETS_CAPABILITY),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    return build_wired_capability_registry(
        _DEFAULT_REGISTRY_PATH,
        _WIRED_CAP_SPECS,
        official_rules=['603.2', '608.2', '613.1f'],
        implementation_components=['quorune.compiler.p2_wire_sa_17', 'quorune.rules.p2_sa_17'],
        summary_template='Dedicated sa-17 lowering for {card_name}.',
        inputs=['oracle text matching canonical sa-17 clause'],
        positive_tests=['test_p2_wire_sa_17_all_cards_exact_with_caps'],
        negative_tests=['test_p2_wire_sa_17_fail_closed_without_caps_or_none'],
        interaction_tests=['test_p2_wire_sa_17_preserves_exact_nodes_untouched'],
        multiplayer_tests=['test_p2_wire_sa_17_ruling_space_beleren_sectors'],
        privacy_tests=['test_p2_wire_sa_17_ruling_vesuvan_drifter_copy_and_peek'],
        replay_tests=['test_p2_wire_sa_17_all_cards_exact_with_caps'],
        dependency_fail_closed_rationale='Verified by explicit_capabilities_gate in p2_wire_sa_17.',
    )


class P2WireSA17CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_p2_wire_sa_17_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_sa_17"
            for name in handler.face_names
        }
        migrated = {"Ancient Cornucopia", "Vesuvan Drifter", "Space Beleren", "Gruff Triplets"}
        self.assertEqual(claimed, set(WIRED_CARDS) - migrated)
        self.assertFalse(any((migrated - {"Space Beleren"}).intersection(h.face_names) for h in handlers))
        self.assertEqual(["quorune.compiler.sector_abilities"],
                         [h.source for h in handlers if "Space Beleren" in h.face_names])
        for card in ALREADY_EXACT_CARDS:
            self.assertNotIn(card, claimed)

    def test_p2_wire_sa_17_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                assert_wire_card_exact(
                    self, record, lambda: compile_oracle_card, lambda: generated_programs,
                )

    def test_p2_wire_sa_17_preserves_exact_nodes_untouched(self) -> None:
        default_reg = load_default_capability_registry()
        # Grove of the Guardian is completely exact without any sa-17 handler.
        grove = self.db.lookup("Grove of the Guardian")
        grove_ir = compile_oracle_card(
            grove,
            capability_registry=default_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(grove_ir.status, "exact")
        self.assertEqual(grove_ir.faces[0].nodes[0].template_id, "activated-mana-fixed-output-v1")
        self.assertEqual(grove_ir.faces[0].nodes[1].template_id, "create-fixed-creature-token-v2")

        # Both activations now resolve through shared owners.
        sooth = compile_oracle_card(
            self.db.lookup("Soothsaying"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(sooth.faces[0].nodes[0].template_id, "fixed-controller-shuffle-v1")
        self.assertTrue(sooth.faces[0].nodes[0].lowerable)

        self.assertEqual(sooth.faces[0].nodes[1].template_id, "announced-controller-top-order-v1")
        self.assertTrue(sooth.faces[0].nodes[1].lowerable)

        drifter = compile_oracle_card(
            self.db.lookup("Vesuvan Drifter"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(drifter.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertEqual(drifter.faces[0].nodes[1].template_id, "look-at-own-library-top-v1")
        flying, look, combat = drifter.faces[0].nodes
        self.assertTrue(all(node.exact and node.lowerable for node in (flying, look, combat)))
        self.assertEqual(
            ("triggered_ability", "battlefield", "step.begin", "fixed-typed-effect-step-trigger-v1"),
            (combat.kind, combat.active_zone, combat.event, combat.template_id),
        )
        self.assertIsNone(combat.target_schema)
        self.assertEqual({"all": [{"field": "step", "op": "eq", "value": "beginning_combat"}]},
                         combat.event_condition)
        offer, = combat.effects
        self.assertEqual("offer_revealed_top_copy", offer["op"])
        self.assertIn(VESUVAN_DRIFTER_CAPABILITY, combat.capability_dependencies)

        corn = compile_oracle_card(
            self.db.lookup("Ancient Cornucopia"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(corn.faces[0].nodes[1].template_id, "activated-mana-fixed-output-v1")

        gain, mana = corn.faces[0].nodes
        self.assertTrue(gain.exact and gain.lowerable and mana.exact and mana.lowerable)
        self.assertEqual(("triggered_ability", "battlefield", "spell.cast", "fixed-optional-cast-spell-color-life-v1"),
                         (gain.kind, gain.active_zone, gain.event, gain.template_id))
        self.assertIn(ANCIENT_CORNUCOPIA_CAPABILITY, gain.capability_dependencies)
        self.assertIn("trigger.usage.once_per_turn_optional_result", gain.capability_dependencies)
        self.assertIsNotNone(gain.trigger_limit)

        gruff = compile_oracle_card(
            self.db.lookup("Gruff Triplets"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(gruff.faces[0].nodes[0].template_id, "printed-keyword-list-v1")

    def test_p2_wire_sa_17_fail_closed_without_caps_or_none(self) -> None:
        from quorune.rules import nontoken_entry_copy, source_death_named_counters

        current = [(name, cap) for name, cap, _ in _WIRED_CAP_SPECS if name != "Gruff Triplets"]
        current.extend([("Gruff Triplets", nontoken_entry_copy.CAPABILITY),
                        ("Gruff Triplets", source_death_named_counters.CAPABILITY),
                        ("Space Beleren", "state.sector.space_sculptor")])
        for card_name, cap_id in current:
            with self.subTest(card=card_name, mode="missing_cap"):
                record = self.db.lookup(card_name)
                reg_missing = registry_without_cap_transitive(_DEFAULT_REGISTRY_PATH, cap_id)
                ir = compile_oracle_card(
                    record,
                    capability_registry=reg_missing,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                blockers = {
                    b for face in ir.faces for res in face.residuals for b in res.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", blockers)

            with self.subTest(card=card_name, mode="registry_none"):
                record = self.db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir.status, "exact")
                blockers = {
                    b for face in ir.faces for res in face.residuals for b in res.blockers
                }
                self.assertIn(f"capability:{cap_id}", blockers)

    def test_p2_wire_sa_17_fragment_schema(self) -> None:
        self.assertTrue(_FRAGMENT_PATH.exists())
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["status"], "ready-to-wire")
        # The archived fragment predates the announced-X migration.
        archived = {row["name"] for row in data["cards"] if row["mode"] == "wired"}
        self.assertEqual(archived, {*WIRED_CARDS, "Soothsaying"})
        self.assertCountEqual([cap["id"] for cap in data["capabilities"]],
                              [*(row[1] for row in _WIRED_CAP_SPECS), "activation.announced_x.look_top_x_reorder"])
        for cap in data["capabilities"]:
            self.assertEqual(cap["status"], "ready-to-wire")
            self.assertEqual(cap["blockers"], [])
            self.assertTrue(cap["tests"])


class P2WireSA17RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_17_ruling_space_beleren_sectors(self) -> None:
        bf = [
            {"object_id": "sb", "name": "Space Beleren", "type_line": "Legendary Planeswalker — Jace", "controller": "p1"},
            {"object_id": "c1", "name": "Bear", "type_line": "Creature — Bear", "controller": "p1"},
            {"object_id": "c2", "name": "Goblin", "type_line": "Creature — Goblin", "controller": "p2"},
            {"object_id": "c3", "name": "Elf", "type_line": "Creature — Elf", "controller": "p3"},
        ]
        state, order = assign_sectors_sba(
            bf,
            SpaceBelerenState(),
            turn_order=("p1", "p2", "p3"),
            choices={"c1": "alpha", "c2": "alpha", "c3": "beta"},
        )
        # Opponents (p2, p3) assign before controller (p1).
        self.assertEqual(order, ("c2", "c3", "c1"))
        # Without +1 activated, blocking across sectors is legal.
        self.assertTrue(
            space_beleren_can_block(state, "c2", "c3", has_space_sculptor_on_battlefield=True)
        )
        # After +1 activated, only same-sector blocking is legal.
        state = activate_space_beleren_plus_one(state, has_space_sculptor_on_battlefield=True)
        self.assertTrue(
            space_beleren_can_block(state, "c1", "c2", has_space_sculptor_on_battlefield=True)
        )
        self.assertFalse(
            space_beleren_can_block(state, "c1", "c3", has_space_sculptor_on_battlefield=True)
        )
        # Controller change preserves sector assignment.
        state = space_beleren_change_controller(state, "c3")
        self.assertEqual(state.sector_of("c3"), "beta")
        # -1 and -5 choose sector on resolution.
        self.assertEqual(resolve_space_beleren_minus_one(bf, state, chosen_sector="alpha"), ("c1", "c2"))
        self.assertEqual(resolve_space_beleren_minus_five(bf, state, chosen_sector="beta"), ("c3",))
        # When Space Beleren leaves battlefield, all assignments are lost and blocking is unrestricted.
        bf_no_sb = [p for p in bf if p["object_id"] != "sb"]
        cleared, cleared_order = assign_sectors_sba(
            bf_no_sb, state, turn_order=("p1", "p2", "p3"), choices={}
        )
        self.assertEqual(cleared.assignments, {})
        self.assertEqual(cleared_order, ())
        self.assertFalse(cleared.blocking_restricted_this_turn)
        self.assertTrue(
            space_beleren_can_block(cleared, "c1", "c3", has_space_sculptor_on_battlefield=False)
        )

    def test_p2_wire_sa_17_ruling_vesuvan_drifter_copy_and_peek(self) -> None:
        hydra = {
            "name": "Hydra Broodmaster",
            "type_line": "Creature — Hydra",
            "mana_cost": "{X}{G}{G}",
            "power": 0,
            "toughness": 0,
        }
        res = resolve_vesuvan_drifter_combat_trigger(hydra, choose_reveal=True)
        self.assertTrue(res.became_copy)
        self.assertEqual(res.copied_name, "Hydra Broodmaster")
        self.assertEqual(res.x_value_in_mana_cost, 0)
        self.assertTrue(res.has_flying)
        self.assertFalse(res.has_look_at_top_ability)
        self.assertEqual(res.duration, "until_end_of_turn")
        # Peek rules.
        self.assertTrue(vesuvan_drifter_can_look_at_top(is_copying_other=False))
        self.assertFalse(vesuvan_drifter_can_look_at_top(is_copying_other=False, in_action_lock=True))
        self.assertFalse(vesuvan_drifter_can_look_at_top(is_copying_other=True))
        self.assertTrue(vesuvan_drifter_can_look_at_top(is_copying_other=True, other_look_effect=True))
        # Non-creature reveal does not copy.
        land = {"name": "Island", "type_line": "Basic Land — Island"}
        self.assertFalse(resolve_vesuvan_drifter_combat_trigger(land, choose_reveal=True).became_copy)

    def test_p2_wire_sa_17_ruling_ancient_cornucopia_colors_and_once(self) -> None:
        self.assertEqual(spell_color_count([]), 0)
        self.assertEqual(spell_color_count(["G", "G", "W"]), 2)
        self.assertEqual(spell_color_count(["W", "U", "B", "R", "G"]), 5)
        # Declining does not consume the once-per-turn gate.
        declined = resolve_ancient_cornucopia_cast(
            spell_colors=["W", "U"], used_this_turn=False, choose_gain=False
        )
        self.assertTrue(declined.triggered)
        self.assertEqual(declined.life_gained, 0)
        self.assertFalse(declined.used_this_turn_after)
        # Accepting gains distinct color count and locks the rest of the turn.
        accepted = resolve_ancient_cornucopia_cast(
            spell_colors=["W", "U", "R"],
            used_this_turn=False,
            choose_gain=True,
            spell_countered_before_resolution=True,
        )
        self.assertTrue(accepted.triggered)
        self.assertEqual(accepted.life_gained, 3)
        self.assertTrue(accepted.used_this_turn_after)
        self.assertTrue(accepted.used_last_known_info)
        # Subsequent spell in same turn does not trigger.
        blocked = resolve_ancient_cornucopia_cast(
            spell_colors=["G"], used_this_turn=True, choose_gain=True
        )
        self.assertFalse(blocked.triggered)
        self.assertEqual(blocked.life_gained, 0)

    def test_p2_wire_sa_17_ruling_gruff_triplets_etb_and_dies(self) -> None:
        nontoken = resolve_gruff_triplets_etb(is_token=False)
        self.assertTrue(nontoken.triggered)
        self.assertEqual(nontoken.tokens_created, 2)
        token = resolve_gruff_triplets_etb(is_token=True)
        self.assertFalse(token.triggered)
        self.assertEqual(token.tokens_created, 0)
        bf = [
            {"object_id": "gt1", "name": "Gruff Triplets", "type_line": "Creature — Satyr Warrior", "controller": "p1"},
            {"object_id": "gt2", "name": "Gruff Triplets", "type_line": "Creature — Satyr Warrior", "controller": "p1"},
            {"object_id": "gt3", "name": "Gruff Triplets", "type_line": "Creature — Satyr Warrior", "controller": "p2"},
            {"object_id": "bear", "name": "Grizzly Bears", "type_line": "Creature — Bear", "controller": "p1"},
        ]
        dies = resolve_gruff_triplets_dies(bf, controller="p1", last_known_power=6)
        self.assertEqual(dies.counters_per_creature, 6)
        self.assertEqual(dies.recipient_ids, ("gt1", "gt2"))
        negative = resolve_gruff_triplets_dies(bf, controller="p1", last_known_power=-2)
        self.assertEqual(negative.counters_per_creature, 0)
