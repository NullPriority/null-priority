from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
SPHINX_ACTIVATE_CAPS: tuple[str, ...] = (
    'activation.energy.fixed_payment',
    'activation.energy.pay_x_draw_x_cards',
    'cost.energy.fixed_resolution_payment',
    'zone.draw.library_to_hand',
)
SPHINX_ACTIVATE_DEPS: tuple[str, ...] = (
    'activation.energy.fixed_payment',
    'cost.energy.fixed_resolution_payment',
    'zone.draw.library_to_hand',
)
SPHINX_TRIGGER_CAPS: tuple[str, ...] = (
    'counter.producer.fixed_effect',
    'life.gain.fixed_public_scope',
    'trigger.life_gain.get_that_many_energy_counters',
    'trigger.placement.apnap',
)
SPHINX_TRIGGER_DEPS: tuple[str, ...] = (
    'counter.producer.fixed_effect',
    'life.gain.fixed_public_scope',
    'trigger.placement.apnap',
)
SUNKEN_PALACE_CAPS: tuple[str, ...] = (
    'activation.cost.exile_graveyard_cards',
    'activation.mana.exile_seven_graveyard_copy_spell_or_ability_on_spend',
    'activation.selected_zone_change.fixed',
    'mana.activated.fixed_output',
    'stack.copy.additional_spell_copy',
    'stack.copy.paid_nonmana_activation',
)
SUNKEN_PALACE_DEPS: tuple[str, ...] = (
    'activation.cost.exile_graveyard_cards',
    'activation.selected_zone_change.fixed',
    'mana.activated.fixed_output',
    'stack.copy.additional_spell_copy',
    'stack.copy.paid_nonmana_activation',
)
TARMOGOYF_NEST_CAPS: tuple[str, ...] = (
    'attachment.aura.simple_object',
    'condition.history.graveyard_card_types',
    'continuous.power_toughness.live_quantity',
    'static.aura.grant_create_tarmogoyf_token_ability',
    'token.creation.fixed_definition',
)
TARMOGOYF_NEST_DEPS: tuple[str, ...] = (
    'attachment.aura.simple_object',
    'condition.history.graveyard_card_types',
    'continuous.power_toughness.live_quantity',
    'token.creation.fixed_definition',
)
TEMPT_WITH_MAYHEM_CAPS: tuple[str, ...] = (
    'spell.tempting_offer.copy_target_instant_or_sorcery',
    'stack.copy.additional_spell_copy',
    'stack.copy.fixed_instant_or_sorcery',
    'target.revalidate_resolution',
)
TEMPT_WITH_MAYHEM_DEPS: tuple[str, ...] = (
    'stack.copy.additional_spell_copy',
    'stack.copy.fixed_instant_or_sorcery',
    'target.revalidate_resolution',
)
TITANS_VANGUARD_CAPS: tuple[str, ...] = (
    'continuous.characteristics.devoid',
    'counter.placement.mixed_controlled_recipients_plus_one',
    'trigger.cast_or_attack.colorless_creatures_plus_one_counter',
    'trigger.event.normalized_self_attack',
    'trigger.event.normalized_spell_cast',
    'trigger.placement.apnap',
)
TITANS_VANGUARD_DEPS: tuple[str, ...] = (
    'continuous.characteristics.devoid',
    'counter.placement.mixed_controlled_recipients_plus_one',
    'trigger.event.normalized_self_attack',
    'trigger.event.normalized_spell_cast',
    'trigger.placement.apnap',
)
from quorune.errors import GameRuleError
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.p2_sa_68 import (
    ALREADY_EXACT_CARDS,
    CAPABILITY_SPHINX_ACTIVATE,
    CAPABILITY_SPHINX_TRIGGER,
    CAPABILITY_SUNKEN_PALACE,
    CAPABILITY_TARMOGOYF_NEST,
    CAPABILITY_TEMPT_WITH_MAYHEM,
    CAPABILITY_TITANS_VANGUARD,
    FAMILY_CARDS,
    CreatureSnapshot,
    EnergyLifeGainEvent,
    StackObjectSnapshot,
    activate_sunken_palace_copy_mana,
    compute_tarmogoyf_token_spec,
    count_graveyard_card_types,
    enchanted_land_granted_ability_text,
    is_effective_colorless,
    resolve_sphinx_life_gain_triggers,
    resolve_sphinx_pay_energy_draw,
    resolve_sunken_palace_delayed_copy,
    resolve_tempt_with_mayhem,
    resolve_titans_vanguard_trigger,
)
from common import resolve_pinned_card_db

