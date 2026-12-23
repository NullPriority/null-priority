"""Fixture contracts that keep independent test cases isolated."""
from __future__ import annotations

from contextlib import contextmanager, ExitStack
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import minimal_card_record


def record(**fields):
    return minimal_card_record(
        oracle_id="fixture-identity", name="Fixture record", mana_cost="{2}",
        mana_value=2, type_line="Artifact", oracle_text="", **fields,
    )


class MinimalCardRecordFixtureTests(unittest.TestCase):
    def test_default_mutable_metadata_belongs_to_each_record(self):
        first, second = record(), record()
        first.raw["local-test-state"] = True
        first.legalities["commander"] = "banned"
        self.assertEqual(second.raw, {})
        self.assertEqual(second.legalities, {"commander": "legal"})
        self.assertEqual(second.oracle_id, "fixture-identity")
        self.assertEqual(second.mana_cost, "{2}")
        self.assertEqual(second.mana_value, 2)
        self.assertEqual(second.oracle_text, "")

    def test_explicit_fields_keep_values_identity_and_empty_overrides(self):
        legalities, raw = {}, {"original": object()}
        faces = [object()]
        value = record(
            legalities=legalities, raw=raw, faces=faces, layout="transform",
            power="*", toughness="0", released_at="2001-01-01",
        )
        self.assertIs(value.legalities, legalities)
        self.assertIs(value.raw, raw)
        self.assertIs(value.faces, faces)
        self.assertEqual(value.layout, "transform")
        self.assertEqual(value.power, "*")
        self.assertEqual(value.toughness, "0")
        self.assertEqual(value.released_at, "2001-01-01")


@contextmanager
def observed_database_setup(owner, events, *, fail_build=False):
    def temporary_directory():
        name = f"fixture-{sum(event[0] == 'temporary' for event in events)}"
        events.append(("temporary", name))
        return SimpleNamespace(name=name, cleanup=lambda: events.append(("cleanup", name)))

    def build(sources, destination):
        events.append(("build", tuple(sources), destination))
        if fail_build:
            raise RuntimeError("fixture build failed")

    def database(path):
        events.append(("database", path))
        return SimpleNamespace(path=path, close=lambda: events.append(("close", path)))

    def registry():
        value = object()
        events.append(("registry", value))
        return value

    with ExitStack() as stack:
        stack.enter_context(patch.object(owner, "TemporaryDirectory", temporary_directory))
        stack.enter_context(patch.object(owner, "build_fixture_database", build))
        stack.enter_context(patch.object(owner, "CardDatabase", database))
        stack.enter_context(patch.object(owner, "load_default_capability_registry", registry))
        yield


