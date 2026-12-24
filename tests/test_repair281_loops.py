import unittest
from types import SimpleNamespace as NS

from quorune.errors import GameRuleError
from quorune.mandatory_loop_model import MandatoryLinkedLoopWatch, RECEIVED_DAMAGE_LOOP_FAMILY
from quorune.trigger_targeting import _linked_controllers, record_linked_loop_decision
from tests import test_linked_exile_return as linked
from tests import test_repair274_integrated_result as results


class LoopTests(unittest.TestCase):
    def test_interrupt(self):
        watch, _ = MandatoryLinkedLoopWatch(schema_version=2).observe(
            "a" * 64, "S1", family=RECEIVED_DAMAGE_LOOP_FAMILY,
        )
        for decision in (NS(kind="priority", responses={}),
                         NS(kind="priority", responses={"B": None}),
                         NS(kind="semantic.target", continuation={"selection": {"stack_ref": "S1"}}),
                         NS(kind="optional")):
            state = NS(mandatory_linked_loop=watch)
            record_linked_loop_decision(state, decision)
            self.assertEqual(watch.cleared(), state.mandatory_linked_loop)

    def test_ring(self):
        fixture = linked.LinkedAbilityExileNativeTests()
        fixture.setUpClass()
        self.addCleanup(fixture.temporary.cleanup)
        self.addCleanup(fixture.db.close)
        session, _, _ = fixture.linked_loop("Oblivion Ring", 104040177)
        fixture.advance_linked_loop(session)
        game = session.engine
        idle = fixture.add(game, "Oblivion Ring", seat="D", zone="exile", ref="idle-ring")
        participants = {c.object_id: c for c in session.state.cards.values()
                        if c.ref in {"loop-holder", "loop-held", "loop-entrant", idle.ref}}
        item = session.state.stack[0]
        schema = {"legal_refs": ["loop-holder"]}
        self.assertEqual(("C", "B", "A"), _linked_controllers(game, item, schema, participants))
        held = next(c for c in participants.values() if c.ref == "loop-held")
        del participants[held.object_id]
        with self.assertRaises(GameRuleError):
            _linked_controllers(game, item, schema, participants)

    def test_repair281_loops_LoopTests_departure(self):
        fixture = results.ResultIntegrationTests()
        game = fixture.engine(True)
        game._eliminate_players(["B"], reason="conceded")
        fixture.apply_result(game, result="draw")
        self.assertEqual(tuple("CDE"), tuple(game.active_seats))
        self.assertFalse(game.state.game_over)
