import scenario_protocol_fixture as scenario
from unittest import TestCase
from unittest.mock import patch

from tests.test_impl247_13 import _ProposalFixture
from quorune.record import authoritative_state_hash
from quorune.rules.casting import proposal as p


class Proposal(_ProposalFixture, TestCase):
    fixtures = ("battlefield-target-reduction-cards.json",)

    def scene(self):
        session = self.session(2891401)
        engine = session.engine
        source = self.add(engine, "Bounty of Might", zone="hand")
        body = self.add(engine, "Generic Bound Body", seat="D")
        scenario.prepare_checkpoint(self, session, mana={"C": 4, "G": 2})
        return engine, source, body

    def test_repair289_offer_Proposal_joint(self):
        engine, source, body = self.scene()
        before = authoritative_state_hash(engine.state)
        request = p.CastProposalRequest.from_submission("A", {"card": source.ref, "pay": "auto"})
        role = p.AnnouncementRole.begin(request, source, "joint", ("B", "C"),
                                        (("targets", False), ("targets", True)))
        active = engine.active_seats
        role = role.answer("A", role.cursor, active, "opponent", "C")
        self.assertIsNone(role.prompt("C"))
        role = role.answer("A", role.cursor, active, "targets", [body.ref])
        done = role.answer("C", role.cursor, active, "targets", [body.ref] * 2)
        with patch.object(engine, "pending_announcement", create=True, return_value=(done, "joint")):
            expected = self.inspect_cast(engine, request)
            self.assertEqual((body.ref,) * 3, expected.targets)
            original = p._cast_targets_and_tap_costs
            departed = False

            def targeting(*args):
                nonlocal departed
                result = original(*args)
                departed = True
                return result

            with (patch.object(p, "_cast_targets_and_tap_costs", targeting),
                  patch.object(type(engine), "active_seats", property(
                      lambda _: [s for s in active if not departed or s != "C"]))):
                with self.assertRaises(p.CastProposalError) as caught:
                    self.inspect_cast(engine, request)
                self.assertEqual("invalid_announcement", caught.exception.reason)
            self.assertEqual(expected, self.inspect_cast(engine, request))
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_repair289_offer_Proposal_window(self):
        engine, source, body = self.scene()
        request = p.CastProposalRequest.from_submission(
            "A", {"card": source.ref, "pay": "auto", "targets": [body.ref] * 3})
        before = authoritative_state_hash(engine.state)
        expected = self.inspect_cast(engine, request)
        for method, reason in (("legendary_spell_cast_is_legal", "legendary_spell_cast_restriction"),
                               ("_zone_lifecycle_cast_timing_is_legal", "zone_lifecycle_timing")):
            with patch.object(p, method, side_effect=[True, False]):
                with self.assertRaises(p.CastProposalError) as caught:
                    self.inspect_cast(engine, request)
                self.assertEqual(reason, caught.exception.reason)
            self.assertEqual(expected, self.inspect_cast(engine, request))
            self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_repair289_offer_Proposal_count(self):
        engine, source, body = self.scene()
        request = p.CastProposalRequest.from_submission(
            "A", {"card": source.ref, "pay": "auto", "targets": [body.ref] * 3})
        expected = self.inspect_cast(engine, request)
        original = engine._cast_cost_options

        def alternatives(*args, **kwargs):
            options = original(*args, **kwargs)
            if not kwargs["hint"]:
                return options
            return [dict(options[0], kind="additional_alternative", id=key)
                    for key in ("first", "second")]

        with patch.object(engine, "_cast_cost_options", alternatives):
            with self.assertRaises(p.CastProposalError) as caught:
                self.inspect_cast(engine, request)
            self.assertEqual("cost_option_required", caught.exception.reason)
            timed = p._timed_prices

            def only_first(*args, **kwargs):
                options = timed(*args, **kwargs)
                return tuple(o for o in options if o.to_dict()["id"] != "second")

            with patch.object(p, "_timed_prices", only_first):
                self.assertEqual(expected, self.inspect_cast(engine, request))