class NativeDatabaseFixtureContractTests(unittest.TestCase):
    def test_local_descriptor_and_inherited_calls_keep_independent_resources(self):
        import inherited_composition_fixture as inherited
        import native_database_fixture as owner

        class Parent(inherited.InheritedNativeFixture):
            setUpClass = owner.native_database_setup(
                filename="shared.sqlite3", sources=("source.json",), deck_name="Shared fixture",
            )

        class Alternative(inherited.InheritedNativeFixture):
            @classmethod
            def setUpClass(cls):
                raise AssertionError("The parent's local setup must precede this sibling base")

        class Child(Parent, Alternative):
            pass

        class Sibling(inherited.InheritedNativeFixture):
            setUpClass = owner.native_database_setup(
                filename="shared.sqlite3", sources=("source.json",), deck_name="Shared fixture",
            )

        self.assertIsInstance(Parent.__dict__["setUpClass"], classmethod)
        self.assertIsNot(Parent.__dict__["setUpClass"], Sibling.__dict__["setUpClass"])
        events = []
        with observed_database_setup(owner, events):
            for fixture in (Parent, Child, Sibling):
                fixture.setUpClass()
                self.assertIn("db", fixture.__dict__)
                self.assertEqual(fixture.deck.name, "Shared fixture")
                self.assertEqual(fixture.deck.commanders, ["Isamaru, Hound of Konda"])
            self.assertEqual(len({id(fixture.db) for fixture in (Parent, Child, Sibling)}), 3)
            self.assertEqual(len({id(fixture.registry) for fixture in (Parent, Child, Sibling)}), 3)
            self.assertEqual(len({id(fixture.deck.entries) for fixture in (Parent, Child, Sibling)}), 3)
            for fixture in (Child, Parent, Sibling):
                fixture.tearDownClass()
                self.assertEqual(events[-2:], [
                    ("close", fixture.db.path), ("cleanup", fixture.temporary.name),
                ])

    def test_explicit_fixture_order_and_deck_inputs_are_preserved(self):
        import inherited_composition_fixture as inherited
        import native_database_fixture as owner

        class Fixture(inherited.InheritedNativeFixture):
            setUpClass = owner.native_database_setup(
                filename="custom.sqlite3", sources=("second.json", "first.json"),
                deck_name="Custom fixture", commander="Generic Bound Commander",
                land="Generic Bound Plains", land_count=17,
            )

        events = []
        with observed_database_setup(owner, events):
            Fixture.setUpClass()
            self.assertEqual([event[0] for event in events], ["temporary", "build", "database", "registry"])
            self.assertEqual(events[1][1], (
                owner.ROOT / "tests/fixtures/second.json", owner.ROOT / "tests/fixtures/first.json",
            ))
            self.assertEqual(events[1][2], Path(Fixture.temporary.name) / "custom.sqlite3")
            self.assertEqual([(entry.name, entry.quantity, entry.board) for entry in Fixture.deck.entries], [
                ("Generic Bound Commander", 1, "commander"), ("Generic Bound Plains", 17, "mainboard"),
            ])
            self.assertEqual(Fixture.deck.commanders, ["Generic Bound Commander"])
            Fixture.tearDownClass()

    def test_borrowed_unbound_method_keeps_the_defining_class_inputs(self):
        import inherited_composition_fixture as inherited
        import native_database_fixture as owner

        class Defining(inherited.InheritedNativeFixture):
            setUpClass = owner.native_database_setup(
                filename="defining.sqlite3", sources=("defining.json",), deck_name="Defining fixture",
            )

        class Recipient(inherited.InheritedNativeFixture):
            setUpClass = owner.native_database_setup(
                filename="recipient.sqlite3", sources=("recipient.json",), deck_name="Recipient fixture",
            )

        events = []
        with observed_database_setup(owner, events):
            Defining.setUpClass.__func__(Recipient)
            self.assertNotIn("temporary", Defining.__dict__)
            self.assertEqual(Recipient.db.path.name, "defining.sqlite3")
            self.assertEqual(Recipient.deck.name, "Defining fixture")
            self.assertEqual(events[1][1], (owner.ROOT / "tests/fixtures/defining.json",))
            Recipient.tearDownClass()

    def test_failed_build_keeps_the_original_partial_setup_boundary(self):
        import inherited_composition_fixture as inherited
        import native_database_fixture as owner

        class Broken(inherited.InheritedNativeFixture):
            setUpClass = owner.native_database_setup(
                filename="broken.sqlite3", sources=("broken.json",), deck_name="Broken",
            )

        events = []
        with observed_database_setup(owner, events, fail_build=True):
            with self.assertRaisesRegex(RuntimeError, "fixture build failed"):
                Broken.setUpClass()
            self.assertEqual([event[0] for event in events], ["temporary", "build"])
            self.assertIn("temporary", Broken.__dict__)
            for attribute in ("db", "registry", "deck"):
                self.assertNotIn(attribute, Broken.__dict__)
            Broken.temporary.cleanup()

    def test_requested_class_cleanups_cover_success_and_each_acquisition_failure(self):
        import native_database_fixture as owner

        expected = {
            None: ["temporary", "build", "database", "registry", "body", "close", "cleanup"],
            "build": ["temporary", "build", "cleanup"],
            "database": ["temporary", "build", "database_failure", "cleanup"],
            "registry": ["temporary", "build", "database", "registry_failure", "close", "cleanup"],
            "deck": ["temporary", "build", "database", "registry", "deck_failure", "close", "cleanup"],
        }
        for stage, order in expected.items():
            with self.subTest(stage=stage):
                events = []

                class Fixture(unittest.TestCase):
                    setUpClass = owner.native_database_setup(
                        filename="cleanup.sqlite3", sources=("source.json",), deck_name="Cleanup",
                        cleanup_temporary=True, cleanup_database=True,
                    )

                    def test_body(self):
                        events.append(("body",))

                def fail(*args, **kwargs):
                    events.append((stage + "_failure",))
                    raise RuntimeError(stage + " setup failed")

                with observed_database_setup(owner, events, fail_build=stage == "build"), ExitStack() as stack:
                    if stage in {"database", "registry", "deck"}:
                        target = {"database": "CardDatabase", "registry": "load_default_capability_registry",
                                  "deck": "DeckDefinition"}[stage]
                        stack.enter_context(patch.object(owner, target, fail))
                    result = unittest.TestResult()
                    unittest.TestSuite((Fixture("test_body"),)).run(result)
                self.assertEqual([event[0] for event in events], order)
                self.assertEqual(result.testsRun, int(stage is None))
                self.assertEqual(result.failures, [])
                self.assertEqual(len(result.errors), int(stage is not None))
                if stage is not None:
                    self.assertIn("fixture build failed" if stage == "build" else stage + " setup failed",
                                  result.errors[0][1])
                before = list(events)
                Fixture.doClassCleanups()
                self.assertEqual(events, before)

    def test_unrequested_resources_preserve_inherited_registry_and_deck(self):
        import native_database_fixture as owner

        for registry_requested, deck_name in ((False, None), (False, "Only deck"), (True, None)):
            with self.subTest(registry=registry_requested, deck=deck_name):
                inherited_registry, inherited_deck = object(), object()

                class Parent:
                    registry = inherited_registry
                    deck = inherited_deck

                class Fixture(Parent):
                    setUpClass = owner.native_database_setup(
                        filename="optional.sqlite3", sources=("source.json",),
                        registry=registry_requested, deck_name=deck_name,
                    )

                events = []
                with observed_database_setup(owner, events):
                    Fixture.setUpClass()
                    try:
                        self.assertEqual(sum(event[0] == "registry" for event in events), int(registry_requested))
                        if registry_requested:
                            self.assertIn("registry", Fixture.__dict__)
                            self.assertIsNot(Fixture.registry, inherited_registry)
                        else:
                            self.assertNotIn("registry", Fixture.__dict__)
                            self.assertIs(Fixture.registry, inherited_registry)
                        if deck_name is None:
                            self.assertNotIn("deck", Fixture.__dict__)
                            self.assertIs(Fixture.deck, inherited_deck)
                        else:
                            self.assertEqual(Fixture.deck.name, deck_name)
                            self.assertIsNot(Fixture.deck, inherited_deck)
                    finally:
                        Fixture.db.close()
                        Fixture.temporary.cleanup()

    def test_resource_finisher_owns_only_the_requested_database_cleanup(self):
        import native_database_fixture as owner

        caller_temporary, inherited_registry, inherited_deck = object(), object(), object()

        class Fixture(unittest.TestCase):
            temporary = caller_temporary
            registry = inherited_registry
            deck = inherited_deck

        path = Path("already-built.sqlite3")
        events = []
        with observed_database_setup(owner, events):
            owner.finish_native_database(Fixture, path, registry=False, cleanup_database=True)
            self.assertEqual(events, [("database", path)])
            self.assertIs(Fixture.db.path, path)
            self.assertIs(Fixture.temporary, caller_temporary)
            self.assertIs(Fixture.registry, inherited_registry)
            self.assertIs(Fixture.deck, inherited_deck)
            Fixture.doClassCleanups()
            self.assertEqual(events, [("database", path), ("close", path)])


