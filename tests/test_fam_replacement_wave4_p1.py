from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import tempfile
import unittest

from common import (
    add_fixture_permanent,
    assert_fixture_replays,
    make_rules_fixture_session,
    pass_current,
    prepare_fixture_main_phase,
    register_current_fixture_programs,
)
from quorune.card_programs import bind_card_program_runtime
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.discard_effect_origin import DiscardEffectOrigin
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.record import checkpoint_envelope
from quorune.rules.capabilities import (
    CapabilityRegistry,
    DEFAULT_CAPABILITY_REGISTRY,
    load_default_capability_registry,
)
from quorune.rules.effect_discard_library_top import (
    EFFECT_DISCARD_LIBRARY_TOP_CAPABILITY,
    EFFECT_DISCARD_LIBRARY_TOP_FIELD,
    EFFECT_DISCARD_LIBRARY_TOP_HANDLER,
    EffectDiscardLibraryTopHandler,
    effect_discard_library_top_descriptor,
    effect_discard_library_top_effects,
)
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
                "summary": "Proposed capability for isolated Wave 4 test verification.",
                "inputs": ["effect-caused hand discard"],
                "outputs": ["optional library-top destination replacement"],
                "exclusions": ["cost discards", "cleanup discards"],
            },
            "implementation_components": ["quorune.rules.effect_discard_library_top"],
            "dependency_fail_closed_status": "passed",
            "dependency_fail_closed_rationale": "Fails closed when unregistered or downgraded.",
            "implementation_mutation_status": "killed",
            "implementation_mutation_rationale": "Removing effect-origin guard allows cost discards to replace.",
            "positive_tests": ["test_repl4_library_of_leng_effect_discard_optional_library_top_and_privacy"],
            "negative_tests": ["test_repl4_library_of_leng_fail_closed_under_default_registry_and_cost_discard"],
            "interaction_tests": ["test_repl4_library_of_leng_effect_discard_optional_library_top_and_privacy"],
            "multiplayer_tests": ["test_repl4_library_of_leng_effect_discard_optional_library_top_and_privacy"],
            "privacy_tests": ["test_repl4_library_of_leng_effect_discard_optional_library_top_and_privacy"],
            "replay_tests": ["test_repl4_library_of_leng_effect_discard_optional_library_top_and_privacy"],
        })
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "caps.json"
        path.write_text(json.dumps(raw), encoding="utf-8")
        reg = CapabilityRegistry.from_path(path)
        reg.mark_evidence_verified("0" * 64)
        return reg


