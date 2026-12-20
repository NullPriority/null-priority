"""Resolve an admitted combat trigger up to its counter removal request."""

from test_modal_event_compositions import GlissaCombatModesTests


def build_distribution_scene(stack):
    class DistributionFixture(GlissaCombatModesTests):
        """Keep each registered fixture database alive for this server's lifetime."""

    DistributionFixture.setUpClass()
    stack.callback(DistributionFixture.tearDownClass)
    fixture = DistributionFixture()
    game, source = fixture.position(103007001)
    ring = fixture.add(game.engine, "Sol Ring", seat="B")
    ring.counters.update({"charge": 2, "oil": 1, "shield": 2})
    fixture.ready_attack(game, source)
    fixture.choose_mode(game, "A", "mode_3", [ring.ref])
    pending = fixture.resolve(game)
    fixture.assertEqual(("semantic.choice", ["A"]), (pending.kind, list(pending.actors)))
    return game
