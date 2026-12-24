"""Rally the Ranks awaiting a native creature type designation."""

from common import keep_all, make_session, pass_current
from quorune.record import checkpoint_envelope
from test_entry_designations import EntryDesignationTests


def build_vocabulary_scene(stack):
    class VocabularyFixture(EntryDesignationTests):
        """Keep the card database alive for the duration of the game."""

    VocabularyFixture.setUpClass()
    stack.callback(VocabularyFixture.tearDownClass)
    fixture = VocabularyFixture()
    game = make_session(
        fixture.db, fixture.mishra, fixture.zimone, players=4, seed=61412001, auto_pass_empty=False
    )
    keep_all(game)
    engine = game.engine
    spell = fixture.card(game, "Rally the Ranks", "A")
    for seat in ("A", "B"):
        fixture.card(game, "Llanowar Elves", seat, "battlefield")
    fixture.card(game, "Baleful Strix", "A", "battlefield")
    fixture.card(game, "Shared Triumph", "D")
    engine.state.players["A"].mana_pool.update(C=1, W=1)
    engine.permissions.invalidate_current()
    engine.state.pending_decision = None
    engine.state.started = True
    engine.state.active_player = "A"
    engine.state.phase = "precombat_main"
    engine.state.step = "main"
    engine._grant_priority("A")
    engine.pump()
    game.initial_checkpoint = checkpoint_envelope(engine.state)
    game.commands.clear()
    game.decisions.clear()
    cast = game.act("pilot:A", {"action_id": f"cast:{spell.ref}", "pay": "auto"})
    fixture.assertTrue(cast.ok, cast.summary)
    for _ in range(12):
        if engine.state.pending_decision.kind == "replacement.order":
            break
        pass_current(game)
    fixture.assertEqual("replacement.order", engine.state.pending_decision.kind)
    return game
