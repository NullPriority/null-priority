"""CR 503.1, 603.3a, 608.2c, and 701.9b govern the sealed upkeep discard."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_setup
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_bound_effect_programs import record
from test_controller_creature_keyword_absence import register_card


ORIGINAL = "Bottomless Pit"


class UpkeepRandomDiscardTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = native_database_setup(
        filename="upkeep-random-discard.sqlite3",
        sources=(
            "scheduled-player-creature-return-cards.json",
            "upkeep-random-discard-cards.json",
        ),
        deck_name="Scheduled random discard",
    )

    def test_pinned_original_and_existing_upkeep_sibling_close_with_distinct_results(self):
        for name, operation in ((ORIGINAL, "discard_random_cards"), ("Sunken Hope", "choose_cards_apnap")):
            with self.subTest(card=name):
                binding, semantics = register_card(self.db, self.registry, name)
                self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
                card = self.db.lookup(name, fuzzy=False)
                program, = semantics.programs_for_oracle(card.oracle_id)
                self.assertEqual(("step.begin", "battlefield"), (program.event, program.active_zone))
                self.assertEqual({"all": [{"field": "step", "op": "eq", "value": "upkeep"}]},
                                 program.event_condition)
                self.assertIsNone(program.target_schema)
                effect, = program.effects
                self.assertEqual((operation, "$controller", ["$context.player"], 1),
                                 (effect["op"], effect["actor"], effect["players"], effect["count"]))
                if name == ORIGINAL:
                    self.assertIn("zone.discard.fixed_random", program.capability_dependencies)
                    self.assertIn("trigger.event.scheduled_player_result", program.capability_dependencies)
                    for changed in (
                        replace(program, event_condition={"all": [{"field": "step", "op": "eq", "value": "draw"}]}),
                        replace(program, effects=[{**effect, "count": 2}]),
                        replace(program, effects=[{**effect, "actor": "$context.player"}]),
                    ):
                        strict = bind_semantic_program_runtime(
                            changed, capability_registry=self.registry, profile="commander_review",
                        )
                        self.assertFalse(strict["strict"], strict)

    def test_unknown_optional_filtered_and_variable_random_upkeep_results_remain_residual(self):
        for body in ("that player may discard a card at random.",
                     "that player discards a land card at random.",
                     "that player discards X cards at random."):
            text = "At the beginning of each player's upkeep, " + body
            with self.subTest(body=body):
                ir = compile_oracle_card(record(text, "Enchantment"), capability_registry=self.registry)
                self.assertNotEqual("exact", ir.status)

    def test_actual_trigger_discards_from_the_upkeep_players_hand_after_source_removal_and_replays(self):
        # The pinned ruling assigns the ability to the enchantment's controller.
        # CR 113.7a keeps the already stacked instruction live when its source leaves.
        game = self.session(70190071)
        source = self.add(game.engine, ORIGINAL, zone="hand")
        removal = self.add(game.engine, "Disenchant", zone="hand", seat="B")
        self.add(game.engine, "Plains", seat="B", ref="upkeep-first-plains")
        self.add(game.engine, "Plains", seat="B", ref="upkeep-second-plains")
        scenario.prepare_checkpoint(self, game, source, mana={"C": 1, "B": 2})
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        self.until(game, lambda current: current.state.active_player == "B"
                   and current.state.step == "upkeep" and self.trigger_count(current, source) == 1)
        item, = [item for item in game.state.stack if item.source_object_id == source.object_id]
        self.assertEqual(("A", "B", []), (item.controller, item.context["player"], item.targets))
        self.cast_for(game, "B", removal, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        hands = {seat: set(player.zones["hand"]) for seat, player in game.state.players.items()}
        self.assertGreater(len(hands["B"]), 1)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        for seat, before in hands.items():
            after = set(game.state.players[seat].zones["hand"])
            if seat == "B":
                discarded, = before - after
                self.assertEqual("graveyard", game.state.cards[discarded].zone)
                self.assertTrue(after < before)
                observer = json.dumps(game.packet("pilot:C", full=True))
                for key in after:
                    self.assertNotIn(game.state.cards[key].ref, observer)
            else:
                self.assertEqual(before, after)
        self.replay(game, load=True)

    def test_actual_empty_upkeep_hand_resolves_without_a_choice(self):
        game = self.session(70190072)
        source = self.add(game.engine, ORIGINAL)
        self.assert_closed(game, source)
        for card in tuple(game.state.players["B"].zones["hand"]):
            game.engine.move_card(card, "outside", log=False)
        scenario.prepare_checkpoint(self, game)
        self.until(game, lambda current: current.state.active_player == "B"
                   and current.state.step == "upkeep" and self.trigger_count(current, source) == 1)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([], game.state.players["B"].zones["hand"])
        self.replay(game, load=True)
