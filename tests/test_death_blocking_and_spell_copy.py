from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from dataclasses import replace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class DeathBlockingAndSpellCopyTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "death-blocking-and-spell-copy.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/legendary-coattacker-draw-cards.json",
            ROOT / "tests/fixtures/actual-mana-spent-library-selection-cards.json",
            ROOT / "tests/fixtures/second-ability-resolution-draw-cards.json",
            ROOT / "tests/fixtures/death-blocking-and-spell-copy-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Death and spell actions", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_unknown_combat_history_and_unbound_action_recipients_do_not_compile(self):
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        for name, before, after in (
            ("Guildsworn Prowler", "wasn't blocking", "hadn't blocked this turn"),
            ("Mage Hunter", "an opponent", "a player"),
            ("Mage Hunter", "they lose", "you lose"),
        ):
            with self.subTest(after=after):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                changed = replace(record, oracle_text=record.oracle_text.replace(before, after))
                self.assertTrue(compile_oracle_card(changed, **options).material_residuals)

    def test_lethal_damage_reads_the_departed_creatures_blocking_state(self):
        for blocking in (False, True):
            with self.subTest(blocking=blocking):
                game = self.session(491506 + int(blocking))
                seat = "B" if blocking else "A"
                source = self.add(game.engine, "Guildsworn Prowler", seat=seat)
                bear = self.add(game.engine, "Grizzly Bears", seat="A" if blocking else "B")
                attacker, blocker = (bear, source) if blocking else (source, bear)
                attacker.acquired_control_turn_count = -1
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                before = len(game.state.players[seat].draw_history)
                self.attack(game, [(attacker, "B")])
                self.until(game, lambda s: s.state.pending_decision is not None
                           and s.state.pending_decision.kind == "combat.blockers")
                result = game.act("pilot:B", {"action_id": "block", "blocks": {blocker.ref: attacker.ref}})
                self.assertTrue(result.ok, result.summary)
                self.until(game, lambda s: s.state.cards[source.object_id].zone == "graveyard")
                self.assertEqual(int(not blocking), self.trigger_count(game, source))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before + int(not blocking), len(game.state.players[seat].draw_history))
                self.replay(game, load=True)

    def test_controller_cast_is_excluded_but_opponents_twincast_and_copy_each_lose_life(self):
        game = self.session(491508)
        source = self.add(game.engine, "Mage Hunter")
        spell = self.add(game.engine, "Hop to It", zone="hand")
        twincast = self.add(game.engine, "Twincast", zone="hand", seat="B")
        for card in (source, spell, twincast):
            self.assert_closed(game, card)
        self.prepare(game, mana={"W": 3})
        game.state.players["B"].mana_pool["U"] = 2
        self.checkpoint(game)
        before = {seat: game.state.players[seat].life for seat in "ABCD"}
        self.cast(game, "A", spell)
        self.assertEqual(0, self.trigger_count(game, source))
        self.cast_for(game, "B", twincast, [game.state.stack[-1].ref])
        self.assertEqual(1, self.trigger_count(game, source))
        self.resolve_top(game)
        self.assertEqual(before["B"] - 1, game.state.players["B"].life)
        self.resolve_top(game)
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertEqual("spell_copy", game.state.stack[-2].kind)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({**before, "B": before["B"] - 2}, {seat: game.state.players[seat].life for seat in "ABCD"})
        self.replay(game, load=True)
