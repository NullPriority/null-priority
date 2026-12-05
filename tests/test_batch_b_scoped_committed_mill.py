"""Original witnesses for actual milled-card grants and post-mill graveyard choice."""

from dataclasses import replace
import json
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
from quorune.rules.scoped_committed_mill import committed_milled_play_permission
from scripts.build_test_database import build_fixture_database


class ScopedCommittedMillWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "scoped-mill.json"
        common = {"layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
                  "colors": [], "color_identity": [], "mana_cost": "{1}", "cmc": 1, "oracle_text": ""}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000903127", "name": "Rainline Ledger",
             "type_line": "Artifact",
             "oracle_text": "When this artifact enters, mill one card. You may play that card this turn."},
            {"oracle_id": "00000000-0000-4000-8000-000000903141", "name": "Reefline Guide",
             "type_line": "Creature — Scout", "power": "1", "toughness": "4",
             "oracle_text": "Whenever Reefline Guide attacks, mill two cards. Then you may return a land card from your graveyard to the battlefield tapped."},
            {"oracle_id": "00000000-0000-4000-8000-000000904127", "name": "Glassline Archive",
             "type_line": "Enchantment",
             "oracle_text": "If a card would be put into an opponent's graveyard from anywhere, exile it instead."},
            {"oracle_id": "00000000-0000-4000-8000-000000905127", "name": "Silt Ledger",
             "type_line": "Artifact"},
            {"oracle_id": "00000000-0000-4000-8000-000000906127", "name": "Riverbound Switch",
             "type_line": "Enchantment",
             "oracle_text": "If an opponent would mill one or more cards, they mill twice that many cards instead."},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        database = folder / "scoped-mill.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Original mill results", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    @staticmethod
    def _put_on_top(game, *cards):
        library = game.state.players["A"].zones["library"]
        for card in reversed(cards):
            library.remove(card.object_id)
            library.append(card.object_id)

    def _land_result(self, seed, *, empty=False):
        game = self.session(seed)
        source = self.add(game.engine, "Reefline Guide")
        source.acquired_control_turn_count = -1
        old_land = self.add(game.engine, "Generic Bound Plains", zone="graveyard", ref="OLD-LAND")
        foreign = self.add(game.engine, "Generic Bound Plains", zone="graveyard", seat="B", ref="FOREIGN-LAND")
        model = self.add(game.engine, "Silt Ledger", zone="graveyard", ref="NONLAND")
        self.assert_closed(game, source)
        self.prepare(game)
        if empty:
            for object_id in tuple(game.state.players["A"].zones["library"]):
                game.engine.move_card(object_id, "exile", reason="Prepare an empty library before the committed Mill")
        self.checkpoint(game)
        self.attack(game, [(source, "C")])
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        return game, old_land, foreign, model

    def test_optional_land_choice_includes_preexisting_owned_card_after_empty_mill_and_replays(self):
        game, land, foreign, model = self._land_result(903141, empty=True)
        home = game.state.cards[land.object_id].logical_object_id
        before = authoritative_state_hash(game.state)
        for target in (foreign, model):
            result = game.act("pilot:A", {"action_id": "choose", "card": target.ref})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", {"action_id": "choose", "card": land.ref})
        self.assertTrue(result.ok, result.summary)
        current = game.state.cards[land.object_id]
        self.assertEqual(("battlefield", True), (current.zone, current.tapped))
        self.assertNotEqual(home, current.logical_object_id)
        self.replay(game, load=True)

    def test_land_choice_can_be_declined_without_any_additional_movement(self):
        game, land, _, _ = self._land_result(904141)
        result = game.act("pilot:A", {"action_id": "choose"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("graveyard", game.state.cards[land.object_id].zone)
        self.replay(game, load=True)

    def _play_result(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, "Rainline Ledger", zone="hand")
        first = self.add(game.engine, "Silt Ledger", zone="library", ref="TOP")
        second = self.add(game.engine, "Generic Bound Plains", zone="library", ref="FOLLOWING")
        previous = self.add(game.engine, "Silt Ledger", zone="exile", ref="UNRELATED")
        redirect = self.add(game.engine, "Glassline Archive", seat="B")
        amplify = self.add(game.engine, "Riverbound Switch", seat="C")
        self._put_on_top(game, first, second)
        for card in (source, first, second, redirect, amplify):
            self.assert_closed(game, card)
        self.prepare(game, mana={"C": 3})
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        return game, source, first, second, previous

    def test_committed_mill_multiplier_grants_both_public_cards_with_cost_and_turn_pin(self):
        game, _, first, second, previous = self._play_result(903127)
        self.assertTrue(all(game.state.cards[card.object_id].zone == "exile" for card in (first, second)))
        for original in (first, second):
            card = game.state.cards[original.object_id]
            permission = committed_milled_play_permission(game.state, "A", card)
            self.assertEqual((True, True, False),
                             (permission["allow_land"], permission["allow_spell"], permission["without_mana_cost"]))
            self.assertIsNone(committed_milled_play_permission(game.state, "B", card))
        self.assertIsNone(committed_milled_play_permission(game.state, "A", previous))
        self.replay(game, load=True)
        game.engine.move_card(first.object_id, "graveyard", reason="Leave the sealed public Mill incarnation")
        game.engine.move_card(first.object_id, "exile", reason="Return as a distinct public incarnation")
        self.assertIsNone(committed_milled_play_permission(game.state, "A", game.state.cards[first.object_id]))

    def test_withdrawing_committed_card_result_breaks_play_witness_and_raw_scope_stays_closed(self):
        game, source, *_ = self._play_result(904127)
        program = next(p for p in game.engine.semantics.programs_for_oracle(source.oracle_id) if p.event.startswith("permanent.enter"))
        effect, = program.effects
        corrupt = replace(program, effects=({**effect, "followup": {**effect["followup"], "schema_version": 2}},))
        binding = bind_semantic_program_runtime(corrupt, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"], binding)
        with patch("quorune.milling.current_public_milled_cards", return_value=()):
            with self.assertRaises((AssertionError, TypeError)):
                self.test_committed_mill_multiplier_grants_both_public_cards_with_cost_and_turn_pin()

    def test_milled_play_grant_expires_with_turn_and_rejects_forged_records(self):
        game, _, first, _, _ = self._play_result(905127)
        card = game.state.cards[first.object_id]
        self.assertIsNotNone(committed_milled_play_permission(game.state, "A", card))
        grants = card.annotations["milled_incarnation_turn_play"]
        original = dict(grants["A"])
        for changed in (
            {**original, "player": "B"},
            {**original, "identity": "other-incarnation"},
            {**original, "zone": "graveyard"},
            {**original, "schema_version": True},
            {**original, "unexpected": 1},
        ):
            grants["A"] = changed
            self.assertIsNone(committed_milled_play_permission(game.state, "A", card))
        grants["A"] = original
        game.state.turn_sequence += 1
        self.assertIsNone(committed_milled_play_permission(game.state, "A", card))
