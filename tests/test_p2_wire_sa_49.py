from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_sa_49 to p2_wire_specs/sa_43_56.json.
import json as _sa_json
from pathlib import Path as _sa_Path

_SA_SPEC_HANDLERS = {h["handler_id"]: h for h in _sa_json.loads((_sa_Path(__file__).resolve().parent.parent / "quorune" / "compiler" / "p2_wire_specs" / "sa_43_56.json").read_text(encoding="utf-8"))["handlers"]}
NECROPOLIS_FIEND_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-49-necropolis-fiend"]["nodes"][0]["capability_deps"])
NECROPOLIS_FIEND_DEPS = ('activation.cost.exile_graveyard_cards', 'casting.payment.delve')
NERIV_ATTACK_EXILE_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-49-neriv-crackling-vanguard"]["nodes"][0]["capability_deps"])
NERIV_ATTACK_EXILE_DEPS = ('token.creation.fixed_definition', 'trigger.event.normalized_public_action', 'trigger.placement.apnap', 'zone.change.destination_replacement')
PROTECTOR_EXILE_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-49-protector-of-the-wastes"]["nodes"][0]["capability_deps"])
PROTECTOR_EXILE_DEPS = ('keyword_action.monstrosity.fixed', 'permanent.designation.monstrous', 'trigger.event.normalized_zone_change', 'trigger.placement.apnap')
REUNION_REANIMATE_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-49-reunion-of-the-house"]["nodes"][0]["capability_deps"])
REUNION_REANIMATE_DEPS = ('card.exile.public_graveyard', 'zone.change.destination_replacement')
SELVALAS_STAMPEDE_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-49-selvala-s-stampede"]["nodes"][0]["capability_deps"])
SELVALAS_STAMPEDE_DEPS = ('library.order.fixed_target_then_optional_shuffle', 'trigger.placement.apnap', 'zone.change.destination_replacement')
SHIKO_NARSET_FLURRY_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-49-shiko-and-narset-unified"]["nodes"][0]["capability_deps"])
SHIKO_NARSET_FLURRY_DEPS = ('stack.copy.cast_event_spell', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_49 import (
    CAPABILITY_NECROPOLIS_FIEND_ACTIVATED,
    CAPABILITY_NERIV_ATTACK_EXILE,
    CAPABILITY_PROTECTOR_EXILE_TRIGGER,
    CAPABILITY_REUNION_REANIMATE,
    CAPABILITY_SELVALAS_STAMPEDE,
    CAPABILITY_SHIKO_NARSET_FLURRY,
    FAMILY_CARDS,
    apply_monstrosity_designation,
    count_differently_named_tokens,
    effective_token_english_name,
    resolve_necropolis_fiend_ability,
    resolve_neriv_attack_trigger,
    resolve_protector_exile_trigger,
    resolve_reunion_of_the_house,
    resolve_selvalas_stampede,
    resolve_shiko_narset_flurry,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_NEW_CAPS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("Necropolis Fiend", CAPABILITY_NECROPOLIS_FIEND_ACTIVATED, NECROPOLIS_FIEND_DEPS, ("107.3a", "602.2", "613.4c")),
    ("Neriv, Crackling Vanguard", CAPABILITY_NERIV_ATTACK_EXILE, NERIV_ATTACK_EXILE_DEPS, ("111.4", "603.2", "603.3")),
    ("Protector of the Wastes", CAPABILITY_PROTECTOR_EXILE_TRIGGER, PROTECTOR_EXILE_DEPS, ("115.1", "603.2", "701.37", "701.37a")),
    ("Reunion of the House", CAPABILITY_REUNION_REANIMATE, REUNION_REANIMATE_DEPS, ("115.1c", "208.3", "608.2b")),
    ("Selvala's Stampede", CAPABILITY_SELVALAS_STAMPEDE, SELVALAS_STAMPEDE_DEPS, ("603.3b", "608.2c", "701.24")),
    ("Shiko and Narset, Unified", CAPABILITY_SHIKO_NARSET_FLURRY, SHIKO_NARSET_FLURRY_DEPS, ("121.1", "603.2", "707.10", "707.10f")),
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
                    "quorune.compiler.p2_wire_sa_49",
                    "quorune.rules.p2_sa_49",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-sa-49 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-sa-49 clause"],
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
                "positive_tests": ["test_p2_wire_sa_49_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_49_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_49_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_49_rulings_protector_and_stampede"],
                "privacy_tests": ["test_p2_wire_sa_49_rulings_neriv_and_necropolis"],
                "replay_tests": ["test_p2_wire_sa_49_generated_programs_contract"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_49.",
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
                    "quorune.compiler.p2_wire_sa_49",
                    "quorune.rules.p2_sa_49",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-sa-49 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-sa-49 clause"],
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
                "positive_tests": ["test_p2_wire_sa_49_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_49_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_49_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_49_rulings_protector_and_stampede"],
                "privacy_tests": ["test_p2_wire_sa_49_rulings_neriv_and_necropolis"],
                "replay_tests": ["test_p2_wire_sa_49_generated_programs_contract"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_49.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA49Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    def _compile(self, name: str, registry: CapabilityRegistry | None):
        card = self.db.lookup(name)
        return compile_oracle_card(card, capability_registry=registry)

    def test_p2_wire_sa_49_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {name for h in handlers if h.source.startswith("p2_wire_specs.sa_43_56:sa-49-") for name in h.face_names}
        self.assertEqual(claimed, set(FAMILY_CARDS))

    def test_p2_wire_sa_49_all_cards_exact_with_caps(self) -> None:
        expected_caps = {
            "Necropolis Fiend": (2, NECROPOLIS_FIEND_CAPS),
            "Neriv, Crackling Vanguard": (2, NERIV_ATTACK_EXILE_CAPS),
            "Protector of the Wastes": (1, PROTECTOR_EXILE_CAPS),
            "Reunion of the House": (0, REUNION_REANIMATE_CAPS),
            "Selvala's Stampede": (0, SELVALAS_STAMPEDE_CAPS),
            "Shiko and Narset, Unified": (1, SHIKO_NARSET_FLURRY_CAPS),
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

    def test_p2_wire_sa_49_preserves_already_exact_nodes(self) -> None:
        fiend = self._compile("Necropolis Fiend", self.reg_with_caps).faces[0]
        self.assertTrue(fiend.nodes[0].exact)
        self.assertTrue(fiend.nodes[0].lowerable)
        self.assertEqual(fiend.nodes[0].template_id, "ordinary-delve-payment-v1")
        self.assertTrue(fiend.nodes[1].exact)
        self.assertEqual(fiend.nodes[1].template_id, "printed-keyword-list-v1")

        neriv = self._compile("Neriv, Crackling Vanguard", self.reg_with_caps).faces[0]
        self.assertTrue(neriv.nodes[0].exact)
        self.assertEqual(neriv.nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(neriv.nodes[1].exact)
        self.assertTrue(neriv.nodes[1].lowerable)
        self.assertEqual(neriv.nodes[1].template_id, "create-fixed-creature-token-v2")

        protector = self._compile("Protector of the Wastes", self.reg_with_caps).faces[0]
        self.assertTrue(protector.nodes[0].exact)
        self.assertEqual(protector.nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(protector.nodes[2].exact)
        self.assertTrue(protector.nodes[2].lowerable)
        self.assertEqual(protector.nodes[2].template_id, "keyword-action-monstrosity-fixed-v1")

        shiko = self._compile("Shiko and Narset, Unified", self.reg_with_caps).faces[0]
        self.assertTrue(shiko.nodes[0].exact)
        self.assertEqual(shiko.nodes[0].template_id, "printed-keyword-list-v1")

    def test_p2_wire_sa_49_fail_closed_without_caps_or_none(self) -> None:
        checks = (
            ("Necropolis Fiend", CAPABILITY_NECROPOLIS_FIEND_ACTIVATED),
            ("Neriv, Crackling Vanguard", CAPABILITY_NERIV_ATTACK_EXILE),
            ("Protector of the Wastes", CAPABILITY_PROTECTOR_EXILE_TRIGGER),
            ("Reunion of the House", CAPABILITY_REUNION_REANIMATE),
            ("Selvala's Stampede", CAPABILITY_SELVALAS_STAMPEDE),
            ("Shiko and Narset, Unified", CAPABILITY_SHIKO_NARSET_FLURRY),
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

    def test_p2_wire_sa_49_generated_programs_contract(self) -> None:
        for name in FAMILY_CARDS:
            card = self.db.lookup(name)
            progs = generated_programs(self.db, card, capability_registry=self.reg_with_caps)
            for prog in progs:
                self.assertTrue(bool(prog.key))
                self.assertTrue(bool(prog.oracle_id))
            self.assertFalse(any("p2-sa-49" in prog.key for prog in progs))

    def test_p2_wire_sa_49_rulings_neriv_and_necropolis(self) -> None:
        with self.assertRaises(GameRuleError):
            resolve_necropolis_fiend_ability(announced_x=-1, graveyard_card_ids=(), target_ref="c1")
        with self.assertRaises(GameRuleError):
            resolve_necropolis_fiend_ability(announced_x=2, graveyard_card_ids=("g1",), target_ref="c1")
        with self.assertRaises(GameRuleError):
            resolve_necropolis_fiend_ability(announced_x=2, graveyard_card_ids=("g1", "g1"), target_ref="c1")
        fiend_ok = resolve_necropolis_fiend_ability(announced_x=3, graveyard_card_ids=("g1", "g2", "g3"), target_ref="c1")
        self.assertEqual((fiend_ok.power_delta, fiend_ok.toughness_delta, fiend_ok.duration), (-3, -3, "until_end_of_turn"))
        fiend_fizz = resolve_necropolis_fiend_ability(announced_x=1, graveyard_card_ids=("g1",), target_ref="c1", target_is_legal=False)
        self.assertTrue(fiend_fizz.fizzled)
        self.assertEqual(fiend_fizz.exiled_graveyard_ids, ("g1",))

        tokens = (
            {"controller": "p1", "is_token": True, "type_line": "Creature — Elf"},
            {"controller": "p1", "is_token": True, "type_line": "Creature — Elf"},
            {"controller": "p1", "is_token": True, "type_line": "Creature — Goblin"},
            {"controller": "p2", "is_token": True, "type_line": "Creature — Soldier"},
            {"controller": "p1", "is_token": False, "type_line": "Creature — Dragon"},
        )
        self.assertEqual(effective_token_english_name(tokens[0]), "Elf Token")
        self.assertEqual(count_differently_named_tokens(tokens, controller="p1"), 2)
        neriv_no_cmd = resolve_neriv_attack_trigger(
            controller="p1",
            controlled_tokens=tokens,
            library_top_card_ids=("l1", "l2", "l3"),
            attacked_with_commander_this_turn=False,
        )
        self.assertEqual(neriv_no_cmd.exiled_card_ids, ("l1", "l2"))
        self.assertEqual(neriv_no_cmd.playable_card_ids, ())
        neriv_cmd = resolve_neriv_attack_trigger(
            controller="p1",
            controlled_tokens=tokens,
            library_top_card_ids=("l1", "l2", "l3"),
            attacked_with_commander_this_turn=True,
        )
        self.assertEqual(neriv_cmd.playable_card_ids, ("l1", "l2"))

    def test_p2_wire_sa_49_rulings_protector_and_stampede(self) -> None:
        ok = resolve_protector_exile_trigger(
            (
                {"object_id": "a1", "controller": "p2", "type_line": "Artifact"},
                {"object_id": "e1", "controller": "p3", "type_line": "Enchantment"},
            )
        )
        self.assertEqual(ok.exiled_target_ids, ("a1", "e1"))
        with self.assertRaises(GameRuleError):
            resolve_protector_exile_trigger(
                (
                    {"object_id": "a1", "controller": "p2", "type_line": "Artifact"},
                    {"object_id": "e1", "controller": "p2", "type_line": "Enchantment"},
                )
            )
        with self.assertRaises(GameRuleError):
            resolve_protector_exile_trigger(({"object_id": "c1", "controller": "p2", "type_line": "Creature — Bear"},))
        self.assertEqual(apply_monstrosity_designation(is_monstrous=False, plus_one_counters=0, monstrosity_n=3), (True, 3, True))
        self.assertEqual(apply_monstrosity_designation(is_monstrous=True, plus_one_counters=3, monstrosity_n=3), (True, 3, False))

        with self.assertRaises(GameRuleError):
            resolve_selvalas_stampede(vote_order=(("p1", "abstain"),), library_cards=())
        stampede = resolve_selvalas_stampede(
            vote_order=(("p1", "wild"), ("p2", "wild"), ("p3", "free")),
            library_cards=(
                {"object_id": "land1", "type_line": "Basic Land — Forest"},
                {"object_id": "cr1", "type_line": "Creature — Elf"},
                {"object_id": "inst1", "type_line": "Instant"},
                {"object_id": "cr2", "type_line": "Creature — Bear"},
                {"object_id": "cr3", "type_line": "Creature — Hydra"},
            ),
            hand_permanent_choices=({"object_id": "h1", "type_line": "Artifact"},),
        )
        self.assertEqual(stampede.creatures_put_onto_battlefield, ("cr1", "cr2"))
        self.assertEqual(stampede.shuffled_back_ids, ("land1", "inst1"))
        self.assertEqual(stampede.permanents_from_hand, ("h1",))
        self.assertEqual(
            stampede.order,
            ("vote", "wild_creatures_enter", "shuffle_rest", "free_hand_permanents_enter"),
        )

    def test_p2_wire_sa_49_rulings_reunion_and_shiko_narset(self) -> None:
        reunion_ok = resolve_reunion_of_the_house(
            (
                {"object_id": "c1", "type_line": "Creature — Knight", "power": 5},
                {"object_id": "c2", "type_line": "Creature — Knight", "power": 5},
                {"object_id": "c3", "type_line": "Creature — Clone", "power": 0},
            )
        )
        self.assertFalse(reunion_ok.fizzled)
        self.assertEqual(reunion_ok.returned_card_ids, ("c1", "c2", "c3"))
        self.assertEqual(reunion_ok.self_destination, "exile")

        reunion_fizz = resolve_reunion_of_the_house(
            (
                {"object_id": "c1", "type_line": "Creature — Lhurgoyf", "power": 6},
                {"object_id": "c2", "type_line": "Creature — Giant", "power": 5},
            )
        )
        self.assertTrue(reunion_fizz.fizzled)
        self.assertEqual(reunion_fizz.returned_card_ids, ())
        self.assertEqual(reunion_fizz.self_destination, "graveyard")

        self.assertFalse(
            resolve_shiko_narset_flurry(
                spells_cast_this_turn_including_this=1,
                targets_permanent_or_player=True,
            ).triggered
        )
        flurry_copy = resolve_shiko_narset_flurry(
            spells_cast_this_turn_including_this=2,
            targets_permanent_or_player=True,
            spell_type_line="Enchantment — Aura",
        )
        self.assertTrue(flurry_copy.copied_spell)
        self.assertFalse(flurry_copy.drew_card)
        self.assertTrue(flurry_copy.becomes_token_on_resolution)
        self.assertFalse(flurry_copy.counts_as_created_token)
        self.assertFalse(flurry_copy.counts_as_cast)
        self.assertTrue(flurry_copy.preserves_x_and_modes)

        flurry_draw = resolve_shiko_narset_flurry(
            spells_cast_this_turn_including_this=2,
            targets_permanent_or_player=False,
        )
        self.assertFalse(flurry_draw.copied_spell)
        self.assertTrue(flurry_draw.drew_card)
