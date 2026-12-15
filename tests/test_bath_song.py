"""Chapter III shuffles its legal targets before producing unrestricted mana."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.any_number_target_shapes import any_number_target_node_capabilities
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.library_order_shapes import OWN_GRAVEYARD_SHUFFLE_CAPABILITY
from scripts.build_test_database import build_fixture_database


class BathSongTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "bath-song.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/saga-budgeted-graveyard-return-cards.json",
            ROOT / "tests/fixtures/activated-self-transform-cards.json",
            ROOT / "tests/fixtures/bath-song-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Shuffle and mana", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def test_final_chapter_requires_ordered_untargeted_mana_and_owned_shuffle(self):
        record = self.db.lookup("The Bath Song", fuzzy=False)
        ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (node for node in ir.faces[0].nodes if node.event == "saga.chapter.3")
        order, mana = node.effects
        self.assertIn(OWN_GRAVEYARD_SHUFFLE_CAPABILITY, node.capability_dependencies)
        self.assertEqual(("shuffle", "own", "$targets"), (order["position"], order["scope"], order["cards"]))
        self.assertEqual({"op": "mana", "player": "$controller", "color": "U", "amount": 2, "source": "$source"}, mana)
        for effects in ((mana, order), ({**order, "position": "top"}, mana),
                        (order, {**mana, "player": "$target.0"})):
            self.assertFalse(any_number_target_node_capabilities(
                effects=effects, target_schema=node.target_schema, mechanic_ids=node.mechanics,
            ))
        changed = replace(record, oracle_text=record.oracle_text.replace("Add {U}{U}.", "Add {U}{U} if you control a Wizard."))
        self.assertTrue(compile_oracle_card(
            changed, capability_registry=self.registry, capability_profile="commander_review",
        ).material_residuals)

    def test_third_chapter_zero_partial_and_all_invalid_targets_replay(self):
        for announced, removed in ((0, 0), (2, 1), (1, 1)):
            with self.subTest(announced=announced, removed=removed):
                game = self.session(751200 + announced)
                source = self.add(game.engine, "The Bath Song", ref="song-source")
                source.counters["lore"] = 2
                plan = self.add(game.engine, "Contentious Plan", zone="hand")
                cremate = self.add(game.engine, "Cremate", seat="B", zone="hand")
                owned = tuple(self.add(game.engine, "Grizzly Bears", zone="graveyard", ref=f"song-own-{index}")
                              for index in range(2))
                opponent = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="song-foreign")
                game.state.players["B"].mana_pool["B"] = 1
                self.assert_closed(game, source)
                self.prepare(game, mana={"C": 1, "U": 1})
                self.checkpoint(game)
                self.cast(game, "A", plan)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                chosen = game.act("pilot:A", {"action_id": "choose", "objects": [source.ref], "plan": "PROLIFERATE"})
                self.assertTrue(chosen.ok, chosen.summary)
                self.assertEqual("semantic.target", self.resolve(game).kind)
                before = authoritative_state_hash(game.state)
                invalid = {"action_id": "choose", "targets": [opponent.ref]}
                self.assertFalse(game.act("pilot:A", invalid).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.target(game, "A", [card.ref for card in owned[:announced]])
                if removed:
                    self.cast(game, "B", cremate, [owned[0].ref])
                    self.resolve_top(game)
                game = self.replay(game, load=True)
                self.resolve_top(game)
                resolves = announced == 0 or announced > removed
                self.assertEqual(2 if resolves else 0, game.state.players["A"].mana_pool.get("U", 0))
                self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[opponent.object_id].zone)
                self.assertEqual("exile" if removed else "graveyard", game.state.cards[owned[0].object_id].zone)
                self.assertEqual("library" if announced == 2 else "graveyard", game.state.cards[owned[1].object_id].zone)
                self.replay(game, load=True)
