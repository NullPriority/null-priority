"""Enter the native declare-attackers step with two independently identified blockers."""

from test_monarch_transition_sacrifice import MonarchTransitionSacrificeTests


def build_combat_scene(stack):
    class CombatFixture(MonarchTransitionSacrificeTests):
        """Keep registered card programs available for the whole game."""

    CombatFixture.setUpClass()
    stack.callback(CombatFixture.tearDownClass)
    fixture = CombatFixture()
    game = fixture.session(765001)
    attacker = fixture.add(game.engine, "Palace Sentinels", ref="attacker")
    attacker.acquired_control_turn_count = -1
    fixture.add(game.engine, "Grizzly Bears", seat="B", ref="bear")
    fixture.add(game.engine, "Darksteel Myr", seat="B", ref="myr")
    fixture.start(game, attacker)
    fixture.until(game, lambda active: active.state.pending_decision is not None
                  and active.state.pending_decision.kind == "combat.attackers")
    return game
