from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from common import (
    add_fixture_permanent,
    make_rules_fixture_session,
    prepare_fixture_main_phase,
)
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.continuous_effect_state import commit_continuous_effect
from quorune.deck import DeckDefinition, DeckEntry
from quorune.declaration_rule_effects import continuous_journal_effect_from_dict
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
    CombatDamageCountersMillHandler,
    CombatDamageCountersMillPlan,
    combat_damage_counters_mill_descriptor,
    plan_combat_damage_counters_mill,
)
from quorune.rules.entry_basic_land_sacrifice import (
    ENTRY_LAND_SACRIFICE_CAPABILITY,
    ENTRY_LAND_SACRIFICE_FIELD,
    ENTRY_LAND_SACRIFICE_HANDLER,
    EntryBasicLandSacrificeChoice,
    EntryBasicLandSacrificeHandler,
    entry_basic_land_sacrifice_descriptor,
    entry_basic_land_sacrifice_options,
)
from quorune.rules.turn_controlled_graveyard_exile_return import (
    COSMIC_INTERVENTION_RETURN_FIELD,
    ResolvedTurnControlledGraveyardExileReturn,
    collect_turn_controlled_graveyard_exile_return_effects,
    turn_controlled_graveyard_exile_return_effect,
)
from quorune.semantic_runtime import zone_replacements as sr_zone_replacements
from quorune.semantic_runtime.zone_replacement_model import ZoneChangeSubjectSnapshot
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


def _extended_registry_with(cap_id: str, *, official_rules: list[str], dependencies: list[str]) -> CapabilityRegistry:
    raw = json.loads(Path(DEFAULT_CAPABILITY_REGISTRY).read_text(encoding="utf-8"))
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
                "summary": "Proposed capability for isolated Wave 5 verification.",
                "inputs": ["typed replacement inputs"],
                "outputs": ["typed replacement output"],
                "exclusions": ["unrepresented variants"],
            },
            "implementation_components": ["quorune.rules"],
            "dependency_fail_closed_status": "passed",
            "dependency_fail_closed_rationale": "Fails closed when unregistered or downgraded.",
            "implementation_mutation_status": "killed",
            "implementation_mutation_rationale": "Mutation of subtype/origin/combat guards fails closed.",
            "positive_tests": ["test_repl5_entry_basic_land_sacrifice_cluster"],
            "negative_tests": ["test_repl5_entry_basic_land_sacrifice_cluster"],
            "interaction_tests": ["test_repl5_entry_basic_land_sacrifice_cluster"],
            "multiplayer_tests": ["test_repl5_entry_basic_land_sacrifice_cluster"],
            "privacy_tests": ["test_repl5_entry_basic_land_sacrifice_cluster"],
            "replay_tests": ["test_repl5_entry_basic_land_sacrifice_cluster"],
        })
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "caps.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        reg = CapabilityRegistry.from_path(path)
        reg.mark_evidence_verified("0" * 64)
        return reg


