"""Two independent Twenty-Toed Toad triggers from one declared attack."""

from test_actual_card_play_and_fixed_cleanup_limit import AttackCounterHandWinTests


def build_trigger_scene(stack):
    class TriggerFixture(AttackCounterHandWinTests):
        """Keep the native card database scoped to this room."""

    TriggerFixture.setUpClass()
    stack.callback(TriggerFixture.tearDownClass)
    fixture = TriggerFixture()
    game = fixture.session(60822003)
    source = fixture.add(game.engine, fixture.original)
    other = fixture.add(game.engine, "Grizzly Bears")
    fixture.assert_closed(game, source)
    fixture.prepare(game)
    fixture.checkpoint(game)
    fixture.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
    result = game.act("pilot:A", {"action_id": "attack", "attackers": {source.ref: "B", other.ref: "C"}})
    fixture.assertTrue(result.ok, result.summary)
    fixture.assertEqual("trigger.order", game.state.pending_decision.kind)
    fixture.assertEqual(["A"], game.state.pending_decision.actors)
    return game
