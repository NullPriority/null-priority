"""Cross-zone Adventure face and name witnesses."""
import unittest

from optional_result_followup_fixture import OptionalResultFollowupFixture
from quorune.adventure import adventure_cast_permission, has_adventure_card_face
from quorune.entry_designations import resolve_entry_card_name
from quorune.record import authoritative_state_hash


NORMAL = "Merfolk Secretkeeper"
INSET = "Venture Deeper"


class AdventureFacesTests(OptionalResultFollowupFixture, unittest.TestCase):
    def test_face_changes_only_during_the_adventure_spell(self):
        game = self.session(268081)
        source = self.add(game.engine, NORMAL, zone="hand")
        self.assert_closed(game, source)
        self.ready(game, {"U": 4})

        def check(zone, name, present, absent):
            card = game.state.cards[source.object_id]
            self.assertEqual(zone, card.zone)
            data = game.engine._effective_card_data(card)
            self.assertEqual(name, data["name"])
            self.assertIn(present, data["type_line"])
            self.assertNotIn(absent, data["type_line"])
            self.assertTrue(has_adventure_card_face(game.engine.card_record(card)))
            return card

        def cast_offers():
            self.priority(game, "A")
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            return {a["face"]: a for a in actions
                    if a.get("action") == "cast" and a.get("card") == source.ref}

        check("hand", NORMAL, "Creature", "Sorcery")
        self.assertEqual({NORMAL, INSET}, set(cast_offers()))
        before = len(game.state.players["C"].zones["library"])
        self.cast_face(game, source, INSET, ["C"])
        game = self.replay(game, load=True)
        check("stack", INSET, "Sorcery", "Creature")
        self.settle(game)
        self.assertEqual(before - 4, len(game.state.players["C"].zones["library"]))
        current = check("exile", NORMAL, "Creature", "Sorcery")
        self.assertTrue(adventure_cast_permission(game.engine, "A", current))
        self.assertFalse(adventure_cast_permission(game.engine, "C", current))
        offers = cast_offers()
        self.assertEqual({NORMAL}, set(offers))
        prior = authoritative_state_hash(game.state)
        denied = game.act("pilot:A", {"action_id": offers[NORMAL]["id"],
                                     "face": INSET, "targets": ["C"], "pay": "auto"})
        self.assertFalse(denied.ok)
        self.assertEqual(prior, authoritative_state_hash(game.state))
        self.cast_face(game, source, NORMAL)
        check("stack", NORMAL, "Creature", "Sorcery")
        self.settle(game)
        game = self.replay(game, load=True)
        permanent = check("battlefield", NORMAL, "Creature", "Sorcery")
        self.assertFalse(adventure_cast_permission(game.engine, "A", permanent))

    def test_adventure_name_uses_only_its_own_type(self):
        for name, allowed, denied in ((NORMAL, "creature", "sorcery"),
                                      (INSET, "sorcery", "creature")):
            with self.subTest(name=name):
                self.assertEqual(name, resolve_entry_card_name(
                    self.db, name.lower(), nonland=True, required_types=(allowed,)))
                with self.assertRaises(ValueError):
                    resolve_entry_card_name(self.db, name, nonland=True, required_types=(denied,))
        with self.assertRaises(ValueError):
            resolve_entry_card_name(self.db, f"{NORMAL} // {INSET}", nonland=False)
