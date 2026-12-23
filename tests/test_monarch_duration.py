import scenario_protocol_fixture as scenario
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_counter_placement_events as ordering


class MonarchDurationTests(InheritedNativeFixture, unittest.TestCase):
    order_triggers = ordering.CounterPlacementEventRuntimeTests.order_triggers

    setUpClass = native_database_setup(
        filename="duration.sqlite3",
        sources=(
            "twinflame-copies-cards.json",
            "precons-finish-cards.json",
        ),
        deck_name="Duration",
    )

    def test_monarch_duration_withdrawal_and_mutant(self):
        record = self.db.lookup("Palace Jailer", fuzzy=False)
        self.assert_shared_capability_required(record.oracle_id, "zone.linked_exile_return.fixed")
        options = dict(capability_registry=self.registry, capability_profile="commander_review")
        near = replace(record, oracle_text=record.oracle_text.replace("until an opponent", "until a player"))
        self.assertNotEqual("exact", compile_oracle_card(near, **options).status)
        from quorune.compiler.monarch_exile import monarch_exile_pair
        template, effects, schema, mechanics = monarch_exile_pair()
        with patch("quorune.compiler.monarch_exile.monarch_exile_pair",
                   return_value=(template, effects, dict(schema, count=2), mechanics)):
            self.assertNotEqual("exact", compile_oracle_card(record, **options).status)

    def test_monarch_duration_cast_rejection_and_replay(self):
        game = self.session(7250911)
        host = game.engine
        source = self.add(host, "Palace Jailer", zone="hand")
        bear = self.add(host, "Grizzly Bears", seat="B", ref="duration-bear")
        own = self.add(host, "Grizzly Bears", ref="duration-own")
        scenario.prepare_checkpoint(self, game, source, mana={"W": 2, "C": 2})
        self.cast(game, "A", source)
        self.resolve_top(game)
        self.order_triggers(game)
        self.assertEqual("semantic.target", game.state.pending_decision.kind)
        before = authoritative_state_hash(game.state)
        rejected = game.act("pilot:A", {"action_id": "choose", "targets": [own.ref]})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.target(game, "A", [bear.ref])
        self.order_triggers(game)
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        self.assertEqual("A", game.state.monarch)
        self.assertEqual("exile", game.state.cards[bear.object_id].zone)
        self.assertEqual(1, len(game.state.monarch_exiles))
        game.engine.move_card(source.object_id, "graveyard", reason="source departed")
        self.assertEqual("exile", game.state.cards[bear.object_id].zone)
        game.engine.become_monarch("C", reason="other opponent")
        returned = game.state.cards[bear.object_id]
        self.assertEqual(("battlefield", "B"), (returned.zone, returned.controller))
        self.assertFalse(game.state.monarch_exiles)
