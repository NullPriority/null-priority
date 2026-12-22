"""CR 401.4, 400.7 and the pinned owner-order ruling."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class OwnerBottomTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        db = Path(cls.temporary.name) / "owners.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "bound-effect-program-cards.json", "fixed-public-zone-move-cards.json",
            "precons-wave2-cards.json",
        )], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Owners", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_bottom_withdrawal(self):
        self.assert_requires_capability("3dd196b6-a85a-4e3e-bb57-ec34241f8117", "zone.move.owner_bottom_batch")

    def pending(self):
        game = self.session(351234)
        spell = self.add(game.engine, "Terminus", zone="hand")
        self.assert_closed(game, spell)
        groups = {seat: [self.add(game.engine, name, seat=seat, ref=f"{seat}-{index}")
                         for index, name in enumerate(("Grizzly Bears", "Birds of Paradise"))]
                  for seat in ("B", "C")}
        game.engine.change_control(groups["B"][0].object_id, "A")
        land = self.add(game.engine, "Forest", seat="B")
        self.prepare(game, mana={"C": 4, "W": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", spell)
        self.assertEqual(["B"], self.resolve(game).actors)
        return game, groups, land

    def test_bottom_normal_action(self):
        game, groups, land = self.pending()
        libraries = {seat: list(player.zones["library"]) for seat, player in game.state.players.items()}
        for seat, cards in groups.items():
            self.assertEqual([seat], game.state.pending_decision.actors)
            if seat == "C":
                for observer in ("A", "C", "D"):
                    packet = game.packet("pilot:" + observer, full=True)
                    self.assertNotIn("orders", (packet.get("decision") or {}).get("ctx") or {})
            self.assertTrue(all(game.state.cards[c.object_id].zone == "battlefield"
                                for pair in groups.values() for c in pair))
            result = game.act("pilot:" + seat, {"action_id": "choose", "cards": [c.ref for c in reversed(cards)]})
            self.assertTrue(result.ok, result.summary)
            libraries[seat][:0] = [c.object_id for c in reversed(cards)]
        self.settle(game)
        self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
        self.assertEqual(libraries, {seat: list(p.zones["library"]) for seat, p in game.state.players.items()})
        self.replay(game, load=True)

    def test_bottom_rejection(self):
        game, groups, _ = self.pending()
        refs = [c.ref for c in groups["B"]]
        before = authoritative_state_hash(game.state)
        for seat, order in (("A", refs), ("B", refs[:1]), ("B", refs[:1] * 2),
                            ("B", [refs[0], groups["C"][0].ref])):
            self.assertFalse(game.act("pilot:" + seat, {"action_id": "choose", "cards": order}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))

    def test_bottom_rollback_replay(self):
        from quorune.errors import GameRuleError
        from quorune.zone_transitions import ZoneTransitionOwner

        game, groups, _ = self.pending()
        def choose(seat):
            return game.act("pilot:" + seat, {"action_id": "choose", "cards": [c.ref for c in groups[seat]]})

        self.assertTrue(choose("B").ok)
        self.assertEqual(["C"], game.state.pending_decision.actors)
        self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        with patch.object(ZoneTransitionOwner, "_publish_simultaneous_zone_batch",
                          side_effect=GameRuleError("late batch failure")) as publish:
            self.assertFalse(choose("C").ok)
            publish.assert_called_once()
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(choose("C").ok)
        self.settle(game)
        self.replay(game, load=True)

    def test_bottom_mutation(self):
        from quorune.rules.library_partition import commit_ordered_library_arrivals

        def reverse_arrivals(library, order, committed):
            commit_ordered_library_arrivals(library, order, committed)
            library[:len(order.members)] = reversed(library[:len(order.members)])

        with patch("quorune.zone_transitions.commit_ordered_library_arrivals", side_effect=reverse_arrivals):
            self.assert_mutation_detected(type(self)("test_bottom_normal_action"))

    def test_bottom_native_parity(self):
        from _quorune_rules_native import owner_bottom_batch
        from quorune.compiler.public_zone_move_templates import public_zone_move_effect_template

        rows = [("A", "token", True), ("C", "c", False), ("B", "b", False), ("B", "d", False)]
        seats = ("B", "C", "A")
        self.assertEqual([("B", ["b", "d"])], owner_bottom_batch(seats, rows, [])[0])
        self.assertEqual(([], ["d", "b", "c", "token"]), owner_bottom_batch(seats, rows, [["d", "b"]]))
        with self.assertRaises(ValueError):
            owner_bottom_batch(seats, rows, [["b", "c"]])
        for subject in ("all artifacts", "target creature", "all creatures you control"):
            self.assertIsNone(public_zone_move_effect_template(
                f"Put {subject} on the bottom of their owners' libraries."
            ))
