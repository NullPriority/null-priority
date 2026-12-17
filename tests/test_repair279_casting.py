from dataclasses import replace
from types import SimpleNamespace as NS
import unittest

import test_casting_spells_rules as fixture
from quorune.rules.casting import commit, proposal as cast
from quorune.record import authoritative_state_hash


class CastingTests(unittest.TestCase):
    setUpClass = classmethod(fixture.CastingSpellRuleTests.setUpClass.__func__)
    tearDownClass = classmethod(fixture.CastingSpellRuleTests.tearDownClass.__func__)
    make_session = fixture.CastingSpellRuleTests.make_session

    def test_locked_proposal(self):
        session = self.make_session(60107)
        engine = session.engine
        ring = fixture.CastingSpellRuleTests.card(session, "A", "Sol Ring")
        engine.move_card(ring.object_id, "hand", log=False)
        engine.state.players["A"].mana_pool["C"] = 1
        req = cast.CastProposalRequest.from_submission("A", {"card": ring.ref, "pay": "auto"})
        proposal = cast.build_cast_proposal(engine, req)
        before = authoritative_state_hash(engine.state)
        self.assertEqual(proposal.fingerprint, cast.build_cast_proposal(engine, req).fingerprint)
        commit._revalidate_cast_announcement(engine, proposal, req.response())
        for key, value in (("selected_modes", ["other"]), ("damage_allocation", {"B": 1}),
                           ("announcement_fingerprint", "")):
            details = cast.thaw_json(proposal.details)
            details[key] = value
            with self.assertRaises(cast.CastProposalError):
                commit._revalidate_cast_announcement(engine, replace(proposal, details=details), req.response())
        for change in (dict(requirements={}), dict(targets=("B",)), dict(tap_cost_refs=("other",))):
            with self.assertRaises(cast.CastProposalError):
                commit._revalidate_cast_announcement(engine, replace(proposal, **change), req.response())
        self.assertEqual(before, authoritative_state_hash(engine.state))

    def test_repair279_casting_CastingTests_placement(self):
        card = NS(object_id="o", logical_object_id="v", zone="stack")
        item = NS(controller="A", stack_id="s", card_object_id="o", semantic_key="k",
                  targets=["B"], modes=["a"], x_value=1, chosen_face=None)
        host = NS(state=NS(cards={"o": card}, stack=[item]))
        placed = commit._PlacedSpell(item, "v", "s", commit._PlacedSpell.capture(item))
        placed.validate(host, card)
        for field, value in (("modes", []), ("targets", ["C"]), ("x_value", True), ("controller", "B")):
            previous = getattr(item, field)
            setattr(item, field, value)
            with self.assertRaises(cast.CastProposalError):
                placed.validate(host, card)
            setattr(item, field, previous)

    def test_alternative(self):
        record = NS(keywords=["Bestow"])
        self.assertEqual(cast._ordinary_branch(record, None, "creature", False), (None, True))
        self.assertEqual(cast._ordinary_branch(record, object(), "creature", False), (None, False))
        self.assertEqual(cast._ordinary_branch(record, None, None, True), (True, True))
        self.assertEqual(cast._ordinary_branch(NS(), None, "blocked", True), (None, False))

    def test_private_cursor(self):
        source = NS(ref="card:1", logical_object_id="v1")
        req = cast.CastProposalRequest.from_submission("A", {"card": source.ref})
        role = cast.AnnouncementRole.begin(req, source, "d", ("B",), (("targets", True),))
        self.assertEqual(role.prompt("B"), ("targets", ()))
        self.assertIsNone(role.prompt("C"))
        for change in (dict(answers=((), ())), dict(steps=(("targets", 1),)), dict(eligible=("A", "B"))):
            with self.assertRaises(ValueError):
                replace(role, **change).prompt("B")