class BoundNativeDatabaseFixtureContractTests(unittest.TestCase):
    def test_bound_factory_keeps_fresh_resources_and_requested_class_cleanups(self):
        import native_database_fixture as owner

        class Fixture(unittest.TestCase):
            setUpClass = owner.bound_native_database_setup(
                filename="bound.sqlite3", sources=("second.json", "first.json"),
                deck_name="Bound fixture", cleanup_temporary=True, cleanup_database=True,
            )

        class Child(Fixture):
            pass

        events = []
        with observed_database_setup(owner, events):
            for fixture in (Fixture, Child):
                fixture.setUpClass()
                self.assertEqual([event[0] for event in events[-4:]],
                                 ["temporary", "build", "database", "registry"])
                self.assertEqual(events[-3][1], (
                    owner.ROOT / "tests/fixtures/second.json", owner.ROOT / "tests/fixtures/first.json",
                ))
                self.assertEqual(fixture.db.path, Path(fixture.temporary.name) / "bound.sqlite3")
                self.assertEqual(fixture.deck.name, "Bound fixture")
                self.assertEqual(fixture.deck.commanders, ["Generic Bound Commander"])
                self.assertEqual([(entry.name, entry.quantity, entry.board) for entry in fixture.deck.entries], [
                    ("Generic Bound Commander", 1, "commander"), ("Generic Bound Plains", 30, "mainboard"),
                ])
                fixture.doClassCleanups()
                self.assertEqual(events[-2:], [("close", fixture.db.path), ("cleanup", fixture.temporary.name)])
            self.assertIsNot(Fixture.db, Child.db)
            self.assertIsNot(Fixture.registry, Child.registry)
            self.assertIsNot(Fixture.deck.entries, Child.deck.entries)

    def test_bound_finisher_keeps_local_build_resources_and_explicit_land_count(self):
        import native_database_fixture as owner

        caller_temporary = object()

        class Fixture:
            temporary = caller_temporary

        path = Path("caller-built.sqlite3")
        events = []
        with observed_database_setup(owner, events):
            owner.finish_bound_native_database(Fixture, path, deck_name="Local bound", land_count=17)
        self.assertEqual([event[0] for event in events], ["database", "registry"])
        self.assertIs(Fixture.db.path, path)
        self.assertIs(Fixture.temporary, caller_temporary)
        self.assertEqual(Fixture.deck.name, "Local bound")
        self.assertEqual(Fixture.deck.commanders, ["Generic Bound Commander"])
        self.assertEqual([(entry.name, entry.quantity, entry.board) for entry in Fixture.deck.entries], [
            ("Generic Bound Commander", 1, "commander"), ("Generic Bound Plains", 17, "mainboard"),
        ])


