import scenario_protocol_fixture as scenario
import unittest
import test_private_opponent_top_exile as fixtures
from dataclasses import replace
from inherited_composition_fixture import InheritedNativeFixture
from quorune.record import authoritative_state_hash
from quorune.rules.private_opponent_top_exile import FIELD, current_private_top_exile_permission
from test_private_opponent_top_exile import PRIVATE_ADVENTURE


class PrivateOpponentTopExileTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(fixtures.PrivateOpponentTopExileTests.setUpClass.__func__)
    top = fixtures.PrivateOpponentTopExileTests.top
    assert_private_batch = fixtures.PrivateOpponentTopExileTests.assert_private_batch
    actions = fixtures.PrivateOpponentTopExileTests.actions
    cast_face = fixtures.PrivateOpponentTopExileTests.cast_face

    def test_face_down_play_requires_current_viewer_across_private_grants(self):
        from quorune.rules.private_opponent_top_exile import (
            controller_private_top_exile_play_permission, private_top_exile_viewer,
        )

        game = self.session(60130601)
        adventure = self.add(game.engine, PRIVATE_ADVENTURE, zone="hand")
        spell = self.top(game, "Shock", "A", "viewer-spell")
        land = self.top(game, "Mountain", "A", "viewer-land")
        game.state.players["A"].zones["library"][-2:] = [spell.object_id, land.object_id]
        scenario.prepare_checkpoint(self, game, mana={"C": 7, "R": 4})
        self.cast_face(game, adventure, "Flameshape")
        self.settle(game)
        self.assert_private_batch(game, (land, spell))
        current = game.state.cards[spell.object_id]
        self.assertEqual("A", private_top_exile_viewer(game.state, current))
        self.assertIsNone(controller_private_top_exile_play_permission(game.engine, "A", current))
        self.cast_face(game, adventure, "Gandalf, Goblins' Bane")
        self.settle(game)
        game = self.replay(game, load=True)
        current = game.state.cards[spell.object_id]
        self.assertTrue(current.face_down)
        self.assertIn("cast:" + current.ref, self.actions(game))
        before = authoritative_state_hash(game.state)

        for version in (1, 2, 3, 4):
            with self.subTest(version=version):
                raw = dict(current.annotations[FIELD])
                if version != 3:
                    raw.pop("controlled_subtype")
                    raw["schema_version"] = version
                candidate = replace(current, owner="B" if version == 1 else "A", annotations={FIELD: raw})

                def permission(card):
                    if version == 3:
                        return controller_private_top_exile_play_permission(game.engine, "A", card)
                    return current_private_top_exile_permission(game.state, "A", card)

                self.assertEqual("A", private_top_exile_viewer(game.state, candidate))
                self.assertTrue(permission(candidate)["allow_spell"])
                for invalid in (
                    replace(candidate, known_to=[]),
                    replace(candidate, known_to=["B"]),
                    replace(candidate, known_to=["A", "B"]),
                    replace(candidate, known_to="A"),
                    replace(candidate, annotations={FIELD: {**raw, "identity": "stale"}}),
                    replace(candidate, annotations={FIELD: {**raw, "viewer": "B"}}),
                    replace(candidate, annotations={FIELD: {**raw, "schema_version": True}}),
                ):
                    self.assertIsNone(private_top_exile_viewer(game.state, invalid))
                    self.assertIsNone(permission(invalid))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast(game, "A", spell, ["B"])
        self.assertEqual("stack", game.state.cards[spell.object_id].zone)
        self.assertIsNone(private_top_exile_viewer(game.state, game.state.cards[spell.object_id]))
        self.replay(game, load=True)
