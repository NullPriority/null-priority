"""CR 107.3a, 601.2b, 601.7 and 602.3 at the proposal and commit boundaries."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
import test_announced_x_additional_costs as controls
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.printed_mana_cost_model import CURRENT_PRINTED_MANA_COST_VERSION
from quorune.public_alternative_costs import ANNOUNCED_X_PITCH_POLICY
from quorune.record import authoritative_state_hash
from quorune.rules.action_proposals import freeze_json, thaw_json
from quorune.rules.activation import proposal as activation
from quorune.rules.activation.model import ActivationProposalError, ActivationProposalRequest
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.additional_zone_costs import ANNOUNCED_PITCH_X
from quorune.rules.casting.commit import commit_cast
from quorune.rules.casting.model import CastProposalError, CastProposalRequest
from quorune.rules.casting.proposal import (
    AnnouncementRole, _CastXBinding, bind_announcement, build_cast_proposal, validate_cast_commit_x,
)
from quorune.turn_priority_owner import inspection_telemetry_scope
from scripts.build_test_database import build_fixture_database


class AnnouncementTests(unittest.TestCase):
    source = SimpleNamespace(ref="source", logical_object_id="object:3")
    seats = ("A", "B", "C", "D")

    def test_no_numeric_alias_or_cross_source_replay(self):
        for kind, key, error in (
            (CastProposalRequest, "card", CastProposalError),
            (ActivationProposalRequest, "source", ActivationProposalError),
        ):
            with self.subTest(kind=kind):
                body = {key: "source", "x": 1}
                request = kind.from_submission("D", body)
                plan = (("targets", True),)
                other = SimpleNamespace(ref="other", logical_object_id=self.source.logical_object_id)
                with self.assertRaises(ValueError):
                    AnnouncementRole.begin(request, other, "d7", ("B",), plan)
                role = AnnouncementRole.begin(request, self.source, "d7", ("B",), plan)
                for count in (False, 0.0):
                    with self.assertRaisesRegex(ValueError, "cursor"):
                        role.answer("B", ("d7", count, "B"), self.seats, "targets", ["C"])
                for bad in ([1], ["A", None], {"g": [True]}, {"g": [{"ref": "A"}]}):
                    with self.assertRaises(ValueError):
                        role.answer("B", role.cursor, self.seats, "targets", bad)
                self.assertEqual(role.answers, ())
                done = role.answer("B", role.cursor, self.seats, "targets", ["C"])
                host = SimpleNamespace(active_seats=self.seats, pending_announcement=lambda *_: (done, "d7"))
                for x in (True, 1.0):
                    forged = kind.from_submission("D", {**body, "x": x})
                    with self.assertRaises(error) as rejected:
                        bind_announcement(host, forged, self.source, error)
                    self.assertEqual("invalid_announcement", rejected.exception.reason)
                with self.assertRaises(error):
                    bind_announcement(host, request, other, error)
                self.assertEqual(bind_announcement(host, request, self.source, error).response(),
                                 {**body, "targets": ["C"]})
                self.assertEqual(request.response(), body)
                host.pending_announcement = lambda *_: (None, "d7")
                with self.assertRaises(error):
                    bind_announcement(host, request, self.source, error)

    def test_joint_answers_are_private_and_do_not_advance_on_rejection(self):
        for kind, key, field in (
            (CastProposalRequest, "card", "modes"),
            (ActivationProposalRequest, "source", "targets"),
        ):
            request = kind.from_submission("D", {key: "source"})
            def play():
                start = AnnouncementRole.begin(request, self.source, "d8", self.seats[:3],
                                               ((field, False), (field, True)))
                first = start.answer("D", start.cursor, self.seats, "opponent", "B")
                with self.assertRaises(ValueError):
                    first.answer("B", first.cursor, self.seats, field, ["D"])
                next_role = first.answer("D", first.cursor, self.seats, field, ["A"])
                self.assertEqual([next_role.prompt(seat) for seat in self.seats],
                                 [None, (field, ()), None, None])
                with self.assertRaises(ValueError):
                    next_role.answer("B", first.cursor, self.seats, field, ["D"])
                done = next_role.answer("B", next_role.cursor, self.seats, field, ["D"])
                with self.assertRaises(ValueError):
                    done.bind(request, self.source, "d8", ("A", "C", "D"))
                return done.bind(request, self.source, "d8", self.seats).response()
            self.assertEqual(play(), {key: "source", field: ["A", "D"]})
            self.assertEqual(play(), play())

    def test_alternative_x_and_cost_id_are_single_exact_choices(self):
        body = {"card": "source", "cost_option": "pitch-x3", "x": 3}
        request = CastProposalRequest.from_submission("D", body)
        quote = {"x_value_policy": ANNOUNCED_X_PITCH_POLICY, ANNOUNCED_PITCH_X: 3}
        binding = _CastXBinding.from_request(request)
        binding.validate(quote)
        for bad in (2, 3.0, None):
            with self.assertRaises(CastProposalError):
                binding.validate({**quote, ANNOUNCED_PITCH_X: bad})
        with self.assertRaises(CastProposalError):
            _CastXBinding.from_request(replace(request, cost_option_id="normal"))
        for choice in (["normal", "pitch-x3"], {}, False, 7):
            with self.assertRaises(CastProposalError):
                _CastXBinding.from_request(CastProposalRequest.from_submission(
                    "D", {**body, "cost_option": choice}))

    def test_omission_is_distinct_from_zero_and_legacy_stays_unsealed(self):
        strict = SimpleNamespace(printed_mana_cost_version=CURRENT_PRINTED_MANA_COST_VERSION)
        legacy = SimpleNamespace(printed_mana_cost_version=2)
        details = {"selected_cost_option": {"id": "normal"}}
        proposal = SimpleNamespace(cost_option_id="normal", details=freeze_json(details))
        validate_cast_commit_x(proposal, {}, state=legacy)
        with self.assertRaises(CastProposalError):
            validate_cast_commit_x(proposal, {}, state=strict)
        seal = {"version": strict.printed_mana_cost_version, "x": None, "cost_option": None}
        proposal.details = freeze_json({**details, "cast_declaration": seal})
        validate_cast_commit_x(proposal, {}, state=strict)
        with self.assertRaises(CastProposalError):
            validate_cast_commit_x(proposal, {"x": 0}, state=strict)
        with self.assertRaises(CastProposalError):
            validate_cast_commit_x(proposal, {}, state=legacy)


class _ProposalFixture:
    register_fixture_cards_on_add = True
    session = controls.AnnouncedAdditionalXRuntimeTests.session
    add = controls.AnnouncedAdditionalXRuntimeTests.add
    prepare = controls.AnnouncedAdditionalXRuntimeTests.prepare
    checkpoint = controls.AnnouncedAdditionalXRuntimeTests.checkpoint
    replay = controls.AnnouncedAdditionalXRuntimeTests.replay
    private_replay = controls.AnnouncedAdditionalXRuntimeTests.private_replay
    binding = controls.AnnouncedAdditionalXRuntimeTests.binding
    until = controls.AnnouncedAdditionalXRuntimeTests.until
    actions = controls.AnnouncedAdditionalXRuntimeTests.actions

    @staticmethod
    def inspect_cast(engine, request):
        # A hypothetical quote must not add candidate queries to the replay checkpoint.
        with inspection_telemetry_scope(engine.state):
            return build_cast_proposal(engine, request)

    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        path = Path(cls.temp.name) / "announcements.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", *cls.fixtures,
        )], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Announcements", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 20),
        ], ["Generic Bound Commander"])


class CostBindingTests(_ProposalFixture, unittest.TestCase):
    fixtures = ("announced-x-activation-cards.json", "announced-x-additional-cost-cards.json")

    def test_cast_rejects_changed_declaration_before_stack_or_payment(self):
        session = self.session(2471301)
        engine = session.engine
        source = self.add(engine, "Hatred", zone="hand")
        target = self.add(engine, "Generic Bound Body")
        private = self.add(engine, "Generic Bound Growth", seat="C", zone="hand")
        self.prepare(session, mana={"B": 2, "C": 3})
        self.checkpoint(session)
        response = {"card": source.ref, "x": 3, "targets": [target.ref], "pay": "auto"}
        request = CastProposalRequest.from_submission("A", response)
        before = authoritative_state_hash(session.state)
        proposal = self.inspect_cast(engine, request)
        details = thaw_json(proposal.details)
        self.assertEqual(3, details["cast_declaration"]["x"])
        self.assertEqual(3, details["selected_cost_option"]["announced_additional_x"])
        self.assertEqual(proposal, self.inspect_cast(engine, request))
        for mutation in ({"x": 2}, {"x": 3.0}, {"x": True}, {"x": None},
                         {"cost_option": "other"}):
            with self.assertRaises(CastProposalError) as rejected:
                commit_cast(engine, proposal, {**response, **mutation})
            self.assertIn(rejected.exception.reason, {"invalid_cast_x", "stale_cast_declaration"})
            self.assertEqual(before, authoritative_state_hash(session.state))
        with self.assertRaises(CastProposalError):
            commit_cast(engine, replace(proposal, cost_option_id="other"), response)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:A", {"action_id": "cast:" + source.ref,
                                         "targets": [target.ref], "x": 3, "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(37, session.state.players["A"].life)
        self.assertEqual(3, session.state.stack[-1].x_value)
        self.private_replay(session, private)

    def test_activation_rejects_repricing_after_target_selection(self):
        session = self.session(2471302)
        engine = session.engine
        source = self.add(engine, "Drana, Kalastria Bloodchief")
        target = self.add(engine, "Grizzly Bears", seat="B")
        self.prepare(session, mana={"C": 2, "B": 2})
        self.checkpoint(session)
        ability = next(row for row in engine._activated_abilities(source) if row.chooses_activation_x)
        request = ActivationProposalRequest.from_submission("A", {
            "source": source.ref, "ability": ability.ability_id, "x": 2,
            "pay": "auto", "targets": [target.ref],
        })
        before = authoritative_state_hash(session.state)
        collect = activation._collect_activation_payment
        for altered in (1, 2.0, None):
            def reprice(*args):
                requirements, _, mana, details = collect(*args)
                return requirements, altered, mana, details

            with patch.object(activation, "_collect_activation_payment", side_effect=reprice):
                with self.assertRaises(ActivationProposalError) as rejected:
                    activation.build_activation_proposal(engine, request, record_optimization=False)
            self.assertEqual("invalid_activation_x", rejected.exception.reason)
            self.assertEqual(before, authoritative_state_hash(session.state))
        proposal = activation.build_activation_proposal(engine, request, record_optimization=False)
        self.assertEqual((target.ref,), proposal.targets)
        self.assertEqual(2, thaw_json(proposal.details)["announced_x"])
        self.assertEqual(before, authoritative_state_hash(session.state))


class DefinedDamageTests(_ProposalFixture, unittest.TestCase):
    fixtures = ("any-number-target-cards.json",)

    def test_defined_total_has_no_x_prompt_and_split_is_sealed_by_target_order(self):
        from quorune.announced_damage import ANNOUNCED_DAMAGE_CONTEXT

        session = self.session(2471303)
        engine = session.engine
        source = self.add(engine, "Jaws of Stone", zone="hand")
        private = self.add(engine, "Generic Bound Growth", seat="C", zone="hand")
        for index in range(3):
            self.add(engine, "Mountain", ref=f"mountain-{index}").tapped = True
        self.prepare(session, mana={"R": 1, "C": 5})
        self.checkpoint(session)
        offer = next(row for row in self.actions(session) if row["id"] == "cast:" + source.ref)
        self.assertTrue(offer["cost_options"])
        for option in offer["cost_options"]:
            self.assertNotIn("x", option.get("choice_schema", {}))
        split = {"B": 1, "D": 2}
        command = {"action_id": offer["id"], "targets": ["D", "B"], "pay": "auto",
                   "damage_allocation": split}
        before = authoritative_state_hash(session.state)
        for change in ({"x": 3}, {"x": 0}, {"targets": ["D", "D"], "damage_allocation": {"D": 3}},
                       {"damage_allocation": {"D": 3, "B": 0}}, {"damage_allocation": {"D": 1, "B": 1}}):
            self.assertFalse(session.act("pilot:A", {**command, **change}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        engine = session.engine
        request = CastProposalRequest.from_submission("A", {
            "card": source.ref, "targets": ["D", "B"], "pay": "auto", "damage_allocation": split,
        })
        proposal = self.inspect_cast(engine, request)
        expected = {"schema_version": 2, "total": 3, "shares": [2, 1]}
        self.assertEqual(thaw_json(proposal.details)[ANNOUNCED_DAMAGE_CONTEXT], expected)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(session.state.stack[-1].context[ANNOUNCED_DAMAGE_CONTEXT], expected)
        self.private_replay(session, private)


class TargetInstanceTests(_ProposalFixture, unittest.TestCase):
    fixtures = ("battlefield-target-reduction-cards.json",)

    def test_bound_spell_targets_reuse_once_per_instance_and_keep_the_caster(self):
        # The trusted role is synthetic. Bounty supplies the real three-instance
        # target grammar, without changing what the card itself can delegate.
        session = self.session(2471304)
        engine = session.engine
        source = self.add(engine, "Bounty of Might", zone="hand")
        body = self.add(engine, "Generic Bound Body", seat="D")
        self.prepare(session, mana={"C": 4, "G": 2})
        self.checkpoint(session)
        before = authoritative_state_hash(session.state)
        response = {"card": source.ref, "pay": "auto"}
        request = CastProposalRequest.from_submission("A", response)
        start = AnnouncementRole.begin(request, source, "spell:14", ("B", "C", "D"),
                                       (("targets", True),))
        role = start.answer("A", start.cursor, engine.active_seats, "opponent", "C")
        with self.assertRaises(ValueError):
            role.answer("B", role.cursor, engine.active_seats, "targets", [body.ref] * 3)
        chosen = [body.ref] * 3
        done = role.answer("C", role.cursor, engine.active_seats, "targets", chosen)
        chosen.clear()
        forged = CastProposalRequest.from_submission("A", {**response, "targets": [body.ref] * 3})
        with patch.object(engine, "pending_announcement", create=True, return_value=(done, "spell:14")):
            with self.assertRaises(CastProposalError) as rejected:
                self.inspect_cast(engine, forged)
            self.assertEqual("invalid_announcement", rejected.exception.reason)
            proposal = self.inspect_cast(engine, request)
            self.assertEqual(proposal, self.inspect_cast(engine, request))
        self.assertEqual("A", proposal.seat)
        self.assertEqual((body.ref,) * 3, proposal.targets)
        groups = thaw_json(proposal.target_groups)
        self.assertEqual(3, len(groups))
        self.assertTrue(all(refs == [body.ref] for refs in groups.values()))
        self.assertEqual(before, authoritative_state_hash(session.state))
