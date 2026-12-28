from __future__ import annotations

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT, keep_all, load_assets, register_current_fixture_programs
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown, bound_native_database_setup
from quorune import CommanderSession, GameConfig, oracle_ir as oracle_ir_owner, preflight as preflight_owner
from quorune.card_programs import CardProgram
from quorune.card_programs.adapters import with_checked_source_residuals
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry, DeckLoader
from quorune.engine import GameRuleError
from quorune.model import CardInstance, StackItem
from quorune.oracle_ir import register_generated_programs
from quorune.preflight import (
    _card_source_hashes,
    card_semantic_status,
    semantic_preflight,
)
from quorune.record import pause_reason_for_state
from quorune.report import derive_review
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import _VALIDATION_REGISTRY
from quorune.semantics import SemanticProgram, SemanticRegistry
from quorune.triggered_mana_model import FIXED_TRIGGERED_MANA_EVENT
from scripts.build_test_database import build_fixture_database
from server.deck_readiness import assess_deck, compact_deck_preflight
from engine_advance_support import set_phase_step
from session_fixture_support import teardown_prepared_rules_cls


class SemanticPreflightV2Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_trigger_subscription_preserves_typed_values_across_frozen_containers(self):
        from quorune.preflight_coverage import _trigger_subscription_json
        from quorune.replacement.immutable import FrozenMap

        first = {"field": "opponent", "op": "eq", "value": True}
        second = {"field": "count", "op": "eq", "value": 1}
        condition = {"all": [first, second]}
        limit = {"schema_version": 1, "kind": "once_per_turn"}
        expected = _trigger_subscription_json(condition, limit)
        self.assertEqual(expected, _trigger_subscription_json(FrozenMap(condition), FrozenMap(limit)))
        mixed = {"all": [FrozenMap(first), second]}
        self.assertEqual(expected, _trigger_subscription_json(mixed, limit))
        self.assertIsInstance(mixed["all"][0], FrozenMap)
        self.assertNotEqual(expected, _trigger_subscription_json({"all": [second, first]}, limit))
        self.assertNotEqual(expected, _trigger_subscription_json({"all": [{**first, "value": 1}, second]}, limit))
        self.assertNotEqual(expected, _trigger_subscription_json(condition, FrozenMap({**limit, "schema_version": True})))
        self.assertNotEqual(_trigger_subscription_json(None, {}), _trigger_subscription_json({}, None))

    def test_seeded_trigger_roles_require_current_printed_source(self):
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE as fragment
        from server.deck_readiness import programs_ready

        # The Communicator is an existing grant control. Its own cast trigger and
        # the equipped creature's attack trigger must remain independently usable.
        control = "Starfleet Communicator"
        cases = (
            ("Loki, the Deceiver", "n1", "granted_only"),
            ("Loki, the Deceiver", "n2", "one_or_more_event_batch"),
            ("Loki, the Deceiver", "n1", "one_or_more_event_batch"),
            ("Loki, the Deceiver", "n1", "ability_id"),
            ("Loki, the Deceiver", "n1", "template_id"),
            ("Glorious Purpose", "n1", "granted_triggered_ability"),
            ("Glorious Purpose", "n2", "intervening_condition"),
            ("Scarlet Witch, Chaotic Avenger", "n2", fragment),
            ("M'Baku, Jabari Chieftain", "n1", "intervening_condition"),
            ("Okoye, Mighty and Adored", "n2", "ability_id"),
            ("The Spear of Bashenga", "n3", "template_id"),
            ("Loki, the Deceiver", "n1", "destination"),
            ("Glorious Purpose", "n1", "event_condition"),
            ("Scarlet Witch, Chaotic Avenger", "n2", "strip_all"),
            (control, "n2:granted", "granted_only"),
        )
        registry = SemanticRegistry()
        names = dict.fromkeys(name for name, _, _ in cases)
        deck = DeckDefinition("Trigger roles", [DeckEntry(name) for name in names], [])
        self.assertTrue(programs_ready(assess_deck(self.db, deck, registry=registry)))
        grant_id = self.db.lookup(control).oracle_id
        child = registry.get(f"{grant_id}:trigger:front:n2:granted")
        self.assertIs(child.provenance["granted_only"], True)
        self.assertIn("granted_triggered_ability", child.coverage)
        self.assertFalse(registry.get(f"{grant_id}:trigger:front:n1").provenance.get("granted_only"))
        for name, suffix, field in cases:
            with self.subTest(card=name, suffix=suffix, field=field):
                oid = self.db.lookup(name).oracle_id
                original = registry.get(f"{oid}:trigger:front:{suffix}")
                if name != control:
                    self.assertIn(fragment, original.coverage)
                    self.assertFalse(original.provenance.get("granted_only"))
                if field == "granted_only":
                    changed = replace(original, provenance={**original.provenance, field: name != control})
                elif field == "template_id":
                    changed = replace(original, provenance={**original.provenance, field: "other"})
                elif field == "ability_id":
                    changed = replace(original, ability_id="trigger:front:n99")
                elif field == "destination":
                    changed = replace(original, destination="exile")
                elif field == "event_condition":
                    changed = replace(original, event_condition=None)
                elif field == "strip_all":
                    changed = replace(original, coverage=[])
                else:
                    changed = replace(original, coverage=sorted(set(original.coverage) ^ {field}))
                self.assertNotEqual(original, changed)
                registry.put(changed)
                checked = {}
                single = DeckDefinition("Retained trigger", [DeckEntry(name)], [])
                report = assess_deck(self.db, single, registry=registry, checked_card_programs=checked)
                row, = report["cards"]
                self.assertIn(f"triggered_ability:{original.ability_id}:source_mismatch", row["unresolved"])
                self.assertFalse(row["card_program_strict_capability_ready"])
                self.assertFalse(row["oracle_ir"]["covered_by_existing_trusted_runtime"])
                self.assertNotIn(oid, checked)
                self.assertFalse(programs_ready(report))
                self.assertFalse(report["card_rules_ready"])
                self.assertFalse(report["trusted_only_ready"])
                self.assertFalse(compact_deck_preflight(report)["card_behavior_ready"])
                registry.put(original)
        self.assertTrue(programs_ready(semantic_preflight(self.db, deck, registry=registry)))

    def test_deck_admission_requires_each_printed_trigger(self):
        caged_sun_id = "09b895ff-e729-48d1-bfc1-ea5fd7adda6a"
        caged_sun = {
            "oracle_id": caged_sun_id,
            "name": "Caged Sun",
            "type_line": "Artifact",
            "mana_cost": "{6}",
            "cmc": 6,
            "oracle_text": (
                "As this artifact enters, choose a color.\n"
                "Creatures you control of the chosen color get +1/+1.\n"
                "Whenever a land's ability causes you to add one or more mana of the chosen "
                "color, add an additional one mana of that color."
            ),
            "produced_mana": ["W", "U", "B", "R", "G"],
            "layout": "normal",
            "legalities": {"commander": "legal"},
        }
        unsupported_mana = {
            **caged_sun,
            "oracle_id": "60a4b353-34d8-48a5-b6c5-bb801c5dd5d7",
            "name": "Unsupported Mana Test Artifact",
            "oracle_text": caged_sun["oracle_text"].replace("additional one", "additional two"),
        }
        mixed = {
            **caged_sun,
            "oracle_id": "656e785a-e094-4860-89ad-62e668423f46",
            "name": "Mixed Event Test Artifact",
            "oracle_text": (
                "When this artifact enters, draw a card.\n"
                "When this artifact enters, a player secretly chooses a new starting player."
            ),
            "produced_mana": [],
        }
        with TemporaryDirectory() as tmp:
            fixture = Path(tmp, "trigger-gaps.json")
            fixture.write_text(
                json.dumps({
                    "schema_version": 1,
                    "cards": [caged_sun, unsupported_mana, mixed],
                    "rulings": [{
                        "oracle_id": caged_sun_id,
                        "published_at": "2022-06-10",
                        "source": "wotc",
                        "comment": (
                            "An ability that triggers from the resolution of an activated mana "
                            "ability is also a mana ability. This means that if the land's ability "
                            "that caused you to add mana was an activated mana ability, Caged Sun's "
                            "triggered ability won't use the stack and can't be responded to."
                        ),
                    }],
                }),
                encoding="utf-8",
            )
            database = Path(tmp, "trigger-gaps.sqlite3")
            build_fixture_database(
                [ROOT / "tests/fixtures/source-chosen-tap-mana-cards.json", fixture], database,
            )
            db = CardDatabase(database)
            with db:
                commander = "Isamaru, Hound of Konda"
                for name, residual_line, supported_event in (
                    ("Gauntlet of Power", None, FIXED_TRIGGERED_MANA_EVENT),
                    (caged_sun["name"], None, FIXED_TRIGGERED_MANA_EVENT),
                    (unsupported_mana["name"], 3, "characteristics.evaluate"),
                    (mixed["name"], 2, "permanent.enter.self"),
                ):
                    with self.subTest(card=name):
                        deck = DeckDefinition("Trigger coverage", [
                            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 98),
                            DeckEntry(name),
                        ], [commander])
                        self.assertEqual([], DeckLoader(db).validate_commander_deck(deck))
                        checked = {}
                        registry = SemanticRegistry()
                        report = assess_deck(db, deck, registry=registry, checked_card_programs=checked)
                        row = next(row for row in report["cards"] if row["name"] == name)
                        binding = row["card_program_runtime_binding"]
                        card_program = checked[row["oracle_id"]]
                        self.assertEqual(registry.card_program_for_oracle(row["oracle_id"]), card_program)
                        self.assertIn(supported_event, [ability.event for ability in card_program.abilities])
                        self.assertEqual((), card_program.residuals)
                        ready = residual_line is None
                        self.assertEqual(ready, row["oracle_ir"]["covered_by_existing_trusted_runtime"])
                        self.assertEqual(ready, row["card_program_strict_capability_ready"])
                        self.assertEqual(ready, report["oracle_residual_gate_pass"])
                        self.assertEqual(ready, report["card_rules_ready"])
                        self.assertEqual(ready, report["compatibility_ready"])
                        self.assertFalse(report["trusted_only_ready"])
                        present = compact_deck_preflight(report)
                        self.assertEqual(ready, present["card_behavior_ready"])
                        if ready:
                            self.assertEqual("fully_playable", row["status"])
                            self.assertEqual(card_program.fingerprint, row["card_program_fingerprint"])
                        else:
                            self.assertEqual("partial", row["status"])
                            self.assertEqual(["triggered_ability"], row["unresolved"])
                            self.assertEqual([name], report["oracle_ir_uncovered_residual_cards"])
                            residual, = row["oracle_ir"]["material_residuals"]
                            self.assertEqual(residual_line, residual["source_line"])
                            self.assertIn("trust_basis:unresolved", binding["blockers"])
                            self.assertIn(
                                f"program:{row['oracle_id']}:trust_basis:unresolved",
                                report["match_trust_closure"]["compatibility_blockers"],
                            )
                            self.assertEqual([{
                                "name": name,
                                "reasons": ["Triggered ability needs additional rules support"],
                            }], present["affected_cards"])
                            ir = oracle_ir_owner.compile_oracle_card(
                                db.lookup(name),
                                capability_registry=load_default_capability_registry(),
                                capability_profile="commander_review",
                            )
                            source_residual, = ir.material_residuals
                            assessed = with_checked_source_residuals(card_program, [("front", source_residual)])
                            self.assertEqual(assessed.fingerprint, row["card_program_fingerprint"])
                            self.assertEqual(assessed, CardProgram.from_dict(assessed.to_dict()))
                            stale = with_checked_source_residuals(assessed, [
                                ("front", replace(source_residual, reason="Earlier diagnostic")),
                            ])
                            self.assertEqual("Earlier diagnostic", stale.residuals[0]["reason"])
                            self.assertEqual(assessed, with_checked_source_residuals(
                                stale, [("front", source_residual)],
                            ))

    def test_generated_static_coverage_requires_trusted_matching_source(self):
        from dataclasses import replace
        registry = SemanticRegistry()
        record = self.db.lookup("Stridehangar Automaton")
        register_generated_programs(self.db, registry, (record,),
            capability_registry=load_default_capability_registry(), capability_profile="commander_review",
            promote_exact_runtime_handlers=True)
        key = f"{record.oracle_id}:static:front:n1"
        generated = registry.get(key)
        self.assertIsNotNone(generated)
        self.assertIn("runtime_static_handler", generated.coverage)
        self.assertEqual("fully_playable", card_semantic_status(record, registry, db=self.db)["status"])
        registry.put(replace(generated, trust_level="provisional"))
        self.assertIn("static_ability", card_semantic_status(record, registry, db=self.db)["unresolved"])
        registry.put(replace(generated, provenance={**generated.provenance, "source_oracle_hash": "0" * 64}))
        drifted = card_semantic_status(record, registry, db=self.db)
        self.assertEqual("unresolved", drifted["status"])
        self.assertIn("semantic_source_hash_drift", drifted["unresolved"])

    def test_native_replacement_coverage_requires_its_registered_capability(self):
        from dataclasses import replace
        record=self.db.lookup('Worldwalker Helm')
        registry=SemanticRegistry()
        capabilities=load_default_capability_registry()
        register_current_fixture_programs(self.db, registry, (record,), capability_registry=capabilities)
        self.assertEqual('fully_playable',card_semantic_status(record,registry,db=self.db,
            capability_registry=capabilities)['status'])
        current=next(p for p in registry.programs_for_oracle(record.oracle_id)
            if 'token.creation.additional_replacement' in p.capability_dependencies)
        registry.put(replace(current,capability_dependencies=tuple(value for value in
            current.capability_dependencies if value!='token.creation.additional_replacement'),
            capability_closure=None))
        row=card_semantic_status(record,registry,db=self.db,capability_registry=capabilities)
        self.assertNotEqual('fully_playable',row['status'])
        self.assertIn('replacement_effect',row['unresolved'])

    def test_native_static_owner_cannot_cover_an_unrelated_source_line(self):
        from dataclasses import replace
        from test_qualified_zone_event_queries import query_record
        text=('Creatures you control get +1/+1.\n'
            'As this enchantment enters, an opponent secretly chooses a color.\n'
            'Creatures of the chosen color get +1/+1.')
        record=replace(query_record(text),name='Generic Native Preflight Boundary',
            type_line='Enchantment',mana_cost='{2}{W}')
        registry=SemanticRegistry()
        capabilities=load_default_capability_registry()
        register_generated_programs(self.db,registry,(record,),capability_registry=capabilities,
            capability_profile='commander_review',promote_exact_runtime_handlers=True)
        current=next(p for p in registry.programs_for_oracle(record.oracle_id)
            if p.trust_level=='trusted' and p.provenance.get('source_span',{}).get('line')==1)
        row=card_semantic_status(record,registry,db=self.db,capability_registry=capabilities)
        self.assertIn('static_ability',row['unresolved'])
        self.assertNotEqual('fully_playable',row['status'])
        start=text.index('As this enchantment')
        registry.put(replace(current,provenance={**current.provenance,
            'source_span':{'start':start,'end':text.index('\n',start),'line':2}}))
        row=card_semantic_status(record,registry,db=self.db,capability_registry=capabilities)
        self.assertIn('static_ability',row['unresolved'])
        self.assertNotEqual('fully_playable',row['status'])

    # CR 605, 611 and 614. A quoted trigger belongs to its source activation.
    _land_abilities = {
        "dd01ef1f-f6be-498f-82e0-dc04833e685f": ("static:front:n1", "ability:ab2", "ability:ab3"),
        "e103f422-85c0-43f8-8a2f-8b7863e503fa": ("static:front:n1", "ability:ab2"),
        "169a26d2-7bc9-4403-9c92-98d4bd5ca4f3": ("static:front:n1", "static:front:n2", "ability:ab3"),
        "8d38194e-b607-4ff4-9c19-0e8636d463bf": (
            "static:front:n1", "ability:ab2", "ability:ab3", "trigger:front:n3:granted",
        ),
    }

    def test_exact_land_lines_require_current_bound_entry_and_grant_pairs(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime

        exercised = set()
        caps = load_default_capability_registry()
        for oracle_id, expected in self._land_abilities.items():
            with self.subTest(oracle_id=oracle_id):
                record = self.db.by_oracle_id(oracle_id)
                registry = SemanticRegistry()
                self.assertNotEqual("fully_playable", card_semantic_status(record, registry, db=self.db)["status"])
                register_current_fixture_programs(self.db, registry, (record,), capability_registry=caps)
                programs = registry.programs_for_oracle(oracle_id)
                self.assertCountEqual(expected, [program.ability_id for program in programs])
                self.assertNotEqual("fully_playable", card_semantic_status(record, registry)["status"])
                row = card_semantic_status(record, registry, db=self.db, capability_registry=caps)
                self.assertEqual(("fully_playable", "trusted", []),
                                 (row["status"], row["trust_level"], row["unresolved"]))
                self.assertTrue(row["source_hash_match"])
                for program in programs:
                    self.assertTrue(bind_semantic_program_runtime(
                        program, capability_registry=caps, profile="commander_review",
                    )["strict"])
                    self.assertEqual(row["oracle_hash"], program.provenance["source_oracle_hash"])
                    self.assertEqual(row["rulings_hash"], program.provenance["source_rulings_hash"])
                    exercised.add((oracle_id, program.ability_id))
        self.assertEqual({(oid, key) for oid, keys in self._land_abilities.items() for key in keys}, exercised)
        self.assertEqual(12, len(exercised))

    def test_typed_land_source_coverage_rejects_missing_children_and_unrelated_siblings(self):
        from capability_registry_support import registry_downgrading

        caps = load_default_capability_registry()
        exercised = set()
        for oracle_id, expected in self._land_abilities.items():
            record = self.db.by_oracle_id(oracle_id)
            registry = SemanticRegistry()
            register_current_fixture_programs(self.db, registry, (record,), capability_registry=caps)
            programs = registry.programs_for_oracle(oracle_id)
            self.assertCountEqual(expected, [program.ability_id for program in programs])
            hint = "triggered_ability" if any(key.endswith(":granted") for key in expected) else "replacement_effect"

            def blocked(capabilities=caps):
                row = card_semantic_status(record, registry, db=self.db, capability_registry=capabilities)
                self.assertNotEqual("fully_playable", row["status"], row)
                self.assertIn(hint, row["unresolved"], row)

            for current in programs:
                with self.subTest(oracle_id=oracle_id, ability=current.ability_id):
                    registry.remove(current.key)
                    blocked()
                    provenance = current.provenance
                    span = provenance["source_span"]
                    changes = [
                        {"trust_level": "provisional"},
                        {"provenance": {**provenance, "face_id": "back"}},
                        {"provenance": {**provenance, "template_id": "unregistered-variant"}},
                        {"provenance": {**provenance, "source_rulings_hash": "0" * 64}},
                        {"provenance": {**provenance, "source_span": {**span, "end": span["end"] - 1}}},
                        {"capability_closure": {**current.capability_closure, "fingerprint": "0" * 64}},
                    ]
                    for field in ("handlers", "effects"):
                        operations = getattr(current, field)
                        changes.extend({field: operations[:i] + operations[i + 1:]} for i in range(len(operations)))
                    for change in changes:
                        registry.put(replace(current, **change))
                        blocked()
                    registry.put(current)
                    exercised.add((oracle_id, current.ability_id))
            for dependency in sorted({key for program in programs for key in program.capability_dependencies}):
                with self.subTest(oracle_id=oracle_id, dependency=dependency):
                    blocked(registry_downgrading(dependency, verified_fingerprint=caps.evidence_fingerprint))
            for suffix in ("\nWhenever a land dreams, draw a card.", " Then choose an unknown value."):
                with self.subTest(oracle_id=oracle_id, suffix=suffix):
                    altered = replace(record, oracle_text=record.oracle_text + suffix)
                    separate = SemanticRegistry()
                    register_current_fixture_programs(self.db, separate, (altered,), capability_registry=caps)
                    row = card_semantic_status(altered, separate, db=self.db, capability_registry=caps)
                    self.assertNotEqual("fully_playable", row["status"])
                    self.assertIn("triggered_ability" if suffix.startswith("\n") else hint, row["unresolved"])
        self.assertEqual({(oid, key) for oid, keys in self._land_abilities.items() for key in keys}, exercised)
        self.assertEqual(12, len(exercised))

    def test_preflight_v2_records_exact_sources_and_material_fields(self):
        with patch.object(
            CapabilityRegistry, "from_path", wraps=CapabilityRegistry.from_path,
        ) as loader:
            report = semantic_preflight(self.db, self.zimone)
        self.assertEqual(1, loader.call_count)
        self.assertIsNone(_VALIDATION_REGISTRY.get())
        self.assertEqual(3, report["schema_version"])
        self.assertEqual("commander_review", report["capability_profile"])
        self.assertEqual(
            64, len(report["capability_evidence_fingerprint"])
        )
        self.assertIn("match_trust_closure", report)
        self.assertFalse(report["trusted_only_ready"])
        self.assertTrue(report["compatibility_ready"])
        self.assertEqual(
            report["deck_fingerprint"],
            report["deck_list_fingerprint"],
        )
        self.assertIsNotNone(report["deck_source_fingerprint"])
        by_name = {row["name"]: row for row in report["cards"]}
        offer = by_name["An Offer You Can't Refuse"]
        self.assertEqual("front", offer["active_face"])
        self.assertIn("stack", offer["zones"])
        self.assertEqual("trusted_card", offer["support_kind"])
        self.assertTrue(offer["source_hash_match"])
        self.assertEqual(64, len(offer["oracle_hash"]))
        self.assertEqual(64, len(offer["rulings_hash"]))
        self.assertTrue(offer["scenario_tests"])
        self.assertIn(
            "spell_effect", offer["material_effect_categories"]
        )

    def test_preflight_reuses_only_request_local_matching_oracle_ir(self):
        card = "An Offer You Can't Refuse"
        deck = DeckDefinition(
            "First list", [DeckEntry(card), DeckEntry("Island", 2, tags=["Mana"]),
                           DeckEntry("Island", 3, tags=["Distinguished printing"])],
            [], source="first input",
        )
        register = preflight_owner._register_deck_programs

        def register_without_capture(db, deck, registry, capabilities, profile, captured):
            return register(db, deck, registry, capabilities, profile, {})

        with patch.object(preflight_owner, "_register_deck_programs", register_without_capture):
            ordinary = semantic_preflight(self.db, deck, collect_source_diagnostics=True)
        with (
            patch.object(oracle_ir_owner, "compile_oracle_card", wraps=oracle_ir_owner.compile_oracle_card) as compiler,
            patch.object(preflight_owner, "_status_oracle_ir", wraps=preflight_owner._status_oracle_ir) as fallback,
        ):
            first = semantic_preflight(self.db, deck, collect_source_diagnostics=True)
            self.assertEqual([1, 2, 3], [row["quantity"] for row in first["cards"]])
            self.assertCountEqual([card, "Island"], [call.args[0].name for call in compiler.call_args_list])
            compiler.reset_mock()
            second = semantic_preflight(self.db, replace(deck, name="Second list", source="second input"))
            self.assertCountEqual([card, "Island"], [call.args[0].name for call in compiler.call_args_list])
            fallback.assert_not_called()
        self.assertEqual(ordinary, first)
        self.assertEqual("Second list", second["deck"])
        self.assertEqual("second input", second["source"])
        self.assertNotEqual(first["deck_source_fingerprint"], second["deck_source_fingerprint"])

        record = self.db.lookup(card)
        capabilities = load_default_capability_registry()
        ir = oracle_ir_owner.compile_oracle_card(
            record, capability_registry=capabilities, capability_profile="commander_review",
        )
        registry = SemanticRegistry()
        with patch.object(preflight_owner, "_status_oracle_ir", wraps=preflight_owner._status_oracle_ir) as fallback:
            card_semantic_status(
                record, registry, db=self.db, capability_registry=capabilities,
                _compiled_oracle_ir=(replace(record, type_line="Creature"), ir),
            )
        fallback.assert_called_once_with(record, capabilities, "commander_review")

    def test_trusted_program_is_invalidated_by_source_hash_drift(self):
        registry = SemanticRegistry()
        record = self.db.lookup("An Offer You Can't Refuse")
        register_generated_programs(
            self.db, registry, (record,),
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review", promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True, promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        program = registry.get(f"{record.oracle_id}:spell:front")
        self.assertIsNotNone(program)
        program.provenance["source_oracle_hash"] = "0" * 64

        row = card_semantic_status(
            record,
            registry,
            db=self.db,
        )

        self.assertFalse(row["source_hash_match"])
        self.assertEqual("unresolved", row["status"])
        self.assertIn("semantic_source_hash_drift", row["unresolved"])

    def test_rulings_hash_is_independent_of_database_import_order(self):
        record = self.db.lookup("An Offer You Can't Refuse")
        rulings = self.db.rulings(record)

        class OrderedRulings:
            def __init__(self, values):
                self.values = values

            def rulings(self, _record):
                return list(self.values)

        forward = _card_source_hashes(OrderedRulings(rulings), record)
        reverse = _card_source_hashes(
            OrderedRulings(reversed(rulings)),
            record,
        )
        self.assertEqual(forward, reverse)

    def test_reminder_text_does_not_invent_source_mana_ability(self):
        row = card_semantic_status(
            self.db.lookup("An Offer You Can't Refuse"),
            SemanticRegistry(),
            db=self.db,
        )

        self.assertNotIn(
            "mana_ability", row["material_effect_categories"]
        )
        self.assertNotIn("mana_ability", row["unresolved"])

    def test_mixed_keyword_and_static_card_is_not_silently_complete(self):
        row = card_semantic_status(
            self.db.lookup("Roaming Throne"),
            SemanticRegistry(include_builtin_packs=False),
            db=self.db,
        )

        self.assertIn(
            "combat_or_protection_keyword",
            row["material_effect_categories"],
        )
        self.assertIn("static_ability", row["material_effect_categories"])
        self.assertIn("keyword:ward", row["unresolved"])
        self.assertEqual("unresolved", row["status"])

    def test_transforming_planeswalkers_use_bound_face_local_loyalty_lines(self):
        from quorune.card_programs.model import _ability_face_id

        capabilities = load_default_capability_registry()
        for name in (
            "Ral, Monsoon Mage // Ral, Leyline Prodigy",
            "Jace, Vryn's Prodigy // Jace, Telepath Unbound",
        ):
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                registry = SemanticRegistry()
                register_current_fixture_programs(
                    self.db, registry, (record,), capability_registry=capabilities,
                )
                report = card_semantic_status(record, registry, db=self.db, capability_registry=capabilities)
                self.assertEqual("fully_playable", report["status"], report["unresolved"])
                loyalty_programs = [
                    program for program in registry.programs_for_oracle(record.oracle_id)
                    if program.ability_id.startswith("ability:") and _ability_face_id(program) == record.faces[-1]["name"]
                ]
                self.assertTrue(loyalty_programs)
                for program in loyalty_programs:
                    registry.remove(program.key)
                report = card_semantic_status(record, registry, db=self.db, capability_registry=capabilities)
                self.assertNotEqual("fully_playable", report["status"])
                self.assertTrue(any(reason.startswith("activated_ability:") for reason in report["unresolved"]))

    def test_each_nonmana_activated_ability_needs_exact_coverage(self):
        row = card_semantic_status(
            self.db.lookup("Deathrite Shaman"),
            SemanticRegistry(include_builtin_packs=False),
            db=self.db,
        )

        self.assertEqual(
            {
                "activated_ability:ab1",
                "activated_ability:ab2",
                "activated_ability:ab3",
            },
            {
                value
                for value in row["unresolved"]
                if value.startswith("activated_ability:")
            },
        )

    def test_unrestricted_generic_mana_ability_remains_trusted_builtin(self):
        row = card_semantic_status(
            self.db.lookup("Sol Ring"),
            SemanticRegistry(),
            db=self.db,
        )

        self.assertEqual("fully_playable", row["status"])
        self.assertNotIn("mana_ability", row["unresolved"])

    def test_exact_equip_keyword_is_recognized_as_supported(self):
        registry = SemanticRegistry()
        record = self.db.lookup("Lightning Greaves")
        register_current_fixture_programs(self.db, registry, (record,))
        row = card_semantic_status(
            record,
            registry,
            db=self.db,
        )

        self.assertIn("keyword_ability", row["material_effect_categories"])
        self.assertNotIn("keyword:equip", row["unresolved"])
        self.assertEqual("fully_playable", row["status"])

    def test_damage_result_keywords_are_recognized_by_preflight(self):
        for name, keyword in (
            ("Phyrexian Crusader", "infect"),
            ("Boggart Ram-Gang", "wither"),
            ("Healer's Hawk", "lifelink"),
            ("Crawling Chorus", "toxic"),
        ):
            with self.subTest(name=name):
                row = card_semantic_status(
                    self.db.lookup(name),
                    SemanticRegistry(),
                    db=self.db,
                )
                self.assertNotIn(f"keyword:{keyword}", row["unresolved"])


class TrustedOnlyPolicyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls._prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        teardown_prepared_rules_cls(cls)

    def make_session(self, seed: int) -> CommanderSession:
        decks = {"A": self.mishra, "B": self.zimone}
        config = GameConfig(
            seed=seed,
            profile="commander_duel",
            semantic_policy="trusted_only",
            auto_pass_empty_priority=False,
        )
        if 2 not in self._prepared_rules_by_players:
            self._prepared_rules_by_players[2] = CommanderSession.prepare_rules(
                self.db,
                decks,
                review_profile=config.review_profile,
            )
        session = CommanderSession.create(
            self.db,
            decks,
            first_player="A",
            seed=seed,
            config=config,
            prepared_rules=self._prepared_rules_by_players[2],
        )
        keep_all(session)
        session.engine.permissions.invalidate_current()
        session.engine.state.pending_decision = None
        return session

    @staticmethod
    def card(engine, name: str, owner: str):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == owner and card.printed_name == name
        )

    def test_provisional_cast_is_not_advertised(self):
        session = self.make_session(801)
        engine = session.engine
        intent = self.card(engine, "Diabolic Intent", "B")
        engine.semantics.get(
            f"{intent.oracle_id}:spell:front"
        ).trust_level = "provisional"
        fodder = self.card(engine, "Birds of Paradise", "B")
        engine.move_card(intent.object_id, "hand")
        engine.move_card(
            fodder.object_id,
            "battlefield",
            controller="B",
        )
        engine.state.players["B"].mana_pool.update({"C": 1, "B": 1})
        set_phase_step(engine, 'B')
        engine.state.priority_player = "B"

        hints = engine._priority_action_hints("B")

        self.assertFalse(
            any(
                action.get("card") == intent.ref
                for action in hints["actions"]
            )
        )
        diagnostic = hints["diagnostic"]["unresolved_cost_semantics"]
        self.assertTrue(
            any(
                row.get("card") == intent.ref
                and row.get("reason")
                == "semantic_policy_requires_trusted"
                for row in diagnostic
            )
        )

    def test_untrusted_resolution_pauses_without_arbiter(self):
        session = self.make_session(802)
        engine = session.engine
        intent = self.card(engine, "Diabolic Intent", "B")
        program_key = f"{intent.oracle_id}:spell:front"
        engine.semantics.get(program_key).trust_level = "provisional"
        engine._remove_from_zone(intent)
        intent.zone = "stack"
        item = StackItem(
            stack_id="trusted-only-test",
            ref="S-untrusted",
            kind="spell",
            controller="B",
            label=intent.printed_name,
            card_object_id=intent.object_id,
            semantic_key=program_key,
            default_destination="graveyard",
            visibility=list(engine.seats),
        )
        engine.state.stack.append(item)
        engine.state.priority_player = None

        engine._prepare_stack_resolution()

        self.assertIsNone(engine.state.pending_decision)
        pause = pause_reason_for_state(engine.state)
        self.assertEqual("semantic_unsupported", pause["kind"])
        self.assertEqual("provisional", pause["trust_level"])
        self.assertTrue(
            any(
                event.code == "fidelity.semantic_unsupported"
                for event in engine.state.events
            )
        )

    def test_trusted_generic_mana_permanent_resolves(self):
        session = self.make_session(803)
        engine = session.engine
        ring = self.card(engine, "Sol Ring", "A")
        engine._remove_from_zone(ring)
        ring.zone = "stack"
        item = StackItem(
            stack_id="trusted-generic-test",
            ref="S-generic",
            kind="spell",
            controller="A",
            label=ring.printed_name,
            card_object_id=ring.object_id,
            semantic_key=f"{ring.oracle_id}:spell:front",
            default_destination="battlefield",
            visibility=list(engine.seats),
        )
        engine.state.stack.append(item)
        engine.state.priority_player = None

        engine._prepare_stack_resolution()

        self.assertEqual("battlefield", ring.zone)
        self.assertIsNone(pause_reason_for_state(engine.state))

    def test_untrusted_permanent_program_does_not_auto_resolve_from_prose(self):
        session = self.make_session(805)
        engine = session.engine
        engine.state.config.semantic_policy = "arbitrate_or_pause"
        ring = self.card(engine, "Sol Ring", "A")
        semantic_key = f"{ring.oracle_id}:spell:front"
        engine.semantics.put(
            SemanticProgram(
                key=semantic_key,
                label=ring.printed_name,
                destination="battlefield",
                requires_arbiter=True,
                oracle_id=ring.oracle_id,
                ability_id="test:preflight-semantic-key",
            )
        )
        engine._remove_from_zone(ring)
        ring.zone = "stack"
        item = StackItem(
            stack_id="untrusted-permanent-test",
            ref="S-untrusted-permanent",
            kind="spell",
            controller="A",
            label=ring.printed_name,
            card_object_id=ring.object_id,
            semantic_key=semantic_key,
            default_destination="battlefield",
            visibility=list(engine.seats),
        )
        engine.state.stack.append(item)
        engine.state.priority_player = None

        engine._prepare_stack_resolution()

        self.assertEqual("stack", ring.zone)
        self.assertEqual("arbiter.resolve", engine.state.pending_decision.kind)

    def test_pilot_cannot_supply_semantic_key(self):
        session = self.make_session(804)
        engine = session.engine
        ring = self.card(engine, "Sol Ring", "A")
        engine.move_card(ring.object_id, "hand")
        set_phase_step(engine, 'A')
        engine.state.priority_player = "A"
        with self.assertRaises(GameRuleError):
            engine._cast(
                "A",
                {
                    "card": ring.ref,
                    "semantic_key": "attacker:chosen",
                },
            )

    def test_duplicated_pod_can_only_be_deck_operation_evidence(self):
        session = CommanderSession.create(
            self.db,
            {
                "A": self.mishra,
                "B": self.zimone,
                "C": self.mishra,
                "D": self.zimone,
            },
            first_player="A",
            seed=805,
            config=GameConfig(
                seed=805,
                profile="commander_multiplayer",
                semantic_policy="trusted_only",
            ),
        )
        session.engine.permissions.invalidate_current()
        session.state.pending_decision = None
        session.state.game_over = True
        session.state.winner = "A"
        session.state.started = True
        session.state.action_opportunities = []
        decisions = []
        for index, seat in enumerate("ABCD", start=1):
            decision_id = f"D{index}"
            session.state.action_opportunities.append(
                {
                    "decision_id": decision_id,
                    "turn_sequence": 1,
                    "seat": seat,
                    "active_player": "A",
                    "phase": "precombat_main",
                    "step": "main",
                    "meaningful_actions_exist": True,
                    "meaningful_action_ids": ["pass"],
                    "outcome": "pilot_task_issued",
                    "incorrectly_suppressed": False,
                }
            )
            decisions.append(
                {
                    "decision_id": decision_id,
                    "accepted": True,
                    "role": "pilot",
                    "principal": f"pilot:{seat}",
                    "seat": seat,
                    "action": "pass",
                    "action_id": "pass",
                    "reason": "No stronger action is available.",
                    "legal_alternatives": [{"id": "pass"}],
                }
            )
        manifest = {
            "replay": {"verification": "pass"},
            "profile_fingerprint_match": True,
            "players": [
                {"deck_list_fingerprint": "mishra"},
                {"deck_list_fingerprint": "zimone"},
                {"deck_list_fingerprint": "mishra"},
                {"deck_list_fingerprint": "zimone"},
            ],
            "codex_arena": {
                "pilot_thread_count": 4,
                "persistent_thread_reuse": True,
                "primary_made_strategic_decision": False,
                "seat_projection_verified": True,
                "provider_identity_verified": True,
                "model_identity_verified": True,
                "codex_subagent_run": True,
                "stop_reason": {"kind": "winner"},
            },
        }

        review = derive_review(
            session.engine,
            decisions=decisions,
            manifest=manifest,
        )

        self.assertTrue(
            review["fidelity"]["deck_operation_evidence"]
        )
        self.assertEqual(
            "deck_operation_evidence",
            review["fidelity"]["classification"],
        )
        self.assertFalse(review["fidelity"]["matchup_evidence"])


class NormalizedZoneEventTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls._prepared_rules_by_players = {}

    @classmethod
    def tearDownClass(cls):
        teardown_prepared_rules_cls(cls)

    def make_session(self, seed: int) -> CommanderSession:
        decks = {"A": self.zimone, "B": self.mishra}
        config = GameConfig(
            seed=seed,
            profile="commander_duel",
            semantic_policy="arbitrate_or_pause",
        )
        if 2 not in self._prepared_rules_by_players:
            self._prepared_rules_by_players[2] = CommanderSession.prepare_rules(
                self.db,
                decks,
                review_profile=config.review_profile,
            )
        session = CommanderSession.create(
            self.db,
            decks,
            first_player="A",
            seed=seed,
            config=config,
            prepared_rules=self._prepared_rules_by_players[2],
        )
        session.engine.permissions.invalidate_current()
        session.state.pending_decision = None
        return session

    @staticmethod
    def card(engine, name: str, owner: str):
        return next(
            card
            for card in engine.state.cards.values()
            if card.owner == owner and card.printed_name == name
        )

    def test_graveyard_source_observes_land_enter(self):
        session = self.make_session(806)
        engine = session.engine
        bloodghast = self.card(engine, "Elves of Deep Shadow", "A")
        land = self.card(engine, "Island", "A")
        engine.move_card(bloodghast.object_id, "graveyard")
        engine.semantics.put(
            SemanticProgram(
                key=f"{bloodghast.oracle_id}:test:landfall",
                label="Bloodghast test landfall",
                oracle_id=bloodghast.oracle_id,
                ability_id="test:landfall",
                active_zone="graveyard",
                event="land.enter",
                effects=[],
            )
        )

        engine.move_card(
            land.object_id,
            "battlefield",
            controller="A",
            semantic_events=True,
            reason="zone-event test",
        )
        self.assertFalse(engine._stabilize())

        self.assertTrue(
            any(
                item.label == "Bloodghast test landfall"
                for item in engine.state.stack
            )
        )

    def test_self_dies_trigger_uses_last_known_battlefield_zone(self):
        session = self.make_session(807)
        engine = session.engine
        hulk = self.card(engine, "Elves of Deep Shadow", "A")
        engine.move_card(
            hulk.object_id,
            "battlefield",
            controller="A",
        )
        engine.semantics.put(
            SemanticProgram(
                key=f"{hulk.oracle_id}:test:dies",
                label="Self dies test",
                oracle_id=hulk.oracle_id,
                ability_id="test:dies",
                active_zone="battlefield",
                event="creature.dies.self",
                effects=[],
            )
        )

        engine.apply_effect(
            {"op": "sacrifice", "card": hulk.ref},
            actor="A",
        )
        self.assertFalse(engine._stabilize())

        self.assertEqual("graveyard", hulk.zone)
        self.assertTrue(
            any(
                item.label == "Self dies test"
                for item in engine.state.stack
            )
        )

    def test_declarative_event_condition_matches_normalized_context(self):
        session = self.make_session(8071)
        engine = session.engine
        source = self.card(engine, "Elves of Deep Shadow", "A")
        engine.move_card(
            source.object_id,
            "battlefield",
            controller="A",
        )
        engine.semantics.put(
            SemanticProgram(
                key=f"{source.oracle_id}:test:upkeep",
                label="Conditional upkeep test",
                oracle_id=source.oracle_id,
                ability_id="test:upkeep",
                active_zone="battlefield",
                event="step.begin",
                event_condition={
                    "all": [
                        {
                            "field": "step",
                            "op": "eq",
                            "value": "upkeep",
                        },
                        {
                            "field": "player",
                            "op": "eq",
                            "value": "$source.controller",
                        },
                    ]
                },
                effects=[],
            )
        )

        engine._dispatch_semantic_event(
            "step.begin",
            {"phase": "combat", "step": "beginning_combat", "player": "A"},
        )
        engine._dispatch_semantic_event(
            "step.begin",
            {"phase": "beginning", "step": "upkeep", "player": "B"},
        )
        self.assertFalse(engine._stabilize())
        self.assertFalse(engine.state.stack)

        engine._dispatch_semantic_event(
            "step.begin",
            {"phase": "beginning", "step": "upkeep", "player": "A"},
        )
        self.assertFalse(engine._stabilize())
        self.assertEqual(
            ["Conditional upkeep test"],
            [item.label for item in engine.state.stack],
        )

    def test_simultaneous_semantic_triggers_use_apnap_and_owner_order(self):
        session = self.make_session(8072)
        engine = session.engine
        source_a = self.card(engine, "Elves of Deep Shadow", "A")
        source_b = self.card(engine, "Sensei's Divining Top", "B")
        for source in (source_a, source_b):
            engine.move_card(
                source.object_id,
                "battlefield",
                controller=source.owner,
            )
        for suffix, label in (("one", "A trigger one"), ("two", "A trigger two")):
            engine.semantics.put(
                SemanticProgram(
                    key=f"{source_a.oracle_id}:test:{suffix}",
                    label=label,
                    oracle_id=source_a.oracle_id,
                    ability_id=f"test:{suffix}",
                    active_zone="battlefield",
                    event="test.simultaneous",
                    effects=[],
                )
            )
        engine.semantics.put(
            SemanticProgram(
                key=f"{source_b.oracle_id}:test:three",
                label="B trigger",
                oracle_id=source_b.oracle_id,
                ability_id="test:three",
                active_zone="battlefield",
                event="test.simultaneous",
                effects=[],
            )
        )
        engine.state.active_player = "A"
        engine.state.config.auto_pass_empty_priority = False

        engine._dispatch_semantic_event(
            "test.simultaneous",
            {},
            sources=[source_a, source_b],
        )
        self.assertTrue(engine._stabilize())
        packet = session.packet("pilot:A", full=True)
        self.assertEqual("trigger.order", packet["decision"]["kind"])
        by_label = {
            item["label"]: item["id"]
            for item in packet["decision"]["ctx"]["triggers"]
        }
        result = scenario.accepted_action(self, session.act,
            "pilot:A",
            {
                "action_id": "order",
                "triggers": [
                    by_label["A trigger two"],
                    by_label["A trigger one"],
                ],
                "plan": "DEVELOP_ENGINE",
                "reason": (
                    "Choose A's bottom-to-top order before the nonactive "
                    "player's trigger is placed."
                ),
            },
        )
        self.assertEqual(
            ["A trigger two", "A trigger one", "B trigger"],
            [item.label for item in engine.state.stack],
        )

    def test_hybrid_cast_cost_exposes_only_payable_variants(self):
        session = self.make_session(808)
        engine = session.engine
        shaman = self.card(engine, "Deathrite Shaman", "A")
        engine.move_card(shaman.object_id, "hand")
        set_phase_step(engine, 'A')
        engine.state.priority_player = "A"
        engine.state.players["A"].mana_pool["G"] = 1

        action = next(
            action
            for action in engine._priority_action_hints("A")["actions"]
            if action.get("card") == shaman.ref
        )

        self.assertEqual(1, len(action["cost_options"]))
        self.assertEqual(
            1,
            action["cost_options"][0]["requirements"]["G"],
        )
        engine._cast("A", {"card": shaman.ref})
        self.assertEqual("stack", shaman.zone)
        self.assertEqual(0, engine.state.players["A"].mana_pool["G"])

    def test_sacrifice_additional_cost_is_required_and_paid(self):
        session = self.make_session(809)
        engine = session.engine
        intent = self.card(engine, "Diabolic Intent", "A")
        engine.move_card(intent.object_id, "hand")
        program = engine.semantics.get(
            f"{intent.oracle_id}:spell:front"
        )
        self.assertIsNotNone(program)
        program.cost_schema = {
            "additional_costs": [
                {
                    "kind": "sacrifice",
                    "count": 1,
                    "types_any": ["creature"],
                }
            ]
        }
        set_phase_step(engine, 'A')
        engine.state.priority_player = "A"
        engine.state.players["A"].mana_pool.update({"B": 1, "C": 1})

        self.assertFalse(
            any(
                action.get("card") == intent.ref
                for action in engine._priority_action_hints("A")["actions"]
            )
        )

        fodder_ref = engine.create_token(
            "A",
            name="Fodder",
            characteristics={
                "type_line": "Token Creature",
                "power": "1",
                "toughness": "1",
            },
        )[0]
        action = next(
            action
            for action in engine._priority_action_hints("A")["actions"]
            if action.get("card") == intent.ref
        )
        self.assertIn(
            fodder_ref,
            action["cost_options"][0]["choice_schema"][
                "sacrifice_cards"
            ]["legal_refs"],
        )

        engine._cast(
            "A",
            {
                "card": intent.ref,
                "sacrifice_cards": [fodder_ref],
            },
        )

        fodder = next(
            card for card in engine.state.cards.values()
            if card.ref == fodder_ref
        )
        self.assertEqual("outside", fodder.zone)
        self.assertEqual("stack", intent.zone)
        cast_event = next(
            event
            for event in reversed(engine.state.events)
            if event.code == "stack.cast"
        )
        self.assertIn(
            fodder_ref,
            cast_event.details.get(
                "additional_cost_objects", []
            ),
        )

    def test_convoke_pays_colored_x_cost_without_using_mana_sources(self):
        session = self.make_session(810)
        engine = session.engine
        chord = self.card(engine, "Chord of Calling", "A")
        engine.move_card(chord.object_id, "hand")
        creatures = [
            engine.create_token(
                "A",
                name=f"Green Fodder {index}",
                characteristics={
                    "type_line": "Token Creature",
                    "colors": ["G"],
                    "power": "1",
                    "toughness": "1",
                },
            )[0]
            for index in range(3)
        ]
        set_phase_step(engine, 'A')
        engine.state.priority_player = "A"

        action = next(
            action
            for action in engine._priority_action_hints("A")["actions"]
            if action.get("card") == chord.ref
        )
        option = action["cost_options"][0]
        self.assertEqual(0, sum(option["requirements"].values()))
        self.assertEqual(
            set(creatures),
            set(
                option["choice_schema"]["convoke_cards"][
                    "legal_refs"
                ]
            ),
        )

        engine._cast(
            "A",
            {
                "card": chord.ref,
                "x": 0,
                "convoke_cards": creatures,
            },
        )

        self.assertEqual("stack", chord.zone)
        self.assertTrue(
            all(
                next(
                    card
                    for card in engine.state.cards.values()
                    if card.ref == ref
                ).tapped
                for ref in creatures
            )
        )

    def test_improvise_only_reduces_generic_mana(self):
        session = self.make_session(811)
        engine = session.engine
        whir = self.card(engine, "Whir of Invention", "B")
        engine.move_card(whir.object_id, "hand")
        artifacts = [
            engine.create_token(
                "B",
                name=f"Improvise Artifact {index}",
                characteristics={"type_line": "Token Artifact"},
            )[0]
            for index in range(2)
        ]
        set_phase_step(engine, 'B')
        engine.state.priority_player = "B"
        engine.state.players["B"].mana_pool["U"] = 3

        engine._cast(
            "B",
            {
                "card": whir.ref,
                "x": 2,
                "improvise_cards": artifacts,
            },
        )

        self.assertEqual("stack", whir.zone)
        self.assertEqual(0, engine.state.players["B"].mana_pool["U"])
        self.assertTrue(
            all(
                next(
                    card
                    for card in engine.state.cards.values()
                    if card.ref == ref
                ).tapped
                for ref in artifacts
            )
        )

    def test_affinity_reduction_is_derived_from_public_artifacts(self):
        session = self.make_session(812)
        engine = session.engine
        record = self.db.lookup("Myr Enforcer")
        register_generated_programs(
            self.db,
            engine.semantics,
            (record,),
            trust_level="provisional",
            capability_registry=load_default_capability_registry(),
            capability_profile=engine.state.config.review_profile,
            promote_exact_runtime_handlers=True,
            promote_exact_capability_declarations=True,
        )
        enforcer = CardInstance(
            object_id="fixture:preflight-myr-enforcer",
            ref="B-preflight-affinity",
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner="B",
            controller="B",
            zone="hand",
            zone_timestamp=engine.state.event_sequence + 1,
            known_to=["B"],
        )
        engine.state.cards[enforcer.object_id] = enforcer
        engine.state.players["B"].zones["hand"].append(enforcer.object_id)
        for index in range(7):
            engine.create_token(
                "B",
                name=f"Affinity Artifact {index}",
                characteristics={"type_line": "Token Artifact"},
            )
        set_phase_step(engine, 'B')
        engine.state.priority_player = "B"

        action = next(
            action
            for action in engine._priority_action_hints("B")["actions"]
            if action.get("card") == enforcer.ref
        )
        self.assertEqual(
            0,
            action["cost_options"][0]["requirements"]["GENERIC"],
        )
        engine._cast("B", {"card": enforcer.ref})
        self.assertEqual("stack", enforcer.zone)


class FaceActivationPreflightTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = bound_native_database_setup(
        filename="balamb-transform-preflight.sqlite3",
        sources=(
            "bound-effect-program-cards.json",
            "balamb-garden-transform-preflight-cards.json",
        ),
        deck_name="Face activation",
    )

    def test_front_transform_and_back_crew_keep_distinct_current_programs(self):
        card = self.db.lookup("Balamb Garden, SeeD Academy", fuzzy=False)
        registry = SemanticRegistry()
        register_current_fixture_programs(self.db, registry, (card,), capability_registry=self.registry)
        legacy = f"{card.oracle_id}:ability:ab3"
        self.assertEqual("Balamb Garden, Airborne", registry.get(legacy).provenance["face_id"])
        front = registry.get(f"{legacy}:face:Balamb Garden, SeeD Academy")
        self.assertEqual("ability:ab3:face:Balamb Garden, SeeD Academy", front.ability_id)
        self.assertEqual("trusted", front.trust_level)
        self.assertIn("permanent.transform.face_change", front.capability_dependencies)
        report = card_semantic_status(card, registry, db=self.db, capability_registry=self.registry)
        self.assertEqual("fully_playable", report["status"], report["unresolved"])
        missing = card_semantic_status(card, SemanticRegistry(), db=self.db, capability_registry=self.registry)
        self.assertIn("keyword:transform", missing["unresolved"])

    def test_native_balamb_pays_for_the_original_front_and_replays_the_transform(self):
        game = self.session(157001)
        game.state.config.semantic_policy = "trusted_only"
        balamb = self.add(game.engine, "Balamb Garden, SeeD Academy // Balamb Garden, Airborne", ref="test-balamb")
        balamb.active_face = "Balamb Garden, SeeD Academy"
        town = self.add(game.engine, "Treno, Dark City", ref="test-other-town")
        town.tapped = True
        scenario.prepare_checkpoint(self, game, balamb, mana={"C": 4, "G": 1, "U": 1})
        self.priority(game, "A")
        action = f"activate:{balamb.ref}:ab3"
        outcome = scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action, "pay": "auto"})
        stack_item = game.state.stack[-1]
        self.assertEqual(
            f"{balamb.oracle_id}:ability:ab3:face:Balamb Garden, SeeD Academy",
            stack_item.semantic_key,
        )
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        current = game.state.cards[balamb.object_id]
        self.assertEqual(("Balamb Garden, Airborne", 1), (current.active_face, current.transform_count))
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
