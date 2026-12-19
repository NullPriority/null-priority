from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import (
    add_fixture_permanent,
    assert_fixture_replays,
    make_rules_fixture_session,
    make_session,
    prepare_fixture_main_phase,
)
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import _generated_programs_and_rulings_from_ir
from quorune.compiler.replacement_shield_nodes import match_replacement_shield_lowering
from quorune.continuous_effect_model import ContinuousEffectError
from quorune.deck import DeckDefinition, DeckEntry
from quorune.declaration_rule_effects import continuous_journal_effect_from_dict
from quorune.effect_runtime.linked_zone_movement import apply_move_if_in_zone
from quorune.entry_copy import restore_prepared_copy_entry, serialize_prepared_copy_entry
from quorune.errors import GameRuleError
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from quorune.rules.combat_damage_counters_mill import (
    COMBAT_DAMAGE_COUNTERS_MILL_CAPABILITY,
    COMBAT_DAMAGE_COUNTERS_MILL_HANDLER,
)
from quorune.rules.combat_damage_reflection import (
    EYE_FOR_AN_EYE_CAPABILITY,
    MIRROR_STRIKE_CAPABILITY,
    ResolvedNextSourceDamageReflect,
    ResolvedUnblockedAttackerRedirect,
    commit_eye_for_an_eye_shield,
    commit_mirror_strike_shield,
)
from quorune.rules.entry_basic_land_sacrifice import (
    ENTRY_LAND_SACRIFICE_CAPABILITY,
    ENTRY_LAND_SACRIFICE_FIELD,
    ENTRY_LAND_SACRIFICE_HANDLER,
    EntryBasicLandSacrificeHandler,
    require_prepared_sacrifice,
)
from quorune.rules.noncast_creature_entry_exile import (
    NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY,
    commit_noncast_creature_entry_exile,
)
from quorune.rules.turn_controlled_graveyard_exile_return import (
    COSMIC_INTERVENTION_CAPABILITY,
    COSMIC_INTERVENTION_RETURN_FIELD,
    apply_cosmic_intervention_return,
    commit_cosmic_intervention_shield,
)
from quorune.semantic_runtime import damage_replacements as sr_damage_replacements
from quorune.semantic_runtime import zone_replacements as sr_zone_replacements
from quorune.semantic_runtime.entry_cost_preparation import expand_entry_land_sacrifices
from quorune.semantics import SemanticRegistry
from quorune.zone_trigger_events import ZoneTransitionKind


