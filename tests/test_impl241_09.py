"""CR 702.103a,d. Check actual graveyard permission sources at the offer and commit."""
import unittest

import test_turn_cast_grants as grants
from quorune.record import authoritative_state_hash


class BestowPermissionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        grants.TurnCastGrantTests.setUpClass()
        cls.addClassCleanup(grants.TurnCastGrantTests.tearDownClass)

    def test_graveyard_uses_only_the_chosen_spell_type(self):
        fixture = grants.TurnCastGrantTests()
        for provider, bestowed in (("Danitha, New Benalia's Light", True), ("Karador, Ghost Chieftain", False)):
            with self.subTest(provider=provider):
                game = fixture.session(70210311)
                fixture.add(game.engine, provider)
                body = fixture.add(game.engine, "Generic Bound Body")
                dryad = fixture.add(game.engine, "Leafcrown Dryad", zone="graveyard")
                hidden = fixture.add(game.engine, "Generic Bound Growth", seat="C", zone="hand")
                fixture.prepare(game, mana={"C": 3, "G": 1})
                fixture.checkpoint(game)
                option, = fixture.grants(game, dryad)
                self.assertEqual(bestowed, "Bestow" in option["label"])
                before = authoritative_state_hash(game.state)
                rejected = game.act("pilot:A", {
                    "action_id": "cast:" + dryad.ref, "cost_option": "normal" if bestowed else "bestow",
                    "pay": "manual", "payment": {"C": 1 if bestowed else 3, "G": 1},
                    "targets": [] if bestowed else [body.ref],
                })
                self.assertFalse(rejected.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                fixture.use(game, dryad, option, {"C": 3 if bestowed else 1, "G": 1},
                            [body.ref] if bestowed else [])
                self.assertIsNone(fixture.resolve(game))
                permanent = game.state.cards[dryad.object_id]
                self.assertEqual("battlefield", permanent.zone)
                self.assertEqual(body.object_id if bestowed else None, permanent.attached_to)
                fixture.private_replay(game, hidden)

    def test_free_alternative_does_not_combine_with_bestow(self):
        fixture = grants.TurnCastGrantTests()
        game = fixture.session(70210312)
        fixture.add(game.engine, "One with the Multiverse")
        dryad = fixture.add(game.engine, "Leafcrown Dryad", zone="hand")
        fixture.add(game.engine, "Generic Bound Body")
        fixture.prepare(game, mana={"C": 3, "G": 1})
        fixture.checkpoint(game)
        options = fixture.options(game, dryad)
        self.assertIn("bestow", [option["id"] for option in options])
        free, = [option for option in options if option.get("permission_source")]
        self.assertNotIn("Bestow", free["label"])
        fixture.use(game, dryad, free)
        self.assertIsNone(fixture.resolve(game))
        permanent = game.state.cards[dryad.object_id]
        self.assertEqual("battlefield", permanent.zone)
        self.assertIsNone(permanent.attached_to)
        self.assertNotIn("bestowed", permanent.annotations)
        fixture.replay(game, load=True)
