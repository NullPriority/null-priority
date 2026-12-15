"""Live type and combat predicates for one target, a power source, or a sacrifice choice."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class TypedLandAndFlyingTargetsTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "qualified.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/independent-target-clause-cards.json",
            ROOT / "tests/fixtures/typed-land-and-flying-targets.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Qualified targets", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def reject(self, game, seat, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_land_name_and_current_flying_and_attacking_predicates_are_bounded(self):
        opts = dict(capability_registry=self.registry, capability_profile="commander_review")
        for name, old, new in (
            ("Wake of Destruction", "other lands", "other permanents"),
            ("Wing Puncture", "with flying", "with flying or reach"),
            ("Wing Shards", "attacking creature", "attacking or blocking creature"),
        ):
            card = self.db.lookup(name)
            ir = compile_oracle_card(card, **opts)
            self.assertEqual("exact", ir.status, ir.material_residuals)
            changed = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(changed, **opts).status)

    def test_destroy_all_current_lands_with_one_name(self):
        game = self.session(60834000)
        spell = self.add(game.engine, "Wake of Destruction", zone="hand")
        first = self.add(game.engine, "Island", seat="B", ref="first")
        other = self.add(game.engine, "Island", seat="C", ref="second")
        forest = self.add(game.engine, "Forest", seat="D")
        body = self.add(game.engine, "Grizzly Bears", seat="D")
        self.assert_closed(game, spell)
        self.prepare(game, mana={"R": 3, "C": 3})
        self.checkpoint(game)
        self.reject(game, "A", {"action_id": "cast:" + spell.ref, "targets": [body.ref], "pay": "auto"})
        self.cast(game, "A", spell, [first.ref])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["graveyard", "graveyard", "battlefield"], [
            game.state.cards[card.object_id].zone for card in (first, other, forest)
        ])
        self.replay(game, load=True)

    def test_source_must_be_controlled_and_only_current_flying_target_takes_damage(self):
        for blink in (False, True):
            with self.subTest(blink=blink):
                game = self.session(60834010 + blink)
                spell = self.add(game.engine, "Wing Puncture", zone="hand")
                fighter = self.add(game.engine, "Grizzly Bears", ref="fighter")
                drake = self.add(game.engine, "Wind Drake", seat="B")
                ground = self.add(game.engine, "Grizzly Bears", seat="C", ref="ground")
                response = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
                self.add(game.engine, "Plains", seat="B")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"G": 1})
                self.checkpoint(game)
                for targets in ([fighter.ref, ground.ref], [ground.ref, drake.ref]):
                    self.reject(game, "A", {"action_id": "cast:" + spell.ref, "targets": targets, "pay": "auto"})
                self.cast(game, "A", spell, [fighter.ref, drake.ref])
                if blink:
                    self.cast(game, "B", response, [drake.ref])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield", game.state.cards[fighter.object_id].zone)
                self.assertEqual("battlefield" if blink else "graveyard", game.state.cards[drake.object_id].zone)
                self.replay(game, load=True)

    def test_sacrifice_only_attackers_and_retarget_storm_copy_to_empty_player(self):
        for storm in (False, True):
            with self.subTest(storm=storm):
                game = self.session(60834020 + storm)
                spell = self.add(game.engine, "Wing Shards", zone="hand")
                first, second, idle = [self.add(game.engine, "Grizzly Bears", ref=f"bear-{i}") for i in range(3)]
                for card in (first, second, idle):
                    card.acquired_control_turn_count = -1
                for i in range(3):
                    self.add(game.engine, "Plains", ref=f"mana-{i}")
                prior = self.add(game.engine, "Phyrexian Walker", zone="hand")
                self.assert_closed(game, spell)
                self.prepare(game, mana={})
                self.checkpoint(game)
                if storm:
                    self.cast(game, "A", prior)
                    self.assertIsNone(self.resolve(game))
                self.attack(game, [(first, "B"), (second, "B")])
                self.cast(game, "A", spell, ["A"])
                if storm:
                    self.assertEqual("semantic.storm", self.resolve(game).kind)
                    command = {"action_id": "choose", "copy_targets": [["B"]]}
                    self.reject(game, "C", command)
                    result = game.act("pilot:A", command)
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual(["B"], list(game.state.stack[-1].targets))
                    self.resolve_top(game)
                    self.assertEqual("battlefield", game.state.cards[first.object_id].zone)
                self.assertEqual("choice.apnap", self.resolve(game).kind)
                game = self.replay(game, load=True)
                self.reject(game, "A", {"action_id": "choose", "cards": [idle.ref]})
                self.reject(game, "A", {"action_id": "choose", "cards": []})
                result = game.act("pilot:A", {"action_id": "choose", "cards": [first.ref]})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("graveyard", game.state.cards[first.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[second.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[idle.object_id].zone)
                self.replay(game, load=True)