PINNED_DB = Path(
    os.environ.get(
        "QUORUNE_PINNED_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)


def _registry_without(*cap_ids: str) -> CapabilityRegistry:
    raw = json.loads(Path(DEFAULT_CAPABILITY_REGISTRY).read_text(encoding="utf-8"))
    excluded = set(cap_ids)
    raw["capabilities"] = [row for row in raw["capabilities"] if row["id"] not in excluded]
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "caps.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        reg = CapabilityRegistry.from_path(path)
        reg.mark_evidence_verified("0" * 64)
        return reg


def _extended_registry_with(specs: list[tuple[str, list[str], list[str]]]) -> CapabilityRegistry:
    raw = json.loads(Path(DEFAULT_CAPABILITY_REGISTRY).read_text(encoding="utf-8"))
    for cap_id, official_rules, dependencies in specs:
        if not any(row["id"] == cap_id for row in raw["capabilities"]):
            raw["capabilities"].append({
                "id": cap_id,
                "version": 1,
                "status": "trusted",
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "required_evidence": ["positive", "negative", "privacy", "replay"],
                "dependencies": dependencies,
                "official_rules": official_rules,
                "blockers": [],
                "applicability": {
                    "summary": "Proposed capability for isolated Wave 6 verification.",
                    "inputs": ["typed replacement inputs"],
                    "outputs": ["typed replacement output"],
                    "exclusions": ["unrepresented variants"],
                },
                "implementation_components": ["quorune.rules"],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Fails closed when unregistered or downgraded.",
                "implementation_mutation_status": "killed",
                "implementation_mutation_rationale": "Mutation of guard fields fails closed.",
                "positive_tests": ["test_repl6_replacement_shield_lowering_fail_closed_and_exact"],
                "negative_tests": ["test_repl6_replacement_shield_lowering_fail_closed_and_exact"],
                "interaction_tests": ["test_repl6_replacement_shield_lowering_fail_closed_and_exact"],
                "multiplayer_tests": ["test_repl6_replacement_shield_lowering_fail_closed_and_exact"],
                "privacy_tests": ["test_repl6_replacement_shield_lowering_fail_closed_and_exact"],
                "replay_tests": ["test_repl6_replacement_shield_lowering_fail_closed_and_exact"],
            })
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "caps.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        reg = CapabilityRegistry.from_path(path)
        reg.mark_evidence_verified("0" * 64)
        return reg


def _add_card_in_zone(session, db, name: str, owner: str, zone: str, ref: str) -> CardInstance:
    engine = session.engine
    record = db.lookup(name)
    card = CardInstance(
        object_id=f"fixture:{ref}",
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=owner,
        controller=owner,
        zone=zone,
        zone_timestamp=engine.state.event_sequence + 1,
        ref=ref,
        known_to=list(engine.seats),
        revealed_to=list(engine.seats),
    )
    engine.state.cards[card.object_id] = card
    engine.state.players[owner].zones[zone].append(card.object_id)
    return card


def _register_program(session, db, name: str, bound_programs) -> None:
    record = db.lookup(name)
    programs = tuple(bound_programs)
    orig = session.engine.semantics.runtime_handler_programs_for_oracle

    def _patched(oracle_id, *, active_zone=None, event=None):
        if oracle_id == record.oracle_id:
            return tuple(
                p for p in programs
                if (active_zone in (None, "all") or p.active_zone in (active_zone, "all"))
                and (event is None or p.event == event)
            )
        return orig(oracle_id, active_zone=active_zone, event=event)

    session.engine.semantics.runtime_handler_programs_for_oracle = _patched
    session.engine.semantic_program_is_current_trusted = lambda prog: True
    orig_keys = session.engine._effective_static_component_keys

    def _patched_keys(card, *, prospective_zone=None, prospective_controller=None):
        keys = set(orig_keys(card, prospective_zone=prospective_zone, prospective_controller=prospective_controller))
        if card.oracle_id == record.oracle_id:
            keys.update(p.key for p in programs)
        return frozenset(keys)

    session.engine._effective_static_component_keys = _patched_keys


def _make_session(cls, seed: int = 1):
    return make_rules_fixture_session(
        cls.db, cls.deck, cls.deck, seed=seed, players=2,
        prepared_rules_by_players=cls.prepared,
    )


class ReplacementFamilyWave6Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.deck = DeckDefinition(
            "Replacement Family Wave 6 Deck",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 39),
            ],
            ["Isamaru, Hound of Konda"],
        )
        cls.default_caps = load_default_capability_registry()
        cls.prepared = {}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def test_repl6_entry_basic_land_sacrifice_expansion_and_decline(self) -> None:
        record = self.db.lookup("Kjeldoran Outpost")
        ext_caps = _extended_registry_with([
            (
                ENTRY_LAND_SACRIFICE_CAPABILITY,
                ["118.11", "614.1c", "614.12", "616.1", "701.17a"],
                ["zone.change.destination_replacement"],
            ),
        ])
        ir = compile_oracle_card(
            record,
            capability_registry=ext_caps,
            capability_profile="commander_review",
        )
        self.assertEqual(ir.status, "exact")
        sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()
        try:
            with patch.object(sr_zone_replacements, "load_default_capability_registry", return_value=ext_caps):
                reg = sr_zone_replacements.default_zone_change_replacement_registry()
                self.assertTrue(any(row["handler_id"] == ENTRY_LAND_SACRIFICE_HANDLER for row in reg.inventory()))
                prog = compile_best_available_card_program(
                    self.db,
                    record,
                    semantic_registry=SemanticRegistry(),
                    capability_registry=ext_caps,
                    capability_profile="commander_review",
                )
                bound_info = bind_card_program_runtime(prog, capability_registry=ext_caps, profile="commander_review")
                self.assertTrue(bound_info["strict_capability_ready"], bound_info.get("blockers"))
                generated, _ = _generated_programs_and_rulings_from_ir(
                    self.db,
                    record,
                    ir,
                    trust_level="trusted",
                    capability_registry=ext_caps,
                    capability_profile="commander_review",
                    has_rules_derived_trust_carrier=False,
                )
                bound_programs = tuple(
                    p for p in generated
                    if any(d.get("handler_id") == ENTRY_LAND_SACRIFICE_HANDLER for d in p.handlers)
                )
                self.assertTrue(bound_programs)
                with patch.object(
                    sr_zone_replacements,
                    "default_zone_change_replacement_registry",
                    return_value=reg,
                ):
                    # 1. Sacrifice Plains -> Kjeldoran Outpost enters battlefield, Plains goes to graveyard.
                    session = _make_session(self, seed=101)
                    prepare_fixture_main_phase(session, "A")
                    _register_program(session, self.db, "Kjeldoran Outpost", bound_programs)
                    plains = add_fixture_permanent(session.engine, self.db, seat="A", name="Plains", ref="pl_1")
                    outpost = _add_card_in_zone(session, self.db, "Kjeldoran Outpost", owner="A", zone="hand", ref="KO1")
                    snap = sr_zone_replacements.capture_zone_change_replacement_snapshot(
                        session.engine,
                        ((outpost.object_id, "battlefield"),),
                    )
                    sac_effect = next(
                        eff for eff in snap.effects
                        if eff.source_id == outpost.ref
                        and any(
                            getattr(op, "field", None) == ENTRY_LAND_SACRIFICE_FIELD
                            and op.value != "decline"
                            for op in eff.operations
                        )
                    )
                    prepared = sr_zone_replacements._prepare_zone_change_snapshot(
                        snap,
                        selections=(sac_effect.effect_id,),
                        host=session.engine,
                    )
                    plan = prepared[outpost.object_id]
                    self.assertIsNotNone(plan.entry_basic_land_sacrifice)
                    self.assertEqual(plan.entry_basic_land_sacrifice.object_id, plains.object_id)
                    self.assertIs(plan.entry_basic_land_sacrifice.transition_kind, ZoneTransitionKind.SACRIFICE)

                    # Round-trip serialization preserves entry_basic_land_sacrifice and rejects loss.
                    wire = serialize_prepared_copy_entry(plan)
                    restored = restore_prepared_copy_entry(wire, revision=plan.state_revision)
                    self.assertIsNotNone(restored.entry_basic_land_sacrifice)
                    self.assertEqual(restored.entry_basic_land_sacrifice.object_id, plains.object_id)
                    bad_wire = dict(wire, entry_basic_land_sacrifice=None)
                    with self.assertRaisesRegex(ValueError, "lost its selected sacrifice"):
                        restore_prepared_copy_entry(bad_wire, revision=plan.state_revision)

                    # Expansion prepends the sacrifice move before entering.
                    changes, plans, kinds = expand_entry_land_sacrifices(
                        session.engine,
                        ((outpost.object_id, "battlefield"),),
                        prepared,
                        {outpost.object_id: ZoneTransitionKind.ORDINARY},
                        error_type=GameRuleError,
                    )
                    self.assertEqual(changes, ((plains.object_id, "graveyard"), (outpost.object_id, "battlefield")))
                    self.assertIs(kinds[plains.object_id], ZoneTransitionKind.SACRIFICE)
                    self.assertIn(plains.object_id, plans)

                    # Stale incarnation check fails closed.
                    moved_plains = session.engine.move_card(plains.object_id, "graveyard", reason="stale-test")
                    self.assertEqual(moved_plains.zone, "graveyard")
                    with self.assertRaisesRegex(GameRuleError, "battlefield incarnation"):
                        expand_entry_land_sacrifices(
                            session.engine,
                            ((outpost.object_id, "battlefield"),),
                            prepared,
                            {outpost.object_id: ZoneTransitionKind.ORDINARY},
                            error_type=GameRuleError,
                        )
                    # Mismatched prepared sacrifice fails closed.
                    with self.assertRaises(ValueError):
                        require_prepared_sacrifice(plan, plan)

                    # 2. Live move with sacrifice option commits Plains -> graveyard and Outpost -> battlefield.
                    session_live = _make_session(self, seed=102)
                    prepare_fixture_main_phase(session_live, "A")
                    _register_program(session_live, self.db, "Kjeldoran Outpost", bound_programs)
                    plains_live = add_fixture_permanent(session_live.engine, self.db, seat="A", name="Plains", ref="pl_2")
                    outpost_live = _add_card_in_zone(session_live, self.db, "Kjeldoran Outpost", owner="A", zone="hand", ref="KO2")
                    snap_live = sr_zone_replacements.capture_zone_change_replacement_snapshot(
                        session_live.engine,
                        ((outpost_live.object_id, "battlefield"),),
                    )
                    sac_live = next(
                        eff for eff in snap_live.effects
                        if eff.source_id == outpost_live.ref
                        and any(
                            getattr(op, "field", None) == ENTRY_LAND_SACRIFICE_FIELD
                            and op.value != "decline"
                            for op in eff.operations
                        )
                    )
                    moved = session_live.engine.move_card(
                        outpost_live.object_id,
                        "battlefield",
                        reason="play-outpost",
                        replacement_selections=(sac_live.effect_id,),
                    )
                    self.assertEqual(moved.zone, "battlefield")
                    self.assertEqual(session_live.engine.state.cards[plains_live.object_id].zone, "graveyard")

                    # 3. Decline option sends Outpost to graveyard and leaves Plains untouched.
                    session_dec = _make_session(self, seed=103)
                    prepare_fixture_main_phase(session_dec, "A")
                    _register_program(session_dec, self.db, "Kjeldoran Outpost", bound_programs)
                    plains_dec = add_fixture_permanent(session_dec.engine, self.db, seat="A", name="Plains", ref="pl_3")
                    outpost_dec = _add_card_in_zone(session_dec, self.db, "Kjeldoran Outpost", owner="A", zone="hand", ref="KO3")
                    snap_dec = sr_zone_replacements.capture_zone_change_replacement_snapshot(
                        session_dec.engine,
                        ((outpost_dec.object_id, "battlefield"),),
                    )
                    decl_dec = next(
                        eff for eff in snap_dec.effects
                        if eff.source_id == outpost_dec.ref
                        and any(
                            getattr(op, "field", None) == ENTRY_LAND_SACRIFICE_FIELD
                            and op.value == "decline"
                            for op in eff.operations
                        )
                    )
                    moved_dec = session_dec.engine.move_card(
                        outpost_dec.object_id,
                        "battlefield",
                        reason="play-outpost-decline",
                        replacement_selections=(decl_dec.effect_id,),
                    )
                    self.assertEqual(moved_dec.zone, "graveyard")
                    self.assertEqual(session_dec.engine.state.cards[plains_dec.object_id].zone, "battlefield")
        finally:
            sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()

    def test_repl6_szadek_damage_registry_conditional_registration(self) -> None:
        # Present in registered default registry.
        default_reg = sr_damage_replacements.default_damage_replacement_registry()
        self.assertTrue(
            any(row["handler_id"] == COMBAT_DAMAGE_COUNTERS_MILL_HANDLER for row in default_reg.inventory())
        )
        # Absent when capability is stripped (no startup crash).
        stripped_caps = _registry_without(COMBAT_DAMAGE_COUNTERS_MILL_CAPABILITY)
        sr_damage_replacements.default_damage_replacement_registry.cache_clear()
        try:
            with patch.object(sr_damage_replacements, "load_default_capability_registry", return_value=stripped_caps):
                stripped_reg = sr_damage_replacements.default_damage_replacement_registry()
                self.assertFalse(
                    any(row["handler_id"] == COMBAT_DAMAGE_COUNTERS_MILL_HANDLER for row in stripped_reg.inventory())
                )
        finally:
            sr_damage_replacements.default_damage_replacement_registry.cache_clear()

        # Registered and frozen when capability is present.
        ext_caps = _extended_registry_with([
            (
                COMBAT_DAMAGE_COUNTERS_MILL_CAPABILITY,
                ["120.1", "122.1a", "614.1a", "614.6", "616.1", "701.13"],
                ["damage.replacement.order"],
            ),
        ])
        sr_damage_replacements.default_damage_replacement_registry.cache_clear()
        try:
            with patch.object(sr_damage_replacements, "load_default_capability_registry", return_value=ext_caps):
                ext_reg = sr_damage_replacements.default_damage_replacement_registry()
                self.assertTrue(
                    any(row["handler_id"] == COMBAT_DAMAGE_COUNTERS_MILL_HANDLER for row in ext_reg.inventory())
                )
        finally:
            sr_damage_replacements.default_damage_replacement_registry.cache_clear()

    def test_repl6_cosmic_intervention_exile_return_and_ownership(self) -> None:
        session = _make_session(self, seed=201)
        prepare_fixture_main_phase(session, "A")
        engine = session.engine

        # Stripped registry fails closed.
        stripped_caps = _registry_without(COSMIC_INTERVENTION_CAPABILITY)
        with self.assertRaisesRegex(GameRuleError, COSMIC_INTERVENTION_CAPABILITY):
            commit_cosmic_intervention_shield(
                engine, source_ref="C99", controller="A", capability_registry=stripped_caps,
            )

        ext_caps = _extended_registry_with([
            (
                COSMIC_INTERVENTION_CAPABILITY,
                ["603.7", "614.1a", "614.15", "616.1"],
                ["zone.change.destination_replacement"],
            ),
        ])
        shield = commit_cosmic_intervention_shield(
            engine, source_ref="C99", controller="A", capability_registry=ext_caps,
        )
        self.assertEqual(shield.controller, "A")

        # Put a permanent owned by B onto battlefield, then steal control to A.
        stolen = add_fixture_permanent(engine, self.db, seat="B", name="Plains", ref="stolen_pl")
        stolen.controller = "A"
        engine.state.players["B"].zones["battlefield"].remove(stolen.object_id)
        engine.state.players["A"].zones["battlefield"].append(stolen.object_id)

        # Dying sends it to exile and schedules delayed next-end-step return under owner B.
        exiled = engine.move_card(stolen.object_id, "graveyard", reason="destroy-stolen")
        self.assertEqual(exiled.zone, "exile")
        self.assertEqual(len(engine.state.delayed_triggers), 1)
        delayed = engine.state.delayed_triggers[0]
        self.assertEqual(delayed.controller, "B")
        self.assertEqual(delayed.event_kind, "step.begin")
        self.assertEqual(delayed.condition, {"phase": "ending", "step": "end_step"})
        instr = delayed.stack_template["context"]["dynamic_effects"][0]
        self.assertIn(COSMIC_INTERVENTION_RETURN_FIELD, instr)

        # Wrong actor does nothing; exact owner returns to battlefield under B's control.
        self.assertIsNone(apply_cosmic_intervention_return(engine, instr, actor="A", reason="wrong-actor"))
        self.assertEqual(engine.state.cards[stolen.object_id].zone, "exile")

        # Tampered metadata fails closed.
        bad_instr = {
            "op": "move_if_in_zone",
            COSMIC_INTERVENTION_RETURN_FIELD: {**instr[COSMIC_INTERVENTION_RETURN_FIELD], "extra": 1},
        }
        with self.assertRaisesRegex(GameRuleError, "closed"):
            apply_cosmic_intervention_return(engine, bad_instr, actor="B", reason="bad")

        # Dispatch via apply_move_if_in_zone returns it under owner B's control.
        returned_ref = apply_move_if_in_zone(
            engine, instr, actor="B", operation="move_if_in_zone", reason="next-end-step",
        )
        returned = engine.state.cards[stolen.object_id]
        self.assertEqual(returned_ref, returned.ref)
        self.assertEqual(returned.zone, "battlefield")
        self.assertEqual(returned.controller, "B")
        self.assertEqual(returned.owner, "B")

        # Re-invoking with stale incarnation/zone_change_counter is a no-op.
        self.assertIsNone(apply_cosmic_intervention_return(engine, instr, actor="B", reason="stale"))

        # Verify shield journal codec round-trip + clean unmodified session replay integrity.
        self.assertEqual(continuous_journal_effect_from_dict(shield.to_dict()), shield)
        replay_session = make_session(
            self.db, self.deck, self.deck, players=2, seed=202,
            prepared_rules_by_players=self.prepared,
        )
        assert_fixture_replays(self, replay_session, self.db, "cosmic-intervention")

    def test_repl6_eye_for_an_eye_and_mirror_strike_shields(self) -> None:
        session = _make_session(self, seed=301)
        prepare_fixture_main_phase(session, "A")
        engine = session.engine

        # Stripped registry fails closed.
        stripped_caps = _registry_without(EYE_FOR_AN_EYE_CAPABILITY, MIRROR_STRIKE_CAPABILITY)
        with self.assertRaisesRegex(GameRuleError, EYE_FOR_AN_EYE_CAPABILITY):
            commit_eye_for_an_eye_shield(
                engine, source_ref="C1", protected_player="A",
                chosen_source_id="O2", chosen_source_logical_id="L2",
                capability_registry=stripped_caps,
            )
        with self.assertRaisesRegex(GameRuleError, MIRROR_STRIKE_CAPABILITY):
            commit_mirror_strike_shield(
                engine, source_ref="C2", protected_player="A",
                attacker_object_id="O3", attacker_logical_object_id="L3",
                capability_registry=stripped_caps,
            )

        ext_caps = _extended_registry_with([
            (EYE_FOR_AN_EYE_CAPABILITY, ["120.1", "614.1a", "614.6", "616.1"], ["damage.replacement.order"]),
            (MIRROR_STRIKE_CAPABILITY, ["120.1", "614.1a", "614.9", "616.1"], ["damage.replacement.order"]),
        ])
        efa = commit_eye_for_an_eye_shield(
            engine, source_ref="C1", protected_player="A",
            chosen_source_id="O2", chosen_source_logical_id="L2",
            capability_registry=ext_caps,
        )
        mst = commit_mirror_strike_shield(
            engine, source_ref="C2", protected_player="A",
            attacker_object_id="O3", attacker_logical_object_id="L3",
            capability_registry=ext_caps,
        )

        # Round-trip & closed field rejection.
        self.assertEqual(continuous_journal_effect_from_dict(efa.to_dict()), efa)
        self.assertEqual(continuous_journal_effect_from_dict(mst.to_dict()), mst)
        with self.assertRaises(ContinuousEffectError):
            ResolvedNextSourceDamageReflect.from_dict({**efa.to_dict(), "extra": True})
        with self.assertRaises(ContinuousEffectError):
            ResolvedUnblockedAttackerRedirect.from_dict({**mst.to_dict(), "extra": True})

        # reflection_for guards.
        self.assertEqual(
            efa.reflection_for(
                damage_source_id="O2", damage_source_logical_id="L2",
                source_controller="B", damaged_player="A", amount=4,
            ),
            ("B", 4),
        )
        self.assertIsNone(efa.reflection_for(
            damage_source_id="O2", damage_source_logical_id="STALE",
            source_controller="B", damaged_player="A", amount=4,
        ))
        self.assertIsNone(efa.reflection_for(
            damage_source_id="O2", damage_source_logical_id="L2",
            source_controller="B", damaged_player="B", amount=4,
        ))
        self.assertIsNone(efa.reflection_for(
            damage_source_id="O2", damage_source_logical_id="L2",
            source_controller="B", damaged_player="A", amount=0,
        ))
        consumed = ResolvedNextSourceDamageReflect(**{
            **{k: getattr(efa, k) for k in (
                "effect_id", "source_id", "protected_player",
                "chosen_source_id", "chosen_source_logical_id", "timestamp",
            )},
            "consumed": True,
        })
        self.assertIsNone(consumed.reflection_for(
            damage_source_id="O2", damage_source_logical_id="L2",
            source_controller="B", damaged_player="A", amount=4,
        ))

        # redirect_target guards.
        self.assertEqual(
            mst.redirect_target(
                damage_source_id="O3", damage_source_logical_id="L3",
                source_controller="B", damaged_player="A", is_combat=True, amount=5,
            ),
            "B",
        )
        self.assertIsNone(mst.redirect_target(
            damage_source_id="O3", damage_source_logical_id="L3",
            source_controller="B", damaged_player="A", is_combat=False, amount=5,
        ))
        self.assertIsNone(mst.redirect_target(
            damage_source_id="O3", damage_source_logical_id="STALE",
            source_controller="B", damaged_player="A", is_combat=True, amount=5,
        ))
        self.assertIsNone(mst.redirect_target(
            damage_source_id="O3", damage_source_logical_id="L3",
            source_controller=None, damaged_player="A", is_combat=True, amount=5,
        ))
        self.assertIsNone(mst.redirect_target(
            damage_source_id="O3", damage_source_logical_id="L3",
            source_controller="B", damaged_player="A", is_combat=True, amount=0,
        ))

    def test_repl6_replacement_shield_lowering_fail_closed_and_exact(self) -> None:
        hallowed = self.db.lookup("Hallowed Moonlight").oracle_text
        mistcaller = self.db.lookup("Mistcaller").oracle_text
        cosmic = self.db.lookup("Cosmic Intervention").oracle_text.splitlines()[0]
        eye = self.db.lookup("Eye for an Eye").oracle_text
        mirror = self.db.lookup("Mirror Strike").oracle_text

        # Non-match returns None.
        self.assertIsNone(match_replacement_shield_lowering("Draw a card.", capability_registry=self.default_caps))

        # All 5 fail closed under stripped registry (and lower cleanly under registered default registry).
        stripped_caps = _registry_without(
            NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY,
            COSMIC_INTERVENTION_CAPABILITY,
            EYE_FOR_AN_EYE_CAPABILITY,
            MIRROR_STRIKE_CAPABILITY,
        )
        for text, expected_cap in (
            (hallowed, NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY),
            (mistcaller, NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY),
            (cosmic, COSMIC_INTERVENTION_CAPABILITY),
            (eye, EYE_FOR_AN_EYE_CAPABILITY),
            (mirror, MIRROR_STRIKE_CAPABILITY),
        ):
            self.assertIsNotNone(match_replacement_shield_lowering(text, capability_registry=self.default_caps))
            with self.assertRaisesRegex(ValueError, expected_cap):
                match_replacement_shield_lowering(text, capability_registry=stripped_caps)

        # commit_noncast_creature_entry_exile fails closed under stripped registry.
        session = _make_session(self)
        with self.assertRaisesRegex(GameRuleError, NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY):
            commit_noncast_creature_entry_exile(
                session.engine, source_ref="C1", nontoken_only=False, capability_registry=stripped_caps,
            )

        # Extended registry lowers all 5 cleanly with exact closed descriptors.
        ext_caps = _extended_registry_with([
            (NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY, ["111.6", "400.7", "608.2c", "614.1c", "614.12", "616.1"], ["zone.change.destination_replacement"]),
            (COSMIC_INTERVENTION_CAPABILITY, ["603.7", "614.1a", "614.15", "616.1"], ["zone.change.destination_replacement"]),
            (EYE_FOR_AN_EYE_CAPABILITY, ["120.1", "614.1a", "614.6", "616.1"], ["damage.replacement.order"]),
            (MIRROR_STRIKE_CAPABILITY, ["120.1", "614.1a", "614.9", "616.1"], ["damage.replacement.order"]),
        ])
        self.assertEqual(
            match_replacement_shield_lowering(hallowed, capability_registry=ext_caps)["nontoken_only"], False,
        )
        self.assertEqual(
            match_replacement_shield_lowering(hallowed, capability_registry=ext_caps)["draw_cards"], 1,
        )
        self.assertEqual(
            match_replacement_shield_lowering(mistcaller, capability_registry=ext_caps)["nontoken_only"], True,
        )
        self.assertEqual(
            match_replacement_shield_lowering(cosmic, capability_registry=ext_caps)["kind"],
            "spell_turn_controlled_graveyard_exile_return",
        )
        self.assertEqual(
            match_replacement_shield_lowering(eye, capability_registry=ext_caps)["kind"],
            "spell_next_chosen_source_damage_reflect",
        )
        self.assertEqual(
            match_replacement_shield_lowering(mirror, capability_registry=ext_caps)["kind"],
            "spell_unblocked_attacker_damage_redirect",
        )

        # commit_noncast_creature_entry_exile commits cleanly under extended registry.
        shield = commit_noncast_creature_entry_exile(
            session.engine, source_ref="C1", nontoken_only=True, capability_registry=ext_caps,
        )
        self.assertTrue(shield.nontoken_only)


if __name__ == "__main__":
    unittest.main()
