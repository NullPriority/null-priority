from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_sa_54 to p2_wire_specs/sa_43_56.json.
import json as _sa_json
from pathlib import Path as _sa_Path

_SA_SPEC_HANDLERS = {h["handler_id"]: h for h in _sa_json.loads((_sa_Path(__file__).resolve().parent.parent / "quorune" / "compiler" / "p2_wire_specs" / "sa_43_56.json").read_text(encoding="utf-8"))["handlers"]}
BIOVISIONARY_WIN_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-54-biovisionary"]["nodes"][0]["capability_deps"])
BIOVISIONARY_WIN_DEPS = ('trigger.placement.apnap',)
GOND_GATE_MANA_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-54-gond-gate"]["nodes"][1]["capability_deps"])
GOND_GATE_MANA_DEPS = ('mana.activated.fixed_output',)
GOND_GATE_UNTAPPED_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-54-gond-gate"]["nodes"][0]["capability_deps"])
GOND_GATE_UNTAPPED_DEPS = ('zone.change.destination_replacement',)
HAPPILY_EVER_AFTER_WIN_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-54-happily-ever-after"]["nodes"][0]["capability_deps"])
HAPPILY_EVER_AFTER_WIN_DEPS = ('quantity_expression.player_half_starting_life_threshold', 'trigger.placement.apnap')
MAZES_END_ACTIVATE_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-54-maze-s-end"]["nodes"][0]["capability_deps"])
MAZES_END_ACTIVATE_DEPS = ('activation.source_zone_change.owner_hand', 'zone.change.destination_replacement')
SAHEELI_COMBAT_COPY_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-54-saheeli-radiant-creator"]["nodes"][0]["capability_deps"])
SAHEELI_COMBAT_COPY_DEPS = ('cost.energy.fixed_resolution_payment', 'token.creation.fixed_copy', 'token.creation.fixed_haste_then_cleanup', 'trigger.placement.apnap', 'trigger.reflexive.fixed_action_result')
WIZENED_MENTOR_TRIGGER_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-54-wizened-mentor"]["nodes"][0]["capability_deps"])
WIZENED_MENTOR_TRIGGER_DEPS = ('token.creation.fixed_definition', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'trigger.usage.once_per_turn')
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_54 import (
    CAPABILITY_BIOVISIONARY_WIN,
    CAPABILITY_GOND_GATE_MANA,
    CAPABILITY_GOND_GATE_UNTAPPED,
    CAPABILITY_HAPPILY_EVER_AFTER_WIN,
    CAPABILITY_MAZES_END_ACTIVATE,
    CAPABILITY_SAHEELI_COMBAT_COPY,
    CAPABILITY_WIZENED_MENTOR_TRIGGER,
    FAMILY_CARDS,
    check_biovisionary_end_step,
    check_happily_ever_after_upkeep,
    evaluate_wizened_mentor_trigger,
    gond_gate_producible_colors,
    resolve_mazes_end_activation,
    resolve_saheeli_combat_copy,
    should_gate_enter_untapped,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_NEW_CAPS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "Saheeli, Radiant Creator",
        CAPABILITY_SAHEELI_COMBAT_COPY,
        SAHEELI_COMBAT_COPY_DEPS,
        ("107.14", "122.1", "603.12", "702.10", "707.2", "707.9a", "707.9b"),
    ),
    (
        "Wizened Mentor",
        CAPABILITY_WIZENED_MENTOR_TRIGGER,
        WIZENED_MENTOR_TRIGGER_DEPS,
        ("111.1", "602.2", "603.2", "603.2g", "605.1a"),
    ),
    (
        "Biovisionary",
        CAPABILITY_BIOVISIONARY_WIN,
        BIOVISIONARY_WIN_DEPS,
        ("104.2b", "201.1", "513.1", "603.4"),
    ),
    (
        "Gond Gate",
        CAPABILITY_GOND_GATE_UNTAPPED,
        GOND_GATE_UNTAPPED_DEPS,
        ("205.3i", "614.1c", "614.12"),
    ),
    (
        "Gond Gate",
        CAPABILITY_GOND_GATE_MANA,
        GOND_GATE_MANA_DEPS,
        ("105.1", "205.3i", "605.1a"),
    ),
    (
        "Happily Ever After",
        CAPABILITY_HAPPILY_EVER_AFTER_WIN,
        HAPPILY_EVER_AFTER_WIN_DEPS,
        ("104.2b", "105.1", "105.2", "300.1", "503.1", "603.4"),
    ),
    (
        "Maze's End",
        CAPABILITY_MAZES_END_ACTIVATE,
        MAZES_END_ACTIVATE_DEPS,
        ("104.2b", "201.1", "205.3i", "305.1", "602.2", "608.2", "701.19", "701.20", "701.23"),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps, rules in _NEW_CAPS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": list(rules),
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_54",
                    "quorune.rules.p2_sa_54",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-sa-54 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-sa-54 clause"],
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
                "positive_tests": ["test_p2_wire_sa_54_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_54_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_54_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_54_rulings_wizened_mentor"],
                "privacy_tests": ["test_p2_wire_sa_54_rulings_mazes_end"],
                "replay_tests": ["test_p2_wire_sa_54_generated_programs_contract"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_54.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


def _registry_without_cap(missing_cap: str) -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = [entry for entry in raw["capabilities"] if entry["id"] != missing_cap]
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps, rules in _NEW_CAPS:
        if cap_id == missing_cap or cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": list(rules),
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_54",
                    "quorune.rules.p2_sa_54",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-sa-54 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-sa-54 clause"],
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
                "positive_tests": ["test_p2_wire_sa_54_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_54_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_54_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_54_rulings_wizened_mentor"],
                "privacy_tests": ["test_p2_wire_sa_54_rulings_mazes_end"],
                "replay_tests": ["test_p2_wire_sa_54_generated_programs_contract"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_54.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA54Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    def _compile(self, name: str, registry: CapabilityRegistry | None):
        card = self.db.lookup(name)
        return compile_oracle_card(card, capability_registry=registry)

    def test_p2_wire_sa_54_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {name for h in handlers if h.source.startswith("p2_wire_specs.sa_43_56:sa-54-") for name in h.face_names}
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_sa_54_all_cards_exact_with_caps(self) -> None:
        expected_caps = {
            ("Saheeli, Radiant Creator", 1): SAHEELI_COMBAT_COPY_CAPS,
            ("Wizened Mentor", 0): WIZENED_MENTOR_TRIGGER_CAPS,
            ("Biovisionary", 0): BIOVISIONARY_WIN_CAPS,
            ("Gond Gate", 0): GOND_GATE_UNTAPPED_CAPS,
            ("Gond Gate", 2): GOND_GATE_MANA_CAPS,
            ("Happily Ever After", 1): HAPPILY_EVER_AFTER_WIN_CAPS,
            ("Maze's End", 2): MAZES_END_ACTIVATE_CAPS,
        }
        for card_name in FAMILY_CARDS:
            ir = self._compile(card_name, self.reg_with_caps)
            self.assertEqual(len(ir.faces), 1)
            face = ir.faces[0]
            self.assertTrue(face.exact, msg=f"{card_name} not exact: {face.residuals}")
            self.assertEqual(face.residuals, ())
            for node_idx, node in enumerate(face.nodes):
                self.assertTrue(node.exact, msg=f"{card_name} node {node_idx} not exact")
                if (card_name, node_idx) in expected_caps:
                    self.assertFalse(node.lowerable)
                    self.assertEqual(node.capability_dependencies, expected_caps[(card_name, node_idx)])

    def test_p2_wire_sa_54_preserves_already_exact_nodes(self) -> None:
        saheeli = self._compile("Saheeli, Radiant Creator", self.reg_with_caps).faces[0].nodes[0]
        self.assertEqual(saheeli.template_id, "fixed-counter-spell-cast-characteristic-trigger-v1")
        self.assertTrue(saheeli.lowerable)

        gond_c = self._compile("Gond Gate", self.reg_with_caps).faces[0].nodes[1]
        self.assertEqual(gond_c.template_id, "activated-mana-fixed-output-v1")
        self.assertTrue(gond_c.lowerable)

        happily_etb = self._compile("Happily Ever After", self.reg_with_caps).faces[0].nodes[0]
        self.assertEqual(happily_etb.template_id, "bound-effect-program-v1")
        self.assertTrue(happily_etb.lowerable)

        maze_tap = self._compile("Maze's End", self.reg_with_caps).faces[0].nodes[0]
        self.assertEqual(maze_tap.template_id, "zone-entry-state-self-tapped-v1")
        self.assertTrue(maze_tap.lowerable)

        maze_c = self._compile("Maze's End", self.reg_with_caps).faces[0].nodes[1]
        self.assertEqual(maze_c.template_id, "activated-mana-fixed-output-v1")
        self.assertTrue(maze_c.lowerable)

    def test_p2_wire_sa_54_fail_closed_without_caps_or_none(self) -> None:
        cases = (
            ("Saheeli, Radiant Creator", CAPABILITY_SAHEELI_COMBAT_COPY),
            ("Wizened Mentor", CAPABILITY_WIZENED_MENTOR_TRIGGER),
            ("Biovisionary", CAPABILITY_BIOVISIONARY_WIN),
            ("Gond Gate", CAPABILITY_GOND_GATE_UNTAPPED),
            ("Gond Gate", CAPABILITY_GOND_GATE_MANA),
            ("Happily Ever After", CAPABILITY_HAPPILY_EVER_AFTER_WIN),
            ("Maze's End", CAPABILITY_MAZES_END_ACTIVATE),
        )
        for card_name, missing_cap in cases:
            reg_missing = _registry_without_cap(missing_cap)
            face_missing = self._compile(card_name, reg_missing).faces[0]
            self.assertFalse(face_missing.exact, msg=f"{card_name} should fail without {missing_cap}")
            blockers_missing = {b for r in face_missing.residuals for b in r.blockers}
            self.assertIn(f"capability:missing:{missing_cap}", blockers_missing)

            face_none = self._compile(card_name, None).faces[0]
            self.assertFalse(face_none.exact, msg=f"{card_name} should fail with registry=None")
            blockers_none = {b for r in face_none.residuals for b in r.blockers}
            self.assertIn(f"capability:{missing_cap}", blockers_none)

    def test_p2_wire_sa_54_generated_programs_contract(self) -> None:
        for card_name in FAMILY_CARDS:
            card = self.db.lookup(card_name)
            progs = generated_programs(self.db, card, capability_registry=self.reg_with_caps)
            for prog in progs:
                self.assertTrue(bool(prog.key))
                self.assertTrue(bool(prog.oracle_id))
            # Newly wired p2_sa_54 nodes are lowerable=False, so they must not emit generic programs.
            self.assertFalse(any("p2-sa-54" in prog.key for prog in progs))

    def test_p2_wire_sa_54_rulings_saheeli(self) -> None:
        declined = resolve_saheeli_combat_copy(
            available_energy=3,
            choose_to_pay=False,
            target_permanent={"name": "Sol Ring", "type_line": "Artifact"},
        )
        self.assertFalse(declined.paid_energy)
        self.assertEqual(declined.remaining_energy, 3)
        self.assertFalse(declined.reflexive_triggered)

        short = resolve_saheeli_combat_copy(
            available_energy=2,
            choose_to_pay=True,
            target_permanent={"name": "Sol Ring", "type_line": "Artifact"},
        )
        self.assertFalse(short.paid_energy)
        self.assertEqual(short.remaining_energy, 2)

        copied = resolve_saheeli_combat_copy(
            available_energy=4,
            choose_to_pay=True,
            target_permanent={"name": "Solemn Simulacrum", "type_line": "Artifact Creature — Golem"},
            target_controller="p1",
            controller="p1",
        )
        self.assertTrue(copied.paid_energy)
        self.assertEqual(copied.remaining_energy, 1)
        self.assertTrue(copied.reflexive_triggered)
        self.assertTrue(copied.token_created)
        self.assertEqual((copied.token_power, copied.token_toughness), (5, 5))
        self.assertIn("artifact", copied.token_types)
        self.assertIn("creature", copied.token_types)
        self.assertIn("haste", copied.token_keywords)
        self.assertTrue(copied.sacrifice_at_next_end_step)

        wrong_owner = resolve_saheeli_combat_copy(
            available_energy=3,
            choose_to_pay=True,
            target_permanent={"name": "Sol Ring", "type_line": "Artifact"},
            target_controller="p2",
            controller="p1",
        )
        self.assertTrue(wrong_owner.paid_energy)
        self.assertFalse(wrong_owner.token_created)

        with self.assertRaises(GameRuleError):
            resolve_saheeli_combat_copy(available_energy=-1, choose_to_pay=True)

    def test_p2_wire_sa_54_rulings_wizened_mentor(self) -> None:
        own = evaluate_wizened_mentor_trigger(
            activator="p1",
            controller="p1",
            source_is_permanent=True,
            is_mana_ability=False,
            already_triggered_this_turn=False,
        )
        self.assertFalse(own.triggered)

        mana = evaluate_wizened_mentor_trigger(
            activator="p2",
            controller="p1",
            source_is_permanent=True,
            is_mana_ability=True,
            already_triggered_this_turn=False,
        )
        self.assertFalse(mana.triggered)

        first = evaluate_wizened_mentor_trigger(
            activator="p2",
            controller="p1",
            source_is_permanent=True,
            is_mana_ability=False,
            already_triggered_this_turn=False,
        )
        self.assertTrue(first.triggered)
        self.assertEqual(first.tokens_created, 1)
        self.assertEqual((first.token_color, first.token_subtype), ("W", "Zombie"))
        self.assertTrue(first.triggered_this_turn_after)

        second = evaluate_wizened_mentor_trigger(
            activator="p3",
            controller="p1",
            source_is_permanent=True,
            is_mana_ability=False,
            already_triggered_this_turn=True,
        )
        self.assertFalse(second.triggered)

    def test_p2_wire_sa_54_rulings_biovisionary(self) -> None:
        three = [{"name": "Biovisionary", "type_line": "Creature — Human Wizard"}] * 3
        res_three = check_biovisionary_end_step(three)
        self.assertFalse(res_three.triggers)
        self.assertFalse(res_three.wins_on_resolution)

        four_with_token = three + [
            {"name": "Biovisionary", "type_line": "Token Creature — Human Wizard"}
        ]
        res_win = check_biovisionary_end_step(four_with_token)
        self.assertTrue(res_win.triggers)
        self.assertTrue(res_win.wins_on_resolution)

        res_removed = check_biovisionary_end_step(
            four_with_token,
            resolution_creatures=three,
        )
        self.assertTrue(res_removed.triggers)
        self.assertFalse(res_removed.wins_on_resolution)

    def test_p2_wire_sa_54_rulings_gond_gate(self) -> None:
        self.assertTrue(
            should_gate_enter_untapped(
                type_line="Land — Gate",
                entrant_controller="p1",
                gond_gate_controller="p1",
            )
        )
        self.assertFalse(
            should_gate_enter_untapped(
                type_line="Land — Gate",
                entrant_controller="p2",
                gond_gate_controller="p1",
            )
        )
        self.assertFalse(
            should_gate_enter_untapped(
                type_line="Land — Forest",
                entrant_controller="p1",
                gond_gate_controller="p1",
            )
        )
        colors = gond_gate_producible_colors(
            [
                {"type_line": "Land — Gate", "producible_colors": ["W", "U"]},
                {"type_line": "Land — Gate", "producible_colors": ["B", "C"]},
                {"type_line": "Land — Mountain", "producible_colors": ["R"]},
            ]
        )
        self.assertEqual(colors, ("B", "U", "W"))

    def test_p2_wire_sa_54_rulings_happily_ever_after(self) -> None:
        # 5 colors, 6 types (enchantment, creature, artifact, land, instant, sorcery), life >= 40
        perms = [
            {"type_line": "Enchantment", "colors": ["W"]},
            {"type_line": "Legendary Creature — Elf", "colors": ["G", "U"]},
            {"type_line": "Artifact Creature — Construct", "colors": ["B", "R"]},
            {"type_line": "Basic Land — Plains", "colors": []},
        ]
        gy = [
            {"type_line": "Instant"},
            {"type_line": "Sorcery"},
        ]
        win = check_happily_ever_after_upkeep(
            controlled_permanents=perms,
            graveyard_cards=gy,
            life_total=40,
            starting_life_total=40,
        )
        self.assertTrue(win.triggers_and_wins)
        self.assertEqual(len(win.card_types_found), 6)
        self.assertNotIn("legendary", win.card_types_found)
        self.assertNotIn("basic", win.card_types_found)

        low_life = check_happily_ever_after_upkeep(
            controlled_permanents=perms,
            graveyard_cards=gy,
            life_total=39,
            starting_life_total=40,
        )
        self.assertFalse(low_life.triggers_and_wins)

    def test_p2_wire_sa_54_rulings_mazes_end(self) -> None:
        gates_9 = [{"name": f"Gate {i}", "type_line": "Land — Gate"} for i in range(9)]
        gates_dup = gates_9 + [{"name": "Gate 0", "type_line": "Land — Gate"}]
        res_dup = resolve_mazes_end_activation(
            library_cards=[],
            controlled_permanents_after_put=gates_dup,
        )
        self.assertTrue(res_dup.returned_self_as_cost)
        self.assertTrue(res_dup.library_shuffled)
        self.assertFalse(res_dup.counts_as_land_drop)
        self.assertEqual(len(res_dup.distinct_gate_names), 9)
        self.assertFalse(res_dup.wins_game)

        res_win = resolve_mazes_end_activation(
            library_cards=[{"name": "Gate 9", "type_line": "Land — Gate"}],
            controlled_permanents_after_put=gates_9,
            chosen_gate_name="Gate 9",
        )
        self.assertEqual(res_win.gate_found, "Gate 9")
        self.assertEqual(len(res_win.distinct_gate_names), 10)
        self.assertTrue(res_win.wins_game)

        with self.assertRaises(GameRuleError):
            resolve_mazes_end_activation(
                library_cards=[{"name": "Forest", "type_line": "Basic Land — Forest"}],
                controlled_permanents_after_put=gates_9,
                chosen_gate_name="Forest",
            )


if __name__ == "__main__":
    unittest.main()
