"""Original damage-threshold trigger and gameplay replay witnesses."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.damage_permanent_event_bindings import damage_permanent_binding_spec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


_LOOKOUT = "Whenever a source you control deals 6 or more damage to a player, draw a card."


class CommittedDamageThresholdWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "shieldback-lookout.json"
        common = {"mana_cost": "{R}", "cmc": 1, "colors": ["R"], "color_identity": ["R"],
                  "layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"}}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000901169", "name": "Shieldback Lookout",
             "type_line": "Creature — Scout", "power": "2", "toughness": "4", "oracle_text": _LOOKOUT},
            {"oracle_id": "00000000-0000-4000-8000-000000901170", "name": "Signal Flash",
             "type_line": "Instant", "oracle_text": "This spell deals 4 damage to any target."},
            {"oracle_id": "00000000-0000-4000-8000-000000901171", "name": "Signal Flare",
             "type_line": "Instant", "oracle_text": "This spell deals 6 damage to any target."},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        path = folder / "shieldback-lookout.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Shieldback Lookout", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_requires_an_actual_damaging_source_controller_a_player_and_the_inclusive_threshold(self):
        binding = damage_permanent_binding_spec(_LOOKOUT, card_name="Shieldback Lookout")
        self.assertIsNotNone(binding)
        self.assertEqual("damage.dealt", binding.event)
        self.assertEqual({"all": [
            {"field": "source_controller", "op": "eq", "value": "$source.controller"},
            {"field": "target_kind", "op": "eq", "value": "player"},
            {"field": "amount", "op": "gte", "value": 6},
        ]}, binding.condition)
        self.assertIsNone(damage_permanent_binding_spec(
            _LOOKOUT.replace("a source you control", "every source"), card_name="Shieldback Lookout",
        ))

    def test_only_the_qualifying_committed_damage_event_draws_and_replays(self):
        game = self.session(901169)
        source = self.add(game.engine, "Shieldback Lookout")
        four = self.add(game.engine, "Signal Flash", zone="hand", ref="BELOW-DAMAGE-THRESHOLD")
        foreign = self.add(game.engine, "Signal Flare", seat="B", zone="hand", ref="OPPONENT-DAMAGE-SOURCE")
        creature = self.add(game.engine, "Signal Flare", zone="hand", ref="CREATURE-DAMAGE-ONLY")
        positive = self.add(game.engine, "Signal Flare", zone="hand", ref="QUALIFYING-PLAYER-DAMAGE")
        recipient = self.add(game.engine, "Generic Bound Body", seat="C", ref="DAMAGE-RECIPIENT-CREATURE")
        self.assert_closed(game, source)
        self.prepare(game, mana={"R": 3})
        game.state.players["B"].mana_pool["R"] = 1
        self.checkpoint(game)
        for actor, spell, target, expected_draws in (
            ("A", four, "B", 0), ("B", foreign, "A", 0),
            ("A", creature, recipient.ref, 0), ("A", positive, "B", 1),
        ):
            with self.subTest(actor=actor, target=target, expected_draws=expected_draws):
                before = len(game.state.players["A"].zones["hand"])
                self.cast(game, actor, spell, [target])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before - int(actor == "A") + expected_draws,
                                 len(game.state.players["A"].zones["hand"]))
        self.assertEqual("graveyard", game.state.cards[recipient.object_id].zone)
        self.replay(game, load=True)

    def test_mutation_changing_the_committed_amount_changes_below_threshold_draws(self):
        from quorune.damage import DamageEvent

        game = self.session(901422)
        source = self.add(game.engine, "Shieldback Lookout")
        spell = self.add(game.engine, "Signal Flash", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"R": 1})
        original = DamageEvent.semantic_context
        counted = []

        def force_threshold(event):
            data = original(event)
            if data["amount"] == 4 and data["target_kind"] == "player" and data["source_controller"] == "A":
                counted.append(data["source"])
                data["amount"] = 6
            return data

        hand_before = len(game.state.players["A"].zones["hand"])
        life_before = game.state.players["B"].life
        self.cast(game, "A", spell, ["B"])
        with patch.object(DamageEvent, "semantic_context", force_threshold):
            self.assertIsNone(self.resolve(game))
        self.assertTrue(counted)
        self.assertEqual(life_before - 4, game.state.players["B"].life)
        self.assertEqual(hand_before, len(game.state.players["A"].zones["hand"]))