_PINNED_DB = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent / "quorune" / "rules" / "capability-registry.json"
)

_NEW_CAPS: tuple[tuple[str, str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "Sphinx of the Revelation",
        CAPABILITY_SPHINX_TRIGGER,
        SPHINX_TRIGGER_DEPS,
        ("122.1d", "119.9", "603.2"),
    ),
    (
        "Sphinx of the Revelation",
        CAPABILITY_SPHINX_ACTIVATE,
        SPHINX_ACTIVATE_DEPS,
        ("122.1d", "602.2b", "107.3a", "121.1"),
    ),
    (
        "Sunken Palace",
        CAPABILITY_SUNKEN_PALACE,
        SUNKEN_PALACE_DEPS,
        ("605.1a", "603.7", "707.10", "707.10c"),
    ),
    (
        "Tarmogoyf Nest",
        CAPABILITY_TARMOGOYF_NEST,
        TARMOGOYF_NEST_DEPS,
        ("303.4", "613.1f", "604.3", "111.3", "300.1"),
    ),
    (
        "Tempt with Mayhem",
        CAPABILITY_TEMPT_WITH_MAYHEM,
        TEMPT_WITH_MAYHEM_DEPS,
        ("707.10", "707.10c", "115.5", "101.4"),
    ),
    (
        "Titans' Vanguard",
        CAPABILITY_TITANS_VANGUARD,
        TITANS_VANGUARD_DEPS,
        ("702.114a", "603.2", "601.2i", "508.1m", "122.1a"),
    ),
)


def _cap_entry(
    card_name: str, cap_id: str, deps: tuple[str, ...], rules: tuple[str, ...]
) -> dict[str, object]:
    return {
        "id": cap_id,
        "version": 1,
        "status": "trusted",
        "official_rules": list(rules),
        "supported_profiles": ["traditional", "commander_duel", "commander_review"],
        "dependencies": list(deps),
        "implementation_components": [
            "quorune.compiler.p2_wire_sa_68",
            "quorune.rules.p2_sa_68",
        ],
        "applicability": {
            "summary": f"Dedicated p2-sa-68 lowering for {card_name}.",
            "inputs": ["oracle text matching canonical p2-sa-68 clause"],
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
        "positive_tests": ["test_p2_wire_sa_68_all_cards_exact_with_caps"],
        "negative_tests": ["test_p2_wire_sa_68_fail_closed_without_caps_or_none"],
        "interaction_tests": ["test_p2_wire_sa_68_preserves_already_exact_nodes"],
        "multiplayer_tests": ["test_p2_wire_sa_68_rulings_tempt_with_mayhem"],
        "privacy_tests": ["test_p2_wire_sa_68_rulings_sunken_palace"],
        "replay_tests": ["test_p2_wire_sa_68_generated_programs_returns_list"],
        "blockers": [],
        "dependency_fail_closed_status": "passed",
        "dependency_fail_closed_rationale": "Verified by explicit_capabilities_gate in p2_wire_sa_68.",
        "implementation_mutation_status": "killed",
        "implementation_mutation_rationale": "Verified by fail-closed tests without capability.",
    }


def _registry_with_fragment_caps() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw["capabilities"])
    existing_ids = {entry["id"] for entry in caps}
    for card_name, cap_id, deps, rules in _NEW_CAPS:
        if cap_id in existing_ids:
            continue
        caps.append(_cap_entry(card_name, cap_id, deps, rules))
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
        caps.append(_cap_entry(card_name, cap_id, deps, rules))
    raw["capabilities"] = caps
    registry = CapabilityRegistry(raw, _owns_document=True)
    registry.mark_evidence_verified(load_default_capability_registry()._evidence_fingerprint)
    return registry


