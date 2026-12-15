from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.native_rules import native
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.target_player_query_amounts import TARGET_CREATURE_LOSS_WIPE_CAPABILITY, target_player_query_node_capabilities
from scripts.build_test_database import build_fixture_database


class TargetCreatureCountWipeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "target-creature-count-wipe.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/target-creature-count-wipe-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Opponent creature count then creature wipe", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_native_original_requires_its_opponent_count_before_the_wipe(self):
        record = self.db.lookup("Villainous Wrath", fuzzy=False)
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                spell, = ir.faces[0].nodes
                self.assertIn(TARGET_CREATURE_LOSS_WIPE_CAPABILITY, spell.capability_dependencies)
                self.assertEqual("opponent", spell.target_schema["player_relation"])
                self.assertFalse(target_player_query_node_capabilities(
                    effects=tuple(reversed(spell.effects)), target_schema=spell.target_schema,
                ))
                with patch.object(native, "DestructionCompiler", wraps=native.DestructionCompiler) as owner:
                    owner.is_target_creature_count_loss_then_wipe.return_value = False
                    self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_actual_target_life_loss_uses_pre_wipe_creatures_after_a_response(self):
        for initial_targets in (3, 1):
            with self.subTest(initial_target_creatures=initial_targets):
                game = self.session(38000010 + initial_targets)
                spell = self.add(game.engine, "Villainous Wrath", zone="hand")
                opponent_creatures = tuple(self.add(game.engine, "Grizzly Bears", seat="B", ref=f"wrath-target-{i}")
                                           for i in range(initial_targets))
                other = self.add(game.engine, "Grizzly Bears", seat="C", ref="wrath-other")
                protected = self.add(game.engine, "Darksteel Myr", ref="wrath-indestructible")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                self.assert_closed(game, spell)
                self.prepare(game, mana={"C": 8, "B": 3})
                game.state.players["B"].mana_pool["U"] = 1
                self.checkpoint(game)
                initial_life = {seat: game.state.players[seat].life for seat in "ABCD"}

                self.cast(game, "A", spell, ["B"])
                self.cast(game, "B", bounce, [opponent_creatures[0].ref])
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[opponent_creatures[0].object_id].zone)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                self.assertEqual(initial_life["B"] - (initial_targets - 1), game.state.players["B"].life)
                self.assertTrue(all(game.state.players[seat].life == initial_life[seat] for seat in "ACD"))
                for card in (*opponent_creatures[1:], other):
                    self.assertEqual("graveyard", game.state.cards[card.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[protected.object_id].zone)
                self.replay(game, load=True)
