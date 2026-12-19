from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Migrated to quorune/compiler/p2_wire_specs/sa_29_42.json:
JEGANTHA_COMPANION_CAPABILITY = 'setup.commander.companion_unique_mana_symbols'
JEGANTHA_COMPANION_CAPS: tuple[str, ...] = (
    'mana.spend.noncast_payment',
    'setup.commander.companion_role_ban',
    'setup.commander.companion_unique_mana_symbols',
)
JEGANTHA_MANA_CAPABILITY = 'mana.activated.wubrg_no_generic_spend'
JEGANTHA_MANA_CAPS: tuple[str, ...] = (
    'mana.activated.fixed_output',
    'mana.activated.restricted_fixed_output',
    'mana.activated.typed_spend_rules',
    'mana.activated.wubrg_no_generic_spend',
)
NECROSKITTER_CAPABILITY = 'trigger.dies.opponent_minus_one_counter_reanimate'
NECROSKITTER_CAPS: tuple[str, ...] = (
    'trigger.dies.opponent_minus_one_counter_reanimate',
    'trigger.event.counter_qualified_zone_change',
    'trigger.event.normalized_zone_change',
    'trigger.placement.apnap',
)
PUCAS_COVENANT_CAPABILITY = 'trigger.dies.controlled_with_counter_return_permanent_mv_le'
PUCAS_COVENANT_CAPS: tuple[str, ...] = (
    'trigger.dies.controlled_with_counter_return_permanent_mv_le',
    'trigger.event.counter_qualified_zone_change',
    'trigger.event.normalized_zone_change',
    'trigger.placement.apnap',
    'trigger.usage.once_per_turn_optional_result',
)
REAPER_CAPABILITY = 'trigger.dies.opponent_minus_one_counter_reanimate_once_per_turn'
REAPER_CAPS: tuple[str, ...] = (
    'trigger.dies.opponent_minus_one_counter_reanimate_once_per_turn',
    'trigger.event.counter_qualified_zone_change',
    'trigger.event.normalized_zone_change',
    'trigger.placement.apnap',
    'trigger.usage.once_per_turn_optional_result',
)
SLITHERMUSE_CAPABILITY = 'trigger.ltb.choose_opponent_draw_hand_difference'
SLITHERMUSE_CAPS: tuple[str, ...] = (
    'trigger.event.normalized_card_draw',
    'trigger.event.normalized_zone_change',
    'trigger.ltb.choose_opponent_draw_hand_difference',
    'trigger.placement.apnap',
)
SUBTERFUGE_CAPABILITY = 'trigger.etb.grant_flying_and_combat_damage_draw_eot'
SUBTERFUGE_CAPS: tuple[str, ...] = (
    'combat.block.flying',
    'target.revalidate_resolution',
    'trigger.etb.grant_flying_and_combat_damage_draw_eot',
    'trigger.event.normalized_card_draw',
    'trigger.event.normalized_zone_change',
    'trigger.placement.apnap',
)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_42 import (
    FAMILY_CARDS,
    jegantha_companion_deck_legal,
    jegantha_companion_special_action_legal,
    jegantha_mana_can_pay_symbol,
    jegantha_mana_output,
    permanent_card_mana_value_in_graveyard,
    resolve_necroskitter_dies_trigger,
    resolve_pucas_covenant_dies_trigger,
    resolve_reaper_dies_trigger,
    resolve_slithermuse_ltb_trigger,
    resolve_subterfuge_combat_damage_draw,
    resolve_subterfuge_etb_trigger,
)