class WireCompilerAssertionTests(unittest.TestCase):
    def test_program_variants_keep_their_distinct_field_contracts(self):
        from unittest.mock import Mock
        from p2_wire_compiler_assertions import assert_wire_card_complete, assert_wire_card_exact

        self.db, self.reg_with_caps, record = object(), object(), object()
        node = SimpleNamespace(exact=True, capability_dependencies=("alpha", "beta"))
        ir = SimpleNamespace(status="exact", material_residuals=(), faces=[SimpleNamespace(nodes=[node])])
        program = SimpleNamespace(key="key", oracle_id="oracle")
        compile_card = Mock(return_value=ir)
        generate = Mock(return_value=[program])
        assert_wire_card_exact(self, record, lambda: compile_card, lambda: generate)
        with self.assertRaisesRegex(AttributeError, "label"):
            assert_wire_card_complete(self, record, lambda: compile_card, lambda: generate)
        program.label, program.ability_id, program.active_zone, program.event = "", "ability", "zone", "event"
        with self.assertRaises(AssertionError):
            assert_wire_card_complete(self, record, lambda: compile_card, lambda: generate)
        program.label = "label"
        assert_wire_card_complete(self, record, lambda: compile_card, lambda: generate)
        compile_card.assert_called_with(
            record, capability_registry=self.reg_with_caps, capability_profile="commander_review",
        )
        generate.assert_called_with(
            self.db, record, capability_registry=self.reg_with_caps, capability_profile="commander_review",
        )

    def test_failed_compile_stops_before_program_generation(self):
        from unittest.mock import Mock
        from p2_wire_compiler_assertions import assert_wire_card_complete, assert_wire_card_exact

        self.reg_with_caps = object()
        compile_card = Mock(return_value=SimpleNamespace(status="partial"))
        generate = Mock()
        for check in (assert_wire_card_exact, assert_wire_card_complete):
            with self.subTest(check=check.__name__), self.assertRaises(AssertionError):
                check(self, object(), lambda: compile_card, lambda: generate)
        generate.assert_not_called()
        self.assertEqual(compile_card.call_count, 2)

    def test_missing_capability_resolves_compile_before_registry_then_again(self):
        from p2_wire_compiler_assertions import assert_wire_card_missing_capability

        events, record, registry = [], object(), object()
        cap_id = "contract-capability"

        def second(card, *, capability_registry, capability_profile):
            events.append(("second", card, capability_registry, capability_profile))
            return SimpleNamespace(status="partial", material_residuals=[
                SimpleNamespace(blockers=(f"capability:{cap_id}",)),
            ])

        def first(card, *, capability_registry, capability_profile):
            events.append(("first", card, capability_registry, capability_profile))
            current[0] = second
            return SimpleNamespace(status="partial", material_residuals=[
                SimpleNamespace(blockers=(f"capability:missing:{cap_id}",)),
            ])

        def wrong_compile(*args, **kwargs):
            self.fail("The compiler must be resolved before the registry argument")

        def without(capability):
            events.append(("registry", capability))
            current[0] = wrong_compile
            return registry

        current = [first]
        assert_wire_card_missing_capability(self, record, cap_id, lambda: current[0], lambda: without)
        self.assertEqual(events, [
            ("registry", cap_id),
            ("first", record, registry, "commander_review"),
            ("second", record, None, "commander_review"),
        ])

    def test_missing_capability_failure_prevents_the_second_compile(self):
        from unittest.mock import Mock
        from p2_wire_compiler_assertions import assert_wire_card_missing_capability

        compile_card = Mock(return_value=SimpleNamespace(status="exact"))
        without = Mock(return_value=object())
        with self.assertRaises(AssertionError):
            assert_wire_card_missing_capability(
                self, object(), "contract-capability", lambda: compile_card, lambda: without,
            )
        self.assertEqual(compile_card.call_count, 1)
        without.assert_called_once_with("contract-capability")


