import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from quorune.rules.combat_hit_results import bind, dependencies
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.combat_hit_results import CAST, DRAW, PREFIX, TEXT
from scripts.build_test_database import build_fixture_database
import test_combat_damage_library_access as helpers


class CombatHitResults(InheritedNativeFixture, unittest.TestCase):
    offers = helpers.CombatDamageLibraryAccessTests.offers
    accept = helpers.CombatDamageLibraryAccessTests.accept
    reject = helpers.CombatDamageLibraryAccessTests.reject

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "combat.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / name for name in (
            "precons-finish-cards.json", "additional-end-step-cards.json", "combat-damage-library-access-cards.json",
            "activated-self-transform-cards.json", "crime-cards.json", "fixed-overload-cards.json",
            "defending-player-top-library-exile-cards.json")], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Combat", [DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30)], [commander])

    def hit(self, name, key, amount):
        self.assert_requires_capability(self.db.lookup(name, fuzzy=False).oracle_id, key)
        text = next(t for t, k in TEXT.items() if k == key)
        self.assertNotIn(text.replace(PREFIX, PREFIX.replace("combat ", "")), TEXT)
        game = self.session(76430000 + amount)
        attacker = self.add(game.engine, name, ref="combat-hit")
        if key == CAST:
            forest = self.add(game.engine, "Forest")
            plains = self.add(game.engine, "Plains")
            spell = self.add(game.engine, "Grizzly Bears", zone="library", ref="hit-spell")
            land = self.add(game.engine, "Plains", zone="library", ref="hit-land")
            for obj in spell, land:
                obj.known_to.clear()
                obj.revealed_to.clear()
        attacker.acquired_control_turn_count = -1
        self.assert_closed(game, attacker)
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(attacker, "C")])
        self.until(game, lambda g: self.trigger_count(g, attacker) == 1)
        self.assertEqual(amount, game.state.stack[-1].context["amount"])
        item = game.state.stack[-1]
        program = game.engine.semantics.get(item.semantic_key)
        mutated = ({**program.effects[0], "count": 1}, *program.effects[1:])
        with self.assertRaises(ValueError):
            dependencies(replace(program, effects=mutated))
        context = dict(item.context, currently_resolving=True)
        with self.assertRaises(ValueError):
            bind(game.engine, replace(item, context=dict(context, combat=False)), program.effects[0])
        if key == DRAW:
            redirected = replace(item, context=dict(context, target="A"))
            self.assertEqual([("A", amount), ("A", amount)], [
                (bound["player"], bound["count"]) for raw in program.effects
                for bound in [bind(game.engine, redirected, raw)]])
        before = {s: tuple(p.zones["library"]) for s, p in game.state.players.items()}
        self.reject(game, "B", "cast:" + attacker.ref)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        for seat, ids in before.items():
            affected = seat == "A" or (key == DRAW and seat == "C")
            self.assertEqual(ids[:-amount] if affected else ids, tuple(game.state.players[seat].zones["library"]))
            if affected:
                for oid in ids[-amount:]:
                    card = game.state.cards[oid]
                    if key == DRAW:
                        self.assertEqual("hand", card.zone)
                        self.assertNotIn(card.ref, json.dumps(game.packet("pilot:B", full=True)))
                    else:
                        self.assertIn(card.ref, json.dumps(game.packet("pilot:B", full=True)))
                        self.assertEqual("exile", card.zone)
                        grant = card.annotations["temporary_play_permission"]
                        self.assertEqual(("A", False, False, True, game.state.turn_sequence),
                                         tuple(grant[k] for k in ("player", "allow_land", "without_mana_cost",
                                                                  "allow_spell", "turn_sequence")))
        if key == CAST:
            cast = "cast:" + spell.ref
            self.priority(game, "A")
            self.reject(game, "A", cast, pay="auto")
            self.until(game, lambda s: s.state.phase == "postcombat_main" and s.state.priority_player == "A")
            self.reject(game, "A", "play-land:" + land.ref)
            self.assertIn(cast, self.offers(game))
            self.accept(game, "A", cast, pay="auto")
            self.assertTrue(all(game.state.cards[o.object_id].tapped for o in (forest, plains)))
            self.resolve_top(game)
            self.assertEqual("battlefield", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_pillager(self):
        self.hit("Dream Pillager", CAST, 4)

    def test_spirit(self):
        self.hit("Diviner Spirit", DRAW, 2)