_PINNED_DB = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_42_capabilities.json"
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    (
        "Jegantha, the Wellspring",
        JEGANTHA_COMPANION_CAPABILITY,
        tuple(c for c in JEGANTHA_COMPANION_CAPS if c != JEGANTHA_COMPANION_CAPABILITY),
    ),
    (
        "Jegantha, the Wellspring",
        JEGANTHA_MANA_CAPABILITY,
        tuple(c for c in JEGANTHA_MANA_CAPS if c != JEGANTHA_MANA_CAPABILITY),
    ),
    (
        "Necroskitter",
        NECROSKITTER_CAPABILITY,
        tuple(c for c in NECROSKITTER_CAPS if c != NECROSKITTER_CAPABILITY),
    ),
    (
        "Puca's Covenant",
        PUCAS_COVENANT_CAPABILITY,
        tuple(c for c in PUCAS_COVENANT_CAPS if c != PUCAS_COVENANT_CAPABILITY),
    ),
    (
        "Slithermuse",
        SLITHERMUSE_CAPABILITY,
        tuple(c for c in SLITHERMUSE_CAPS if c != SLITHERMUSE_CAPABILITY),
    ),
    (
        "Subterfuge",
        SUBTERFUGE_CAPABILITY,
        tuple(c for c in SUBTERFUGE_CAPS if c != SUBTERFUGE_CAPABILITY),
    ),
    (
        "The Reaper, King No More",
        REAPER_CAPABILITY,
        tuple(c for c in REAPER_CAPS if c != REAPER_CAPABILITY),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = json.loads(_DEFAULT_REGISTRY_PATH.read_text(encoding="utf-8"))
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": ["603.2", "608.2c", "613.1f"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_42",
                    "quorune.rules.p2_sa_42",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-42 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-42 clause"],
                    "outputs": ["exact non-lowerable OracleNode gated on capability closure"],
                    "exclusions": ["non-matching oracle text or untrusted capability"],
                },
                "required_evidence": [
                    "positive",
                    "negative",
                    "interaction",
                    "multiplayer",
                    "privacy",
                    "replay",
                ],
                "positive_tests": ["test_p2_wire_sa_42_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_42_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_42_preserves_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_42_ruling_slithermuse_ltb_draw"],
                "privacy_tests": ["test_p2_wire_sa_42_ruling_pucas_covenant_graveyard_mv"],
                "replay_tests": ["test_p2_wire_sa_42_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_42.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_without_cap(cap_id: str) -> CapabilityRegistry:
    raw = json.loads(_DEFAULT_REGISTRY_PATH.read_text(encoding="utf-8"))
    raw["capabilities"] = [entry for entry in raw["capabilities"] if entry["id"] != cap_id]
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA42CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_42_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_sa_42"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_sa_42_all_cards_exact_with_caps(self) -> None:
        for card_name in FAMILY_CARDS:
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertEqual(ir.status, "exact")
                self.assertEqual(ir.material_residuals, ())
                programs = generated_programs(
                    self.db,
                    record,
                    capability_registry=self.reg_with_caps,
                    capability_profile="commander_review",
                )
                self.assertIsInstance(programs, list)
                for prog in programs:
                    self.assertTrue(prog.key)
                    self.assertTrue(prog.oracle_id)
                for face in ir.faces:
                    for node in face.nodes:
                        self.assertTrue(node.exact)
                        self.assertEqual(
                            node.capability_dependencies,
                            tuple(sorted(node.capability_dependencies)),
                        )

    def test_p2_wire_sa_42_preserves_exact_nodes(self) -> None:
        necro_ir = compile_oracle_card(
            self.db.lookup("Necroskitter"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        necro_nodes = {n.node_id: n for n in necro_ir.faces[0].nodes}
        self.assertEqual(necro_nodes["front:n1"].template_id, "printed-keyword-list-v1")
        self.assertTrue(necro_nodes["front:n1"].lowerable)
        self.assertEqual(necro_nodes["front:n2"].template_id, "p2-sa-42-necroskitter-dies-reanimate-v1")
        self.assertFalse(necro_nodes["front:n2"].lowerable)

        slither_ir = compile_oracle_card(
            self.db.lookup("Slithermuse"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        slither_nodes = {n.node_id: n for n in slither_ir.faces[0].nodes}
        self.assertEqual(slither_nodes["front:n2:evoke"].template_id, "fixed-mana-evoke-v2")
        self.assertTrue(slither_nodes["front:n2:evoke"].lowerable)
        self.assertEqual(slither_nodes["front:n1"].template_id, "p2-sa-42-slithermuse-ltb-draw-v1")
        self.assertFalse(slither_nodes["front:n1"].lowerable)

        sub_ir = compile_oracle_card(
            self.db.lookup("Subterfuge"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        sub_nodes = {n.node_id: n for n in sub_ir.faces[0].nodes}
        self.assertEqual(sub_nodes["front:n2"].template_id, "fixed-encore-activation-v1")
        self.assertTrue(sub_nodes["front:n2"].lowerable)
        self.assertEqual(sub_nodes["front:n1"].template_id, "p2-sa-42-subterfuge-etb-grant-v1")
        self.assertFalse(sub_nodes["front:n1"].lowerable)

        reaper_ir = compile_oracle_card(
            self.db.lookup("The Reaper, King No More"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        reaper_nodes = {n.node_id: n for n in reaper_ir.faces[0].nodes}
        self.assertEqual(reaper_nodes["front:n1"].template_id, "place-fixed-counter-target-set-2-creature-v1")
        self.assertTrue(reaper_nodes["front:n1"].lowerable)
        self.assertEqual(reaper_nodes["front:n2"].template_id, "p2-sa-42-reaper-dies-reanimate-v1")
        self.assertFalse(reaper_nodes["front:n2"].lowerable)

    def test_p2_wire_sa_42_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, cap=cap_id):
                record = self.db.lookup(card_name)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=_registry_without_cap(cap_id),
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_missing.status, "exact")
                blockers_missing = {
                    blocker
                    for face in ir_missing.faces
                    for res in face.residuals
                    for blocker in res.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                self.assertNotEqual(ir_none.status, "exact")
                blockers_none = {
                    blocker
                    for face in ir_none.faces
                    for res in face.residuals
                    for blocker in res.blockers
                }
                self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_sa_42_fragment_metadata_matches_specs(self) -> None:
        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["status"], "ready-to-wire")
        cap_ids = {entry["id"] for entry in fragment["capabilities"]}
        self.assertEqual(cap_ids, {cap_id for _card, cap_id, _deps in _WIRED_CAP_SPECS})
        for entry in fragment["capabilities"]:
            self.assertEqual(entry["status"], "ready-to-wire")
            self.assertEqual(entry["blockers"], [])


class P2WireSA42RulingsTests(unittest.TestCase):
    def test_p2_wire_sa_42_ruling_jegantha_companion_and_mana(self) -> None:
        ok = jegantha_companion_deck_legal(
            [
                {"name": "Lightning Bolt", "mana_cost": "{R}"},
                {"name": "Growth Spiral", "mana_cost": "{G}{U}"},
                {"name": "Manamorphose", "mana_cost": "{1}{R/G}"},
            ]
        )
        self.assertTrue(ok.legal)
        bad_x = jegantha_companion_deck_legal([{"name": "Chalice", "mana_cost": "{X}{X}{R}"}])
        self.assertFalse(bad_x.legal)
        self.assertEqual(bad_x.duplicate_symbol, "{X}")
        bad_hybrid = jegantha_companion_deck_legal(
            [{"name": "Burning-Tree Emissary", "mana_cost": "{R/G}{R/G}"}]
        )
        self.assertFalse(bad_hybrid.legal)
        self.assertEqual(bad_hybrid.duplicate_symbol, "{R/G}")

        self.assertTrue(
            jegantha_companion_special_action_legal(
                is_main_phase=True,
                is_active_player=True,
                stack_empty=True,
                already_taken=False,
                in_sideboard=True,
                can_pay_generic_3=True,
            )
        )
        self.assertFalse(
            jegantha_companion_special_action_legal(
                is_main_phase=True,
                is_active_player=True,
                stack_empty=True,
                already_taken=True,
                in_sideboard=True,
                can_pay_generic_3=True,
            )
        )

        self.assertEqual(jegantha_mana_output(), ("W", "U", "B", "R", "G"))
        self.assertTrue(jegantha_mana_can_pay_symbol("{W}"))
        self.assertTrue(jegantha_mana_can_pay_symbol("{C}"))
        self.assertFalse(jegantha_mana_can_pay_symbol("{1}"))
        self.assertFalse(jegantha_mana_can_pay_symbol("{X}"))
        self.assertTrue(jegantha_mana_can_pay_symbol("{2/W}", hybrid_choice="W"))
        self.assertFalse(jegantha_mana_can_pay_symbol("{2/W}", hybrid_choice="2"))
        self.assertTrue(jegantha_mana_can_pay_symbol("{R/G}", hybrid_choice="G"))

    def test_p2_wire_sa_42_ruling_necroskitter_and_reaper_dies_triggers(self) -> None:
        # Owner differs from controller; returns with 0 -1/-1 counters regardless of count.
        res = resolve_necroskitter_dies_trigger(
            controller="p1",
            last_known_controller="p2",
            minus_one_counters=3,
            is_token=False,
            owner="p1",
            accepted=True,
        )
        self.assertTrue(res.returned_to_battlefield)
        self.assertEqual(res.new_controller, "p1")
        self.assertEqual(res.returned_minus_one_counters, 0)

        tok = resolve_necroskitter_dies_trigger(
            controller="p1",
            last_known_controller="p2",
            minus_one_counters=1,
            is_token=True,
            owner="p2",
            accepted=True,
        )
        self.assertTrue(tok.triggered)
        self.assertFalse(tok.returned_to_battlefield)

        # Reaper once-per-turn: declining does not consume; returning consumes.
        declined = resolve_reaper_dies_trigger(
            controller="p1",
            last_known_controller="p2",
            minus_one_counters=1,
            is_token=False,
            owner="p2",
            accepted=False,
            already_used_this_turn=False,
        )
        self.assertFalse(declined.consumed_once_per_turn)

        used = resolve_reaper_dies_trigger(
            controller="p1",
            last_known_controller="p2",
            minus_one_counters=1,
            is_token=False,
            owner="p2",
            accepted=True,
            already_used_this_turn=False,
        )
        self.assertTrue(used.returned_to_battlefield)
        self.assertTrue(used.consumed_once_per_turn)

        blocked = resolve_reaper_dies_trigger(
            controller="p1",
            last_known_controller="p2",
            minus_one_counters=1,
            is_token=False,
            owner="p2",
            accepted=True,
            already_used_this_turn=True,
        )
        self.assertFalse(blocked.returned_to_battlefield)
        self.assertEqual(blocked.reason, "once_per_turn_already_used")

    def test_p2_wire_sa_42_ruling_pucas_covenant_graveyard_mv(self) -> None:
        self.assertEqual(permanent_card_mana_value_in_graveyard("{X}{G}"), 1)
        self.assertEqual(permanent_card_mana_value_in_graveyard("{X}{X}"), 0)
        res = resolve_pucas_covenant_dies_trigger(
            controller="p1",
            dying_card_id="c1",
            dying_controller="p1",
            total_counters=1,
            target_card={
                "id": "c2",
                "zone": "graveyard",
                "owner": "p1",
                "type_line": "Creature — Hydra",
                "mana_cost": "{X}{G}",
            },
            accepted=True,
            already_used_this_turn=False,
        )
        self.assertTrue(res.consumed_once_per_turn)
        self.assertEqual(res.returned_card_id, "c2")
        self.assertEqual(res.destination_zone, "hand")

        with self.assertRaises(ValueError):
            resolve_pucas_covenant_dies_trigger(
                controller="p1",
                dying_card_id="c1",
                dying_controller="p1",
                total_counters=2,
                target_card={
                    "id": "c1",
                    "zone": "graveyard",
                    "owner": "p1",
                    "type_line": "Creature — Elf",
                    "mana_cost": "{G}",
                },
                accepted=True,
                already_used_this_turn=False,
            )

    def test_p2_wire_sa_42_ruling_slithermuse_ltb_draw(self) -> None:
        draw = resolve_slithermuse_ltb_trigger(
            controller="p1",
            chosen_opponent="p2",
            opponent_hand_size=6,
            controller_hand_size=2,
            legal_opponents=("p2", "p3"),
        )
        self.assertEqual(draw.cards_to_draw, 4)
        self.assertTrue(draw.locked_at_resolution)

        zero = resolve_slithermuse_ltb_trigger(
            controller="p1",
            chosen_opponent="p3",
            opponent_hand_size=1,
            controller_hand_size=5,
            legal_opponents=("p2", "p3"),
        )
        self.assertEqual(zero.cards_to_draw, 0)

    def test_p2_wire_sa_42_ruling_subterfuge_etb_grant(self) -> None:
        grant = resolve_subterfuge_etb_trigger(
            target_creature_id="cre-1",
            target_zone="battlefield",
        )
        self.assertEqual(grant.granted_keywords, ("flying",))
        self.assertTrue(grant.granted_combat_damage_draw)
        self.assertEqual(grant.duration, "until_end_of_turn")
        self.assertEqual(
            resolve_subterfuge_combat_damage_draw(
                granted_active=True, combat_damage_to_player=3
            ),
            3,
        )
        self.assertEqual(
            resolve_subterfuge_combat_damage_draw(
                granted_active=False, combat_damage_to_player=3
            ),
            0,
        )
