from __future__ import annotations

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Migrated to quorune/compiler/p2_wire_specs/sa_29_42.json:
LOREHOLD_ARCHIVIST_CAPABILITY = 'trigger.upkeep.if_gy_artifact_or_creature_3_become_prepared'
LOREHOLD_ARCHIVIST_CAPS: tuple[str, ...] = (
    'trigger.condition.fixed_public_state',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
    'trigger.upkeep.if_gy_artifact_or_creature_3_become_prepared',
)
MUDDLE_CAPABILITY = 'trigger.spell_cast.become_copy_nonlegendary_with_myriad'
MUDDLE_CAPS: tuple[str, ...] = (
    'continuous.resolution.fixed_source_characteristics_until_end_of_turn',
    'token.copy.optional_controlled_set',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
    'trigger.spell_cast.become_copy_nonlegendary_with_myriad',
)
NEV_CAPABILITY = 'trigger.first_x_spell_cast.put_x_plus1_counters'
NEV_CAPS: tuple[str, ...] = (
    'counter.producer.dynamic_self_entry',
    'trigger.event.normalized_public_action',
    'trigger.first_x_spell_cast.put_x_plus1_counters',
    'trigger.placement.apnap',
)
PRISMARI_PIANIST_CAPABILITY = 'trigger.spell_cast.elemental_token_scaled_mv5'
PRISMARI_PIANIST_CAPS: tuple[str, ...] = (
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
    'trigger.spell_cast.elemental_token_scaled_mv5',
)
QUINTORIUS_ACTIVATED_CAPABILITY = 'activated.linked_exile_free_cast_library_bottom'
QUINTORIUS_ACTIVATED_CAPS: tuple[str, ...] = (
    'activated.linked_exile_free_cast_library_bottom',
    'activation.selected_zone_change.fixed',
    'zone.library_bottom.resolving_spell',
)
QUINTORIUS_END_STEP_CAPABILITY = 'trigger.end_step.exile_gy_noncreature_nonland_create_spirit'
QUINTORIUS_END_STEP_CAPS: tuple[str, ...] = (
    'trigger.end_step.exile_gy_noncreature_nonland_create_spirit',
    'trigger.event.normalized_public_action',
    'trigger.placement.apnap',
)
RESTORE_RELIC_CAPABILITY = 'spell.graveyard.exile_artifact_or_creature_token_copy'
RESTORE_RELIC_CAPS: tuple[str, ...] = (
    'card.exile.public_graveyard_token_copy',
    'spell.graveyard.exile_artifact_or_creature_token_copy',
)
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_35 import (
    ALREADY_EXACT_CARDS,
    CARD_ORACLE_IDS,
    FAMILY_CARDS,
    PreparedSpellCopyState,
    cast_prepared_spell_copy,
    check_lorehold_archivist_upkeep_condition,
    resolve_lorehold_archivist_upkeep_trigger,
    resolve_muddle_cast_trigger,
    resolve_muddle_myriad_tokens,
    resolve_nev_first_x_spell_trigger,
    resolve_prismari_pianist_trigger,
    resolve_quintorius_activated_ability,
    resolve_quintorius_end_step_trigger,
    resolve_restore_relic_spell,
)

_PINNED_DB = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3"
)
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = Path(
    r"F:\NullPriority-development\Format-Readiness-20261215\pr615-repair\cap-fragments\P2_wire_sa_35_capabilities.json"
)

_WIRED_CARD_NAMES: tuple[str, ...] = (
    "Lorehold Archivist // Restore Relic",
    "Muddle, the Ever-Changing",
    "Nev, the Practical Dean",
    "Prismari Pianist",
    "Quintorius, Loremaster",
)

