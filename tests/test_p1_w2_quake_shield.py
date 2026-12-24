"""P1-10 tests: Quakebringer (#150) and Floating Shield (#110)."""

from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import ContinuousEffectDuration, ContinuousEffectOrigin, Layer
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from quorune.rules.floating_shield import (
    CAPABILITY as SHIELD_CAP,
    TEMPLATE_ID as SHIELD_TEMPLATE,
    build_temporary_color_protection_effect,
    capture_chosen_color_lki,
    clear_end_of_turn_protection_effects,
    execute_floating_shield_protection,
)
from quorune.rules.quakebringer import (
    CAPABILITY as QUAKE_CAP,
    DAMAGE_AMOUNT,
    TEMPLATE_ID as QUAKE_TEMPLATE,
    execute_quakebringer_damage,
    should_trigger_quakebringer,
)
from common import resolve_pinned_card_db
from native_database_fixture import native_database_teardown

PINNED_DB = resolve_pinned_card_db()
def _registry_without(*cap_ids: str) -> CapabilityRegistry:
    excluded = set(cap_ids)
    base = load_default_capability_registry()
    raw = read_capability_registry_document(Path(DEFAULT_CAPABILITY_REGISTRY))
    raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in excluded]
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


def _make_state(players=("A", "B", "C", "D"), life=40):
    return SimpleNamespace(
        players={p: SimpleNamespace(life=life, eliminated=False, conceded=False) for p in players},
        turn_order=tuple(players),
        battlefield={},
        continuous_effects=[],
        timestamp_seq=1,
    )


def _make_card(
    instance_id: str,
    *,
    zone: str = "battlefield",
    controller: str = "A",
    owner: str = "A",
    type_line: str = "Creature — Giant Berserker",
    subtypes=None,
    card_types=None,
    designations=None,
    last_known_information=None,
):
    return SimpleNamespace(
        instance_id=instance_id,
        object_id=instance_id,
        zone=zone,
        controller=controller,
        owner=owner,
        type_line=type_line,
        subtypes=subtypes,
        card_types=card_types,
        designations=designations or {},
        last_known_information=last_known_information,
    )