class ReplacementFamilyWave5Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.deck = DeckDefinition(
            "Replacement Family Wave 5 Deck",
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

    def _session(self, seed: int):
        return make_rules_fixture_session(
            self.db, self.deck, self.deck, seed=seed, players=2,
            prepared_rules_by_players=self.prepared,
        )

    def _add_card(self, session, name: str, *, seat: str, zone: str, ref: str) -> CardInstance:
        engine = session.engine
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(engine.seats),
            revealed_to=list(engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    # ------------------------------------------------------------------
    # 1. Kjeldoran Outpost / Heart of Yavimaya / Lake of the Dead
    # ------------------------------------------------------------------
    def test_repl5_entry_basic_land_sacrifice_cluster(self) -> None:
        ext_caps = _extended_registry_with(
            ENTRY_LAND_SACRIFICE_CAPABILITY,
            official_rules=["118.11", "614.1c", "614.12", "616.1", "701.17a"],
            dependencies=["zone.change.destination_replacement"],
        )
        # Registered default registry includes handler & compiles all 3 exact; stripped fails closed.
        default_reg = sr_zone_replacements.default_zone_change_replacement_registry()
        self.assertTrue(
            any(row["handler_id"] == ENTRY_LAND_SACRIFICE_HANDLER for row in default_reg.inventory())
        )
        stripped_caps = _registry_without(ENTRY_LAND_SACRIFICE_CAPABILITY)
        with patch.object(sr_zone_replacements, "load_default_capability_registry", return_value=stripped_caps):
            sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()
            try:
                stripped_reg = sr_zone_replacements.default_zone_change_replacement_registry()
                self.assertFalse(
                    any(row["handler_id"] == ENTRY_LAND_SACRIFICE_HANDLER for row in stripped_reg.inventory())
                )
            finally:
                sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()
        for name in ("Kjeldoran Outpost", "Heart of Yavimaya", "Lake of the Dead"):
            rec = self.db.lookup(name)
            self.assertEqual(
                "exact",
                compile_oracle_card(rec, capability_registry=self.default_caps, capability_profile="commander_review").status,
                name,
            )
            self.assertNotEqual(
                "exact",
                compile_oracle_card(rec, capability_registry=stripped_caps, capability_profile="commander_review").status,
                name,
            )

        # Extended registry compiles ALL 3 exact & binds strictly.
        with patch.object(sr_zone_replacements, "load_default_capability_registry", return_value=ext_caps):
            sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()
            try:
                ext_reg = sr_zone_replacements.default_zone_change_replacement_registry()
                self.assertTrue(
                    any(row["handler_id"] == ENTRY_LAND_SACRIFICE_HANDLER for row in ext_reg.inventory())
                )
                for name in ("Kjeldoran Outpost", "Heart of Yavimaya", "Lake of the Dead"):
                    rec = self.db.lookup(name)
                    ir = compile_oracle_card(rec, capability_registry=ext_caps, capability_profile="commander_review")
                    self.assertEqual("exact", ir.status, (name, ir.material_residuals))
                    prog = compile_best_available_card_program(
                        self.db, rec,
                        semantic_registry=SemanticRegistry(),
                        capability_registry=ext_caps,
                        capability_profile="commander_review",
                    )
                    bound = bind_card_program_runtime(prog, capability_registry=ext_caps, profile="commander_review")
                    self.assertTrue(bound["strict_capability_ready"], (name, bound.get("blockers")))
            finally:
                sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()

        # Live option filtering check for Kjeldoran Outpost (Plains only, exclude phased-out & opponent).
        session = self._session(85101)
        engine = session.engine
        outpost = self._add_card(session, "Kjeldoran Outpost", seat="A", zone="hand", ref="ko_src")
        plains_ok = add_fixture_permanent(engine, self.db, seat="A", name="Plains", ref="ko_p_ok")
        plains_phased = add_fixture_permanent(engine, self.db, seat="A", name="Plains", ref="ko_p_ph")
        plains_phased.phased_out = True
        add_fixture_permanent(engine, self.db, seat="A", name="Forest", ref="ko_f_no")
        add_fixture_permanent(engine, self.db, seat="B", name="Plains", ref="ko_p_opp")
        subject = ZoneChangeSubjectSnapshot(
            object_id=outpost.object_id, object_ref=outpost.ref, logical_object_id=outpost.logical_object_id,
            owner="A", controller="A", origin="hand", destination="battlefield",
            destination_controller="A", entry_face_id="front", object_types=("land",),
            is_card_object=True, transition_kind=ZoneTransitionKind.ORDINARY,
        )
        opts = entry_basic_land_sacrifice_options(engine, subject, subtype="plains", component_id="c1")
        self.assertEqual(2, len(opts))  # 1 eligible Plains + decline
        self.assertIn(plains_ok.ref, opts[0].label)
        self.assertIn("Decline", opts[1].label)
        self.assertTrue(any(
            getattr(op, "field", None) == "destination" and getattr(op, "value", None) == "graveyard"
            for op in opts[1].operations
        ))

        # Validation & closed fields.
        with self.assertRaises(ValueError):
            entry_basic_land_sacrifice_descriptor("waste")
        choice = EntryBasicLandSacrificeChoice(plains_ok.object_id, plains_ok.ref, plains_ok.logical_object_id, "A", "plains")
        self.assertEqual(choice, EntryBasicLandSacrificeChoice.from_dict(choice.to_dict()))
        with self.assertRaises(ValueError):
            EntryBasicLandSacrificeChoice.from_dict({**choice.to_dict(), "subtype": "desert"})
        handler = EntryBasicLandSacrificeHandler()
        good = entry_basic_land_sacrifice_descriptor("swamp")
        self.assertEqual("swamp", handler.validate(good))
        for bad in ({**good, "subtype": "cave"}, {**good, "extra": True}, {**good, "schema_version": True}):
            with self.assertRaises(Exception):
                handler.validate(bad)

        altered = replace(
            self.db.lookup("Kjeldoran Outpost"),
            oracle_id="00000000-0000-4000-8000-000000850101",
            name="Altered Outpost",
            oracle_text=(
                "If this land would enter, sacrifice a Desert instead. "
                "If you do, put this land onto the battlefield. If you don't, put it into its owner's graveyard.\n"
                "{T}: Add {W}."
            ),
        )
        self.assertNotEqual(
            "exact",
            compile_oracle_card(altered, capability_registry=ext_caps, capability_profile="commander_review").status,
        )

    # ------------------------------------------------------------------
    # 2. Cosmic Intervention (P1)
    # ------------------------------------------------------------------
    def test_repl5_cosmic_intervention_shield_round_trip_and_live_exile(self) -> None:
        shield = ResolvedTurnControlledGraveyardExileReturn("CI1", "ci_spell", "A", 3)
        self.assertEqual(shield, continuous_journal_effect_from_dict(shield.to_dict()))
        with self.assertRaises(Exception):
            ResolvedTurnControlledGraveyardExileReturn.from_dict({**shield.to_dict(), "extra": True})

        def _subj(*, origin: str, dest: str, controller: str, owner: str, ref: str):
            return ZoneChangeSubjectSnapshot(
                object_id=f"fixture:{ref}", object_ref=ref, logical_object_id=f"fixture:{ref}@0",
                owner=owner, controller=controller, origin=origin, destination=dest,
                destination_controller=owner, entry_face_id="front", object_types=("creature",),
                is_card_object=True, transition_kind=ZoneTransitionKind.ORDINARY,
            )

        # Controlled permanent stolen from B -> exiled with owner=B captured for delayed return!
        hit = turn_controlled_graveyard_exile_return_effect(
            shield, _subj(origin="battlefield", dest="graveyard", controller="A", owner="B", ref="s1"),
        )
        self.assertIsNotNone(hit)
        meta_op = next(op for op in hit.operations if getattr(op, "field", None) == COSMIC_INTERVENTION_RETURN_FIELD)
        self.assertEqual("B", meta_op.value["owner"])
        self.assertEqual("A", meta_op.value["controller"])

        # Opponent's permanent or discard from hand -> NOT replaced!
        self.assertIsNone(turn_controlled_graveyard_exile_return_effect(
            shield, _subj(origin="battlefield", dest="graveyard", controller="B", owner="B", ref="s2"),
        ))
        self.assertIsNone(turn_controlled_graveyard_exile_return_effect(
            shield, _subj(origin="hand", dest="graveyard", controller="A", owner="A", ref="s3"),
        ))

        # Live zone replacement integration under Cosmic Intervention shield.
        session = self._session(85102)
        engine = session.engine
        commit_continuous_effect(engine.state, ResolvedTurnControlledGraveyardExileReturn("CI2", "ci_spell", "A", 1))
        ally = add_fixture_permanent(engine, self.db, seat="A", name="Grizzly Bears", ref="ci_ally")
        opp = add_fixture_permanent(engine, self.db, seat="B", name="Grizzly Bears", ref="ci_opp")
        hand_card = self._add_card(session, "Grizzly Bears", seat="A", zone="hand", ref="ci_hand")
        prepare_fixture_main_phase(session, "A")

        self.assertEqual(1, len(collect_turn_controlled_graveyard_exile_return_effects(
            engine, (_subj(origin="battlefield", dest="graveyard", controller="A", owner="A", ref="chk"),),
        )))
        self.assertEqual("exile", engine.move_card(ally.object_id, "graveyard", reason="die", semantic_events=True).zone)
        self.assertEqual("graveyard", engine.move_card(opp.object_id, "graveyard", reason="opp die", semantic_events=True).zone)
        self.assertEqual("graveyard", engine.move_card(hand_card.object_id, "graveyard", reason="discard", semantic_events=True).zone)

    # ------------------------------------------------------------------
    # 3. Szadek, Lord of Secrets (P1)
    # ------------------------------------------------------------------
    def test_repl5_szadek_combat_damage_counters_mill_fail_closed_and_plan(self) -> None:
        ext_caps = _extended_registry_with(
            COMBAT_DAMAGE_COUNTERS_MILL_CAPABILITY,
            official_rules=["120.1", "122.1a", "614.1a", "614.6", "616.1", "701.13"],
            dependencies=["damage.replacement.order"],
        )
        record = self.db.lookup("Szadek, Lord of Secrets")
        self.assertEqual(
            "exact",
            compile_oracle_card(record, capability_registry=self.default_caps, capability_profile="commander_review").status,
        )
        stripped_caps = _registry_without(COMBAT_DAMAGE_COUNTERS_MILL_CAPABILITY)
        self.assertNotEqual(
            "exact",
            compile_oracle_card(record, capability_registry=stripped_caps, capability_profile="commander_review").status,
        )
        ir_ext = compile_oracle_card(record, capability_registry=ext_caps, capability_profile="commander_review")
        self.assertEqual("exact", ir_ext.status, ir_ext.material_residuals)

        plan = plan_combat_damage_counters_mill(
            source_ref="sz", damaged_player="B", damage_amount=5, is_combat=True, target_kind="player",
        )
        self.assertEqual(CombatDamageCountersMillPlan("sz", "B", 5, 5, 5), plan)
        self.assertIsNone(plan_combat_damage_counters_mill(
            source_ref="sz", damaged_player="B", damage_amount=5, is_combat=False, target_kind="player",
        ))
        self.assertIsNone(plan_combat_damage_counters_mill(
            source_ref="sz", damaged_player="B", damage_amount=5, is_combat=True, target_kind="permanent",
        ))
        self.assertIsNone(plan_combat_damage_counters_mill(
            source_ref="sz", damaged_player="B", damage_amount=0, is_combat=True, target_kind="player",
        ))
        with self.assertRaises(ValueError):
            CombatDamageCountersMillPlan("sz", "B", 5, 4, 5)

        handler = CombatDamageCountersMillHandler()
        good = combat_damage_counters_mill_descriptor()
        handler.validate(good)
        for bad in ({**good, "extra": 1}, {**good, "handler_id": COMBAT_DAMAGE_COUNTERS_MILL_HANDLER + ".bad"}):
            with self.assertRaises(Exception):
                handler.validate(bad)


if __name__ == "__main__":
    unittest.main()