class P2WireSA68Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(_PINNED_DB)
        cls.reg_with_caps = _registry_with_fragment_caps()

    def _compile(self, name: str, registry: CapabilityRegistry | None):
        card = self.db.lookup(name)
        return compile_oracle_card(
            card, capability_registry=registry, capability_profile="commander_review"
        )

    def test_p2_wire_sa_68_handlers_discovered(self) -> None:
        handlers = discover_p2_face_handlers(refresh=True)
        claimed = {
            name for h in handlers if h.source == "p2_wire_sa_68" for name in h.face_names
        }
        self.assertEqual(claimed, set(FAMILY_CARDS))
        for exact_name in ALREADY_EXACT_CARDS:
            self.assertNotIn(exact_name, claimed)

    def test_p2_wire_sa_68_all_cards_exact_with_caps(self) -> None:
        trenchpost = self._compile("Trenchpost", self.reg_with_caps)
        self.assertEqual(trenchpost.status, "exact")
        self.assertTrue(trenchpost.faces[0].exact)
        self.assertEqual(trenchpost.faces[0].residuals, ())

        expected_caps = {
            "Sphinx of the Revelation": (1, SPHINX_TRIGGER_CAPS),
            "Sunken Palace": (2, SUNKEN_PALACE_CAPS),
            "Tarmogoyf Nest": (1, TARMOGOYF_NEST_CAPS),
            "Tempt with Mayhem": (0, TEMPT_WITH_MAYHEM_CAPS),
            "Titans' Vanguard": (1, TITANS_VANGUARD_CAPS),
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
        sphinx = self._compile("Sphinx of the Revelation", self.reg_with_caps).faces[0]
        self.assertEqual(
            set(sphinx.nodes[2].capability_dependencies), set(SPHINX_ACTIVATE_CAPS)
        )

    def test_p2_wire_sa_68_preserves_already_exact_nodes(self) -> None:
        preserved = {
            "Sphinx of the Revelation": ((0, "front:n1"),),
            "Sunken Palace": ((0, "front:n1"), (1, "front:n2")),
            "Tarmogoyf Nest": ((0, "front:n1"),),
            "Titans' Vanguard": ((0, "front:n1:devoid"), (2, "front:n3")),
        }
        for name, checks in preserved.items():
            face = self._compile(name, self.reg_with_caps).faces[0]
            for node_idx, node_id in checks:
                node = face.nodes[node_idx]
                self.assertEqual(node.node_id, node_id)
                self.assertTrue(node.exact)
                self.assertTrue(node.lowerable)

    def test_p2_wire_sa_68_fail_closed_without_caps_or_none(self) -> None:
        for card_name, cap_id, _deps, _rules in _NEW_CAPS:
            reg_missing = _registry_without_cap(cap_id)
            ir_missing = self._compile(card_name, reg_missing)
            self.assertFalse(ir_missing.faces[0].exact)
            blockers_missing = {
                b for r in ir_missing.faces[0].residuals for b in r.blockers
            }
            self.assertIn(f"capability:missing:{cap_id}", blockers_missing)

            ir_none = self._compile(card_name, None)
            self.assertFalse(ir_none.faces[0].exact)
            blockers_none = {b for r in ir_none.faces[0].residuals for b in r.blockers}
            self.assertIn(f"capability:{cap_id}", blockers_none)

    def test_p2_wire_sa_68_generated_programs_returns_list(self) -> None:
        for name in FAMILY_CARDS:
            card = self.db.lookup(name)
            progs = generated_programs(
                self.db,
                card,
                capability_registry=self.reg_with_caps,
                capability_profile="commander_review",
            )
            self.assertIsInstance(progs, list)
            for prog in progs:
                self.assertTrue(prog.key)
                self.assertTrue(prog.oracle_id)
        trenchpost = self.db.lookup("Trenchpost")
        trench_progs = generated_programs(
            self.db,
            trenchpost,
            capability_registry=self.reg_with_caps,
            capability_profile="commander_review",
        )
        self.assertIsInstance(trench_progs, list)
        self.assertGreaterEqual(len(trench_progs), 1)

    def test_p2_wire_sa_68_rulings_sphinx(self) -> None:
        # Two lifelink creatures dealing combat damage cause two separate triggers.
        res = resolve_sphinx_life_gain_triggers(
            player_id="p1",
            starting_energy=2,
            life_gain_events=[
                EnergyLifeGainEvent("p1", 4),
                EnergyLifeGainEvent("p1", 3),
                EnergyLifeGainEvent("p2", 5),
                EnergyLifeGainEvent("p1", 0),
            ],
        )
        self.assertEqual(res.trigger_count, 2)
        self.assertEqual(res.energy_gained, 7)
        self.assertEqual(res.energy_after, 9)

        draw = resolve_sphinx_pay_energy_draw(
            player_id="p1",
            current_energy=9,
            x=4,
            mana_paid=True,
            source_tapped=True,
        )
        self.assertEqual(draw.cards_drawn, 4)
        self.assertEqual(draw.energy_after, 5)
        with self.assertRaises(GameRuleError):
            resolve_sphinx_pay_energy_draw(
                player_id="p1",
                current_energy=3,
                x=4,
                mana_paid=True,
                source_tapped=True,
            )

    def test_p2_wire_sa_68_rulings_sunken_palace(self) -> None:
        gy = [f"c{i}" for i in range(8)]
        act = activate_sunken_palace_copy_mana(
            controller_id="p1",
            graveyard_card_ids=gy,
            exiled_card_ids=gy[:7],
            mana_paid=True,
            source_tapped=True,
        )
        self.assertEqual(act.mana_added, "{U}")
        with self.assertRaises(GameRuleError):
            activate_sunken_palace_copy_mana(
                controller_id="p1",
                graveyard_card_ids=gy,
                exiled_card_ids=gy[:6],
                mana_paid=True,
                source_tapped=True,
            )

        # Mana abilities can't be copied.
        mana_ab = StackObjectSnapshot(
            object_id="m1",
            controller_id="p1",
            kind="mana_ability",
            is_mana_ability=True,
        )
        self.assertIsNone(
            resolve_sunken_palace_delayed_copy(activation=act, target_object=mana_ab)
        )

        # Countered original still copies; X/modes/divisions preserved; illegal retarget keeps old.
        orig = StackObjectSnapshot(
            object_id="s1",
            controller_id="p1",
            kind="spell",
            card_types=frozenset({"instant"}),
            x_value=5,
            modes=(1,),
            targets=("t1", "t2"),
            damage_division=(2, 3),
            additional_costs_paid=("kicker",),
            countered=True,
        )
        copy = resolve_sunken_palace_delayed_copy(
            activation=act,
            target_object=orig,
            new_targets=("t3", "illegal"),
            legal_targets={"t1", "t2", "t3"},
        )
        assert copy is not None
        self.assertFalse(copy.is_cast)
        self.assertEqual(copy.x_value, 5)
        self.assertEqual(copy.modes, (1,))
        self.assertEqual(copy.damage_division, (2, 3))
        self.assertEqual(copy.additional_costs_paid, ("kicker",))
        self.assertEqual(copy.targets, ("t3", "t2"))

    def test_p2_wire_sa_68_rulings_tarmogoyf_nest(self) -> None:
        self.assertEqual(
            enchanted_land_granted_ability_text(),
            "{1}{G}, {T}: Create a Tarmogoyf token.",
        )
        gy_cards = [
            ("kindred", "enchantment"),
            ("creature", "artifact"),
            ("land",),
            ("instant",),
        ]
        self.assertEqual(count_graveyard_card_types(gy_cards), 6)
        spec = compute_tarmogoyf_token_spec(gy_cards)
        self.assertEqual(spec.name, "Tarmogoyf")
        self.assertEqual(spec.mana_cost, "{1}{G}")
        self.assertEqual(spec.colors, frozenset({"G"}))
        self.assertEqual(spec.power, 6)
        self.assertEqual(spec.toughness, 7)

    def test_p2_wire_sa_68_rulings_tempt_with_mayhem(self) -> None:
        target = StackObjectSnapshot(
            object_id="bolt",
            controller_id="p1",
            kind="spell",
            card_types=frozenset({"instant"}),
            targets=("p2",),
        )
        with self.assertRaises(GameRuleError):
            resolve_tempt_with_mayhem(
                tempt_spell_id="bolt",
                controller_id="p1",
                target_spell=target,
                opponent_order=("p2", "p3"),
                opponent_choices={"p2": True, "p3": False},
            )

        res = resolve_tempt_with_mayhem(
            tempt_spell_id="tempt",
            controller_id="p1",
            target_spell=target,
            opponent_order=("p2", "p3", "p4"),
            opponent_choices={"p2": True, "p3": False, "p4": True},
        )
        self.assertEqual(res.opponents_who_copied, ("p2", "p4"))
        self.assertEqual(res.controller_copy_count, 3)
        # Bottom-to-top: p2, p4, p1, p1, p1 -> resolves p1, p1, p1, p4, p2
        self.assertEqual(
            [c.controller_id for c in res.stack_copies_bottom_to_top],
            ["p2", "p4", "p1", "p1", "p1"],
        )
        self.assertEqual(
            [c.controller_id for c in res.resolution_order],
            ["p1", "p1", "p1", "p4", "p2"],
        )
        self.assertTrue(all(not c.is_cast for c in res.resolution_order))

    def test_p2_wire_sa_68_rulings_titans_vanguard(self) -> None:
        vanguard = CreatureSnapshot(
            object_id="tv",
            controller_id="p1",
            is_creature=True,
            has_devoid=True,
            printed_colors=frozenset({"R", "G"}),
            zone="stack",
        )
        drone = CreatureSnapshot(
            object_id="d1",
            controller_id="p1",
            is_creature=True,
            has_devoid=True,
            printed_colors=frozenset({"R"}),
        )
        painted = CreatureSnapshot(
            object_id="d2",
            controller_id="p1",
            is_creature=True,
            has_devoid=True,
            printed_colors=frozenset({"R"}),
            granted_colors=frozenset({"B"}),
        )
        bear = CreatureSnapshot(
            object_id="b1",
            controller_id="p1",
            is_creature=True,
            has_devoid=False,
            printed_colors=frozenset({"G"}),
        )
        self.assertTrue(is_effective_colorless(vanguard))
        self.assertTrue(is_effective_colorless(drone))
        self.assertFalse(is_effective_colorless(painted))

        # Cast trigger excludes self (still on stack).
        cast_res = resolve_titans_vanguard_trigger(
            controller_id="p1",
            event_kind="cast",
            source_object_id="tv",
            permanents=(vanguard, drone, painted, bear),
        )
        self.assertEqual(cast_res, {"d1": 1})

        # Attack trigger includes self once on battlefield.
        vanguard_bf = CreatureSnapshot(
            object_id="tv",
            controller_id="p1",
            is_creature=True,
            has_devoid=True,
            printed_colors=frozenset({"R", "G"}),
            zone="battlefield",
        )
        atk_res = resolve_titans_vanguard_trigger(
            controller_id="p1",
            event_kind="attack",
            source_object_id="tv",
            permanents=(vanguard_bf, drone, painted, bear),
        )
        self.assertEqual(atk_res, {"tv": 1, "d1": 1})


if __name__ == "__main__":
    unittest.main()
