"""Boundary witnesses for the shared P2 session fixture protocols."""

from types import SimpleNamespace
import unittest

from tests import p2_session_fixture as fixture


class _Session:
    def __init__(self, kind, principals=("principal:A",), *, accepted=True):
        self.state = SimpleNamespace(
            pending_decision=None if kind is None else SimpleNamespace(kind=kind)
        )
        self.principals = principals
        self.accepted = accepted
        self.events = []

    def pending_principals(self):
        self.events.append("principals")
        return self.principals

    def act(self, principal, command):
        self.events.append((principal, command))
        return SimpleNamespace(ok=self.accepted)


class P2SessionFixtureContractTests(unittest.TestCase):
    def test_trust_preserves_live_keys_and_delegates_unlisted_programs(self):
        calls = []
        marker = object()

        def previous(program):
            calls.append(program)
            return marker

        engine = SimpleNamespace(semantic_program_is_current_trusted=previous)
        keys = {"selected"}
        fixture.trust_program_keys(engine, keys)
        selected = SimpleNamespace(key="selected")
        added = SimpleNamespace(key="added")
        self.assertIs(engine.semantic_program_is_current_trusted(selected), True)
        self.assertIs(engine.semantic_program_is_current_trusted(None), marker)
        self.assertIs(engine.semantic_program_is_current_trusted(added), marker)
        keys.add("added")
        self.assertIs(engine.semantic_program_is_current_trusted(added), True)
        self.assertEqual(calls, [None, added])

    def test_trust_propagates_the_original_checkers_exception(self):
        error = ValueError("fixture checker")

        def previous(program):
            raise error

        engine = SimpleNamespace(semantic_program_is_current_trusted=previous)
        fixture.trust_program_keys(engine, set())
        with self.assertRaises(ValueError) as caught:
            engine.semantic_program_is_current_trusted(None)
        self.assertIs(caught.exception, error)

    def test_mulligans_stop_before_principal_lookup_at_priority_or_no_decision(self):
        for kind in (None, "priority"):
            with self.subTest(kind=kind):
                session = _Session(kind)
                fixture.finish_declared_mulligans(session)
                self.assertEqual(session.events, [])

    def test_mulligans_do_not_consume_other_choices_or_missing_principals(self):
        for kind, principals in (("bottom", ("principal:A",)), ("mulligan.declare", ())):
            with self.subTest(kind=kind):
                session = _Session(kind, principals)
                fixture.finish_declared_mulligans(session)
                self.assertEqual(session.events, ["principals"])

    def test_mulligans_stop_after_rejection_and_keep_only_the_first_principal(self):
        session = _Session("mulligan.declare", ("principal:B", "principal:A"), accepted=False)
        fixture.finish_declared_mulligans(session)
        self.assertEqual(session.events, ["principals", ("principal:B", {"action_id": "keep"})])

    def test_mulligan_budget_is_sixteen_declarations(self):
        session = _Session("mulligan.declare")
        fixture.finish_declared_mulligans(session)
        self.assertEqual(session.events, ["principals", ("principal:A", {"action_id": "keep"})] * 16)

    def test_main_phase_stops_before_any_session_read(self):
        engine = SimpleNamespace(state=SimpleNamespace(phase="precombat_main", active_player="A"))
        fixture.advance_to_a_precombat_main(engine, object())

    def test_main_phase_does_not_consume_nonpriority_or_unowned_choices(self):
        engine = SimpleNamespace(state=SimpleNamespace(phase="upkeep", active_player="A"))
        for kind, principals, expected in (
            (None, ("principal:A",), []),
            ("mulligan.declare", ("principal:A",), []),
            ("priority", (), ["principals"]),
        ):
            with self.subTest(kind=kind):
                session = _Session(kind, principals)
                fixture.advance_to_a_precombat_main(engine, session)
                self.assertEqual(session.events, expected)

    def test_main_phase_stops_on_rejection_and_bounds_successful_passes(self):
        engine = SimpleNamespace(state=SimpleNamespace(phase="precombat_main", active_player="B"))
        for accepted, count in ((False, 1), (True, 24)):
            with self.subTest(accepted=accepted):
                session = _Session("priority", ("principal:C", "principal:D"), accepted=accepted)
                fixture.advance_to_a_precombat_main(engine, session)
                self.assertEqual(session.events, ["principals", ("principal:C", {"action_id": "pass"})] * count)
