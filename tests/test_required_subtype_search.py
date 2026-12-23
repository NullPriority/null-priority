"""Two adjacent creature subtypes in a revealed search are conjunctive."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import unittest

from activated_oracle_fixture import ActivatedOracleFixture
from quorune.library_search_model import counted_search_selector_is_closed
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash


class RequiredSubtypeSearchTests(ActivatedOracleFixture, unittest.TestCase):
    fixture = "required-subtype-search-cards.json"

    def test_shared_subtypes_require_both_and_replay_through_private_choice(self):
        game = self.session(701191)
        source = self.add(game.engine, "Radioactive Spider")
        matching = self.add(game.engine, "Web-Warriors", zone="library")
        partial = self.add(game.engine, "Giant Spider", zone="library")
        wildcard = self.add(game.engine, "Avian Changeling", zone="library")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 2})
        ability, = game.engine._activated_abilities(source)
        self.play(game, f"activate:{source.ref}:{ability.ability_id}", pay="auto")
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual("semantic.search", self.resolve(game).kind)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["search_cards"]
        self.assertEqual({matching.ref, wildcard.ref}, {row["id"] for row in rows})
        self.assertNotIn(matching.ref, str(game.packet("pilot:B", full=True)))
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "search_cards": [partial.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", {"action_id": "choose", "search_cards": [matching.ref]})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("hand", game.state.cards[matching.object_id].zone)
        self.assertEqual("library", game.state.cards[partial.object_id].zone)
        self.replay(game, load=True)

    def test_only_canonical_distinct_pairs_are_allowed(self):
        for pair in (["spider"], ["hero", "hero"], ["spider", "unknown"], ["spider", "hero", "bear"]):
            self.assertFalse(counted_search_selector_is_closed({"subtypes": pair}, destination="hand"))
        record = self.db.lookup("Radioactive Spider")
        card = replace(record, oracle_text=record.oracle_text.replace("Spider Hero", "Spider Impossible"))
        self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=self.registry).status)
