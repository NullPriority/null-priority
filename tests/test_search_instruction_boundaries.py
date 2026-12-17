"""Private search resolution and the boundary of supported search zones."""

import json
import unittest

import test_transmute as transmute
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.selection.searching import HiddenSearchOwnerMixin
from quorune.transmute import TRANSMUTE_CONTEXT


class SearchInstructionTests(unittest.TestCase):
    def test_undefined_quality_allows_only_empty_find_through_reload(self):
        """CR 701.23c. Start at the retained quality, after payment."""
        case = transmute.TransmuteRuntimeTests
        case.setUpClass()
        self.addCleanup(case.tearDownClass)
        driver = case()
        for defined in (False, True):
            with self.subTest(defined=defined):
                game = driver.session(70123140)
                _, action = driver.prepare(game, "Tolaria West")
                land = driver.add(game.engine, "Generic Bound Plains", zone="library", ref="zero-land")
                result = game.act("pilot:A", {"action_id": action, "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                # Supply the two snapshot inputs to the search consumer. The
                # producer's hidden-discard behavior is tested separately.
                snapshot = game.state.stack[-1].context[TRANSMUTE_CONTEXT]
                self.assertEqual(0, snapshot["mana_value"])
                snapshot["characteristics_defined"] = defined
                driver.checkpoint(game)
                self.assertEqual("semantic.search", driver.resolve(game).kind)
                game = driver.replay(game, load=True)
                ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
                refs = {row["id"] for row in ctx["search_cards"]}
                if defined:
                    self.assertIn(land.ref, refs)
                else:
                    self.assertFalse(refs)
                for seat in "BCD":
                    self.assertNotIn(land.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
                before = authoritative_state_hash(game.state)
                command = {"action_id": "choose", "cards": [land.ref]}
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                if not defined:
                    self.assertFalse(game.act("pilot:A", command).ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    command = {"action_id": "choose", "cards": []}
                accepted = game.act("pilot:A", command)
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertEqual("hand" if defined else "library", game.state.cards[land.object_id].zone)
                self.assertEqual(1, sum(e.code == "library.shuffle" for e in game.state.events))
                driver.replay(game)

    def test_outside_is_not_a_searchable_game_zone(self):
        """CR 701.23j. An unsupported outside search must not fall back to the library."""
        owner = HiddenSearchOwnerMixin()
        for zone in ("outside", ["library", "outside"]):
            with self.subTest(zone=zone), self.assertRaisesRegex(GameRuleError, "Unsupported semantic search zone"):
                owner._semantic_search_options("A", {"op": "search", "zone": zone})
