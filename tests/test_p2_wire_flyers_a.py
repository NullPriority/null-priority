"""Compiler-wiring, fail-closed gating, and Scryfall ruling tests for ``p2_wire_flyers_a``."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

from pathlib import Path
import unittest

from quorune.carddb import CardDatabase
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from capability_registry_support import build_filtered_spec_registry, build_trusted_spec_row
# Constants migrated from retired quorune.compiler.p2_wire_flyers_a to p2_wire_specs/sb_3.json.
ARCHANGEL_CAPABILITY = 'choice.enters.apnap_war_or_peace_linked_pt'
ARCHANGEL_OF_STRIFE_NAME = 'Archangel of Strife'
COMBAT_CALLIGRAPHER_CAPABILITY = 'token.creation.combat_calligrapher_inkling_attack'
COMBAT_CALLIGRAPHER_NAME = 'Combat Calligrapher'
CONUNDRUM_SPHINX_CAPABILITY = 'trigger.attack.apnap_card_name_simultaneous_top_reveal'
CONUNDRUM_SPHINX_NAME = 'Conundrum Sphinx'
DJINN_CAPABILITY = 'activated.control.noncombat_exchange_two_nonlegendary_creatures'
DJINN_OF_INFINITE_DECEITS_NAME = 'Djinn of Infinite Deceits'
DRAGON_WHELP_CAPABILITY = 'activated.pump.fourth_activation_delayed_end_step_sacrifice'
DRAGON_WHELP_NAME = 'Dragon Whelp'
P2_FACE_HANDLERS = tuple(h for h in discover_p2_face_handlers(refresh=True) if h.source == "p2_wire_flyers_a")
from quorune.oracle_ir import compile_oracle_card, generated_programs
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from quorune.rules.p2_flyers_a import (
    ArchangelChoiceState,
    DragonWhelpTurnState,
    activate_dragon_whelp,
    archangel_pt_bonus,
    can_activate_djinn_exchange,
    cleanup_dragon_whelp_turn,
    combat_calligrapher_can_attack,
    combat_calligrapher_triggers,
    combined_archangel_pt_bonus,
    conundrum_public_view,
    record_archangel_entry_choices,
    remove_archangel_instance,
    resolve_conundrum_sphinx_trigger,
    resolve_djinn_exchange,
    resolve_end_step_sacrifices,
    validate_djinn_targets,
)
from common import resolve_pinned_card_db
from runtime_assertion_support import build_p2_wire_reg_without_cap, setup_p2_wire_temp_registry_class

PINNED_DB = resolve_pinned_card_db()

PROFILE = "commander_review"

_NEW_CAP_SPECS: tuple[dict[str, object], ...] = (
    {
        "id": ARCHANGEL_CAPABILITY,
        "official_rules": ["607.1", "613.4c", "614.12", "702.9"],
        "dependencies": ["continuous.ability.static_characteristic_grant", "trigger.placement.apnap"],
        "implementation_components": [
            "quorune.rules.p2_flyers_a.record_archangel_entry_choices",
            "quorune.rules.p2_flyers_a.archangel_pt_bonus",
            "quorune.rules.p2_flyers_a.combined_archangel_pt_bonus",
            "quorune.rules.p2_flyers_a.remove_archangel_instance",
            "quorune.compiler.p2_wire_flyers_a.compile_archangel_of_strife_faces",
        ],
        "tests": [
            "tests.test_p2_wire_flyers_a.P2WireFlyersATests.test_p2_wire_flyers_a_archangel_exact_and_fail_closed",
            "tests.test_p2_wire_flyers_a.P2WireFlyersATests.test_p2_wire_flyers_a_archangel_rulings",
        ],
    },
    {
        "id": COMBAT_CALLIGRAPHER_CAPABILITY,
        "official_rules": ["508.3a", "603.2", "702.9"],
        "dependencies": [
            "token.creation.attacker_declared_defender",
            "trigger.event.normalized_public_action",
            "trigger.placement.apnap",
        ],
        "implementation_components": [
            "quorune.rules.p2_flyers_a.combat_calligrapher_token_effect",
            "quorune.rules.p2_flyers_a.combat_calligrapher_triggers",
            "quorune.rules.p2_flyers_a.combat_calligrapher_can_attack",
            "quorune.compiler.p2_wire_flyers_a.compile_combat_calligrapher_faces",
        ],
        "tests": [
            "tests.test_p2_wire_flyers_a.P2WireFlyersATests.test_p2_wire_flyers_a_combat_calligrapher_exact_and_fail_closed",
            "tests.test_p2_wire_flyers_a.P2WireFlyersATests.test_p2_wire_flyers_a_combat_calligrapher_restriction_and_triggers",
        ],
    },
    {
        "id": CONUNDRUM_SPHINX_CAPABILITY,
        "official_rules": ["201.4", "603.2", "702.9"],
        "dependencies": ["trigger.event.normalized_public_action", "trigger.placement.apnap"],
        "implementation_components": [
            "quorune.rules.p2_flyers_a.resolve_conundrum_sphinx_trigger",
            "quorune.rules.p2_flyers_a.conundrum_public_view",
            "quorune.compiler.p2_wire_flyers_a.compile_conundrum_sphinx_faces",
        ],
        "tests": [
            "tests.test_p2_wire_flyers_a.P2WireFlyersATests.test_p2_wire_flyers_a_conundrum_sphinx_exact_and_fail_closed",
            "tests.test_p2_wire_flyers_a.P2WireFlyersATests.test_p2_wire_flyers_a_conundrum_sphinx_rulings",
        ],
    },
    {
        "id": DJINN_CAPABILITY,
        "official_rules": ["602.1", "701.10", "702.9"],
        "dependencies": ["activation.mana_cost.static_generic", "continuous.control.permanent_exchange"],
        "implementation_components": [
            "quorune.rules.p2_flyers_a.can_activate_djinn_exchange",
            "quorune.rules.p2_flyers_a.validate_djinn_targets",
            "quorune.rules.p2_flyers_a.resolve_djinn_exchange",
            "quorune.compiler.p2_wire_flyers_a.compile_djinn_of_infinite_deceits_faces",
        ],
        "tests": [
            "tests.test_p2_wire_flyers_a.P2WireFlyersATests.test_p2_wire_flyers_a_djinn_exact_and_fail_closed",
            "tests.test_p2_wire_flyers_a.P2WireFlyersATests.test_p2_wire_flyers_a_djinn_rulings",
        ],
    },
    {
        "id": DRAGON_WHELP_CAPABILITY,
        "official_rules": ["602.1", "603.7", "702.9"],
        "dependencies": ["activation.mana_cost.static_generic", "trigger.delayed.fixed_object_action"],
        "implementation_components": [
            "quorune.rules.p2_flyers_a.activate_dragon_whelp",
            "quorune.rules.p2_flyers_a.resolve_end_step_sacrifices",
            "quorune.rules.p2_flyers_a.cleanup_dragon_whelp_turn",
            "quorune.compiler.p2_wire_flyers_a.compile_dragon_whelp_faces",
        ],
        "tests": [
            "tests.test_p2_wire_flyers_a.P2WireFlyersATests.test_p2_wire_flyers_a_dragon_whelp_exact_and_fail_closed",
            "tests.test_p2_wire_flyers_a.P2WireFlyersATests.test_p2_wire_flyers_a_dragon_whelp_rulings",
        ],
    },
)

ALL_NEW_CAP_IDS: tuple[str, ...] = tuple(str(spec["id"]) for spec in _NEW_CAP_SPECS)


def _trusted_row(spec: dict[str, object]) -> dict[str, object]:
    return build_trusted_spec_row(spec, summary_label='flyers_a')


def _build_temp_registry(
    base_data: dict[str, object],
    tmp_dir: Path,
    filename: str,
    *,
    include_ids: tuple[str, ...],
    omit_id: str | None = None,
    evidence_fingerprint: str | None = None,
) -> CapabilityRegistry:
    return build_filtered_spec_registry(
        base_data,
        ALL_NEW_CAP_IDS,
        _NEW_CAP_SPECS,
        _trusted_row,
        include_ids=include_ids,
        omit_id=omit_id,
        evidence_fingerprint=evidence_fingerprint,
    )


class P2WireFlyersATests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        setup_p2_wire_temp_registry_class(
            cls, registry_path=DEFAULT_CAPABILITY_REGISTRY,
            load_default_fn=load_default_capability_registry,
            read_doc_fn=read_capability_registry_document,
            build_temp_registry_fn=_build_temp_registry,
            card_db_cls=CardDatabase, pinned_db=PINNED_DB, include_ids=ALL_NEW_CAP_IDS,
            db=cls.db,
        )

    def _reg_without_cap(self, cap_id: str) -> CapabilityRegistry:
        return build_p2_wire_reg_without_cap(
            self, cap_id, build_temp_registry_fn=_build_temp_registry, include_ids=ALL_NEW_CAP_IDS,
        )

    def _assert_wired_exact_and_fail_closed(
        self,
        card_name: str,
        cap_id: str,
        expected_node_count: int,
        expected_exact_node_indices: tuple[int, ...],
        expected_wired_node_indices: tuple[int, ...],
    ) -> None:
        rec = self.db.lookup(card_name)

        # Positive under reg_with_caps.
        ir = compile_oracle_card(rec, capability_registry=self.reg_with_caps, capability_profile=PROFILE)
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.material_residuals, ())
        face = ir.faces[0]
        self.assertTrue(face.exact)
        self.assertEqual(len(face.nodes), expected_node_count)
        for idx in expected_exact_node_indices:
            self.assertTrue(face.nodes[idx].exact)
            self.assertTrue(face.nodes[idx].lowerable)
            self.assertEqual(face.nodes[idx].residual_ids, ())
        for idx in expected_wired_node_indices:
            node = face.nodes[idx]
            self.assertTrue(node.exact)
            self.assertFalse(node.lowerable)
            self.assertEqual(node.residual_ids, ())
            self.assertIn(cap_id, node.capability_dependencies)
            self.assertEqual(node.capability_dependencies, tuple(sorted(node.capability_dependencies)))

        # generated_programs must succeed cleanly without crashing.
        programs = generated_programs(
            self.db,
            rec,
            capability_registry=self.reg_with_caps,
            capability_profile=PROFILE,
        )
        self.assertIsInstance(programs, list)

        # Fail-closed when required capability is missing.
        reg_missing = self._reg_without_cap(cap_id)
        ir_missing = compile_oracle_card(rec, capability_registry=reg_missing, capability_profile=PROFILE)
        self.assertNotEqual(ir_missing.status, "exact")
        self.assertTrue(ir_missing.material_residuals)
        all_blockers = {b for r in ir_missing.material_residuals for b in r.blockers}
        self.assertTrue(
            f"capability:missing:{cap_id}" in all_blockers or f"capability:{cap_id}" in all_blockers,
            f"Expected missing blocker for {cap_id} in {sorted(all_blockers)}",
        )

        # Fail-closed when capability_registry is None.
        ir_none = compile_oracle_card(rec, capability_registry=None, capability_profile=PROFILE)
        self.assertNotEqual(ir_none.status, "exact")
        self.assertTrue(ir_none.material_residuals)
        none_blockers = {b for r in ir_none.material_residuals for b in r.blockers}
        self.assertIn(f"capability:{cap_id}", none_blockers)

    def test_p2_wire_flyers_a_autodiscovery_and_angelic_sleuth_baseline(self) -> None:
        discovered = discover_p2_face_handlers(refresh=True)
        discovered_faces = {name for handler in discovered for name in handler.face_names}
        expected_faces = {
            ARCHANGEL_OF_STRIFE_NAME,
            COMBAT_CALLIGRAPHER_NAME,
            CONUNDRUM_SPHINX_NAME,
            DJINN_OF_INFINITE_DECEITS_NAME,
            DRAGON_WHELP_NAME,
        }
        self.assertEqual(len(P2_FACE_HANDLERS), 5)
        self.assertTrue(expected_faces.issubset(discovered_faces))
        self.assertNotIn("Angelic Sleuth", discovered_faces)

        sleuth = self.db.lookup("Angelic Sleuth")
        ir = compile_oracle_card(sleuth, capability_registry=self.reg_with_caps, capability_profile=PROFILE)
        self.assertEqual(ir.status, "exact")
        self.assertEqual(ir.material_residuals, ())

    def test_p2_wire_flyers_a_archangel_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            ARCHANGEL_OF_STRIFE_NAME,
            ARCHANGEL_CAPABILITY,
            expected_node_count=4,
            expected_exact_node_indices=(0,),
            expected_wired_node_indices=(1, 2, 3),
        )

    def test_p2_wire_flyers_a_combat_calligrapher_exact_and_fail_closed(self) -> None:
        from quorune.rules.attacker_declared_defender_token import CAPABILITY
        from wire_assertion_support import dispatch_unclaimed_nodes

        rec = self.db.lookup(COMBAT_CALLIGRAPHER_NAME)
        ir = compile_oracle_card(rec, capability_registry=self.reg_with_caps, capability_profile=PROFILE)
        self.assertEqual(ir.status, "exact", ir.material_residuals)
        self.assertEqual(ir.material_residuals, ())
        face, = ir.faces
        self.assertTrue(face.exact)
        self.assertEqual(len(face.nodes), 3)
        for node in face.nodes:
            self.assertTrue(node.exact and node.lowerable)
            self.assertEqual(node.residual_ids, ())
        self.assertIn(CAPABILITY, face.nodes[2].capability_dependencies)
        self.assertNotIn(COMBAT_CALLIGRAPHER_CAPABILITY, face.nodes[2].capability_dependencies)
        programs = generated_programs(
            self.db, rec, capability_registry=self.reg_with_caps, capability_profile=PROFILE,
        )
        self.assertIsInstance(programs, list)
        self.assertTrue(any(CAPABILITY in p.capability_dependencies for p in programs))

        # Remove the real production authority, preserving the historical wire.
        from copy import deepcopy
        data = deepcopy(self.base_data)
        row = next(c for c in data["capabilities"] if c["id"] == CAPABILITY)
        row.update(status="blocked", blockers=["Withdraw the defender binding"])
        blocked = CapabilityRegistry(data)
        blocked.mark_evidence_verified(self._evidence_fingerprint)
        denied = compile_oracle_card(rec, capability_registry=blocked, capability_profile=PROFILE)
        self.assertNotEqual(denied.status, "exact")
        self.assertTrue(denied.material_residuals)
        self.assertFalse(denied.faces[0].nodes[2].exact)
        self.assertEqual(denied.faces[0].nodes[2].template_id, face.nodes[2].template_id)
        self.assertTrue(any(CAPABILITY in b for r in denied.material_residuals for b in r.blockers))

        def fallback(registry):
            return dispatch_unclaimed_nodes(face, (2,), registry=registry, profile=PROFILE)

        wired = fallback(self.reg_with_caps)
        self.assertTrue(wired.exact, wired.residuals)
        self.assertEqual(wired.nodes[:2], face.nodes[:2])
        node = wired.nodes[2]
        self.assertTrue(node.exact)
        self.assertFalse(node.lowerable)
        self.assertEqual(node.residual_ids, ())
        self.assertIn(COMBAT_CALLIGRAPHER_CAPABILITY, node.capability_dependencies)
        self.assertEqual(node.capability_dependencies, tuple(sorted(node.capability_dependencies)))
        for registry in (self._reg_without_cap(COMBAT_CALLIGRAPHER_CAPABILITY), None):
            with self.subTest(registry_present=registry is not None):
                failed = fallback(registry)
                self.assertFalse(failed.exact)
                blockers = {b for residual in failed.residuals if residual.material for b in residual.blockers}
                expected = {f"capability:{COMBAT_CALLIGRAPHER_CAPABILITY}"}
                if registry is not None:
                    expected.add(f"capability:missing:{COMBAT_CALLIGRAPHER_CAPABILITY}")
                self.assertTrue(expected & blockers, blockers)

    def test_p2_wire_flyers_a_conundrum_sphinx_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            CONUNDRUM_SPHINX_NAME,
            CONUNDRUM_SPHINX_CAPABILITY,
            expected_node_count=2,
            expected_exact_node_indices=(0,),
            expected_wired_node_indices=(1,),
        )

    def test_p2_wire_flyers_a_djinn_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            DJINN_OF_INFINITE_DECEITS_NAME,
            DJINN_CAPABILITY,
            expected_node_count=2,
            expected_exact_node_indices=(0,),
            expected_wired_node_indices=(1,),
        )

    def test_p2_wire_flyers_a_dragon_whelp_exact_and_fail_closed(self) -> None:
        self._assert_wired_exact_and_fail_closed(
            DRAGON_WHELP_NAME,
            DRAGON_WHELP_CAPABILITY,
            expected_node_count=2,
            expected_exact_node_indices=(0,),
            expected_wired_node_indices=(1,),
        )

    def test_p2_wire_flyers_a_archangel_rulings(self) -> None:
        seats = ("p1", "p2", "p3", "p4")
        seen: list[tuple[str, tuple[tuple[str, str], ...]]] = []

        def chooser(seat: str, prior: tuple[tuple[str, str], ...]) -> str:
            seen.append((seat, prior))
            return {"p2": "war", "p3": "peace", "p4": "war", "p1": "peace"}[seat]

        a1 = record_archangel_entry_choices("arch-1", seats, "p2", chooser)
        # Ruling: active player chooses first; each player knows previous choices.
        self.assertEqual([s for s, _ in seen], ["p2", "p3", "p4", "p1"])
        self.assertEqual(seen[0][1], ())
        self.assertEqual(seen[2][1], (("p2", "war"), ("p3", "peace")))
        # Ruling: enters as 9/6 (war) or 6/9 (peace).
        self.assertEqual(archangel_pt_bonus(a1, "p2"), (3, 0))
        self.assertEqual(archangel_pt_bonus(a1, "p3"), (0, 3))
        # Ruling: two Archangels stack (war + peace -> +3/+3).
        a2 = record_archangel_entry_choices(
            "arch-2",
            seats,
            "p2",
            lambda seat, _: "peace" if seat == "p2" else "war",
        )
        self.assertEqual(combined_archangel_pt_bonus((a1, a2), "p2"), (3, 3))
        # Ruling: leaving battlefield immediately removes bonus.
        remaining = remove_archangel_instance((a1, a2), "arch-1")
        self.assertEqual(combined_archangel_pt_bonus(remaining, "p2"), (0, 3))
        self.assertEqual(ArchangelChoiceState.from_dict(a1.to_dict()), a1)

    def test_p2_wire_flyers_a_combat_calligrapher_restriction_and_triggers(self) -> None:
        self.assertFalse(combat_calligrapher_can_attack("p1", ("Inkling",), defender_seat="p1"))
        self.assertFalse(
            combat_calligrapher_can_attack("p1", ("inkling",), defending_planeswalker_controller="p1")
        )
        self.assertTrue(combat_calligrapher_can_attack("p1", ("Inkling",), defender_seat="p2"))
        self.assertTrue(combat_calligrapher_can_attack("p1", ("Angel",), defender_seat="p1"))
        triggers = combat_calligrapher_triggers("p1", ("p1", "p2", "p3"), "p2", ("p1", "p3", "p3"))
        self.assertEqual(len(triggers), 1)
        self.assertEqual(triggers[0]["token_controller"], "p2")
        self.assertEqual(triggers[0]["defending_player"], "p3")

    def test_p2_wire_flyers_a_conundrum_sphinx_rulings(self) -> None:
        seats = ("p1", "p2", "p3")
        libraries = {
            "p1": ({"id": "c1", "name": "Sol Ring"},),
            "p2": ({"id": "c2", "name": "Lightning Bolt"},),
            "p3": ({"id": "c3", "name": "Brainstorm"},),
        }
        hands = {"p1": (), "p2": (), "p3": ()}
        seen_names: list[tuple[str, tuple[tuple[str, str], ...]]] = []

        def chooser(seat: str, prior: tuple[tuple[str, str], ...]) -> str:
            seen_names.append((seat, prior))
            # p1 guesses p2's card; p2 guesses own card; p3 misses.
            return {"p2": "Lightning Bolt", "p3": "Counterspell", "p1": "Lightning Bolt"}[seat]

        new_libs, new_hands, res = resolve_conundrum_sphinx_trigger(
            "sphinx-1",
            seats,
            "p2",
            libraries,
            hands,
            chooser,
        )
        # Ruling: APNAP naming order.
        self.assertEqual([s for s, _ in seen_names], ["p2", "p3", "p1"])
        # Ruling: matching another player's guess still sends card to bottom.
        self.assertEqual(len(new_hands["p2"]), 1)
        self.assertEqual(len(new_hands["p1"]), 0)
        self.assertEqual(new_libs["p1"][0]["id"], "c1")
        self.assertEqual(len(new_hands["p3"]), 0)
        self.assertEqual(new_libs["p3"][0]["id"], "c3")
        self.assertEqual(len(conundrum_public_view(res, "p1")["public_reveals"]), 3)

    def test_p2_wire_flyers_a_djinn_rulings(self) -> None:
        ok, reason = can_activate_djinn_exchange(
            phase="combat",
            step="declare_attackers",
            tapped=False,
            has_summoning_sickness=False,
        )
        self.assertFalse(ok)
        self.assertEqual(reason, "cannot_activate_during_combat")

        creatures = {
            "a": {"controller": "p2", "is_creature": True, "legendary": False},
            "b": {"controller": "p3", "is_creature": True, "legendary": False},
            "c": {"controller": "p2", "is_creature": True, "legendary": False},
            "leg": {"controller": "p3", "is_creature": True, "legendary": True},
        }
        # Ruling: activator p1 need not control either target.
        self.assertEqual(validate_djinn_targets(creatures, "a", "b", "p1"), (True, None))
        swapped, status = resolve_djinn_exchange(creatures, "a", "b", activator="p1")
        self.assertEqual(status, "exchanged")
        self.assertEqual(swapped["a"]["controller"], "p3")
        self.assertEqual(swapped["b"]["controller"], "p2")

        # Ruling: same controller at resolution -> nothing happens.
        same, same_status = resolve_djinn_exchange(creatures, "a", "c", activator="p1")
        self.assertEqual(same_status, "same_controller")
        self.assertEqual(same["a"]["controller"], "p2")

        # Ruling: one illegal target -> fizzle, no swap.
        fizzle, fizzle_status = resolve_djinn_exchange(creatures, "a", "leg", activator="p1")
        self.assertEqual(fizzle_status, "fizzled_one_illegal")
        self.assertEqual(fizzle["a"]["controller"], "p2")

    def test_p2_wire_flyers_a_dragon_whelp_rulings(self) -> None:
        state = DragonWhelpTurnState(source_ref="whelp-1")
        for _ in range(3):
            state, ok, err = activate_dragon_whelp(
                state,
                turn_number=4,
                current_step="main1",
                red_mana_available=1,
            )
            self.assertTrue(ok)
            self.assertIsNone(err)
        # Ruling: first 3 activations create no delayed sacrifice trigger.
        self.assertEqual(len(state.pending_sacrifice_triggers), 0)

        # Ruling: 4th & 5th activations each schedule a delayed trigger.
        state, _, _ = activate_dragon_whelp(state, turn_number=4, current_step="main1", red_mana_available=1)
        state, _, _ = activate_dragon_whelp(state, turn_number=4, current_step="main1", red_mana_available=1)
        self.assertEqual(len(state.pending_sacrifice_triggers), 2)
        self.assertEqual(state.power_bonus, 5)
        state, due_count, sacrificed = resolve_end_step_sacrifices(state, turn_number=4, on_battlefield=True)
        self.assertEqual(due_count, 2)
        self.assertTrue(sacrificed)

        # Ruling: 4th activation during end step waits until next turn's end step.
        end_state = DragonWhelpTurnState(source_ref="whelp-2")
        for _ in range(4):
            end_state, _, _ = activate_dragon_whelp(
                end_state,
                turn_number=5,
                current_step="end_step",
                red_mana_available=1,
            )
        self.assertEqual(end_state.pending_sacrifice_triggers[0]["trigger_turn"], 6)
        cleaned = cleanup_dragon_whelp_turn(end_state)
        self.assertEqual(cleaned.activations_this_turn, 0)
        self.assertEqual(cleaned.power_bonus, 0)
        self.assertEqual(len(cleaned.pending_sacrifice_triggers), 1)
        _, due_next, sac_next = resolve_end_step_sacrifices(cleaned, turn_number=6, on_battlefield=True)
        self.assertEqual(due_next, 1)
        self.assertTrue(sac_next)


if __name__ == "__main__":
    unittest.main()