class WireCapabilityEntryTests(unittest.TestCase):
    def test_entry_keeps_explicit_metadata_and_fresh_defaults(self):
        from capability_registry_fixture import wire_capability_entry

        values = {
            "cap_id": object(), "status": object(), "official_rules": [],
            "dependencies": [], "implementation_components": [],
            "summary": object(), "inputs": [],
            "positive_tests": [], "negative_tests": [], "interaction_tests": [],
            "multiplayer_tests": [], "privacy_tests": [], "replay_tests": [],
            "dependency_fail_closed_rationale": object(),
        }
        first = wire_capability_entry(**values)
        second = wire_capability_entry(**values)
        self.assertIs(first["id"], values["cap_id"])
        self.assertIs(first["applicability"]["summary"], values["summary"])
        self.assertIs(first["applicability"]["inputs"], values["inputs"])
        for key in values.keys() - {"cap_id", "summary", "inputs"}:
            self.assertIs(first[key], values[key])
        first["supported_profiles"].clear()
        first["required_evidence"].clear()
        first["blockers"].append("local")
        first["applicability"]["outputs"].clear()
        first["applicability"]["exclusions"].clear()
        self.assertEqual(second["supported_profiles"], ["traditional", "commander_duel", "commander_review"])
        self.assertEqual(second["required_evidence"], [
            "positive", "negative", "interaction", "multiplayer", "privacy", "replay",
        ])
        self.assertEqual(second["blockers"], [])
        self.assertEqual(second["applicability"]["outputs"], [
            "exact non-lowerable OracleNode gated on capability closure",
        ])
        self.assertEqual(second["applicability"]["exclusions"], [
            "non-matching oracle text or untrusted capability",
        ])
        del values["status"]
        self.assertEqual(wire_capability_entry(**values)["status"], "trusted")


