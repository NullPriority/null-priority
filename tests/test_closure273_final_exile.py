import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

import test_casting_spells_rules as fixture
from quorune.cast_timing import ActionWindow
from quorune.rules.casting import commit
from quorune.rules.casting.source_placement import revalidate_cast_source


class Exile(unittest.TestCase):
    def test_closure273_final_exile_Exile_resolution(self):
        live = NS(zone="exile", object_id="c", logical_object_id="v1", face_down=True,
                  known_to={"A"}, revealed_to=set(), annotations={}, owner="A", object_kind="card")
        stale = NS(**dict(vars(live), face_down=False))
        host = NS(state=NS(cards={"c": live}), semantics={}, card_record=lambda c: "record",
                  seats=list("ABCD"))
        proposal = NS(origin="exile", object_id="c", card_ref="ref", semantic_key="key", seat="A")
        details = {"during_resolution": True}
        for candidate, actor in ((stale, "B"), (live, "C"), (stale, "A")):
            host._resolve_object = lambda *a, **kw: candidate
            proposal.seat = actor
            with self.assertRaises(commit.CastProposalError):
                revalidate_cast_source(host, proposal, details, {})
            self.assertTrue(live.face_down)
        host._resolve_object = lambda *a, **kw: live
        source, _, _ = revalidate_cast_source(host, proposal, details, {})
        self.assertIs(source, live)
        commit._reveal_cast_source(host, source, details)
        self.assertFalse(live.face_down)


class Window(unittest.TestCase):
    setUpClass = classmethod(fixture.CastingSpellRuleTests.setUpClass.__func__)
    tearDownClass = classmethod(fixture.CastingSpellRuleTests.tearDownClass.__func__)
    make_session = fixture.CastingSpellRuleTests.make_session
    card = staticmethod(fixture.CastingSpellRuleTests.card)

    def test_event(self):
        session = self.make_session(60101)
        engine = session.engine
        island = self.card(session, "A", "Island")
        ring = self.card(session, "A", "Sol Ring")
        engine.move_card(island.object_id, "battlefield", controller="A", log=False)
        engine.move_card(ring.object_id, "hand", log=False)
        engine._issue_priority("A")
        capability = engine.permissions.capability_for("pilot:A")
        expected = ActionWindow.capture(engine.state, "A")
        with patch.object(engine, "_log", wraps=engine._log) as log:
            result = engine.try_submit(token=capability.token, principal="pilot:A",
                                       action="cast", payload={"card": ring.ref, "pay": "auto"})
        self.assertTrue(result.ok)
        event, = [call.args[3] for call in log.call_args_list if call.args[1:2] == ("stack.cast",)]
        self.assertEqual(expected, ActionWindow.from_dict(event["action_window"]))
        self.assertFalse(ActionWindow.capture(engine.state, "A").empty_own_main)
