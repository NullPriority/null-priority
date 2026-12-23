"""Original native affected-payer sacrifice witnesses for functional-01."""

import scenario_protocol_fixture as scenario
import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class AffectedSacrificeAlternativeWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "affected-sacrifice.json"
        common = {"layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
                  "colors": [], "color_identity": [], "mana_cost": "{1}", "cmc": 1}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000902104", "name": "Bell of the Floodgate",
             "type_line": "Enchantment",
             "oracle_text": "At the beginning of each opponent's upkeep, Bell of the Floodgate deals 3 damage to that player unless they sacrifice a creature of their choice."},
            {"oracle_id": "00000000-0000-4000-8000-000000902112", "name": "Workshop Tollkeeper",
             "type_line": "Creature — Dwarf", "power": "2", "toughness": "4",
             "oracle_text": "At the beginning of your end step, target opponent may sacrifice two nonland, nontoken permanents. If they don't, you draw a card."},
            {"oracle_id": "00000000-0000-4000-8000-000000903112", "name": "Mortar Laboratory",
             "type_line": "Artifact", "oracle_text": ""},
            {"oracle_id": "00000000-0000-4000-8000-000000904112", "name": "Caravan Apprentice",
             "type_line": "Creature — Scout", "power": "2", "toughness": "4", "oracle_text": ""},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        database = folder / "affected-sacrifice.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Floodgate Workbench", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def act(self, game, seat, action, expect=True):
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:" + seat, action)
        self.assertEqual(expect, result.ok, result.summary)
        if not expect:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def _upkeep(self, seed, eligible):
        game = self.session(seed)
        source = self.add(game.engine, "Bell of the Floodgate")
        self.assert_closed(game, source)
        payer = "B"
        order = game.state.turn_order
        preceding = order[order.index(payer) - 1]
        game.state.last_normal_turn_player = preceding
        model = self.add(game.engine, "Caravan Apprentice", seat=payer) if eligible else None
        self.add(game.engine, "Mortar Laboratory", seat=payer)
        self.add(game.engine, "Caravan Apprentice", seat="C", ref="CARAVAN-C")
        scenario.prepare_checkpoint(self, game, actor=preceding, active=preceding)
        self.until(game, lambda current: current.state.active_player == payer and current.state.step == "upkeep")
        return game, source, payer, model

    def test_upkeep_offers_only_the_actual_opponent_and_paid_sacrifice_avoids_damage(self):
        game, origin, payer, creature = self._upkeep(902104, True)
        start = game.state.players[payer].life
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", [payer]), (decision.kind, decision.actors))
        choice = {"action_id": "choose", "cards": [creature.ref], "pay": True}
        self.act(game, "C", choice, expect=False)
        self.act(game, payer, choice)
        self.assertEqual("graveyard", game.state.cards[creature.object_id].zone)
        self.assertEqual(start, game.state.players[payer].life)
        self.assertEqual("battlefield", game.state.cards[origin.object_id].zone)
        self.replay(game, load=True)

    def test_unpayable_upkeep_runs_only_the_original_source_damage(self):
        game, _, payer, _ = self._upkeep(903104, False)
        initial = {seat: player.life for seat, player in game.state.players.items()}
        self.assertIsNone(self.resolve(game))
        self.assertEqual({seat: life - (3 if seat == payer else 0) for seat, life in initial.items()},
                         {seat: player.life for seat, player in game.state.players.items()})
        self.replay(game, load=True)

    def _end(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, "Workshop Tollkeeper")
        self.assert_closed(game, source)
        owned = [self.add(game.engine, name, seat="B") for name in ("Caravan Apprentice", "Mortar Laboratory")]
        land = self.add(game.engine, "Generic Bound Plains", seat="B")
        token_ref, = game.engine.create_token("B", name="Decoy Widget",
            characteristics={"type_line": "Token Artifact", "colors": []}, reason="Ineligible optional payment")
        foreign = self.add(game.engine, "Mortar Laboratory", seat="D", ref="MORTAR-D")
        scenario.prepare_checkpoint(self, game)
        self.target(game, "A", ["B"])
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["B"]), (decision.kind, decision.actors))
        return game, source, owned, land, token_ref, foreign

    def test_end_step_requires_two_original_nonland_nontoken_permanents_or_draws_for_controller(self):
        game, _, group, land, token, foreign = self._end(902112)
        original_hand = len(game.state.players["A"].zones["hand"])
        first, second = group
        for illegal in ([first.ref], [first.ref, land.ref], [first.ref, token], [first.ref, foreign.ref]):
            self.act(game, "B", {"action_id": "choose", "cards": illegal, "pay": True}, expect=False)
        game = self.replay(game, load=True)
        self.act(game, "B", {"action_id": "choose", "cards": [], "pay": False})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(original_hand + 1, len(game.state.players["A"].zones["hand"]))
        self.assertTrue(all(game.state.cards[card.object_id].zone == "battlefield" for card in group))
        paid, _, group, _, _, _ = self._end(903112)
        original_hand = len(paid.state.players["A"].zones["hand"])
        self.act(paid, "B", {"action_id": "choose", "cards": [card.ref for card in group], "pay": True})
        self.assertIsNone(self.resolve(paid))
        self.assertTrue(all(paid.state.cards[card.object_id].zone == "graveyard" for card in group))
        self.assertEqual(original_hand, len(paid.state.players["A"].zones["hand"]))
        self.replay(paid, load=True)

    def test_authority_rejects_changed_target_payer_and_unscoped_fallback(self):
        game, source, *_ = self._end(904112)
        program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        effect, = program.effects
        child, = effect["declined_effects"]
        changes = (
            replace(program, active_zone="hand"),
            replace(program, effects=({**effect, "player": "$controller"},)),
            replace(program, effects=({**effect, "declined_effects": ({**child, "player": "$target.0"},)},)),
        )
        for change in changes:
            with self.subTest(change=change):
                binding = bind_semantic_program_runtime(change, capability_registry=self.registry, profile="commander_review")
                self.assertFalse(binding["strict"], binding)