class RulesFixtureResetTests(unittest.TestCase):
    def test_reset_variants_keep_their_distinct_clear_order_and_fresh_priority_list(self):
        import common as owner

        variants = (
            (owner.reset_rules_fixture_session, ("commands", "decisions")),
            (owner.reset_rules_fixture_session_with_empty_stack, ("stack", "commands", "decisions")),
            (owner.reset_rules_fixture_session_with_empty_triggers, ("triggers", "stack", "commands", "decisions")),
        )
        for reset, cleared in variants:
            with self.subTest(reset=reset.__name__):
                events = []

                class ObservedList(list):
                    def __init__(self, label):
                        super().__init__([object()])
                        self.label = label

                    def clear(self):
                        events.append(self.label)
                        super().clear()

                collections = {name: ObservedList(name) for name in ("stack", "triggers", "commands", "decisions")}
                original_passes = ["A"]
                state = SimpleNamespace(
                    pending_decision=object(), priority_player="A", priority_passes=original_passes,
                    stack=collections["stack"], pending_trigger_batches=collections["triggers"],
                )
                permissions = SimpleNamespace(invalidate_current=lambda: events.append("invalidate"))
                session = SimpleNamespace(
                    engine=SimpleNamespace(state=state, permissions=permissions),
                    commands=collections["commands"], decisions=collections["decisions"],
                )
                self.assertIs(reset(session), session)
                self.assertEqual(events, ["invalidate", *cleared])
                self.assertIsNone(state.pending_decision)
                self.assertIsNone(state.priority_player)
                self.assertEqual(state.priority_passes, [])
                self.assertIsNot(state.priority_passes, original_passes)
                self.assertEqual(original_passes, ["A"])
                for name, collection in collections.items():
                    self.assertEqual(len(collection), 0 if name in cleared else 1)

    def test_invalidation_failure_stops_before_state_or_log_access(self):
        import common as owner

        events = []

        def fail():
            events.append("invalidate")
            raise RuntimeError("invalidation failed")

        session = SimpleNamespace(engine=SimpleNamespace(permissions=SimpleNamespace(invalidate_current=fail)))
        for reset in (
            owner.reset_rules_fixture_session, owner.reset_rules_fixture_session_with_empty_stack,
            owner.reset_rules_fixture_session_with_empty_triggers,
        ):
            with self.subTest(reset=reset.__name__), self.assertRaisesRegex(RuntimeError, "invalidation failed"):
                reset(session)
        self.assertEqual(events, ["invalidate", "invalidate", "invalidate"])


class CompilerContractFixtureTests(unittest.TestCase):
    def test_strict_program_workflow_keeps_returns_and_count_failure_boundary(self):
        from unittest.mock import Mock
        from compiler_contract_fixture import assert_compiled_programs_strict

        self.db, self.registry, record, program = object(), object(), object(), object()
        ir = SimpleNamespace(status="exact", faces=[SimpleNamespace(residuals=())])
        programs = [program]
        compile_card, generate = Mock(return_value=ir), Mock(return_value=programs)
        bind = Mock(return_value={"strict": True, "blockers": []})
        returned = assert_compiled_programs_strict(
            self, record, "Fixture", 1, lambda: compile_card, lambda: generate, lambda: bind,
        )
        for actual, expected in zip(returned, (record, ir, programs)):
            self.assertIs(actual, expected)
        bind.assert_called_once_with(program, capability_registry=self.registry, profile="commander_review")
        bind.reset_mock()
        with self.assertRaises(AssertionError):
            assert_compiled_programs_strict(
                self, record, "Fixture", 0, lambda: compile_card, lambda: generate, lambda: bind,
            )
        bind.assert_not_called()

    def test_demotion_changes_only_the_selected_status_and_preserves_evidence(self):
        from unittest.mock import Mock
        from compiler_contract_fixture import assert_demoted_capability_blocks_card

        self.registry = SimpleNamespace(evidence_fingerprint=object())
        record = SimpleNamespace(name="Fixture")
        raw = {"capabilities": [{"id": "selected", "status": "trusted"}, {"id": "other", "status": "trusted"}]}
        demoted = Mock()
        registry_type = Mock(return_value=demoted)
        compile_card = Mock(return_value=SimpleNamespace(status="partial", material_residuals=("blocked",)))
        assert_demoted_capability_blocks_card(
            self, raw, record, "selected", lambda: registry_type, lambda: compile_card,
        )
        self.assertEqual(raw["capabilities"], [
            {"id": "selected", "status": "implemented"}, {"id": "other", "status": "trusted"},
        ])
        registry_type.assert_called_once_with(raw)
        demoted.mark_evidence_verified.assert_called_once_with(self.registry.evidence_fingerprint)
        compile_card.assert_called_once_with(
            record, capability_registry=demoted, capability_profile="commander_review",
        )


