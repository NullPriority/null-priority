"""Attack-trigger damage uses the declared creature's actual recipient."""

import tempfile
import unittest
from pathlib import Path

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class DeclaredAttackRecipientDamageTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "declared-attack-recipient-damage.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "declared-attack-recipient-damage-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Declared attack recipient damage", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_each_attacker_uses_its_own_recipient_even_above_two_power(self):
        game = self.session(60367951)
        source = self.add(game.engine, "Hellrider")
        other = self.add(game.engine, "Grizzly Bears")
        other.counters["+1/+1"] = 2
        walker = self.add(game.engine, "Jace Beleren", seat="C")
        walker.counters["loyalty"] = 3
        for creature in (source, other):
            creature.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(source, "B"), (other, walker.ref)])
        self.assertEqual(2, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertEqual([39, 40, 40], [game.state.players[s].life for s in "BCD"])
        self.assertEqual(2, game.state.cards[walker.object_id].counters["loyalty"])
        self.replay(game, load=True)

    def test_only_an_attacking_equipped_creature_can_receive_menace(self):
        from quorune.attachments import attach_objects

        game = self.session(60367952)
        source = self.add(game.engine, "Item Shopkeep")
        first, other, idle = [self.add(game.engine, "Grizzly Bears", ref=label)
                              for label in ("first", "second", "idle")]
        for bearer in (first, idle):
            equipment = self.add(game.engine, "Short Sword", ref="sword-" + bearer.ref)
            attach_objects(game.state.cards, equipment, bearer, source_timestamp=game.engine._next_zone_timestamp())
        first.acquired_control_turn_count = other.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(first, "B"), (other, "B")])
        self.until(game, lambda s: s.state.pending_decision.kind == "semantic.target")
        for wrong in (other, idle):
            self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [wrong.ref]}).ok)
        self.target(game, "A", [first.ref])
        self.assertIsNone(self.resolve(game))
        self.assertIn("menace", game.engine._combat_keywords(game.state.cards[first.object_id]))
        self.replay(game, load=True)

    def test_noncreature_and_ordinal_cast_results_are_independent(self):
        game = self.session(60367953)
        machine = self.add(game.engine, "Machine Man, Model X-51")
        pet = self.add(game.engine, "Infernal Pet")
        first = self.add(game.engine, "Ornithopter", zone="hand")
        second = self.add(game.engine, "Sol Ring", zone="hand")
        for observer in (machine, pet):
            self.assert_closed(game, observer)
        self.prepare(game, mana={"C": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", first)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(any(game.state.cards[obj.object_id].counters for obj in (machine, pet)))
        self.cast_for(game, "A", second)
        self.until(game, lambda s: s.state.pending_decision.kind == "priority")
        self.assertIsNone(self.resolve(game))
        for observer in (machine, pet):
            current = game.state.cards[observer.object_id]
            self.assertEqual(1, current.counters["+1/+1"])
            self.assertIn("flying", game.engine._combat_keywords(current))
        self.replay(game, load=True)

    def test_dragon_or_noncreature_spell_checks_the_stack_not_the_adventure(self):
        game = self.session(60367954)
        source = self.add(game.engine, "Runescale Stormbrood")
        dragon = self.add(game.engine, "Dragon Hatchling", zone="hand")
        spell = self.add(game.engine, "Sol Ring", zone="hand")
        artifact_creature = self.add(game.engine, "Memnite", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 2, "R": 1})
        self.checkpoint(game)
        power = game.engine._numeric_stat(source.object_id, "power")
        for card, increase in ((artifact_creature, 0), (dragon, 2), (spell, 4)):
            self.cast_for(game, "A", card)
            self.assertIsNone(self.resolve(game))
            self.assertEqual(power + increase, game.engine._numeric_stat(source.object_id, "power"))
        self.replay(game, load=True)

    def test_cascade_observers_use_the_spell_keyword_and_the_original_graveyard_card(self):
        game = self.session(60367955)
        observer = self.add(game.engine, "The First Doctor")
        phoenix = self.add(game.engine, "Aurora Phoenix", zone="graveyard")
        for card in (observer, phoenix):
            self.assert_closed(game, card)
        spell = self.add(game.engine, "Shardless Agent", zone="hand")
        self.prepare(game, mana={"G": 1, "U": 1, "C": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", spell)
        self.target(game, "A", [observer.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, game.state.cards[observer.object_id].counters["+1/+1"])
        self.assertEqual("hand", game.state.cards[phoenix.object_id].zone)
        self.replay(game, load=True)

    def test_raid_bombardment_keeps_departed_attacker_recipient_and_hits_the_original_walker(self):
        game = self.session(60367950)
        source = self.add(game.engine, "Raid Bombardment")
        departed = self.add(game.engine, "Grizzly Bears", ref="departing-attacker")
        remains = self.add(game.engine, "Grizzly Bears", ref="walker-attacker")
        large = self.add(game.engine, "Generic Bound Body", ref="large-attacker")
        walker = self.add(game.engine, "Jace Beleren", seat="C")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        walker.counters["loyalty"] = 3
        large.counters["+1/+1"] = 1
        for card in (departed, remains, large):
            card.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        life = {seat: game.state.players[seat].life for seat in "BCD"}
        self.attack(game, [(departed, "B"), (remains, walker.ref), (large, "D")])
        self.assertEqual(2, self.trigger_count(game, source))
        self.cast_for(game, "B", bounce, [departed.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[departed.object_id].zone)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.resolve_top(game)
        self.assertEqual(life["B"] - 1, game.state.players["B"].life)
        self.assertEqual(life["C"], game.state.players["C"].life)
        self.assertEqual(life["D"], game.state.players["D"].life)
        self.assertEqual(2, game.state.cards[walker.object_id].counters["loyalty"])
        self.replay(game, load=True)
