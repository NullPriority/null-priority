import unittest
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import patch

import test_casting_spells_rules as fixture
from quorune.cast_timing import CastTimingPermission
from quorune.record import authoritative_state_hash
from quorune.rules.casting import proposal as cast, commit
from quorune.rules.fixed_payment_groups import FIXED_DISCARD_SACRIFICE_ORDER


class CastTests(unittest.TestCase):
    setUpClass = classmethod(fixture.CastingSpellRuleTests.setUpClass.__func__)
    tearDownClass = classmethod(fixture.CastingSpellRuleTests.tearDownClass.__func__)
    make_session = fixture.CastingSpellRuleTests.make_session
    card = staticmethod(fixture.CastingSpellRuleTests.card)

    def test_commit_authority(self):
        session = self.make_session(60107)
        engine = session.engine
        ring = self.card(session, "A", "Sol Ring")
        engine.move_card(ring.object_id, "hand", log=False)
        engine.state.players["A"].mana_pool["C"] = 1
        req = cast.CastProposalRequest.from_submission("A", {"card": ring.ref, "pay": "auto"})
        proposal = cast.build_cast_proposal(engine, req)
        before = authoritative_state_hash(engine.state)
        commit._revalidate_cast_announcement(engine, proposal, req.response())
        details = cast.thaw_json(proposal.details)
        details["selected_cost_option"][FIXED_DISCARD_SACRIFICE_ORDER] = [1, 0]
        for changed in (replace(proposal, seat="B"), replace(proposal, details=cast.freeze_json(details))):
            with self.assertRaises(cast.CastProposalError):
                commit._revalidate_cast_announcement(engine, changed, req.response())
        self.assertEqual(before, authoritative_state_hash(engine.state))
        ring.zone_change_counter += 1
        with self.assertRaises(cast.CastProposalError):
            commit._revalidate_cast_announcement(engine, proposal, req.response())

    def test_branch(self):
        host = NS(state=NS(config=NS(strict_timing=True), active_player="B", priority_player="A", stack=[]))
        normal = cast.CastCostOption("normal", "normal", {})
        aura = cast.CastCostOption.from_dict(dict(id="bestow", kind="alternate", requirements={},
            bestow_fingerprint="bound", cast_type_line="Enchantment — Aura"))
        spec = NS(cast_cost_option=lambda: aura.to_dict())
        def query(*args, face, **kwargs):
            self.assertEqual(face["type_line"], "Enchantment — Aura")
            return None, (CastTimingPermission(),)
        with patch("quorune.compiled_bestow.compiled_fixed_mana_bestow_spec", return_value=spec), patch(
                "quorune.rules.casting.turn_cast_grants._bestow_type", return_value="Enchantment — Aura"), patch.object(
                cast, "_static_cast_rule_state", side_effect=query) as permission:
            for hint in (True, False):
                args = host, "A", NS(), None, (normal, aura)
                self.assertEqual(cast._branch_prices(*args, None, masked=False, ignore=False, hint=hint), (aura,))
                self.assertEqual(cast._branch_prices(*args, False, masked=True, ignore=False, hint=hint), (normal,))
            permission.side_effect = None
            permission.return_value = None, ()
            self.assertEqual(cast._branch_prices(*args, False, masked=False, ignore=False), (normal,))

    def test_delegation(self):
        source = NS(ref="card:1", logical_object_id="v1")
        req = cast.CastProposalRequest.from_submission("A", {"card": source.ref})
        steps = (("modes", False), ("modes", True), ("targets", True))
        role = cast.AnnouncementRole.begin(req, source, "d", ("B", "C"), steps)
        active = ("A", "B", "C")
        with self.assertRaises(ValueError):
            replace(role, opponent="D").prompt("D")
        with self.assertRaises(ValueError):
            cast.AnnouncementRole.begin(req, source, "d", (" B",), steps)
        for seat, key, value in (("A", "opponent", "C"), ("A", "modes", ["one"]),
                                 ("C", "modes", ["two"]), ("C", "targets", ["A"])):
            role = role.answer(seat, role.cursor, active, key, value)
        host = NS(active_seats=active, pending_announcement=lambda *_: (role, "d"))
        bound = cast.bind_announcement(host, req, source, cast.CastProposalError)
        self.assertEqual(bound.modes, ("one", "two"))
        self.assertEqual(bound.response()["targets"], ["A"])
        host.active_seats = ("A", "B")
        with self.assertRaises(cast.CastProposalError):
            cast.bind_announcement(host, req, source, cast.CastProposalError)