class FixtureEventLogTests(unittest.TestCase):
    def test_event_variants_keep_distinct_context_and_shallow_details(self):
        import fixture_event_log as owner

        source_details = {"nested": []}
        variants = (
            (owner.append_fallback_state_event, 7, 0, "actor", "main1", "main1"),
            (owner.append_current_state_event, 0, None, "", "combat", "blockers"),
            (owner.append_numbered_main_phase_event, 2, None, "p1", "main1", "main"),
        )
        for append, revision, turn, active, phase, step in variants:
            with self.subTest(protocol=append.__name__):
                events = [object()]
                state = SimpleNamespace(
                    events=events, revision="7", turn_sequence=None,
                    active_player="", phase="combat", step="blockers",
                )
                self.assertIsNone(append(
                    SimpleNamespace(state=state), "actor", "code", "summary",
                    source_details, lambda: SimpleNamespace,
                ))
                self.assertEqual(vars(events[1]), {
                    "event_id": 2, "revision": revision, "turn_sequence": turn,
                    "active_player": active, "phase": phase, "step": step,
                    "actor": "actor", "code": "code", "summary": "summary",
                    "details": source_details,
                })
                self.assertIsNot(events[1].details, source_details)
                self.assertIs(events[1].details["nested"], source_details["nested"])

    def test_event_lookup_order_and_missing_context_failure_are_preserved(self):
        import fixture_event_log as owner

        trace = []

        class ObservedEvents(list):
            def __len__(self):
                trace.append("length")
                return super().__len__()

            @property
            def append(self):
                trace.append("append lookup")
                return super().append

        def event_type():
            trace.append("event type lookup")

            def construct(**fields):
                trace.append("construct")
                return SimpleNamespace(**fields)

            return construct

        variants = (
            (owner.append_fallback_state_event, ["append lookup", "event type lookup", "length"]),
            (owner.append_current_state_event, ["append lookup", "event type lookup", "length"]),
            (owner.append_numbered_main_phase_event, ["length", "append lookup", "event type lookup"]),
        )
        for append, prefix in variants:
            with self.subTest(protocol=append.__name__):
                trace.clear()
                state = SimpleNamespace(
                    events=ObservedEvents(), turn_sequence=3, active_player="p2",
                    phase="combat", step="blockers",
                )
                append(SimpleNamespace(state=state), "actor", "code", "summary", {}, event_type)
                self.assertEqual(trace, [*prefix, "construct"])
                trace.clear()
                with self.assertRaises(AttributeError):
                    append(SimpleNamespace(state=SimpleNamespace()), "actor", "code", "summary", {}, event_type)
                self.assertEqual(trace, [])
        trace.clear()
        state = SimpleNamespace(events=ObservedEvents(), turn_sequence=3, active_player="p2")
        with self.assertRaises(AttributeError):
            owner.append_current_state_event(
                SimpleNamespace(state=state), "actor", "code", "summary", {}, event_type,
            )
        self.assertEqual(trace, ["append lookup", "event type lookup", "length"])
        self.assertEqual(state.events, [])

    def test_mapping_log_uses_fresh_details_and_accepts_none(self):
        from fixture_event_log import append_mapping_fixture_event

        host = SimpleNamespace(events=[])
        nested = []
        original = {"nested": nested}
        self.assertIsNone(append_mapping_fixture_event(host, "a", "c", "s", original))
        self.assertIsNone(append_mapping_fixture_event(host, "b", "d", "t", None))
        self.assertEqual(host.events, [
            {"actor": "a", "code": "c", "summary": "s", "details": original},
            {"actor": "b", "code": "d", "summary": "t", "details": {}},
        ])
        self.assertIsNot(host.events[0]["details"], original)
        self.assertIs(host.events[0]["details"]["nested"], nested)
        host.events[1]["details"]["local"] = True
        self.assertEqual(original, {"nested": nested})


