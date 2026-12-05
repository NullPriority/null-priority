"""Exact mana X and simultaneous per-model copy testing with original objects."""

import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class AnnouncedPermanentMulticopyWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "multicopy.json"
        common = {"layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
                  "colors": [], "color_identity": [], "mana_cost": "{1}", "cmc": 1, "oracle_text": ""}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000903111", "name": "Mirrorworks Census",
             "type_line": "Sorcery", "mana_cost": "{X}{X}{U}", "cmc": 1,
             "colors": ["U"], "color_identity": ["U"],
             "oracle_text": "For each of X target permanents, create X tokens that are copies of that permanent."},
            {"oracle_id": "00000000-0000-4000-8000-000000904111", "name": "Forged Measuring Rod",
             "type_line": "Artifact"},
            {"oracle_id": "00000000-0000-4000-8000-000000905111", "name": "Stone Owl",
             "type_line": "Creature — Bird", "power": "2", "toughness": "3"},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        database = folder / "multicopy.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Mirrorworks Witness", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def _scene(self, seed):
        game = self.session(seed)
        spell = self.add(game.engine, "Mirrorworks Census", zone="hand")
        artifact = self.add(game.engine, "Forged Measuring Rod", seat="B")
        creature = self.add(game.engine, "Stone Owl", seat="C")
        offboard = self.add(game.engine, "Stone Owl", seat="D", zone="graveyard", ref="OFFBOARD")
        for card in (spell, artifact, creature, offboard):
            self.assert_closed(game, card)
        self.prepare(game, mana={"U": 1, "C": 4})
        self.checkpoint(game)
        return game, spell, artifact, creature, offboard

    def _submit(self, game, spell, x, refs):
        return game.act("pilot:A", {"action_id": f"cast:{spell.ref}", "x": x, "targets": list(refs), "pay": "auto"})

    def test_paid_x_is_both_exact_target_count_and_the_quantity_per_original_model(self):
        game, spell, artifact, creature, offboard = self._scene(903111)
        original = authoritative_state_hash(game.state)
        for x, refs in ((1, [artifact.ref, creature.ref]), (2, [artifact.ref]),
                        (2, [artifact.ref, artifact.ref]), (2, [offboard.ref, creature.ref])):
            with self.subTest(x=x, refs=refs):
                self.assertFalse(self._submit(game, spell, x, refs).ok)
                self.assertEqual(original, authoritative_state_hash(game.state))
        result = self._submit(game, spell, 2, [artifact.ref, creature.ref])
        self.assertTrue(result.ok, result.summary)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        copies = [card.printed_name for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertCountEqual([artifact.printed_name, artifact.printed_name, creature.printed_name, creature.printed_name], copies)
        self.replay(game, load=True)

    def test_invalidated_original_target_cannot_create_copies_and_zero_remains_legal(self):
        game, spell, artifact, creature, _ = self._scene(904111)
        result = self._submit(game, spell, 2, [artifact.ref, creature.ref])
        self.assertTrue(result.ok, result.summary)
        game.engine.move_card(artifact.object_id, "graveyard", reason="Invalidate one of the original selected slots")
        self.checkpoint(game)
        self.assertIsNone(self.resolve(game))
        copies = [card.printed_name for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertCountEqual([creature.printed_name, creature.printed_name], copies)
        self.replay(game, load=True)

        game, spell, *_ = self._scene(905111)
        result = self._submit(game, spell, 0, [])
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertFalse(any(card.is_token for card in game.state.cards.values()))

    def test_escalating_per_model_copy_count_requires_the_original_raw_descriptor(self):
        game, spell, *_ = self._scene(906111)
        program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)
        effect, = program.effects
        raw = effect["copy_batch"]
        for changed in ({**raw, "schema_version": 6}, {**raw, "printed_multiplier": 5}):
            variant = replace(program, effects=({**effect, "copy_batch": changed},))
            binding = bind_semantic_program_runtime(variant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict"], binding)
        with patch("quorune.token_copy_recipes.announced_permanent_copies_per_model", return_value=1):
            with self.assertRaises(AssertionError):
                self.test_paid_x_is_both_exact_target_count_and_the_quantity_per_original_model()
