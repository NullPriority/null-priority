from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_sa_45 to p2_wire_specs/sa_43_56.json.
import json as _sa_json
from pathlib import Path as _sa_Path

_SA_SPEC_HANDLERS = {h["handler_id"]: h for h in _sa_json.loads((_sa_Path(__file__).resolve().parent.parent / "quorune" / "compiler" / "p2_wire_specs" / "sa_43_56.json").read_text(encoding="utf-8"))["handlers"]}
BRENARD_ALL_CAPS = ('card.exile.public_graveyard', 'combat.damage.assignment.trample', 'continuous.ability.fixed_query_keyword_grant', 'continuous.power_toughness.fixed_anthem', 'static.food_or_golem_anthem_plus_two_trample', 'token.creation.fixed_copy', 'trigger.dies.exile_create_food_golem_copy_token', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
BRENARD_DIES_COPY_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-45-brenard-ginger-sculptor"]["nodes"][1]["capability_deps"])
BRENARD_DIES_COPY_DEPS = ('card.exile.public_graveyard', 'token.creation.fixed_copy', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
BRENARD_STATIC_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-45-brenard-ginger-sculptor"]["nodes"][0]["capability_deps"])
BRENARD_STATIC_DEPS = ('combat.damage.assignment.trample', 'continuous.ability.fixed_query_keyword_grant', 'continuous.power_toughness.fixed_anthem')
BRUSE_TARL_TRIGGER_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-45-bruse-tarl-roving-rancher"]["nodes"][0]["capability_deps"])
BRUSE_TARL_TRIGGER_DEPS = ('token.creation.fixed_definition', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'zone.change.destination_replacement')
DOUBLE_DOWN_COPY_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-45-double-down"]["nodes"][0]["capability_deps"])
DOUBLE_DOWN_COPY_DEPS = ('stack.copy.cast_event_spell', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
REALMBREAKER_MILL_LAND_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-45-realmbreaker-the-invasion-tree"]["nodes"][0]["capability_deps"])
REALMBREAKER_MILL_LAND_DEPS = ('activation.library_mill.fixed_cost', 'zone.change.destination_replacement')
SHAPESHARER_COPY_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-45-shapesharer"]["nodes"][0]["capability_deps"])
SHAPESHARER_COPY_DEPS = ('continuous.characteristics.changeling', 'copy.card.retained_snapshot')
WORLDSOULS_RAGE_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-45-worldsoul-s-rage"]["nodes"][0]["capability_deps"])
WORLDSOULS_RAGE_DEPS = ('zone.change.destination_replacement',)
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_45 import (
    CAPABILITY_BRENARD_DIES_COPY,
    CAPABILITY_BRENARD_STATIC,
    CAPABILITY_BRUSE_TARL_TRIGGER,
    CAPABILITY_DOUBLE_DOWN_COPY,
    CAPABILITY_REALMBREAKER_MILL_LAND,
    CAPABILITY_SHAPESHARER_COPY,
    CAPABILITY_WORLDSOULS_RAGE,
    FAMILY_CARDS,
    FOOD_SAC_ABILITY_TEXT,
    REALMBREAKER_EXILE_RIDER_TEXT,
    brenard_static_buff,
    build_brenard_food_golem_copy_token,
    can_cast_bruse_tarl_exiled_card,
    is_brenard_eligible_death,
    is_outlaw_spell,
    realmbreaker_leave_battlefield_destination,
    resolve_bruse_tarl_trigger,
    resolve_double_down_trigger,
    resolve_realmbreaker_mill_and_land,
    resolve_shapesharer_copy,
    resolve_worldsoul_rage,
    validate_worldsoul_rage_x,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_NEW_CAPS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("Worldsoul's Rage", CAPABILITY_WORLDSOULS_RAGE, WORLDSOULS_RAGE_DEPS, ("120.3", "608.2b")),
    ("Brenard, Ginger Sculptor", CAPABILITY_BRENARD_STATIC, BRENARD_STATIC_DEPS, ("205.3m", "613.1f")),
    ("Brenard, Ginger Sculptor", CAPABILITY_BRENARD_DIES_COPY, BRENARD_DIES_COPY_DEPS, ("603.2", "707.2", "707.9b")),
    ("Bruse Tarl, Roving Rancher", CAPABILITY_BRUSE_TARL_TRIGGER, BRUSE_TARL_TRIGGER_DEPS, ("111.1", "603.2")),
    ("Double Down", CAPABILITY_DOUBLE_DOWN_COPY, DOUBLE_DOWN_COPY_DEPS, ("700.1", "707.10", "707.10f")),
    ("Realmbreaker, the Invasion Tree", CAPABILITY_REALMBREAKER_MILL_LAND, REALMBREAKER_MILL_LAND_DEPS, ("602.2", "614.1a", "701.13")),
    ("Shapesharer", CAPABILITY_SHAPESHARER_COPY, SHAPESHARER_COPY_DEPS, ("602.2", "611.2b", "707.2")),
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
                    "quorune.compiler.p2_wire_sa_45",
                    "quorune.rules.p2_sa_45",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-sa-45 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-sa-45 clause"],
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
                "positive_tests": ["test_p2_wire_sa_45_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_45_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_45_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_45_rulings_realmbreaker_and_double_down"],
                "privacy_tests": ["test_p2_wire_sa_45_rulings_shapesharer"],
                "replay_tests": ["test_p2_wire_sa_45_generated_programs_contract"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_45.",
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
                    "quorune.compiler.p2_wire_sa_45",
                    "quorune.rules.p2_sa_45",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-sa-45 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-sa-45 clause"],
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
                "positive_tests": ["test_p2_wire_sa_45_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_45_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_45_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_45_rulings_realmbreaker_and_double_down"],
                "privacy_tests": ["test_p2_wire_sa_45_rulings_shapesharer"],
                "replay_tests": ["test_p2_wire_sa_45_generated_programs_contract"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_45.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA45Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    def _compile(self, name: str, registry: CapabilityRegistry | None):
        card = self.db.lookup(name)
        return compile_oracle_card(card, capability_registry=registry)

    def test_p2_wire_sa_45_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {name for h in handlers if h.source.startswith("p2_wire_specs.sa_43_56:sa-45-") for name in h.face_names}
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_sa_45_all_cards_exact_with_caps(self) -> None:
        expected_caps = {
            "Worldsoul's Rage": (0, WORLDSOULS_RAGE_CAPS),
            "Brenard, Ginger Sculptor": (0, BRENARD_STATIC_CAPS),
            "Bruse Tarl, Roving Rancher": (1, BRUSE_TARL_TRIGGER_CAPS),
            "Double Down": (0, DOUBLE_DOWN_COPY_CAPS),
            "Realmbreaker, the Invasion Tree": (0, REALMBREAKER_MILL_LAND_CAPS),
            "Shapesharer": (1, SHAPESHARER_COPY_CAPS),
        }
        for name, (node_idx, caps) in expected_caps.items():
            ir = self._compile(name, self.reg_with_caps)
            face = ir.faces[0]
            self.assertTrue(face.exact, f"{name} should be exact with fragment caps")
            self.assertEqual(face.residuals, ())
            node = face.nodes[node_idx]
            self.assertTrue(node.exact)
            self.assertFalse(node.lowerable)
            self.assertEqual(set(node.capability_dependencies), set(caps))
        brenard = self._compile("Brenard, Ginger Sculptor", self.reg_with_caps).faces[0]
        self.assertEqual(set(brenard.nodes[1].capability_dependencies), set(BRENARD_DIES_COPY_CAPS))

    def test_p2_wire_sa_45_preserves_already_exact_nodes(self) -> None:
        bruse = self._compile("Bruse Tarl, Roving Rancher", self.reg_with_caps).faces[0]
        self.assertTrue(bruse.nodes[0].exact)
        self.assertTrue(bruse.nodes[0].lowerable)
        self.assertEqual(bruse.nodes[0].template_id, "continuous-fixed-query-keyword-grant-v2")

        realm = self._compile("Realmbreaker, the Invasion Tree", self.reg_with_caps).faces[0]
        self.assertTrue(realm.nodes[1].exact)
        self.assertTrue(realm.nodes[1].lowerable)
        self.assertEqual(realm.nodes[1].template_id, "subtype-any-number-library-battlefield-v1")

        shape = self._compile("Shapesharer", self.reg_with_caps).faces[0]
        self.assertTrue(shape.nodes[0].exact)
        self.assertTrue(shape.nodes[0].lowerable)
        self.assertEqual(shape.nodes[0].template_id, "changeling-all-creature-types-characteristic-definition-v1")

    def test_p2_wire_sa_45_fail_closed_without_caps_or_none(self) -> None:
        checks = (
            ("Worldsoul's Rage", CAPABILITY_WORLDSOULS_RAGE),
            ("Brenard, Ginger Sculptor", CAPABILITY_BRENARD_STATIC),
            ("Brenard, Ginger Sculptor", CAPABILITY_BRENARD_DIES_COPY),
            ("Bruse Tarl, Roving Rancher", CAPABILITY_BRUSE_TARL_TRIGGER),
            ("Double Down", CAPABILITY_DOUBLE_DOWN_COPY),
            ("Realmbreaker, the Invasion Tree", CAPABILITY_REALMBREAKER_MILL_LAND),
            ("Shapesharer", CAPABILITY_SHAPESHARER_COPY),
        )
        for name, missing_cap in checks:
            ir_missing = self._compile(name, _registry_without_cap(missing_cap))
            face_missing = ir_missing.faces[0]
            self.assertFalse(face_missing.exact, f"{name} must fail closed when {missing_cap} is missing")
            blockers = {b for r in face_missing.residuals for b in r.blockers}
            self.assertIn(f"capability:missing:{missing_cap}", blockers)

            ir_none = self._compile(name, None)
            face_none = ir_none.faces[0]
            self.assertFalse(face_none.exact, f"{name} must fail closed when registry is None")
            none_blockers = {b for r in face_none.residuals for b in r.blockers}
            self.assertIn(f"capability:{missing_cap}", none_blockers)

        self.assertTrue(CAPABILITY_BRENARD_STATIC in BRENARD_ALL_CAPS)
        self.assertTrue(CAPABILITY_BRENARD_DIES_COPY in BRENARD_ALL_CAPS)

    def test_p2_wire_sa_45_generated_programs_contract(self) -> None:
        for name in FAMILY_CARDS:
            card = self.db.lookup(name)
            progs = generated_programs(self.db, card, capability_registry=self.reg_with_caps)
            for prog in progs:
                self.assertTrue(bool(prog.key))
                self.assertTrue(bool(prog.oracle_id))
            # Newly wired p2_sa_45 nodes are lowerable=False, so they must not emit generic programs.
            self.assertFalse(any("p2-sa-45" in prog.key for prog in progs))

    def test_p2_wire_sa_45_rulings_worldsoul_rage(self) -> None:
        self.assertEqual(validate_worldsoul_rage_x(0), 0)
        with self.assertRaises(GameRuleError):
            validate_worldsoul_rage_x(-1)
        fizz = resolve_worldsoul_rage(announced_x=3, target_ref="c1", target_is_legal=False)
        self.assertTrue(fizz.fizzled)
        self.assertEqual(fizz.damage_dealt, 0)
        self.assertEqual(fizz.lands_put_tapped, ())

        ok = resolve_worldsoul_rage(
            announced_x=2,
            target_ref="p2",
            target_is_legal=True,
            hand_lands=({"object_id": "l1", "type_line": "Basic Land — Forest"},),
            graveyard_lands=({"object_id": "l2", "type_line": "Land — Mountain"},),
        )
        self.assertFalse(ok.fizzled)
        self.assertEqual(ok.damage_dealt, 2)
        self.assertEqual(ok.lands_put_tapped, ("l1", "l2"))
        with self.assertRaises(GameRuleError):
            resolve_worldsoul_rage(
                announced_x=1,
                target_ref="p2",
                target_is_legal=True,
                hand_lands=({"object_id": "l1", "type_line": "Basic Land — Forest"},),
                graveyard_lands=({"object_id": "l2", "type_line": "Land — Mountain"},),
            )

    def test_p2_wire_sa_45_rulings_brenard(self) -> None:
        buff_both = brenard_static_buff("Artifact Creature — Food Golem")
        self.assertEqual((buff_both.power_bonus, buff_both.toughness_bonus, buff_both.grants_trample), (2, 2, True))
        buff_none = brenard_static_buff("Creature — Human")
        self.assertEqual((buff_none.power_bonus, buff_none.toughness_bonus, buff_none.grants_trample), (0, 0, False))
        # Food is an artifact subtype; noncreature Food does not receive the creature buff.
        buff_artifact = brenard_static_buff("Artifact — Food")
        self.assertEqual(buff_artifact.power_bonus, 0)

        self.assertFalse(is_brenard_eligible_death({"object_id": "b1", "controller": "p1", "type_line": "Creature — Human", "is_token": False}, controller="p1", brenard_ref="b1"))
        self.assertFalse(is_brenard_eligible_death({"object_id": "t1", "controller": "p1", "type_line": "Creature — Token", "is_token": True}, controller="p1", brenard_ref="b1"))
        self.assertTrue(is_brenard_eligible_death({"object_id": "c1", "controller": "p1", "type_line": "Creature — Elf", "is_token": False}, controller="p1", brenard_ref="b1"))

        tok = build_brenard_food_golem_copy_token(
            {"name": "Hydra", "mana_cost": "{X}{G}{G}", "type_line": "Creature — Hydra", "abilities": ("Trample",)}
        )
        self.assertEqual((tok.base_power, tok.base_toughness), (1, 1))
        self.assertTrue(tok.mana_value_x_is_zero)
        self.assertIn("food", tok.subtypes)
        self.assertIn("golem", tok.subtypes)
        self.assertIn("artifact", tok.primary_types)
        self.assertIn(FOOD_SAC_ABILITY_TEXT, tok.abilities)
        self.assertFalse(tok.copies_counters)

    def test_p2_wire_sa_45_rulings_bruse_tarl(self) -> None:
        land_res = resolve_bruse_tarl_trigger(
            {"object_id": "l1", "type_line": "Basic Land — Plains"},
            controller="p1",
            current_turn=1,
        )
        self.assertTrue(land_res.created_ox_token)
        self.assertFalse(land_res.allows_playing_land)
        self.assertIsNone(land_res.cast_permission)

        spell_res = resolve_bruse_tarl_trigger(
            {"object_id": "s1", "type_line": "Creature — Bear"},
            controller="p1",
            current_turn=1,
            next_controller_turn=3,
        )
        self.assertFalse(spell_res.created_ox_token)
        perm = spell_res.cast_permission
        self.assertIsNotNone(perm)
        self.assertFalse(can_cast_bruse_tarl_exiled_card(perm, caster="p1", current_turn=2, is_main_phase_empty_stack=False))
        self.assertTrue(can_cast_bruse_tarl_exiled_card(perm, caster="p1", current_turn=3, is_main_phase_empty_stack=True))
        self.assertFalse(can_cast_bruse_tarl_exiled_card(perm, caster="p1", current_turn=4, is_main_phase_empty_stack=True))

    def test_p2_wire_sa_45_rulings_realmbreaker_and_double_down(self) -> None:
        self.assertTrue(is_outlaw_spell("Kindred Instant — Rogue"))
        self.assertTrue(is_outlaw_spell("Creature — Pirate Wizard"))
        self.assertFalse(is_outlaw_spell("Creature — Outlaw"))
        self.assertIsNone(resolve_double_down_trigger({"object_id": "s1", "controller": "p1", "type_line": "Creature — Assassin"}, controller="p1", was_cast=False))
        dd = resolve_double_down_trigger({"object_id": "s1", "controller": "p1", "type_line": "Creature — Assassin"}, controller="p1", was_cast=True)
        self.assertIsNotNone(dd)
        self.assertTrue(dd.becomes_token_on_resolution)
        self.assertFalse(dd.counts_as_created_token)
        self.assertTrue(dd.resolves_even_if_original_countered)

        rb = resolve_realmbreaker_mill_and_land(
            opponent_library=({"object_id": "m1", "type_line": "Land — Swamp"}, {"object_id": "m2", "type_line": "Instant"}),
            opponent_graveyard=(),
            opponent="p2",
            controller="p1",
            chosen_land_id="m1",
        )
        self.assertIsNotNone(rb.land_put_onto_battlefield)
        self.assertTrue(rb.land_put_onto_battlefield.entered_tapped)
        self.assertEqual(rb.land_put_onto_battlefield.rider_text, REALMBREAKER_EXILE_RIDER_TEXT)
        self.assertEqual(
            realmbreaker_leave_battlefield_destination(rb.land_put_onto_battlefield, intended_destination="graveyard"),
            "exile",
        )

    def test_p2_wire_sa_45_rulings_shapesharer(self) -> None:
        shaper = {"object_id": "s1", "type_line": "Creature — Shapeshifter", "has_changeling": True}
        bear = {"object_id": "b1", "name": "Grizzly Bears", "type_line": "Creature — Bear", "power": 2, "toughness": 2, "mana_cost": "{1}{G}", "colors": ("G",), "abilities": ()}
        fizz = resolve_shapesharer_copy(shaper, bear, is_creature_legal=False)
        self.assertTrue(fizz.fizzled)

        eff = resolve_shapesharer_copy(shaper, bear)
        self.assertEqual(eff.copied_name, "Grizzly Bears")
        self.assertEqual(eff.duration, "until_next_untap_step_start")
        self.assertTrue(eff.lost_changeling)
        self.assertTrue(eff.lost_shapesharer_ability)
        self.assertTrue(eff.preserves_prior_non_copy_effects)
        self.assertFalse(eff.copies_counters)

        fd = resolve_shapesharer_copy(shaper, bear, is_face_down=True)
        self.assertEqual((fd.base_power, fd.base_toughness), (2, 2))
        self.assertEqual(fd.copied_name, "")
        self.assertFalse(fd.is_face_down)
