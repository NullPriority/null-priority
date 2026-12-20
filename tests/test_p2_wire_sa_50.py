from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
# Constants migrated from retired quorune.compiler.p2_wire_sa_50 to p2_wire_specs/sa_43_56.json.
import json as _sa_json
from pathlib import Path as _sa_Path

_SA_SPEC_HANDLERS = {h["handler_id"]: h for h in _sa_json.loads((_sa_Path(__file__).resolve().parent.parent / "quorune" / "compiler" / "p2_wire_specs" / "sa_43_56.json").read_text(encoding="utf-8"))["handlers"]}
STEWARD_STATIC_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-50-steward-of-the-harvest"]["nodes"][0]["capability_deps"])
STEWARD_STATIC_DEPS = ('card.exile.public_graveyard', 'continuous.ability.battlefield_creature_activation_grant')
STORMBREATH_MONSTROUS_TRIGGER_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-50-stormbreath-dragon"]["nodes"][0]["capability_deps"])
STORMBREATH_MONSTROUS_TRIGGER_DEPS = ('keyword_action.monstrosity.fixed', 'trigger.placement.apnap')
TASIGUR_ACTIVATED_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-50-tasigur-the-golden-fang"]["nodes"][0]["capability_deps"])
TASIGUR_ACTIVATED_DEPS = ('activation.library_mill.fixed_cost', 'casting.payment.delve')
TIP_THE_SCALES_SPELL_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-50-tip-the-scales"]["nodes"][0]["capability_deps"])
TIP_THE_SCALES_SPELL_DEPS = ('continuous.power_toughness.live_quantity', 'trigger.placement.apnap')
TRANSCENDENT_DRAGON_TRIGGER_CAPS: tuple[str, ...] = tuple(_SA_SPEC_HANDLERS["sa-50-transcendent-dragon"]["nodes"][0]["capability_deps"])
TRANSCENDENT_DRAGON_TRIGGER_DEPS = ('casting.permission.classic_flash_cleanup', 'stack.counter.destination_replacement', 'stack.counter.effect', 'trigger.placement.apnap', 'zone.change.destination_replacement')
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_50 import (
    CAPABILITY_STEWARD_STATIC,
    CAPABILITY_STORMBREATH_MONSTROUS_TRIGGER,
    CAPABILITY_TASIGUR_ACTIVATED,
    CAPABILITY_TIP_THE_SCALES_SPELL,
    CAPABILITY_TRANSCENDENT_DRAGON_TRIGGER,
    FAMILY_CARDS,
    WIRED_CARDS,
    collect_steward_granted_abilities,
    intrinsic_basic_land_mana_abilities,
    is_activated_ability_text,
    resolve_monstrosity_activation,
    resolve_stormbreath_monstrous_trigger,
    resolve_tasigur_activation,
    resolve_tip_the_scales,
    resolve_transcendent_dragon_etb,
    rewrite_self_reference_name,
    validate_delve_exile_count,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_NEW_CAPS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "Steward of the Harvest",
        CAPABILITY_STEWARD_STATIC,
        STEWARD_STATIC_DEPS,
        ("201.5", "305.6", "602.1", "607.2a", "613.1f"),
    ),
    (
        "Stormbreath Dragon",
        CAPABILITY_STORMBREATH_MONSTROUS_TRIGGER,
        STORMBREATH_MONSTROUS_TRIGGER_DEPS,
        ("120.3", "603.2", "608.2h", "701.37a", "701.37b"),
    ),
    (
        "Tasigur, the Golden Fang",
        CAPABILITY_TASIGUR_ACTIVATED,
        TASIGUR_ACTIVATED_DEPS,
        ("115.1", "602.2", "608.2d", "701.17a", "702.66a"),
    ),
    (
        "Tip the Scales",
        CAPABILITY_TIP_THE_SCALES_SPELL,
        TIP_THE_SCALES_SPELL_DEPS,
        ("603.12", "608.2h", "613.4c", "701.21a"),
    ),
    (
        "Transcendent Dragon",
        CAPABILITY_TRANSCENDENT_DRAGON_TRIGGER,
        TRANSCENDENT_DRAGON_TRIGGER_DEPS,
        ("107.3b", "118.9", "118.9a", "118.9d", "603.4", "608.2g", "614.1a", "701.6a"),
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
                    "quorune.compiler.p2_wire_sa_50",
                    "quorune.rules.p2_sa_50",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-sa-50 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-sa-50 clause"],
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
                "positive_tests": ["test_p2_wire_sa_50_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_50_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_50_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_50_rulings_tasigur"],
                "privacy_tests": ["test_p2_wire_sa_50_rulings_stormbreath_dragon"],
                "replay_tests": ["test_p2_wire_sa_50_generated_programs_contract"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_50.",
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
                    "quorune.compiler.p2_wire_sa_50",
                    "quorune.rules.p2_sa_50",
                ],
                "applicability": {
                    "summary": f"Dedicated p2-sa-50 lowering for {card_name}.",
                    "inputs": ["oracle text matching canonical p2-sa-50 clause"],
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
                "positive_tests": ["test_p2_wire_sa_50_all_cards_exact_with_caps"],
                "negative_tests": ["test_p2_wire_sa_50_fail_closed_without_caps_or_none"],
                "interaction_tests": ["test_p2_wire_sa_50_preserves_already_exact_nodes"],
                "multiplayer_tests": ["test_p2_wire_sa_50_rulings_tasigur"],
                "privacy_tests": ["test_p2_wire_sa_50_rulings_stormbreath_dragon"],
                "replay_tests": ["test_p2_wire_sa_50_generated_programs_contract"],
                "blockers": [],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_50.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
            }
        )
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA50Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.default_reg = load_default_capability_registry()
        cls.reg_with_caps = _registry_with_fragment_caps()

    def _compile(self, name: str, registry: CapabilityRegistry | None):
        card = self.db.lookup(name)
        return compile_oracle_card(card, capability_registry=registry)

    def test_p2_wire_sa_50_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {name for h in handlers if h.source.startswith("p2_wire_specs.sa_43_56:sa-50-") for name in h.face_names}
        self.assertEqual(claimed, set(WIRED_CARDS))
        self.assertNotIn("Temple of the Dragon Queen", claimed)

    def test_p2_wire_sa_50_all_cards_exact_with_caps(self) -> None:
        expected_caps = {
            "Steward of the Harvest": (1, STEWARD_STATIC_CAPS),
            "Stormbreath Dragon": (2, STORMBREATH_MONSTROUS_TRIGGER_CAPS),
            "Tasigur, the Golden Fang": (1, TASIGUR_ACTIVATED_CAPS),
            "Tip the Scales": (0, TIP_THE_SCALES_SPELL_CAPS),
            "Transcendent Dragon": (2, TRANSCENDENT_DRAGON_TRIGGER_CAPS),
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

        # Temple of the Dragon Queen remains exact with default registry untouched.
        temple = self._compile("Temple of the Dragon Queen", self.default_reg)
        self.assertEqual(temple.status, "exact")
        self.assertTrue(temple.faces[0].exact)
        self.assertEqual(temple.faces[0].residuals, ())

    def test_p2_wire_sa_50_preserves_already_exact_nodes(self) -> None:
        steward = self._compile("Steward of the Harvest", self.reg_with_caps).faces[0]
        self.assertTrue(steward.nodes[0].exact)
        self.assertTrue(steward.nodes[0].lowerable)
        self.assertEqual(
            steward.nodes[0].template_id,
            "exile-target-land-card-from-owner-you-graveyard-v1-fixed-up-to-3-target-set-v1",
        )

        storm = self._compile("Stormbreath Dragon", self.reg_with_caps).faces[0]
        self.assertTrue(storm.nodes[0].exact)
        self.assertTrue(storm.nodes[0].lowerable)
        self.assertEqual(storm.nodes[0].template_id, "printed-keyword-list-v1")
        self.assertTrue(storm.nodes[1].exact)
        self.assertTrue(storm.nodes[1].lowerable)
        self.assertEqual(storm.nodes[1].template_id, "keyword-action-monstrosity-fixed-v1")

        tasigur = self._compile("Tasigur, the Golden Fang", self.reg_with_caps).faces[0]
        self.assertTrue(tasigur.nodes[0].exact)
        self.assertTrue(tasigur.nodes[0].lowerable)
        self.assertEqual(tasigur.nodes[0].template_id, "ordinary-delve-payment-v1")

        dragon = self._compile("Transcendent Dragon", self.reg_with_caps).faces[0]
        self.assertTrue(dragon.nodes[0].exact)
        self.assertTrue(dragon.nodes[0].lowerable)
        self.assertEqual(dragon.nodes[0].template_id, "printed-flash-cast-permission-v1")
        self.assertTrue(dragon.nodes[1].exact)
        self.assertTrue(dragon.nodes[1].lowerable)
        self.assertEqual(dragon.nodes[1].template_id, "printed-keyword-list-v1")

    def test_p2_wire_sa_50_fail_closed_without_caps_or_none(self) -> None:
        checks = (
            ("Steward of the Harvest", CAPABILITY_STEWARD_STATIC),
            ("Stormbreath Dragon", CAPABILITY_STORMBREATH_MONSTROUS_TRIGGER),
            ("Tasigur, the Golden Fang", CAPABILITY_TASIGUR_ACTIVATED),
            ("Tip the Scales", CAPABILITY_TIP_THE_SCALES_SPELL),
            ("Transcendent Dragon", CAPABILITY_TRANSCENDENT_DRAGON_TRIGGER),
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

    def test_p2_wire_sa_50_generated_programs_contract(self) -> None:
        for name in FAMILY_CARDS:
            card = self.db.lookup(name)
            progs = generated_programs(self.db, card, capability_registry=self.reg_with_caps)
            for prog in progs:
                self.assertTrue(bool(prog.key))
                self.assertTrue(bool(prog.oracle_id))
            # Newly wired p2_sa_50 nodes are lowerable=False, so they must not emit generic programs.
            self.assertFalse(any("p2-sa-50" in prog.key for prog in progs))

    def test_p2_wire_sa_50_rulings_steward_of_the_harvest(self) -> None:
        self.assertTrue(is_activated_ability_text("{T}: Add {G}."))
        self.assertFalse(is_activated_ability_text("Whenever this land enters, gain 1 life."))
        self.assertEqual(
            intrinsic_basic_land_mana_abilities("Land — Forest Island"),
            ("{T}: Add {U}.", "{T}: Add {G}."),
        )
        self.assertEqual(
            rewrite_self_reference_name("Sacrifice Gavony Township: Draw a card.", "Gavony Township", "Grizzly Bears"),
            "Sacrifice Grizzly Bears: Draw a card.",
        )
        granted = collect_steward_granted_abilities(
            [
                {
                    "card_ref": "l1",
                    "name": "Stomping Ground",
                    "type_line": "Land — Mountain Forest",
                    "exiled_with_steward": True,
                    "abilities": ("As Stomping Ground enters, you may pay 2 life.",),
                },
                {
                    "card_ref": "l2",
                    "name": "Maze of Ith",
                    "type_line": "Land",
                    "exiled_with_steward": True,
                    "abilities": ("{T}: Untap target attacking creature Maze of Ith targets.",),
                },
                {
                    "card_ref": "l3",
                    "name": "Other Exile",
                    "type_line": "Land — Swamp",
                    "exiled_with_steward": False,
                    "abilities": ("{T}: Add {B}.",),
                },
            ],
            recipient_name="Llanowar Elves",
        )
        texts = [g.ability_text for g in granted]
        self.assertIn("{T}: Add {R}.", texts)
        self.assertIn("{T}: Add {G}.", texts)
        self.assertIn("{T}: Untap target attacking creature Llanowar Elves targets.", texts)
        self.assertFalse(any("pay 2 life" in t for t in texts))
        self.assertFalse(any("{B}" in t for t in texts))

    def test_p2_wire_sa_50_rulings_stormbreath_dragon(self) -> None:
        first = resolve_monstrosity_activation(already_monstrous=False, on_battlefield=True, n=3)
        self.assertTrue(first.became_monstrous)
        self.assertEqual(first.counters_added, 3)
        self.assertTrue(first.triggered_monstrous_ability)

        second = resolve_monstrosity_activation(already_monstrous=True, on_battlefield=True, n=3)
        self.assertFalse(second.became_monstrous)
        self.assertEqual(second.counters_added, 0)
        self.assertFalse(second.triggered_monstrous_ability)
        self.assertTrue(second.still_monstrous)

        left = resolve_monstrosity_activation(already_monstrous=False, on_battlefield=False, n=3)
        self.assertFalse(left.triggered_monstrous_ability)

        dmg = resolve_stormbreath_monstrous_trigger({"p2": 5, "p3": 0, "p4": 3})
        self.assertEqual(dmg.damage_by_opponent, (("p2", 5), ("p3", 0), ("p4", 3)))

    def test_p2_wire_sa_50_rulings_tasigur(self) -> None:
        self.assertEqual(validate_delve_exile_count(generic_mana_requirement=5, exiled_count=5), 5)
        with self.assertRaises(GameRuleError):
            validate_delve_exile_count(generic_mana_requirement=5, exiled_count=6)

        res = resolve_tasigur_activation(
            library_top_to_bottom=["c1", "c2", "c3"],
            graveyard=[
                {"card_ref": "old_spell", "type_line": "Instant"},
                {"card_ref": "c1", "type_line": "Land — Swamp"},
                {"card_ref": "c2", "type_line": "Creature — Bear"},
            ],
            opponents=["p2", "p3"],
            chosen_opponent="p2",
            opponent_chosen_card_ref="old_spell",
        )
        self.assertFalse(res.targeted)
        self.assertEqual(res.milled_cards, ("c1", "c2"))
        self.assertEqual(res.returned_card, "old_spell")

        with self.assertRaises(GameRuleError):
            resolve_tasigur_activation(
                library_top_to_bottom=["c1", "c2"],
                graveyard=[
                    {"card_ref": "c1", "type_line": "Land — Swamp"},
                    {"card_ref": "c2", "type_line": "Creature — Bear"},
                ],
                opponents=["p2"],
                chosen_opponent="p2",
                opponent_chosen_card_ref="c1",
            )

    def test_p2_wire_sa_50_rulings_tip_the_scales(self) -> None:
        empty = resolve_tip_the_scales(controlled_creatures=[], chosen_sacrifice_ref=None)
        self.assertFalse(empty.reflexive_triggered)
        self.assertEqual(empty.x_value, 0)

        res = resolve_tip_the_scales(
            controlled_creatures=[{"card_ref": "c1", "toughness": 6}],
            chosen_sacrifice_ref="c1",
        )
        self.assertTrue(res.reflexive_triggered)
        self.assertEqual(res.x_value, 6)
        self.assertEqual((res.delta_power, res.delta_toughness), (-6, -6))

        with self.assertRaises(GameRuleError):
            resolve_tip_the_scales(
                controlled_creatures=[{"card_ref": "c1", "toughness": 6}],
                chosen_sacrifice_ref=None,
            )

    def test_p2_wire_sa_50_rulings_transcendent_dragon(self) -> None:
        not_cast = resolve_transcendent_dragon_etb(
            was_cast=False,
            target_spell_counterable=True,
            target_spell_has_x=False,
            choose_to_cast=True,
        )
        self.assertFalse(not_cast.triggered)

        uncounterable = resolve_transcendent_dragon_etb(
            was_cast=True,
            target_spell_counterable=False,
            target_spell_has_x=False,
            choose_to_cast=True,
        )
        self.assertTrue(uncounterable.triggered)
        self.assertFalse(uncounterable.countered)
        self.assertFalse(uncounterable.exiled)

        free_x = resolve_transcendent_dragon_etb(
            was_cast=True,
            target_spell_counterable=True,
            target_spell_has_x=True,
            choose_to_cast=True,
        )
        self.assertTrue(free_x.countered)
        self.assertTrue(free_x.exiled)
        self.assertTrue(free_x.cast_free_during_resolution)
        self.assertTrue(free_x.x_forced_zero)
        self.assertTrue(free_x.timing_ignored)

        with self.assertRaises(GameRuleError):
            resolve_transcendent_dragon_etb(
                was_cast=True,
                target_spell_counterable=True,
                target_spell_has_x=False,
                choose_to_cast=True,
                used_alternative_cost=True,
            )
        with self.assertRaises(GameRuleError):
            resolve_transcendent_dragon_etb(
                was_cast=True,
                target_spell_counterable=True,
                target_spell_has_x=False,
                choose_to_cast=True,
                paid_mandatory_additional_costs=False,
            )
