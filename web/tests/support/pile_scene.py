"""Two opaque piles with identical counts. Only A can inspect membership."""

from quorune.rules.exile_piles import ExileProvenanceKind
from test_secret_number_extremes import SecretNumberExtremesTests


def build_pile_scene(stack):
    class PileFixture(SecretNumberExtremesTests):
        """Share only the native four-player deck setup."""

    PileFixture.setUpClass()
    stack.callback(PileFixture.tearDownClass)
    fixture = PileFixture()
    game = fixture.session(4064001)
    engine = game.engine
    hand = list(game.state.players["A"].zones["hand"])
    source = hand[0]
    piles = []
    for pile_id, members in [("first", hand[1:3]), ("second", hand[3:5])]:
        key, _ = engine.exile_cards_with_provenance(
            members, source_object_id=source, pile_id=pile_id, owner="A",
            provenance_kind=ExileProvenanceKind.FACE_DOWN_PILE,
            instruction_id="fixture-private-pile-source", face_down=True, viewers=("A",),
            reason="Face-down exile pile", log=False,
        )
        piles.append(key)
    engine.begin_exile_pile_choice(
        piles=piles, chooser="B", selection_mode="random_from_pile", count=1,
        require_face_down=True, instruction_key="fixture-private-pile-selection",
    )
    fixture.checkpoint(game)
    return game
