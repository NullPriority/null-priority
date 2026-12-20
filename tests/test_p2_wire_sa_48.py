from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_sa_48 to p2_wire_specs/sa_43_56.json.
import json as _sa_json
from pathlib import Path as _sa_Path

_SA_SPEC_HANDLERS = {h["handler_id"]: h for h in _sa_json.loads((_sa_Path(__file__).resolve().parent.parent / "quorune" / "compiler" / "p2_wire_specs" / "sa_43_56.json").read_text(encoding="utf-8"))["handlers"]}
HAMMERHEAD_BOUNCE_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-48-hammerhead-tyrant"]["nodes"][0]["capability_deps"])
HAMMERHEAD_BOUNCE_DEPS = ('permanent.return.owner_hand', 'trigger.event.normalized_public_action', 'trigger.placement.apnap')
INFANTRY_SHIELD_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-48-infantry-shield"]["nodes"][0]["capability_deps"])
INFANTRY_SHIELD_DEPS = ('attachment.equip.fixed_mana', 'combat.block.menace', 'token.creation.fixed_definition', 'trigger.keyword.mobilize.fixed')
IRONWILL_FORGER_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-48-ironwill-forger"]["nodes"][0]["capability_deps"])
IRONWILL_FORGER_DEPS = ('token.creation.fixed_copy', 'trigger.placement.apnap')
KAYA_ALL_CAPS = ('activated.loyalty.exile_all_graveyards_create_spirits', 'activated.loyalty.team_deathtouch_and_token_counter', 'activated.loyalty.twice_tokens_until_end_of_turn', 'activation.loyalty.committed_usage', 'card.exile.public_graveyard', 'combat.block.flying', 'combat.damage.assignment.deathtouch', 'continuous.ability.fixed_query_keyword_grant', 'token.creation.fixed_definition', 'token.creation.global_quantity_replacement')
KAYA_MINUS_SIX_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-48-kaya-geist-hunter"]["nodes"][2]["capability_deps"])
KAYA_MINUS_SIX_DEPS = ('activation.loyalty.committed_usage', 'card.exile.public_graveyard', 'combat.block.flying', 'token.creation.fixed_definition')
KAYA_MINUS_TWO_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-48-kaya-geist-hunter"]["nodes"][1]["capability_deps"])
KAYA_MINUS_TWO_DEPS = ('activation.loyalty.committed_usage', 'token.creation.global_quantity_replacement')
KAYA_PLUS_ONE_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-48-kaya-geist-hunter"]["nodes"][0]["capability_deps"])
KAYA_PLUS_ONE_DEPS = ('activation.loyalty.committed_usage', 'combat.damage.assignment.deathtouch', 'continuous.ability.fixed_query_keyword_grant')
LIER_FLASHBACK_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-48-lier-disciple-of-the-drowned"]["nodes"][0]["capability_deps"])
LIER_FLASHBACK_DEPS = ('casting.flashback.target_printed_mana_until_cleanup', 'stack.counter.prohibition.fixed_query_static', 'zone.change.destination_replacement')
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_48 import (
    ALREADY_EXACT_CARDS,
    CAPABILITY_HAMMERHEAD_BOUNCE,
    CAPABILITY_INFANTRY_SHIELD,
    CAPABILITY_IRONWILL_FORGER,
    CAPABILITY_KAYA_MINUS_SIX,
    CAPABILITY_KAYA_MINUS_TWO,
    CAPABILITY_KAYA_PLUS_ONE,
    CAPABILITY_LIER_FLASHBACK,
    FAMILY_CARDS,
    apply_kaya_minus_two_replacement,
    can_ironwill_forger_grant_myriad,
    evaluate_lier_flashback,
    infantry_shield_grant,
    permanent_mana_value,
    resolve_hammerhead_tyrant_trigger,
    resolve_kaya_minus_six,
    resolve_kaya_plus_one,
    resolve_mobilize_tokens,
    resolve_myriad_tokens,
    spell_mana_value,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_NEW_CAPS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("Hammerhead Tyrant", CAPABILITY_HAMMERHEAD_BOUNCE, HAMMERHEAD_BOUNCE_DEPS, ("202.3", "202.3e", "603.2")),
    ("Infantry Shield", CAPABILITY_INFANTRY_SHIELD, INFANTRY_SHIELD_DEPS, ("301.5", "702.110", "508.4")),
    ("Ironwill Forger", CAPABILITY_IRONWILL_FORGER, IRONWILL_FORGER_DEPS, ("508.4", "603.2", "603.4", "702.116", "707.2")),
    ("Kaya, Geist Hunter", CAPABILITY_KAYA_PLUS_ONE, KAYA_PLUS_ONE_DEPS, ("602.2", "606.3", "702.2")),
    ("Kaya, Geist Hunter", CAPABILITY_KAYA_MINUS_TWO, KAYA_MINUS_TWO_DEPS, ("602.2", "606.3", "611.2b", "614.1a")),
    ("Kaya, Geist Hunter", CAPABILITY_KAYA_MINUS_SIX, KAYA_MINUS_SIX_DEPS, ("111.1", "602.2", "606.3", "702.9")),
    ("Lier, Disciple of the Drowned", CAPABILITY_LIER_FLASHBACK, LIER_FLASHBACK_DEPS, ("601.2b", "601.2f", "613.1f", "702.34a")),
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
                    "quorune.compiler.p2_wire_sa_48",
                    "quorune.rules.p2_sa_48",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-sa-48 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-sa-48 clause"],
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
                "positive_tests": ["test_p2_wire_sa_48_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_48_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_48_preserves_already_exact_nodes_and_card"],
                "multiplayer_tests": ["test_p2_wire_sa_48_rulings_ironwill_forger"],
                "privacy_tests": ["test_p2_wire_sa_48_rulings_lier"],
                "replay_tests": ["test_p2_wire_sa_48_generated_programs_contract"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_48.",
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
                    "quorune.compiler.p2_wire_sa_48",
                    "quorune.rules.p2_sa_48",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-sa-48 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-sa-48 clause"],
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
                "positive_tests": ["test_p2_wire_sa_48_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_48_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_48_preserves_already_exact_nodes_and_card"],
                "multiplayer_tests": ["test_p2_wire_sa_48_rulings_ironwill_forger"],
                "privacy_tests": ["test_p2_wire_sa_48_rulings_lier"],
                "replay_tests": ["test_p2_wire_sa_48_generated_programs_contract"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_48.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA48Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    def _compile(self, name: str, registry: CapabilityRegistry | None):
        card = self.db.lookup(name)
        return compile_oracle_card(card, capability_registry=registry)

    def test_p2_wire_sa_48_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {name for h in handlers if h.source.startswith("p2_wire_specs.sa_43_56:sa-48-") for name in h.face_names}
        self.assertEqual(claimed, set(FAMILY_CARDS))
        for exact_name in ALREADY_EXACT_CARDS:
            self.assertNotIn(exact_name, claimed)

    def test_p2_wire_sa_48_all_cards_exact_with_caps(self) -> None:
        expected_caps = {
            "Hammerhead Tyrant": (1, HAMMERHEAD_BOUNCE_CAPS),
            "Infantry Shield": (0, INFANTRY_SHIELD_CAPS),
            "Ironwill Forger": (0, IRONWILL_FORGER_CAPS),
            "Kaya, Geist Hunter": (0, KAYA_PLUS_ONE_CAPS),
            "Lier, Disciple of the Drowned": (1, LIER_FLASHBACK_CAPS),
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
        kaya = self._compile("Kaya, Geist Hunter", self.reg_with_caps).faces[0]
        self.assertEqual(set(kaya.nodes[1].capability_dependencies), set(KAYA_MINUS_TWO_CAPS))
        self.assertEqual(set(kaya.nodes[2].capability_dependencies), set(KAYA_MINUS_SIX_CAPS))

    def test_p2_wire_sa_48_preserves_already_exact_nodes_and_card(self) -> None:
        hammer = self._compile("Hammerhead Tyrant", self.reg_with_caps).faces[0]
        self.assertTrue(hammer.nodes[0].exact)
        self.assertTrue(hammer.nodes[0].lowerable)
        self.assertEqual(hammer.nodes[0].template_id, "printed-keyword-list-v1")

        shield = self._compile("Infantry Shield", self.reg_with_caps).faces[0]
        self.assertTrue(shield.nodes[1].exact)
        self.assertTrue(shield.nodes[1].lowerable)
        self.assertEqual(shield.nodes[1].template_id, "printed-keyword-list-v1")

        lier = self._compile("Lier, Disciple of the Drowned", self.reg_with_caps).faces[0]
        self.assertTrue(lier.nodes[0].exact)
        self.assertTrue(lier.nodes[0].lowerable)
        self.assertEqual(lier.nodes[0].template_id, "static-spell-query-uncounterable-v1")

        lord = self._compile("Lord of the Forsaken", self.reg_with_caps).faces[0]
        self.assertTrue(lord.exact)
        self.assertEqual(lord.residuals, ())
        self.assertTrue(all(n.exact and n.lowerable for n in lord.nodes))

    def test_p2_wire_sa_48_fail_closed_without_caps_or_none(self) -> None:
        checks = (
            ("Hammerhead Tyrant", CAPABILITY_HAMMERHEAD_BOUNCE),
            ("Infantry Shield", CAPABILITY_INFANTRY_SHIELD),
            ("Ironwill Forger", CAPABILITY_IRONWILL_FORGER),
            ("Kaya, Geist Hunter", CAPABILITY_KAYA_PLUS_ONE),
            ("Kaya, Geist Hunter", CAPABILITY_KAYA_MINUS_TWO),
            ("Kaya, Geist Hunter", CAPABILITY_KAYA_MINUS_SIX),
            ("Lier, Disciple of the Drowned", CAPABILITY_LIER_FLASHBACK),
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

        self.assertTrue(CAPABILITY_KAYA_PLUS_ONE in KAYA_ALL_CAPS)
        self.assertTrue(CAPABILITY_KAYA_MINUS_TWO in KAYA_ALL_CAPS)
        self.assertTrue(CAPABILITY_KAYA_MINUS_SIX in KAYA_ALL_CAPS)

    def test_p2_wire_sa_48_generated_programs_contract(self) -> None:
        for name in FAMILY_CARDS + ALREADY_EXACT_CARDS:
            card = self.db.lookup(name)
            progs = generated_programs(self.db, card, capability_registry=self.reg_with_caps)
            for prog in progs:
                self.assertTrue(bool(prog.key))
                self.assertTrue(bool(prog.oracle_id))
            self.assertFalse(any("p2-sa-48" in prog.key for prog in progs))

    def test_p2_wire_sa_48_rulings_hammerhead_tyrant(self) -> None:
        # 2025-04-04: X on a spell uses chosen X; X on a permanent is 0.
        self.assertEqual(spell_mana_value(2, x_count=1, chosen_x=3), 5)
        self.assertEqual(permanent_mana_value(2), 2)
        res = resolve_hammerhead_tyrant_trigger(
            controller="p1",
            cast_spell_base_mv=2,
            cast_spell_x_count=1,
            cast_spell_chosen_x=3,
            target={"object_id": "perm1", "controller": "p2", "owner": "p2", "type_line": "Creature — Hydra", "base_mana_value": 2},
        )
        self.assertEqual((res.returned_object_id, res.destination, res.owner), ("perm1", "hand", "p2"))
        # Up to one target (None is legal).
        self.assertIsNone(resolve_hammerhead_tyrant_trigger(controller="p1", cast_spell_base_mv=1, target=None).returned_object_id)
        with self.assertRaises(GameRuleError):
            resolve_hammerhead_tyrant_trigger(
                controller="p1",
                cast_spell_base_mv=5,
                target={"object_id": "l1", "controller": "p2", "type_line": "Land — Island", "base_mana_value": 0},
            )
        with self.assertRaises(GameRuleError):
            resolve_hammerhead_tyrant_trigger(
                controller="p1",
                cast_spell_base_mv=2,
                target={"object_id": "c1", "controller": "p2", "type_line": "Creature — Dragon", "base_mana_value": 4},
            )

    def test_p2_wire_sa_48_rulings_infantry_shield(self) -> None:
        grant = infantry_shield_grant(3)
        self.assertTrue(grant.grants_menace)
        self.assertEqual(grant.mobilize_x, 3)
        tokens = resolve_mobilize_tokens(equipped_power=3, attack_targets=("p2", "pw1", "battle1"))
        self.assertEqual(len(tokens), 3)
        self.assertEqual([t.attacking_target for t in tokens], ["p2", "pw1", "battle1"])
        self.assertTrue(all(t.tapped and not t.declared_as_attacker and t.sacrifice_at_next_end_step for t in tokens))
        with self.assertRaises(GameRuleError):
            resolve_mobilize_tokens(equipped_power=2, attack_targets=("p2",))

    def test_p2_wire_sa_48_rulings_ironwill_forger(self) -> None:
        self.assertFalse(can_ironwill_forger_grant_myriad(controls_commander=False, target={"controller": "p1", "type_line": "Creature — Human"}, controller="p1"))
        self.assertFalse(can_ironwill_forger_grant_myriad(controls_commander=True, target={"controller": "p1", "type_line": "Legendary Creature — Human"}, controller="p1"))
        self.assertTrue(can_ironwill_forger_grant_myriad(controls_commander=True, target={"controller": "p1", "type_line": "Creature — Bear"}, controller="p1"))
        # Only one opponent (defending player) -> no tokens.
        self.assertEqual(
            resolve_myriad_tokens(
                source_creature={"name": "Grizzly Bears"},
                opponents=("p2",),
                defending_player="p2",
            ),
            (),
        )
        # Multiple opponents -> tokens attacking player or planeswalker, never a battle.
        tokens = resolve_myriad_tokens(
            source_creature={"name": "Grizzly Bears"},
            opponents=("p2", "p3", "p4"),
            defending_player="p2",
            target_choices={"p3": ("player", "p3"), "p4": ("planeswalker", "pw_jace")},
        )
        self.assertEqual(len(tokens), 2)
        self.assertTrue(all(t.tapped and not t.declared_as_attacker and not t.triggers_myriad and t.triggers_enters and t.exile_at_end_of_combat for t in tokens))
        self.assertTrue(all(not t.copies_counters_or_attachments and not t.copies_non_copy_effects for t in tokens))
        with self.assertRaises(GameRuleError):
            resolve_myriad_tokens(
                source_creature={"name": "Grizzly Bears"},
                opponents=("p2", "p3"),
                defending_player="p2",
                target_choices={"p3": ("battle", "b1")},
            )

    def test_p2_wire_sa_48_rulings_kaya(self) -> None:
        plus = resolve_kaya_plus_one(
            controller="p1",
            controlled_creatures=(
                {"object_id": "t1", "controller": "p1", "type_line": "Creature — Spirit", "is_token": True},
                {"object_id": "n1", "controller": "p1", "type_line": "Creature — Human", "is_token": False},
            ),
            counter_target={"object_id": "t1", "controller": "p1", "type_line": "Creature — Spirit", "is_token": True},
        )
        self.assertEqual(plus.deathtouch_granted_to, ("t1", "n1"))
        self.assertEqual(plus.counter_target, "t1")
        with self.assertRaises(GameRuleError):
            resolve_kaya_plus_one(
                controller="p1",
                controlled_creatures=(),
                counter_target={"object_id": "n1", "controller": "p1", "type_line": "Creature — Human", "is_token": False},
            )

        doubled = apply_kaya_minus_two_replacement(
            active=True,
            controller="p1",
            token_controller="p1",
            original_tokens=({"name": "Spirit", "power": 1, "toughness": 1},),
        )
        self.assertEqual(len(doubled), 2)
        self.assertEqual(doubled[0], doubled[1])

        ult = resolve_kaya_minus_six(
            graveyards={"p1": ({"object_id": "g1"}, {"object_id": "g2"}), "p2": ({"object_id": "g3"},)}
        )
        self.assertEqual(ult.spirit_token_count, 3)
        self.assertEqual(ult.exiled_card_ids, ("g1", "g2", "g3"))
        self.assertEqual(ult.spirit_characteristics["keywords"], ("flying",))

    def test_p2_wire_sa_48_rulings_lier(self) -> None:
        ok = evaluate_lier_flashback(
            {"object_id": "i1", "type_line": "Instant", "mana_cost": "{1}{U}"},
            owner="p1",
            controller="p1",
            zone="graveyard",
        )
        self.assertTrue(ok.castable)
        self.assertEqual(ok.flashback_cost, "{1}{U}")
        self.assertTrue(ok.exile_on_leave_stack)
        self.assertFalse(ok.allows_alternative_costs)
        self.assertTrue(ok.allows_additional_costs)

        no_cost = evaluate_lier_flashback(
            {"object_id": "a1", "type_line": "Sorcery", "mana_cost": ""},
            owner="p1",
            controller="p1",
            zone="graveyard",
        )
        self.assertFalse(no_cost.castable)
        self.assertEqual(no_cost.reason, "no_mana_cost")

        # 2025-10-02 ruling: Adventure / Omen castable as Adventure / Omen half only.
        adv = evaluate_lier_flashback(
            {
                "object_id": "bg1",
                "type_line": "Creature — Giant",
                "mana_cost": "{2}{R}",
                "alt_face_kind": "adventure",
                "alt_face_type_line": "Instant — Adventure",
                "alt_face_mana_cost": "{1}{R}",
            },
            owner="p1",
            controller="p1",
            zone="graveyard",
        )
        self.assertTrue(adv.castable)
        self.assertEqual(adv.casting_face, "adventure")
        self.assertEqual(adv.flashback_cost, "{1}{R}")