class P1TenQuakeShieldTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.pinned_db = cls.db
        cls.default_registry = load_default_capability_registry()
        cls.registry = cls.default_registry
        cls.deck = DeckDefinition(
            "P110",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 59),
            ],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _place_card(self, engine, name: str, *, seat: str, zone: str, ref: str, is_token: bool = False) -> CardInstance:
        row = self.pinned_db.lookup(name, fuzzy=False)
        card = CardInstance(
            object_id="fixture:" + ref,
            ref=ref,
            oracle_id=row.oracle_id,
            printed_name=row.name,
            owner=seat,
            controller=seat,
            zone=zone,
            is_token=is_token,
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats) if zone in ("battlefield", "graveyard", "stack", "exile") else [seat],
            revealed_to=list(engine.seats) if zone in ("battlefield", "graveyard", "stack", "exile") else [seat],
        )
        engine.state.cards[card.object_id] = card
        if zone in engine.state.players[seat].zones:
            engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    # --- Quakebringer (#150) compiler tests ---

    def test_unregistered_effects_leave_material_gaps_instead_of_aborting_deck_review(self):
        from server.deck_readiness import assess_deck, programs_ready

        names = ("Quakebringer", "Floating Shield", "Plains")
        deck = DeckDefinition("Review", [DeckEntry(name) for name in names], [])
        checked = {}
        report = assess_deck(self.db, deck, checked_card_programs=checked)
        self.assertFalse(programs_ready(report))
        by_name = {row["name"]: row for row in report["cards"]}
        self.assertEqual(set(names), set(by_name))
        self.assertEqual("fully_playable", by_name["Plains"]["status"])
        for name in names[:2]:
            with self.subTest(card=name):
                row = by_name[name]
                self.assertIn("program_lowering", row["unresolved"])
                self.assertNotEqual("fully_playable", row["status"])
                self.assertFalse(row["card_program_strict_capability_ready"])
                self.assertTrue(checked[row["oracle_id"]].residuals)

    def test_p1_10_quakebringer_compiles_all_three_nodes_exact_with_extended_registry(self):
        record = self.db.lookup("Quakebringer", fuzzy=False)
        compiled = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(len(compiled.faces), 1)
        face = compiled.faces[0]
        self.assertEqual(len(face.nodes), 3)
        self.assertEqual(face.nodes[0].template_id, "static-life-gain-prohibition-opponent-v1")
        self.assertEqual(face.nodes[1].template_id, QUAKE_TEMPLATE)
        self.assertFalse(face.nodes[1].lowerable)
        self.assertIn("requires_effect_lowering", face.nodes[1].runtime_coverage)
        self.assertTrue(face.nodes[1].exact)
        self.assertEqual(face.nodes[1].active_zone, "battlefield|graveyard")
        self.assertEqual(face.nodes[1].event, "step.begin")
        self.assertEqual(face.nodes[1].capability_dependencies, (QUAKE_CAP,))
        self.assertEqual(face.nodes[2].template_id, "fixed-public-cast-lifecycle-v1")
        self.assertEqual(face.nodes[1].residual_ids, ())
        self.assertTrue(all(r.residual_id not in face.nodes[1].residual_ids for r in face.residuals))

    def test_p1_10_quakebringer_untrusted_registry_retains_dependency_residual(self):
        record = self.db.lookup("Quakebringer", fuzzy=False)
        compiled = compile_oracle_card(
            record,
            capability_registry=_registry_without(QUAKE_CAP),
            capability_profile="commander_review",
        )
        trigger = compiled.faces[0].nodes[1]
        self.assertFalse(trigger.lowerable)
        self.assertIn("requires_effect_lowering", trigger.runtime_coverage)
        self.assertFalse(trigger.exact)
        self.assertEqual(len(trigger.residual_ids), 1)
        residual = next(r for r in compiled.faces[0].residuals if r.residual_id == trigger.residual_ids[0])
        self.assertEqual(residual.kind, "dependency_contract")
        self.assertIn(f"capability:missing:{QUAKE_CAP}", residual.blockers)

    # --- Quakebringer (#150) rules tests ---

    def test_p1_10_quakebringer_battlefield_triggers_without_giant_subtype(self):
        state = _make_state()
        qb = _make_card("qb1", zone="battlefield", controller="A", owner="A", type_line="Creature — Human", subtypes=("Human",))
        state.battlefield["qb1"] = qb
        self.assertTrue(should_trigger_quakebringer(state, qb, "A"))
        self.assertFalse(should_trigger_quakebringer(state, qb, "B"))

    def test_p1_10_quakebringer_graveyard_with_giant_triggers_on_owners_upkeep(self):
        state = _make_state()
        qb = _make_card("qb1", zone="graveyard", controller="B", owner="A")
        giant = _make_card("g1", zone="battlefield", controller="A", owner="A", type_line="Creature — Giant")
        state.battlefield["g1"] = giant
        self.assertTrue(should_trigger_quakebringer(state, qb, "A"))
        self.assertFalse(should_trigger_quakebringer(state, qb, "B"))

    def test_p1_10_quakebringer_graveyard_without_giant_does_not_trigger(self):
        state = _make_state()
        qb = _make_card("qb1", zone="graveyard", controller="A", owner="A")
        opp_giant = _make_card("g2", zone="battlefield", controller="B", owner="B", type_line="Creature — Giant")
        state.battlefield["g2"] = opp_giant
        self.assertFalse(should_trigger_quakebringer(state, qb, "A"))
        for zone in ("hand", "library", "exile", "stack"):
            other = _make_card("qb_z", zone=zone, controller="A", owner="A")
            self.assertFalse(should_trigger_quakebringer(state, other, "A"))

    def test_p1_10_quakebringer_deals_two_to_each_living_opponent(self):
        state = _make_state()
        state.players["C"].eliminated = True
        qb = _make_card("qb1", zone="battlefield", controller="A", owner="A")
        dealt = execute_quakebringer_damage(state, qb, controller="A", amount=DAMAGE_AMOUNT)
        self.assertEqual(dealt, {"B": 2, "D": 2})
        self.assertEqual(state.players["A"].life, 40)
        self.assertEqual(state.players["B"].life, 38)
        self.assertEqual(state.players["C"].life, 40)
        self.assertEqual(state.players["D"].life, 38)

    def test_p1_10_quakebringer_resolves_after_leaving_zone_lki(self):
        state = _make_state()
        qb = _make_card("qb1", zone="graveyard", controller="A", owner="A")
        giant = _make_card("g1", zone="battlefield", controller="A", owner="A", type_line="Creature — Giant")
        state.battlefield["g1"] = giant
        self.assertTrue(should_trigger_quakebringer(state, qb, "A"))
        # Move Quakebringer to exile and remove the Giant after trigger was placed on stack
        qb.zone = "exile"
        state.battlefield.clear()
        dealt = execute_quakebringer_damage(state, qb, controller="A")
        self.assertEqual(dealt, {"B": 2, "C": 2, "D": 2})
        self.assertEqual(state.players["B"].life, 38)

    # --- Floating Shield (#110) compiler tests ---

    def test_p1_10_floating_shield_compiles_all_four_nodes_exact_with_extended_registry(self):
        record = self.db.lookup("Floating Shield", fuzzy=False)
        compiled = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual(len(compiled.faces), 1)
        face = compiled.faces[0]
        self.assertEqual(len(face.nodes), 4)
        self.assertEqual(face.nodes[0].template_id, "printed-keyword-list-v1")
        self.assertEqual(face.nodes[1].template_id, "intrinsic-entry-designation-v1")
        self.assertEqual(face.nodes[2].template_id, "continuous-attached-source-chosen-color-protection-v1")
        act = face.nodes[3]
        self.assertEqual(act.template_id, SHIELD_TEMPLATE)
        self.assertFalse(act.lowerable)
        self.assertIn("requires_effect_lowering", act.runtime_coverage)
        self.assertTrue(act.exact)
        self.assertEqual(act.active_zone, "battlefield")
        self.assertEqual(act.event, "activate")
        self.assertTrue(act.cost.get("sacrifice_source"))
        self.assertEqual(act.capability_dependencies, (SHIELD_CAP,))
        self.assertEqual(act.residual_ids, ())
        self.assertEqual(act.target_schema["types_all"], ["creature"])

    def test_p1_10_floating_shield_untrusted_registry_retains_dependency_residual(self):
        record = self.db.lookup("Floating Shield", fuzzy=False)
        compiled = compile_oracle_card(
            record,
            capability_registry=_registry_without(SHIELD_CAP),
            capability_profile="commander_review",
        )
        act = compiled.faces[0].nodes[3]
        self.assertFalse(act.lowerable)
        self.assertIn("requires_effect_lowering", act.runtime_coverage)
        self.assertFalse(act.exact)
        self.assertEqual(len(act.residual_ids), 1)
        residual = next(r for r in compiled.faces[0].residuals if r.residual_id == act.residual_ids[0])
        self.assertEqual(residual.kind, "dependency_contract")
        self.assertIn(f"capability:missing:{SHIELD_CAP}", residual.blockers)

    # --- Floating Shield (#110) rules tests ---

    def test_p1_10_floating_shield_lki_builds_layer6_eot_protection_without_aura_exemption(self):
        source = _make_card(
            "fs1",
            zone="graveyard",
            type_line="Enchantment — Aura",
            designations={"chosen_color": "R"},
        )
        target = _make_card("c1", zone="battlefield", card_types=("Creature",))
        color = capture_chosen_color_lki(source)
        self.assertEqual(color, "R")
        # Also verify fallback from last_known_information mapping
        lki_only = _make_card("fs2", zone="exile", last_known_information={"chosen_color": "B"})
        self.assertEqual(capture_chosen_color_lki(lki_only), "B")
        self.assertEqual(capture_chosen_color_lki({"chosen_color": "G"}), "G")

        eff = build_temporary_color_protection_effect(
            source_object_id="fs1",
            target_card=target,
            color=color,
            timestamp=10,
        )
        self.assertEqual(eff.layer, Layer.ABILITY)
        self.assertEqual(eff.sublayer, "6")
        self.assertEqual(eff.origin, ContinuousEffectOrigin.RESOLUTION)
        self.assertEqual(eff.duration, ContinuousEffectDuration.UNTIL_END_OF_TURN)
        self.assertEqual(eff.locked_objects[0].object_id, "c1")
        frag_op = next(op for op in eff.operations if op.op == "add_ability_fragment")
        self.assertEqual(frag_op.value["kind"], "protection")
        self.assertEqual(frag_op.value["value"]["quality_kind"], "color")
        self.assertEqual(frag_op.value["value"]["quality"], "R")
        self.assertNotIn("exempt_aura_incarnation", frag_op.value["value"])

    def test_p1_10_floating_shield_rejects_missing_or_invalid_lki_color(self):
        with self.assertRaises(ValueError):
            capture_chosen_color_lki(_make_card("fs_empty", zone="graveyard"))
        with self.assertRaises(ValueError):
            capture_chosen_color_lki({"chosen_color": "PURPLE"})

    def test_p1_10_floating_shield_effect_fizzles_when_target_leaves_battlefield(self):
        state = _make_state()
        missing = execute_floating_shield_protection(
            state,
            source_object_id="fs1",
            target_id="gone",
            lki_chosen_color="W",
        )
        self.assertIsNone(missing)
        self.assertEqual(state.continuous_effects, [])

        artifact = _make_card("art1", zone="battlefield", card_types=("Artifact",))
        state.battlefield["art1"] = artifact
        not_creature = execute_floating_shield_protection(
            state,
            source_object_id="fs1",
            target_id="art1",
            lki_chosen_color="W",
        )
        self.assertIsNone(not_creature)
        self.assertEqual(state.continuous_effects, [])

    def test_p1_10_floating_shield_cleanup_clears_eot_protection(self):
        state = _make_state()
        creature = _make_card("c1", zone="battlefield", card_types=("Creature",))
        state.battlefield["c1"] = creature
        eff = execute_floating_shield_protection(
            state,
            source_object_id="fs1",
            target_id="c1",
            lki_chosen_color="U",
        )
        self.assertIsNotNone(eff)
        self.assertEqual(len(state.continuous_effects), 1)
        removed = clear_end_of_turn_protection_effects(state)
        self.assertEqual(removed, 1)
        self.assertEqual(state.continuous_effects, [])

    # --- Live CommanderSession tests ---

    def _new_session(self, seed: int):
        game = self.session(seed)
        return game.engine

    def test_p1_10_quakebringer_live_commander_session_upkeep_damage(self):
        engine = self._new_session(15001)
        qb = self._place_card(engine, "Quakebringer", seat="A", zone="battlefield", ref="QB:A1")
        self.assertTrue(should_trigger_quakebringer(engine.state, qb, "A"))
        self.assertFalse(should_trigger_quakebringer(engine.state, qb, "B"))
        before_b = engine.state.players["B"].life
        before_c = engine.state.players["C"].life
        before_d = engine.state.players["D"].life
        dealt = execute_quakebringer_damage(engine.state, qb, controller="A")
        self.assertEqual(dealt, {"B": 2, "C": 2, "D": 2})
        self.assertEqual(engine.state.players["B"].life, before_b - 2)
        self.assertEqual(engine.state.players["C"].life, before_c - 2)
        self.assertEqual(engine.state.players["D"].life, before_d - 2)

    def test_p1_10_quakebringer_live_commander_session_determinism(self):
        engine = self._new_session(15002)
        qb = self._place_card(engine, "Quakebringer", seat="A", zone="battlefield", ref="QB:D1")
        baseline = engine.state.transaction_snapshot()
        before_hash = authoritative_state_hash(baseline)
        hashes = []
        for _ in range(2):
            engine.state = baseline.transaction_snapshot()
            execute_quakebringer_damage(engine.state, qb, controller="A")
            hashes.append(authoritative_state_hash(engine.state))
        self.assertNotEqual(before_hash, hashes[0])
        self.assertEqual(hashes[0], hashes[1])

    def test_p1_10_floating_shield_live_commander_session_protects_target_creature(self):
        engine = self._new_session(11001)
        shield = self._place_card(engine, "Floating Shield", seat="A", zone="battlefield", ref="FS:A1")
        creature = self._place_card(engine, "Isamaru, Hound of Konda", seat="A", zone="battlefield", ref="IS:A1")
        shield.annotations["chosen_color"] = "B"
        lki_color = capture_chosen_color_lki(shield)
        # Simulate sacrifice: remove from battlefield before resolution
        engine.state.players["A"].zones["battlefield"].remove(shield.object_id)
        shield.zone = "graveyard"
        engine.state.players["A"].zones["graveyard"].append(shield.object_id)
        state_view = SimpleNamespace(
            battlefield={creature.object_id: _make_card(creature.object_id, zone="battlefield", card_types=("Creature",))},
            continuous_effects=[],
            timestamp_seq=1,
        )
        eff = execute_floating_shield_protection(
            state_view,
            source_object_id=shield.object_id,
            target_id=creature.object_id,
            lki_chosen_color=lki_color,
        )
        self.assertIsNotNone(eff)
        self.assertEqual(eff.locked_objects[0].object_id, creature.object_id)
        self.assertEqual(eff.duration, ContinuousEffectDuration.UNTIL_END_OF_TURN)
        self.assertEqual(clear_end_of_turn_protection_effects(state_view), 1)

    def test_p1_10_floating_shield_live_commander_session_can_target_opponent_creature(self):
        engine = self._new_session(11002)
        shield = self._place_card(engine, "Floating Shield", seat="A", zone="battlefield", ref="FS:A2")
        opp_creature = self._place_card(engine, "Isamaru, Hound of Konda", seat="C", zone="battlefield", ref="IS:C2")
        shield.annotations["chosen_color"] = "G"
        lki_color = capture_chosen_color_lki(shield)
        state_view = SimpleNamespace(
            battlefield={opp_creature.object_id: _make_card(opp_creature.object_id, zone="battlefield", controller="C", owner="C", card_types=("Creature",))},
            continuous_effects=[],
            timestamp_seq=1,
        )
        eff = execute_floating_shield_protection(
            state_view,
            source_object_id=shield.object_id,
            target_id=opp_creature.object_id,
            lki_chosen_color=lki_color,
        )
        self.assertIsNotNone(eff)
        self.assertEqual(eff.locked_objects[0].object_id, opp_creature.object_id)

    def test_p1_10_floating_shield_live_commander_session_determinism(self):
        engine = self._new_session(11003)
        shield = self._place_card(engine, "Floating Shield", seat="A", zone="battlefield", ref="FS:D1")
        shield.annotations["chosen_color"] = "W"
        baseline = engine.state.transaction_snapshot()
        h1 = authoritative_state_hash(baseline)
        h2 = authoritative_state_hash(baseline.transaction_snapshot())
        self.assertEqual(h1, h2)
        self.assertEqual(capture_chosen_color_lki(shield), "W")


if __name__ == "__main__":
    unittest.main()