class NativeDatabaseTeardownTests(unittest.TestCase):
    def test_order_and_live_resource_binding(self):
        from native_database_fixture import native_database_teardown

        events = []

        class Fixture:
            tearDownClass = native_database_teardown(
                database_attributes=("pinned_db", "db"), temporary_attribute="temp",
            )

        def close_pinned():
            events.append("pinned")
            Fixture.db = SimpleNamespace(close=lambda: events.append("replacement"))

        Fixture.pinned_db = SimpleNamespace(close=close_pinned)
        Fixture.db = SimpleNamespace(close=lambda: self.fail("Stale database was captured"))
        Fixture.temp = SimpleNamespace(cleanup=lambda: events.append("temporary"))
        Fixture.tearDownClass()
        self.assertEqual(events, ["pinned", "replacement", "temporary"])

    def test_failed_close_stops_before_later_resource_lookup(self):
        from native_database_fixture import native_database_teardown

        events = []

        class Observed(type):
            def __getattribute__(cls, name):
                if name in {"pinned_db", "db", "temporary"}:
                    events.append(name)
                return super().__getattribute__(name)

        class Fixture(metaclass=Observed):
            tearDownClass = native_database_teardown(database_attributes=("pinned_db", "db"))

        def fail():
            raise RuntimeError("close failed")

        Fixture.pinned_db = SimpleNamespace(close=fail)
        with self.assertRaisesRegex(RuntimeError, "close failed"):
            Fixture.tearDownClass()
        self.assertEqual(events, ["pinned_db"])

    def test_local_descriptor_inheritance_and_borrowed_function_use_receiver(self):
        from native_database_fixture import native_database_teardown

        events = []

        class Parent:
            tearDownClass = native_database_teardown(temporary_attribute=None)
            db = SimpleNamespace(close=lambda: events.append("parent"))

        class Child(Parent):
            db = SimpleNamespace(close=lambda: events.append("child"))

        class Recipient:
            tearDownClass = native_database_teardown(temporary_attribute=None)
            db = SimpleNamespace(close=lambda: events.append("recipient"))

        self.assertIsInstance(Parent.__dict__["tearDownClass"], classmethod)
        self.assertIsNot(Parent.__dict__["tearDownClass"], Recipient.__dict__["tearDownClass"])
        self.assertEqual(Parent.tearDownClass.__name__, "tearDownClass")
        Child.tearDownClass()
        Parent.tearDownClass.__func__(Recipient)
        Parent.tearDownClass()
        self.assertEqual(events, ["child", "recipient", "parent"])

    def test_missing_resource_and_cleanup_failure_are_not_suppressed(self):
        from native_database_fixture import native_database_teardown

        class Fixture:
            tearDownClass = native_database_teardown()

        with self.assertRaises(AttributeError):
            Fixture.tearDownClass()
        events = []
        Fixture.db = SimpleNamespace(close=lambda: events.append("database"))

        def fail():
            events.append("temporary")
            raise OSError("cleanup failed")

        Fixture.temporary = SimpleNamespace(cleanup=fail)
        with self.assertRaisesRegex(OSError, "cleanup failed"):
            Fixture.tearDownClass()
        self.assertEqual(events, ["database", "temporary"])


class SavedFixtureReplayTests(unittest.TestCase):
    def test_saved_replay_reads_the_current_database_and_asserts_after_cleanup(self):
        import common as owner

        events = []
        old_database, new_database = object(), object()
        result = {"ok": True, "commands": 7}
        case = SimpleNamespace(db=old_database)
        saved = []

        def save(path):
            saved.append(path)
            events.append(("save", path.name, path.parent.is_dir()))
            case.db = new_database

        def replay(path, database, *, verify):
            events.append(("replay", path is saved[0], database is new_database, verify))
            return result

        def check(ok, message):
            events.append(("assert", saved[0].parent.exists()))
            self.assertTrue(ok, message)

        case.assertTrue = check
        session = SimpleNamespace(save=save)
        with patch.object(owner, "replay_record", replay):
            actual = owner.assert_saved_fixture_replay(case, session, "original-label")
        self.assertIs(actual, result)
        self.assertEqual(events, [
            ("save", "original-label", True),
            ("replay", True, True, True),
            ("assert", False),
        ])

    def test_save_replay_and_assertion_failures_all_close_the_temporary_directory(self):
        import common as owner

        for failure in ("save", "replay", "assert"):
            with self.subTest(failure=failure):
                events = []
                directories = []

                def save(path):
                    directories.append(path.parent)
                    events.append("save")
                    if failure == "save":
                        raise RuntimeError("save failed")

                def replay(path, database, *, verify):
                    events.append("replay")
                    if failure == "replay":
                        raise RuntimeError("replay failed")
                    return {"ok": False}

                case = SimpleNamespace(db=object(), assertTrue=self.assertTrue)
                error_type = AssertionError if failure == "assert" else RuntimeError
                with patch.object(owner, "replay_record", replay), self.assertRaises(error_type):
                    owner.assert_saved_fixture_replay(case, SimpleNamespace(save=save), "failure")
                self.assertEqual(events, ["save"] if failure == "save" else ["save", "replay"])
                self.assertEqual(len(directories), 1)
                self.assertFalse(directories[0].exists())


if __name__ == "__main__":
    unittest.main()