class ReplacementFamilyWave4P1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(PINNED_DB)
        cls.deck = DeckDefinition(
            "Replacement Family Wave 4 Deck",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 39),
            ],
            ["Isamaru, Hound of Konda"],
        )
        cls.default_caps = load_default_capability_registry()
        cls.ext_caps = _extended_registry_with(
            EFFECT_DISCARD_LIBRARY_TOP_CAPABILITY,
            official_rules=["400.6", "614.1a", "614.15", "616.1", "701.8a", "701.8b", "701.8c"],
            dependencies=["zone.change.destination_replacement"],
        )
        cls.prepared = {}

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _session(self, seed: int):
        return make_rules_fixture_session(
            self.db,
            self.deck,
            self.deck,
            seed=seed,
            players=2,
            prepared_rules_by_players=self.prepared,
        )

    def _add_card(self, session, name: str, *, seat: str, zone: str, ref: str, known_to=None) -> CardInstance:
        engine = session.engine
        record = self.db.lookup(name)
        register_current_fixture_programs(
            self.db, engine.semantics, (record,),
            capability_registry=self.ext_caps,
            profile=engine.state.config.review_profile,
        )
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=list(known_to if known_to is not None else engine.seats),
            revealed_to=list(known_to if known_to is not None else engine.seats),
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def _make_subject(self, *, discard_origin: DiscardEffectOrigin | None, owner: str = "A") -> ZoneChangeSubjectSnapshot:
        return ZoneChangeSubjectSnapshot(
            object_id="fixture:disc",
            object_ref="disc",
            logical_object_id="fixture:disc@0",
            owner=owner,
            controller=owner,
            origin="hand",
            destination="graveyard",
            destination_controller=owner,
            entry_face_id="front",
            object_types=("creature",),
            is_card_object=True,
            transition_kind=ZoneTransitionKind.DISCARD,
            discard_effect_origin=discard_origin,
        )

    def test_repl4_library_of_leng_fail_closed_under_default_registry_and_cost_discard(self) -> None:
        record = self.db.lookup("Library of Leng")
        # Registered default registry compiles exact; removing the capability must still fail closed.
        ir_registered = compile_oracle_card(
            record, capability_registry=self.default_caps, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir_registered.status, ir_registered.material_residuals)
        stripped_caps = _registry_without(EFFECT_DISCARD_LIBRARY_TOP_CAPABILITY)
        ir_default = compile_oracle_card(
            record, capability_registry=stripped_caps, capability_profile="commander_review",
        )
        self.assertNotEqual("exact", ir_default.status)
        prog_default = compile_best_available_card_program(
            self.db, record,
            semantic_registry=SemanticRegistry(),
            capability_registry=stripped_caps,
            capability_profile="commander_review",
        )
        bound_default = bind_card_program_runtime(
            prog_default, capability_registry=stripped_caps, profile="commander_review",
        )
        self.assertFalse(bound_default["strict_capability_ready"])

        # Extended registry compiles exact & strictly binds (and activates the handler in the replacement registry).
        from unittest.mock import patch
        from quorune.semantic_runtime import components as sr_components
        from quorune.semantic_runtime import zone_replacements as sr_zone_replacements
        from quorune.semantic_runtime.components import _runtime_component_registries

        default_zone_reg = sr_zone_replacements.default_zone_change_replacement_registry()
        self.assertTrue(
            any(row["handler_id"] == EFFECT_DISCARD_LIBRARY_TOP_HANDLER for row in default_zone_reg.inventory())
        )
        with patch.object(sr_zone_replacements, "load_default_capability_registry", return_value=stripped_caps):
            sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()
            try:
                stripped_zone_reg = sr_zone_replacements.default_zone_change_replacement_registry()
                self.assertFalse(
                    any(row["handler_id"] == EFFECT_DISCARD_LIBRARY_TOP_HANDLER for row in stripped_zone_reg.inventory())
                )
            finally:
                sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()
        ir_ext = compile_oracle_card(
            record, capability_registry=self.ext_caps, capability_profile="commander_review",
        )
        self.assertEqual("exact", ir_ext.status, ir_ext.material_residuals)
        with patch.object(sr_zone_replacements, "load_default_capability_registry", return_value=self.ext_caps):
            sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()
            try:
                ext_zone_reg = sr_zone_replacements.default_zone_change_replacement_registry()
                self.assertTrue(
                    any(row["handler_id"] == EFFECT_DISCARD_LIBRARY_TOP_HANDLER for row in ext_zone_reg.inventory())
                )
                prog_ext = compile_best_available_card_program(
                    self.db, record,
                    semantic_registry=SemanticRegistry(),
                    capability_registry=self.ext_caps,
                    capability_profile="commander_review",
                )
                bound_ext = bind_card_program_runtime(
                    prog_ext, capability_registry=self.ext_caps, profile="commander_review",
                )
            finally:
                sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()
        self.assertTrue(bound_ext["strict_capability_ready"], bound_ext.get("blockers"))

        # Cost discard (discard_effect_origin=None) MUST produce ZERO replacement effects!
        self.assertEqual(
            (),
            effect_discard_library_top_effects(
                source_ref="lol", source_controller="A", component_id="c1",
                subject=self._make_subject(discard_origin=None, owner="A"),
            ),
        )
        # Opponent's effect discard MUST NOT be replaced by A's Library of Leng!
        origin = DiscardEffectOrigin("S1", "B", "spell")
        self.assertEqual(
            (),
            effect_discard_library_top_effects(
                source_ref="lol", source_controller="A", component_id="c1",
                subject=self._make_subject(discard_origin=origin, owner="B"),
            ),
        )
        # Effect discard for owner A produces BOTH optional library_top and graveyard choices with generic labels.
        effects = effect_discard_library_top_effects(
            source_ref="lol", source_controller="A", component_id="c1",
            subject=self._make_subject(discard_origin=origin, owner="A"),
        )
        self.assertEqual(2, len(effects))
        self.assertNotIn("secret", effects[0].label)
        self.assertNotIn("Grizzly", effects[0].label)
        self.assertEqual("Put discarded card on top of your library", effects[0].label)
        self.assertEqual("Put discarded card into your graveyard", effects[1].label)

        handler = EffectDiscardLibraryTopHandler()
        good = effect_discard_library_top_descriptor()
        handler.validate(good)
        for bad in (
            {**good, "extra": True},
            {**good, "schema_version": True},
            {**good, "handler_id": EFFECT_DISCARD_LIBRARY_TOP_HANDLER + ".bad"},
        ):
            with self.assertRaises(Exception):
                handler.validate(bad)

        altered = replace(
            record,
            oracle_id="00000000-0000-4000-8000-000000840101",
            name="Altered Leng",
            oracle_text=(
                "You have no maximum hand size.\n"
                "If a cost causes you to discard a card, discard it, but you may put it on top of your library instead of into your graveyard."
            ),
        )
        self.assertNotEqual(
            "exact",
            compile_oracle_card(altered, capability_registry=self.ext_caps, capability_profile="commander_review").status,
        )

    def test_repl4_library_of_leng_effect_discard_optional_library_top_and_privacy(self) -> None:
        from unittest.mock import patch
        from quorune.rules.effect_discard_library_top import collect_effect_discard_library_top_effects
        from quorune.semantic_runtime import components as sr_components
        from quorune.semantic_runtime import zone_replacements as sr_zone_replacements
        from quorune.semantic_runtime.components import _runtime_component_registries

        session = self._session(84101)
        engine = session.engine
        with patch.object(sr_zone_replacements, "load_default_capability_registry", return_value=self.ext_caps):
            sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()
            try:
                lol = self._add_card(session, "Library of Leng", seat="A", zone="battlefield", ref="lol_src")
                # Secret card in A's hand — known ONLY to A!
                secret = self._add_card(session, "Grizzly Bears", seat="A", zone="hand", ref="lol_secret", known_to=["A"])
                prepare_fixture_main_phase(session, "A")

                # Direct unit check of collector using trusted extended registry via engine.semantics patch.
                origin = DiscardEffectOrigin("S1", "B", "spell")
                subject = ZoneChangeSubjectSnapshot(
                    object_id=secret.object_id,
                    object_ref=secret.ref,
                    logical_object_id=secret.logical_object_id,
                    owner="A",
                    controller="A",
                    origin="hand",
                    destination="graveyard",
                    destination_controller="A",
                    entry_face_id="front",
                    object_types=("creature",),
                    is_card_object=True,
                    transition_kind=ZoneTransitionKind.DISCARD,
                    discard_effect_origin=origin,
                )
                orig_trust = engine.semantic_program_is_current_trusted
                engine.semantic_program_is_current_trusted = lambda p: True
                try:
                    collected = collect_effect_discard_library_top_effects(engine, (subject,))
                finally:
                    engine.semantic_program_is_current_trusted = orig_trust
                self.assertEqual(2, len(collected))
                self.assertTrue(all(EFFECT_DISCARD_LIBRARY_TOP_HANDLER in e.effect_id for e in collected))
                self.assertTrue(all("Grizzly Bears" not in e.label for e in collected))
                self.assertEqual(["A"], secret.known_to)
                self.assertEqual("battlefield", lol.zone)

                # Verify actual move_card with discard_effect_origin + library_top choice puts secret card on top
                # WITHOUT revealing it to opponent B!
                top_effect_id = next(e.effect_id for e in collected if e.effect_id.endswith(":library_top"))
                engine.semantic_program_is_current_trusted = lambda p: True
                try:
                    moved = engine.move_card(
                        secret.object_id,
                        "graveyard",
                        reason="effect discard",
                        transition_kind=ZoneTransitionKind.DISCARD,
                        discard_effect_origin=origin,
                        replacement_selections=(top_effect_id,),
                        semantic_events=True,
                    )
                finally:
                    engine.semantic_program_is_current_trusted = orig_trust
                lib_a = engine.state.players["A"].zones["library"]
                self.assertEqual("library", moved.zone)
                self.assertEqual(secret.object_id, lib_a[-1], "Effect discard must go to top of owner's library")
                self.assertNotIn(secret.object_id, engine.state.players["A"].zones["graveyard"])
                self.assertEqual(["A"], moved.known_to, "Opponent B must NOT learn the hidden discarded card")
                self.assertNotIn("B", moved.revealed_to)

                # Verify cost discard (discard_effect_origin=None) goes straight to graveyard.
                cost_card = self._add_card(session, "Grizzly Bears", seat="A", zone="hand", ref="lol_cost", known_to=["A"])
                engine.semantic_program_is_current_trusted = lambda p: True
                try:
                    cost_moved = engine.move_card(
                        cost_card.object_id,
                        "graveyard",
                        reason="cost discard",
                        transition_kind=ZoneTransitionKind.DISCARD,
                        discard_effect_origin=None,
                        semantic_events=True,
                    )
                finally:
                    engine.semantic_program_is_current_trusted = orig_trust
                self.assertEqual("graveyard", cost_moved.zone)
            finally:
                sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()

    # ------------------------------------------------------------------
    # 2. Containment Priest / Hallowed Moonlight / Mistcaller cluster
    # ------------------------------------------------------------------
    def test_repl4_noncast_creature_entry_exile_fail_closed_and_runtime(self) -> None:
        from unittest.mock import patch
        from quorune.continuous_effect_state import commit_continuous_effect
        from quorune.declaration_rule_effects import continuous_journal_effect_from_dict
        from quorune.rules.noncast_creature_entry_exile import (
            NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY,
            NONCAST_CREATURE_ENTRY_EXILE_HANDLER,
            NoncastCreatureEntryExileHandler,
            ResolvedNoncastCreatureEntryExile,
            collect_noncast_creature_entry_exile_effects,
            noncast_creature_entry_exile_descriptor,
            noncast_creature_entry_exile_effect,
        )
        from quorune.semantic_runtime import zone_replacements as sr_zone_replacements

        ext_caps = _extended_registry_with(
            NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY,
            official_rules=["111.6", "400.7", "608.2c", "614.1c", "614.12", "616.1"],
            dependencies=["zone.change.destination_replacement"],
        )
        record = self.db.lookup("Containment Priest")
        # Registered default registry compiles exact & includes handler; stripped registry fails closed.
        self.assertEqual(
            "exact",
            compile_oracle_card(record, capability_registry=self.default_caps, capability_profile="commander_review").status,
        )
        default_zone_reg = sr_zone_replacements.default_zone_change_replacement_registry()
        self.assertTrue(
            any(row["handler_id"] == NONCAST_CREATURE_ENTRY_EXILE_HANDLER for row in default_zone_reg.inventory())
        )
        stripped_caps = _registry_without(NONCAST_CREATURE_ENTRY_EXILE_CAPABILITY)
        self.assertNotEqual(
            "exact",
            compile_oracle_card(record, capability_registry=stripped_caps, capability_profile="commander_review").status,
        )
        with patch.object(sr_zone_replacements, "load_default_capability_registry", return_value=stripped_caps):
            sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()
            try:
                stripped_zone_reg = sr_zone_replacements.default_zone_change_replacement_registry()
                self.assertFalse(
                    any(row["handler_id"] == NONCAST_CREATURE_ENTRY_EXILE_HANDLER for row in stripped_zone_reg.inventory())
                )
            finally:
                sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()

        # Extended registry compiles Containment Priest exact & binds strictly.
        self.assertEqual(
            "exact",
            compile_oracle_card(record, capability_registry=ext_caps, capability_profile="commander_review").status,
        )
        with patch.object(sr_zone_replacements, "load_default_capability_registry", return_value=ext_caps):
            sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()
            try:
                ext_zone_reg = sr_zone_replacements.default_zone_change_replacement_registry()
                self.assertTrue(
                    any(row["handler_id"] == NONCAST_CREATURE_ENTRY_EXILE_HANDLER for row in ext_zone_reg.inventory())
                )
                prog_ext = compile_best_available_card_program(
                    self.db, record,
                    semantic_registry=SemanticRegistry(),
                    capability_registry=ext_caps,
                    capability_profile="commander_review",
                )
                bound_ext = bind_card_program_runtime(
                    prog_ext, capability_registry=ext_caps, profile="commander_review",
                )
                self.assertTrue(bound_ext["strict_capability_ready"], bound_ext.get("blockers"))
            finally:
                sr_zone_replacements.default_zone_change_replacement_registry.cache_clear()

        # Round-trip shield serialization (Hallowed Moonlight / Mistcaller).
        shield = ResolvedNoncastCreatureEntryExile("NC1", "hm", 5, nontoken_only=False)
        self.assertEqual(shield, continuous_journal_effect_from_dict(shield.to_dict()))
        with self.assertRaises(Exception):
            ResolvedNoncastCreatureEntryExile.from_dict({**shield.to_dict(), "extra": True})

        handler = NoncastCreatureEntryExileHandler()
        good = noncast_creature_entry_exile_descriptor(nontoken_only=True)
        self.assertTrue(handler.validate(good))
        for bad in ({**good, "nontoken_only": "yes"}, {**good, "extra": 1}):
            with self.assertRaises(Exception):
                handler.validate(bad)

        def _entry_subject(*, origin: str, types: tuple[str, ...] = ("creature",), is_card: bool = True, ref: str = "e1"):
            return ZoneChangeSubjectSnapshot(
                object_id=f"fixture:{ref}", object_ref=ref, logical_object_id=f"fixture:{ref}@0",
                owner="B", controller="B", origin=origin, destination="battlefield",
                destination_controller="B", entry_face_id="front", object_types=types,
                is_card_object=is_card, transition_kind=ZoneTransitionKind.ORDINARY,
            )

        # Cast creature (origin="stack") is NOT exiled!
        self.assertIsNone(noncast_creature_entry_exile_effect(
            effect_id="cp", source_ref="cp", subject=_entry_subject(origin="stack"), nontoken_only=True,
        ))
        # Token (is_card=False) skipped when nontoken_only=True, exiled when nontoken_only=False (Hallowed Moonlight).
        self.assertIsNone(noncast_creature_entry_exile_effect(
            effect_id="cp", source_ref="cp", subject=_entry_subject(origin="outside", is_card=False), nontoken_only=True,
        ))
        self.assertIsNotNone(noncast_creature_entry_exile_effect(
            effect_id="hm", source_ref="hm", subject=_entry_subject(origin="outside", is_card=False), nontoken_only=False,
        ))
        # Non-cast nontoken creature (e.g., reanimate from graveyard) IS exiled!
        self.assertIsNotNone(noncast_creature_entry_exile_effect(
            effect_id="cp", source_ref="cp", subject=_entry_subject(origin="graveyard"), nontoken_only=True,
        ))
        # Non-creature entering from graveyard (e.g., artifact) is NOT exiled!
        self.assertIsNone(noncast_creature_entry_exile_effect(
            effect_id="cp", source_ref="cp", subject=_entry_subject(origin="graveyard", types=("artifact",)), nontoken_only=True,
        ))

        # Live shield integration: Hallowed Moonlight-style shield exiles non-cast reanimation while leaving artifacts alone.
        session = self._session(84102)
        engine = session.engine
        commit_continuous_effect(engine.state, ResolvedNoncastCreatureEntryExile("NC2", "hm", 1, nontoken_only=False))
        reanim = self._add_card(session, "Grizzly Bears", seat="B", zone="graveyard", ref="nc_reanim")
        artifact = self._add_card(session, "Sol Ring", seat="B", zone="graveyard", ref="nc_art")
        prepare_fixture_main_phase(session, "A")
        moved_c = engine.move_card(reanim.object_id, "battlefield", reason="reanimate", semantic_events=True)
        self.assertEqual("exile", moved_c.zone)
        moved_a = engine.move_card(artifact.object_id, "battlefield", reason="reanimate artifact", semantic_events=True)
        self.assertEqual("battlefield", moved_a.zone)
        # Collector also discovers the live shield directly.
        self.assertEqual(1, len(collect_noncast_creature_entry_exile_effects(
            engine, (_entry_subject(origin="graveyard"),),
        )))


if __name__ == "__main__":
    unittest.main()
