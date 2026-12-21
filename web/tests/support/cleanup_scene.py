"""Nine cards in the active hand at the start of cleanup."""

from quorune.turn_step_owner import TURN_STEPS
from test_fixed_public_alternative_costs import ForceOfWillNativeTests


def build_cleanup_scene(stack):
    class CleanupFixture(ForceOfWillNativeTests):
        """Keep the fixture database open while the browser reconnects."""

    CleanupFixture.setUpClass()
    stack.callback(CleanupFixture.tearDownClass)
    fixture = CleanupFixture()
    game = fixture.session(514020)
    engine = game.engine
    for index, name in enumerate(("Force of Will", "Opt"), 91):
        fixture.add(engine, name, zone="hand", ref=f"A{index}")
    fixture.prepare(game, active="A", actor="A")
    engine.permissions.invalidate_current()
    game.state.priority_player = None
    game.state.priority_passes = []
    game.state.phase_index = TURN_STEPS.index(("ending", "cleanup"))
    engine._enter_step()
    fixture.assertEqual("cleanup.discard", game.state.pending_decision.kind)
    fixture.assertEqual(["A"], game.state.pending_decision.actors)
    fixture.assertEqual(2, game.state.pending_decision.payload_by_actor["A"]["count"])
    fixture.checkpoint(game)
    return game
