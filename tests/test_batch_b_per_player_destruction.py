"""Original compiler, authority, gameplay, and replay witnesses for distinct opposing targets."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.per_player_target_sets import per_player_target_set_template
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.per_player_target_sets import per_player_target_node_capabilities
from scripts.build_test_database import build_fixture_database


_TRIBUNAL = "For any number of opponents, destroy target nonland permanent that opponent controls."


class OpposingControllerDestructionWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "borough-tribunal.json"
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [], "cards": [{
            "oracle_id": "00000000-0000-4000-8000-000000901121", "name": "Borough Tribunal",
            "mana_cost": "{W}", "cmc": 1, "type_line": "Instant", "oracle_text": _TRIBUNAL,
            "colors": ["W"], "color_identity": ["W"], "released_at": "2026-01-01",
            "layout": "normal", "legalities": {"commander": "legal"},
        }]}), encoding="utf-8")
        path = folder / "borough-tribunal.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
                                fixtures / "event-player-subject-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Borough Tribunal", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def test_opponent_subset_syntax_reuses_the_original_per_controller_authority(self):
        lowered = per_player_target_set_template(_TRIBUNAL)
        incumbent = per_player_target_set_template(
            "For each opponent, destroy up to one target nonland permanent that player controls."
        )
        self.assertIsNotNone(lowered)
        self.assertEqual(incumbent, lowered)
        _, effects, schema, mechanics = lowered
        self.assertTrue(schema["retain_controller"])
        self.assertTrue(schema["distinct_controllers"])
        self.assertEqual("opponent", schema["controller_relation"])
        self.assertIn("target.set.one_per_player", per_player_target_node_capabilities(
            effects=effects, target_schema=schema, mechanic_ids=mechanics,
        ))
        self.assertIsNone(per_player_target_set_template(_TRIBUNAL.replace("that opponent", "you")))

    def test_two_targets_from_one_opponent_are_denied_and_changed_controller_is_revalidated(self):
        game = self.session(901121)
        empty = self.add(game.engine, "Borough Tribunal", zone="hand", ref="EMPTY-TRIBUNAL")
        spell = self.add(game.engine, "Borough Tribunal", zone="hand", ref="PAIR-TRIBUNAL")
        changed = self.add(game.engine, "Generic Bound Body", seat="B", ref="CHANGED-OPPONENT")
        duplicate = self.add(game.engine, "Generic Bound Body", seat="B", ref="SAME-OPPONENT")
        still_legal = self.add(game.engine, "Generic Bound Body", seat="C", ref="DISTINCT-OPPONENT")
        response = self.add(game.engine, "Generic Event Subject Control", seat="D", zone="hand")
        self.assert_closed(game, spell)
        self.prepare(game, mana={"W": 2})
        game.state.players["D"].mana_pool["W"] = 1
        self.checkpoint(game)
        self.cast(game, "A", empty)
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        before = authoritative_state_hash(game.state)
        rejected = game.act("pilot:A", {"action_id": "cast:" + spell.ref,
            "targets": [changed.ref, duplicate.ref], "pay": "auto"})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

        self.cast(game, "A", spell, [changed.ref, still_legal.ref])
        self.cast(game, "D", response, [changed.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("battlefield", "D"), (game.state.cards[changed.object_id].zone,
                                               game.state.cards[changed.object_id].controller))
        self.assertEqual("graveyard", game.state.cards[still_legal.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[duplicate.object_id].zone)
        self.replay(game, load=True)

    def test_mutation_dropping_retained_controller_destroys_the_changed_target(self):
        with patch("quorune.selection.target_validation.target_controller_matches_snapshot", return_value=True) as changed:
            with self.assertRaisesRegex(AssertionError, "graveyard"):
                self.test_two_targets_from_one_opponent_are_denied_and_changed_controller_is_revalidated()
        self.assertGreater(changed.call_count, 0)
