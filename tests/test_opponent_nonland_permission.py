import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.impulse_access import FREE_CAST_EXILE_INCARNATION, temporary_play_permission_is_current
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.opponent_nonland_permission import CAPABILITY, template
from scripts.build_test_database import build_fixture_database


class OpponentNonlandPermissionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        fixtures = ROOT / "tests" / "fixtures"
        path = Path(cls.temporary.name) / "targeted-nonland-exile.sqlite3"
        build_fixture_database(
            [fixtures / "bound-effect-program-cards.json", fixtures / "nicol-bolas-god-pharaoh-cards.json"],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Targeted nonland exile",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    def test_original_scan_grammar_and_mutation(self):
        source = self.db.lookup("Nicol Bolas, God-Pharaoh", fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        compiled = compile_oracle_card(source, **options)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        ability, = [node for node in compiled.faces[0].nodes if CAPABILITY in node.capability_dependencies]
        self.assertEqual("opponent", ability.target_schema["player_relation"])
        with patch("quorune.rules.opponent_nonland_permission.native_opponent_nonland_free_cast_body",
                   return_value=False):
            self.assertNotEqual("exact", compile_oracle_card(source, **options).status)
        text = source.oracle_text.splitlines()[0].split(": ", 1)[1]
        self.assertIsNone(template(text.replace("Target opponent", "Target player")))
        self.assertIsNone(template(text.replace("Until end of turn", "For as long as it remains exiled")))

    def test_only_the_targeted_library_and_actual_first_nonland_grant_a_free_cast(self):
        for cast in (True, False):
            with self.subTest(cast=cast):
                game = self.session(9010300 + cast)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, "Nicol Bolas, God-Pharaoh")
                source.counters["loyalty"] = 7
                below = self.add(game.engine, "Sol Ring", seat="B", zone="library", ref="hidden-below-the-result")
                qualifying = self.add(game.engine, "Sol Ring", seat="B", zone="library", ref="the-first-nonland")
                land = self.add(game.engine, "Generic Bound Plains", seat="B", zone="library", ref="targeted-top-land")
                other = self.add(game.engine, "Sol Ring", seat="C", zone="library", ref="another-library-top")
                for card in (below, qualifying, land, other):
                    card.known_to.clear()
                    card.revealed_to.clear()
                self.assert_closed(game, source)
                self.prepare(game)
                self.checkpoint(game)
                for seat in "ABCD":
                    projection = json.dumps(game.packet("pilot:" + seat, full=True))
                    self.assertNotIn(below.ref, projection)
                    self.assertNotIn(other.ref, projection)
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                choice = next(action for action in actions if action["id"].startswith(f"activate:{source.ref}:")
                              and (action.get("cost_summary") or {}).get("loyalty") == 2)
                self.assertEqual({"B", "C", "D"}, set(choice["target_schema"]["legal_refs"]))
                self.assertNotIn(qualifying.ref, json.dumps(actions))
                rejected = {"action_id": choice["id"], "targets": ["A"]}
                unchanged = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", rejected).ok)
                self.assertEqual(unchanged, authoritative_state_hash(game.state))
                result = game.act("pilot:A", {**rejected, "targets": ["B"]})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(9, game.state.cards[source.object_id].counters["loyalty"])
                self.assertIsNone(self.resolve(game))

                land = game.state.cards[land.object_id]
                qualifying = game.state.cards[qualifying.object_id]
                self.assertEqual(("exile", "exile"), (land.zone, qualifying.zone))
                self.assertEqual("library", game.state.cards[below.object_id].zone)
                self.assertEqual("library", game.state.cards[other.object_id].zone)
                self.assertNotIn("temporary_play_permission", land.annotations)
                permission = qualifying.annotations["temporary_play_permission"]
                self.assertEqual(qualifying.logical_object_id, permission[FREE_CAST_EXILE_INCARNATION])
                self.assertTrue(temporary_play_permission_is_current(game.state, "A", qualifying, permission))
                self.assertFalse(temporary_play_permission_is_current(game.state, "B", qualifying, permission))
                self.assertTrue(permission["without_mana_cost"])
                for seat in "ABCD":
                    projection = json.dumps(game.packet("pilot:" + seat, full=True))
                    self.assertNotIn(below.ref, projection)
                    self.assertNotIn(other.ref, projection)
                game = self.replay(game, load=True)

                if cast:
                    self.cast(game, "A", qualifying)
                    self.assertIsNone(self.resolve(game))
                    result = game.state.cards[qualifying.object_id]
                    self.assertEqual(("battlefield", "B", "A"), (result.zone, result.owner, result.controller))
                else:
                    turn = game.state.turn_sequence
                    self.until(game, lambda session: session.state.turn_sequence > turn)
                    result = game.state.cards[qualifying.object_id]
                    self.assertEqual("exile", result.zone)
                    self.assertNotIn("temporary_play_permission", result.annotations)
                self.replay(game, load=True)
