"""Current source abilities with public damage and resolution-time choices."""
import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class PublicDamageLinksTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "damage.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
                                ROOT / "tests/fixtures/public-damage-links.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Damage", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_combat_recruit(self):
        game = self.session(8213)
        source = self.add(game.engine, "Lord of the Void")
        source.acquired_control_turn_count = -1
        creature = self.add(game.engine, "Cemetery Gatekeeper", seat="B", zone="library")
        self.assert_closed(game, source)
        self.prepare(game, mana={})
        self.checkpoint(game)
        self.attack(game, [(source, "B")])
        self.until(game, lambda state: self.trigger_count(state, source) == 1)
        self.resolve(game)
        self.assertEqual("battlefield", creature.zone)
        self.assertEqual("A", creature.controller)
        self.assertEqual(6, len(game.state.players["B"].zones["exile"]))
        self.replay(game)

    def test_combat_recruit_mandatory_choice_and_no_creatures(self):
        for number in (0, 2):
            with self.subTest(number=number):
                game = self.session(8250 + number)
                source = self.add(game.engine, "Lord of the Void")
                source.acquired_control_turn_count = -1
                cards = [self.add(game.engine, "Generic Bound Body", seat="B", zone="library", ref=f"hit-{i}")
                         for i in range(number)]
                self.prepare(game, mana={})
                self.checkpoint(game)
                self.attack(game, [(source, "B")])
                self.until(game, lambda state: self.trigger_count(state, source) == 1)
                decision = self.resolve(game)
                if number:
                    self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                    options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
                    self.assertEqual({c.ref for c in cards}, {row["id"] for row in options})
                    game = self.replay(game, load=True)
                    command = {"action_id": "choose", "choice": cards[1].ref}
                    self.assertFalse(game.act("pilot:B", command).ok)
                    result = game.act("pilot:A", command)
                    self.assertTrue(result.ok, result.summary)
                    self.resolve(game)
                    self.assertEqual("A", game.state.cards[cards[1].object_id].controller)
                self.assertEqual(6 if number else 7, len(game.state.players["B"].zones["exile"]))
                self.replay(game, load=True)

    def test_graveyard_retaliation(self):
        game = self.session(8214)
        source = self.add(game.engine, "Vengeful Pharaoh", seat="B", zone="graveyard")
        attacker = self.add(game.engine, "Vial Smasher the Fierce")
        attacker.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.prepare(game, mana={})
        self.checkpoint(game)
        self.attack(game, [(attacker, "B")])
        self.target(game, "B", [attacker.ref])
        self.resolve(game)
        self.assertEqual("graveyard", attacker.zone)
        self.assertEqual(source.object_id, game.state.players["B"].zones["library"][-1])
        self.replay(game)

    def test_paired_player_damage(self):
        game = self.session(7712)
        source = self.add(game.engine, "Sower of Discord", zone="hand")
        self.assert_closed(game, source)
        bolt = self.add(game.engine, "Lightning Bolt", zone="hand")
        self.prepare(game, mana={"B": 8, "R": 1})
        self.checkpoint(game)
        self.cast(game, "A", source)
        choice = self.resolve(game)
        self.assertEqual("replacement.order", choice.kind)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertEqual(6, len(rows))
        key = next(row["id"] for row in rows if row["id"].endswith('["A","B"]'))
        self.assertTrue(game.act("pilot:A", {"action_id": "choose", "replacement": key}).ok)
        self.assertIsNone(self.resolve(game))
        before = [game.state.players[p].life for p in "ABCD"]
        self.cast(game, "A", bolt, ["B"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual([3, 3, 0, 0], [life - game.state.players[p].life for p, life in zip("ABCD", before)])
        self.replay(game, load=True)

    def test_damage_floor_and_return(self):
        game = self.session(7713)
        source = self.add(game.engine, "Ojer Axonil, Deepest Might // Temple of Power", ref="god")
        self.assert_closed(game, source)
        bolts = [self.add(game.engine, "Lightning Bolt", zone="hand", ref=f"bolt{i}") for i in range(3)]
        self.prepare(game, mana={"R": 8})
        self.checkpoint(game)
        life = game.state.players["B"].life
        self.cast(game, "A", bolts[0], ["B"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life - 4, game.state.players["B"].life)
        self.cast(game, "A", bolts[1], [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(3, game.state.cards[source.object_id].marked_damage)
        self.cast(game, "A", bolts[2], [source.ref])
        self.assertIsNone(self.resolve(game))
        from quorune.damage_turn_history import red_noncombat_damage
        self.assertEqual(10, red_noncombat_damage(game.state, "A"))
        returned = game.state.cards[source.object_id]
        self.assertEqual("battlefield", returned.zone)
        self.assertTrue(returned.tapped)
        self.assertEqual("Temple of Power", returned.active_face)
        self.replay(game, load=True)

    def test_temple_after_two_red_spells(self):
        game = self.session(7714)
        source = self.add(game.engine, "Ojer Axonil, Deepest Might // Temple of Power", ref="temple")
        source.active_face = "Temple of Power"
        source.acquired_control_turn_count = -1
        spells = [self.add(game.engine, "Lightning Bolt", zone="hand", ref=f"burn{i}") for i in range(2)]
        self.prepare(game, mana={"R": 8})
        self.checkpoint(game)

        def transforms():
            return [a for a in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    if a["id"].startswith("activate:temple:") and "Transform" in a["label"]]

        life = game.state.players["B"].life
        for spell in spells:
            self.assertFalse(transforms())
            self.cast(game, "A", spell, ["B"])
            self.assertIsNone(self.resolve(game))
        self.assertEqual(life - 6, game.state.players["B"].life)
        offer, = transforms()
        result = game.act("pilot:A", {"action_id": offer["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual("Ojer Axonil, Deepest Might", game.state.cards[source.object_id].active_face)
        self.replay(game, load=True)

    def test_first_spell_walker_choice(self):
        game = self.session(7715)
        self.add(game.engine, "Vial Smasher the Fierce")
        walkers = [self.add(game.engine, "Jace Beleren", seat=p, ref="walker" + p) for p in "BCD"]
        for walker in walkers:
            walker.counters["loyalty"] = 3
        body = self.add(game.engine, "Generic Bound Body", zone="hand")
        self.prepare(game, mana={"W": 2})
        self.checkpoint(game)
        self.cast(game, "A", body)
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        choices = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        seats = {row["id"] for row in choices}
        selected, = seats.intersection("BCD")
        self.assertEqual({selected, "walker" + selected}, seats)
        game = self.replay(game, load=True)
        command = {"action_id": "choose", "choice": "walker" + selected}
        self.assertFalse(game.act("pilot:" + selected, command).ok)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        for walker in walkers:
            self.assertEqual(2 if walker.controller == selected else 3,
                             game.state.cards[walker.object_id].counters["loyalty"])
        self.replay(game, load=True)

    def test_first_spell_random_opponent_only_once(self):
        game = self.session(7711)
        source = self.add(game.engine, "Vial Smasher the Fierce")
        self.assert_closed(game, source)
        spells = [self.add(game.engine, "Generic Bound Body", zone="hand", ref=str(i)) for i in range(2)]
        self.prepare(game, mana={"W": 10})
        self.checkpoint(game)
        before = [game.state.players[p].life for p in "ABCD"]
        for spell in spells:
            self.cast(game, "A", spell)
            self.assertIsNone(self.resolve(game))
        loss = [life - game.state.players[p].life for p, life in zip("ABCD", before)]
        self.assertEqual(0, loss[0])
        self.assertEqual([0, 0, self.db.lookup("Generic Bound Body").mana_value], sorted(loss[1:]))
        self.replay(game, load=True)
