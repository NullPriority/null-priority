import unittest
from inherited_composition_fixture import InheritedNativeFixture
from quorune.record import authoritative_state_hash


class EnergyEntryGames(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from common import ROOT
        from scripts.build_test_database import build_fixture_database
        from quorune.carddb import CardDatabase
        from pathlib import Path
        super().setUpClass()
        cls.db.close()
        fixtures = ROOT / "tests/fixtures"
        path = Path(cls.temporary.name) / "energy.sqlite3"
        build_fixture_database([fixtures / name for name in (
            "bound-effect-program-cards.json", "inherited-rule-composition-cards.json",
            "precons-finish-cards.json")], path)
        cls.db = CardDatabase(path)

    def start_entry(self, dragon):
        session = self.session(374594 + int(dragon))
        source = self.add(session.engine, "Territorial Aetherkite" if dragon else "Amped Raptor", zone="hand")
        other = self.add(session.engine, "Amped Raptor", zone="battlefield" if dragon else "library",
                         seat="B" if dragon else "A", ref="second-dinosaur")
        if not dragon:
            self.add(session.engine, "Generic Bound Plains", zone="library", ref="scan-land")
        self.assert_closed(session, source)
        self.prepare(session, mana={"R": 6})
        self.checkpoint(session)
        self.cast(session, "A", source)
        self.resolve_top(session)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertEqual(2, session.state.players["A"].energy)
        return session, source.object_id, other.object_id

    def reject(self, session, seat, **fields):
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:" + seat, {"action_id": "choose", **fields}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))

    def test_reflexive_energy_game(self):
        session, source, other = self.start_entry(True)
        self.reject(session, "B", pay=True, x=1)
        for amount in (True, 0, 3):
            self.reject(session, "A", pay=True, x=amount)
        for accept in (False, True):
            game = self.replay(session, load=True)
            result = game.act("pilot:A", {"action_id": "choose", "pay": accept, "x": 2 if accept else 0})
            self.assertTrue(result.ok, result.summary)
            self.assertEqual(0 if accept else 2, game.state.players["A"].energy)
            self.assertEqual("battlefield", game.state.cards[other].zone)
            if accept:
                child, = game.state.stack
                self.assertEqual("trigger.reflexive", child.context["event"])
                self.resolve_top(game)
                self.assertEqual("graveyard", game.state.cards[other].zone)
                self.assertEqual("battlefield", game.state.cards[source].zone)
            else:
                self.assertFalse(game.state.stack)
            self.replay(game, load=True)

    def test_nonland_energy_game(self):
        session, _, other = self.start_entry(False)
        self.reject(session, "B", choice="cast")
        self.reject(session, "A", choice="cast", cast={"cost_option": "fake"})
        context = session.packet("pilot:A", full=True)["decision"]["ctx"]
        option, = context["cast_options"]
        self.assertTrue(option["id"].startswith("energy-nonland:"))
        self.assertEqual(2, option["mana_value"])
        for choice in ("decline", "cast"):
            game = self.replay(session, load=True)
            response = {"action_id": "choose", "choice": choice}
            if choice == "cast":
                response["cast"] = {"cost_option": option["id"]}
            result = game.act("pilot:A", response)
            self.assertTrue(result.ok, result.summary)
            self.assertEqual("exile" if choice == "decline" else "stack", game.state.cards[other].zone)
            self.assertEqual(2 if choice == "decline" else 0, game.state.players["A"].energy)
            if choice == "cast":
                self.assertIsNone(self.resolve(game))
                self.assertEqual(2, game.state.players["A"].energy)
            self.replay(game, load=True)

    def test_reflexive_withdrawal(self):
        self.assert_requires_capability("4f63d306-cc14-405c-8424-d8990c670c74",
                                        "trigger.entry.energy_reflexive_damage")

    def test_scan_withdrawal(self):
        self.assert_requires_capability("3ed14ea7-ee62-4604-af3b-deafb00108c3",
                                        "trigger.entry.energy_nonland_cast")