_WIRED_CAP_SPECS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    (
        "Lorehold Archivist // Restore Relic",
        "Lorehold Archivist",
        LOREHOLD_ARCHIVIST_CAPABILITY,
        tuple(c for c in LOREHOLD_ARCHIVIST_CAPS if c != LOREHOLD_ARCHIVIST_CAPABILITY),
    ),
    (
        "Lorehold Archivist // Restore Relic",
        "Restore Relic",
        RESTORE_RELIC_CAPABILITY,
        tuple(c for c in RESTORE_RELIC_CAPS if c != RESTORE_RELIC_CAPABILITY),
    ),
    (
        "Muddle, the Ever-Changing",
        "Muddle, the Ever-Changing",
        MUDDLE_CAPABILITY,
        tuple(c for c in MUDDLE_CAPS if c != MUDDLE_CAPABILITY),
    ),
    (
        "Nev, the Practical Dean",
        "Nev, the Practical Dean",
        NEV_CAPABILITY,
        tuple(c for c in NEV_CAPS if c != NEV_CAPABILITY),
    ),
    (
        "Prismari Pianist",
        "Prismari Pianist",
        PRISMARI_PIANIST_CAPABILITY,
        tuple(c for c in PRISMARI_PIANIST_CAPS if c != PRISMARI_PIANIST_CAPABILITY),
    ),
    (
        "Quintorius, Loremaster",
        "Quintorius, Loremaster",
        QUINTORIUS_END_STEP_CAPABILITY,
        tuple(c for c in QUINTORIUS_END_STEP_CAPS if c != QUINTORIUS_END_STEP_CAPABILITY),
    ),
    (
        "Quintorius, Loremaster",
        "Quintorius, Loremaster",
        QUINTORIUS_ACTIVATED_CAPABILITY,
        tuple(c for c in QUINTORIUS_ACTIVATED_CAPS if c != QUINTORIUS_ACTIVATED_CAPABILITY),
    ),
)


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = json.loads(_DEFAULT_REGISTRY_PATH.read_text(encoding="utf-8"))
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, _face_name, cap_id, deps in _WIRED_CAP_SPECS:
        if cap_id in existing_ids:
            continue
        caps.append(
            {
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "official_rules": ["603.2", "608.2c", "707.2"],
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "dependencies": list(deps),
                "implementation_components": [
                    "quorune.compiler.p2_wire_sa_35",
                    "quorune.rules.p2_sa_35",
                ],
                "applicability": {
                    "summary": f"Dedicated sa-35 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical sa-35 clause"],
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
                "positive_tests": ["test_p2_wire_sa_35_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_35_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_35_preserves_exact_nodes_and_cards"],
                "multiplayer_tests": ["test_p2_wire_sa_35_ruling_muddle_copy_and_myriad"],
                "privacy_tests": ["test_p2_wire_sa_35_ruling_lorehold_archivist_prepare"],
                "replay_tests": ["test_p2_wire_sa_35_all_cards_exact_with_caps"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_35.",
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


class P2WireSA35CompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_p2_wire_sa_35_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name
            for handler in handlers
            if handler.source == "p2_wire_sa_35"
            for name in handler.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))
        for exact_card in ALREADY_EXACT_CARDS:
            self.assertNotIn(exact_card, claimed)

    def test_p2_wire_sa_35_all_cards_exact_with_caps(self) -> None:
        for card_name in (*_WIRED_CARD_NAMES, *ALREADY_EXACT_CARDS):
            with self.subTest(card=card_name):
                record = self.db.lookup(card_name)
                self.assertEqual(record.oracle_id, CARD_ORACLE_IDS[card_name])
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
                if card_name == "Mana Bloom":
                    self.assertEqual(len(programs), 3)

    def test_p2_wire_sa_35_preserves_exact_nodes_and_cards(self) -> None:
        mana_bloom = compile_oracle_card(
            self.db.lookup("Mana Bloom"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(mana_bloom.status, "exact")
        self.assertEqual(len(mana_bloom.faces[0].nodes), 3)
        self.assertEqual(
            mana_bloom.faces[0].nodes[0].template_id,
            "dynamic-self-entry-counter-v1",
        )

        lorehold = compile_oracle_card(
            self.db.lookup("Lorehold Archivist // Restore Relic"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(lorehold.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertFalse(lorehold.faces[0].nodes[1].lowerable)
        self.assertFalse(lorehold.faces[1].nodes[0].lowerable)

        nev = compile_oracle_card(
            self.db.lookup("Nev, the Practical Dean"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(
            nev.faces[0].nodes[0].template_id,
            "continuous-fixed-query-keyword-grant-v2",
        )
        self.assertFalse(nev.faces[0].nodes[1].lowerable)

        quint = compile_oracle_card(
            self.db.lookup("Quintorius, Loremaster"),
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(quint.faces[0].nodes[0].template_id, "printed-keyword-list-v1")
        self.assertFalse(quint.faces[0].nodes[1].lowerable)
        self.assertFalse(quint.faces[0].nodes[2].lowerable)

    def test_p2_wire_sa_35_fail_closed_without_caps_or_none(self) -> None:
        for card_name, face_name, cap_id, _deps in _WIRED_CAP_SPECS:
            with self.subTest(card=card_name, cap=cap_id):
                record = self.db.lookup(card_name)
                reg_missing = _registry_without_cap(cap_id)
                ir_missing = compile_oracle_card(
                    record,
                    capability_registry=reg_missing,
                    capability_profile="commander_review",
                )
                face_missing = next(f for f in ir_missing.faces if f.face_name == face_name)
                self.assertFalse(face_missing.exact)
                blockers_missing = {
                    b for res in face_missing.residuals for b in res.blockers
                }
                self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

                ir_none = compile_oracle_card(
                    record,
                    capability_registry=None,
                    capability_profile="commander_review",
                )
                face_none = next(f for f in ir_none.faces if f.face_name == face_name)
                self.assertFalse(face_none.exact)
                blockers_none = {
                    b for res in face_none.residuals for b in res.blockers
                }
                self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_sa_35_fragment_schema(self) -> None:
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["wave"], "sa-35")
        self.assertEqual(data["status"], "ready-to-wire")
        self.assertEqual(len(data["capabilities"]), len(_WIRED_CAP_SPECS))
        for cap in data["capabilities"]:
            self.assertEqual(cap["status"], "ready-to-wire")
            self.assertEqual(cap["blockers"], [])
            self.assertTrue(cap["tests"])


class P2WireSA35RulesTests(unittest.TestCase):
    def test_p2_wire_sa_35_ruling_lorehold_archivist_prepare(self) -> None:
        base = PreparedSpellCopyState(
            permanent_id="archivist-1",
            controller="p1",
            prepare_spell_name="Restore Relic",
            prepare_spell_base_characteristics={
                "name": "Restore Relic",
                "type_line": "Sorcery",
                "mana_cost": "{2}{R}{W}",
                "colors": ["R", "W"],
            },
        )
        # Fewer than 3 artifact/creature cards at trigger time -> does not trigger
        self.assertFalse(check_lorehold_archivist_upkeep_condition(["Artifact", "Instant", "Land"]))
        no_trig = resolve_lorehold_archivist_upkeep_trigger(
            base,
            graveyard_type_lines_at_trigger=["Artifact", "Creature"],
            graveyard_type_lines_at_resolution=["Artifact", "Creature", "Artifact Creature"],
        )
        self.assertFalse(no_trig["triggered"])
        self.assertFalse(no_trig["resolved"])

        # Intervening-if fails at resolution -> fizzles
        fizzle = resolve_lorehold_archivist_upkeep_trigger(
            base,
            graveyard_type_lines_at_trigger=["Artifact", "Creature", "Artifact"],
            graveyard_type_lines_at_resolution=["Artifact", "Creature"],
        )
        self.assertTrue(fizzle["triggered"])
        self.assertFalse(fizzle["resolved"])

        # Resolves and creates exile copy unaffected by SBA; prepared status is not copiable
        res = resolve_lorehold_archivist_upkeep_trigger(
            base,
            graveyard_type_lines_at_trigger=["Artifact", "Creature", "Artifact"],
            graveyard_type_lines_at_resolution=["Artifact", "Creature", "Artifact"],
        )
        self.assertTrue(res["resolved"])
        self.assertTrue(res["created_exile_copy"])
        self.assertFalse(res["is_copiable_prepared_status"])
        self.assertFalse(res["sba_clears_exile_copy"])

        # Already prepared cannot become prepared a second time
        again = resolve_lorehold_archivist_upkeep_trigger(
            res["state"],
            graveyard_type_lines_at_trigger=["Artifact", "Creature", "Artifact"],
            graveyard_type_lines_at_resolution=["Artifact", "Creature", "Artifact"],
        )
        self.assertFalse(again["created_exile_copy"])

        # Only current controller can cast the copy; casting unprepares immediately (not alt cost)
        wrong = cast_prepared_spell_copy(res["state"], casting_player="p2")
        self.assertFalse(wrong["cast"])
        self.assertEqual(wrong["reason"], "not_current_controller")

        cast_res = cast_prepared_spell_copy(res["state"], casting_player="p1")
        self.assertTrue(cast_res["cast"])
        self.assertFalse(cast_res["is_alternative_cost"])
        self.assertFalse(cast_res["state"].is_prepared)
        self.assertIsNone(cast_res["state"].exiled_copy_id)

    def test_p2_wire_sa_35_ruling_restore_relic_token_copy(self) -> None:
        res = resolve_restore_relic_spell(
            target_card={
                "name": "Hangarback Walker",
                "type_line": "Artifact Creature — Construct",
                "mana_cost": "{X}{X}",
                "power": "0",
                "toughness": "0",
            },
            target_in_controller_graveyard=True,
        )
        self.assertTrue(res["resolved"])
        self.assertTrue(res["exiled"])
        self.assertTrue(res["token_created"])
        self.assertEqual(res["token"]["x_value"], 0)
        self.assertTrue(res["token"]["copied_from_printed_only"])
        self.assertFalse(res["token"]["copies_prior_object_state"])

        illegal = resolve_restore_relic_spell(
            target_card={"name": "Opt", "type_line": "Instant", "mana_cost": "{U}"},
            target_in_controller_graveyard=True,
        )
        self.assertFalse(illegal["resolved"])
        self.assertFalse(illegal["token_created"])

    def test_p2_wire_sa_35_ruling_muddle_copy_and_myriad(self) -> None:
        # Illegal (legendary) target -> fizzles, no myriad
        leg = resolve_muddle_cast_trigger(
            target_creature={"name": "Ragavan", "type_line": "Legendary Creature — Monkey Pirate"},
            target_controlled_by_you=True,
        )
        self.assertFalse(leg["resolved"])
        self.assertFalse(leg["has_myriad"])

        # Up to one: no target chosen is legal no-op
        none_res = resolve_muddle_cast_trigger(
            target_creature=None,
            target_controlled_by_you=True,
        )
        self.assertTrue(none_res["resolved"])
        self.assertFalse(none_res["became_copy"])

        # Copies underlying copiable values, gains myriad, loses own trigger, no ETB/LTB
        copied = resolve_muddle_cast_trigger(
            target_creature={
                "name": "Clone",
                "type_line": "Creature — Shapeshifter",
                "copiable_values": {
                    "name": "Baleful Strix",
                    "type_line": "Artifact Creature — Bird",
                    "mana_cost": "{U}{B}",
                    "power": "1",
                    "toughness": "1",
                },
            },
            target_controlled_by_you=True,
        )
        self.assertTrue(copied["became_copy"])
        self.assertTrue(copied["has_myriad"])
        self.assertFalse(copied["retains_own_trigger"])
        self.assertFalse(copied["triggers_etb_or_ltb"])
        self.assertEqual(copied["copiable_characteristics"]["name"], "Baleful Strix")

        # Myriad: 1v1 produces 0 tokens; 4-player produces 2 tokens attacking other opponents
        duel = resolve_muddle_myriad_tokens(defending_player="p2", opponents=["p2"])
        self.assertEqual(duel["tokens"], ())
        multi = resolve_muddle_myriad_tokens(
            defending_player="p2",
            opponents=["p2", "p3", "p4"],
            attack_choices={"p3": "pw:jace"},
        )
        self.assertEqual(len(multi["tokens"]), 2)
        self.assertFalse(multi["triggers_attack_abilities"])
        self.assertEqual(multi["exile_at"], "end_of_combat")
        self.assertEqual(multi["tokens"][0]["attacking"], "pw:jace")
        with self.assertRaises(ValueError):
            resolve_muddle_myriad_tokens(
                defending_player="p2",
                opponents=["p2", "p3"],
                attack_choices={"p3": "battle:invasion"},
            )

    def test_p2_wire_sa_35_ruling_nev_first_x_spell(self) -> None:
        # First X spell cast before Nev entered -> second X spell does NOT trigger Nev
        second = resolve_nev_first_x_spell_trigger(
            nev_on_battlefield=True,
            spell_mana_cost="{X}{G}",
            chosen_x=5,
            x_spells_cast_this_turn_including_this=2,
        )
        self.assertFalse(second["triggered"])
        self.assertEqual(second["counters_added"], 0)

        first = resolve_nev_first_x_spell_trigger(
            nev_on_battlefield=True,
            spell_mana_cost="{X}{G}",
            chosen_x=4,
            x_spells_cast_this_turn_including_this=1,
        )
        self.assertTrue(first["triggered"])
        self.assertEqual(first["counters_added"], 4)

    def test_p2_wire_sa_35_ruling_prismari_pianist_mv5(self) -> None:
        small = resolve_prismari_pianist_trigger(
            spell_type_line="Instant",
            base_mana_value=2,
        )
        self.assertTrue(small["triggered"])
        self.assertEqual(small["token_count"], 1)
        self.assertTrue(small["resolves_even_if_spell_countered"])

        x_big = resolve_prismari_pianist_trigger(
            spell_type_line="Sorcery",
            base_mana_value=1,
            chosen_x=4,
            x_count_in_mana_cost=1,
        )
        self.assertEqual(x_big["effective_mana_value"], 5)
        self.assertEqual(x_big["token_count"], 3)

        non_is = resolve_prismari_pianist_trigger(
            spell_type_line="Creature — Goblin",
            base_mana_value=6,
        )
        self.assertFalse(non_is["triggered"])

    def test_p2_wire_sa_35_ruling_quintorius_linked_exile(self) -> None:
        # Illegal target at end step fizzles with NO Spirit token
        fizzle = resolve_quintorius_end_step_trigger(
            target_card={"name": "Faithless Looting", "type_line": "Sorcery"},
            target_in_controller_graveyard=True,
            target_legal=False,
        )
        self.assertFalse(fizzle["resolved"])
        self.assertFalse(fizzle["spirit_token_created"])

        ok = resolve_quintorius_end_step_trigger(
            target_card={"name": "Faithless Looting", "type_line": "Sorcery"},
            target_in_controller_graveyard=True,
        )
        self.assertTrue(ok["resolved"])
        self.assertTrue(ok["exiled_linked"])
        self.assertTrue(ok["spirit_token_created"])
        self.assertEqual(ok["token"]["power"], 3)
        self.assertEqual(ok["token"]["toughness"], 2)

        # Spirit exiled by replacement effect is NOT linked
        not_linked = resolve_quintorius_activated_ability(
            target_card={"name": "Spirit Token", "type_line": "Creature — Spirit"},
            exiled_by_quintorius_trigger=False,
        )
        self.assertFalse(not_linked["resolved"])

        # Linked cast without paying mana cost: X=0, no alt cost, additional allowed, bottom replacement
        cast_perm = resolve_quintorius_activated_ability(
            target_card={"name": "Bonfire of the Damned", "type_line": "Sorcery"},
            exiled_by_quintorius_trigger=True,
            has_x_in_mana_cost=True,
        )
        self.assertTrue(cast_perm["cast_permission_granted"])
        self.assertEqual(cast_perm["forced_x_value"], 0)
        self.assertFalse(cast_perm["allows_alternative_cost"])
        self.assertTrue(cast_perm["allows_additional_costs"])
        self.assertTrue(cast_perm["respects_timing_rules"])
        self.assertEqual(cast_perm["graveyard_replacement_destination"], "owner_library_bottom")


if __name__ == "__main__":
    unittest.main()
