"""Original controlled token cohorts and copiable additive-color aftercare."""

import scenario_protocol_fixture as scenario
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
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.token_copy_recipes import TokenCopyBatchKind, TokenCopyBatchSpec, TokenCopyRecipeSpec
from scripts.build_test_database import build_fixture_database


class ControlledTokenAndColorCopyWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "copy-workshop.json"
        common = {"layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
                  "colors": [], "color_identity": [], "mana_cost": "{1}", "cmc": 1,
                  "type_line": "Creature — Gnome", "power": "2", "toughness": "4", "oracle_text": ""}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000902177", "name": "Figurine Foreman",
             "oracle_text": "{1}, {T}: For each creature token you control, create a token that copies that creature."},
            {"oracle_id": "00000000-0000-4000-8000-000000902140", "name": "Kite Foundry Director",
             "oracle_text": "{2}, {T}: Create a token that's a copy of another target creature you control, except it's a 2/3 blue Illusion creature in addition to its other colors and types and it has flying and haste. Sacrifice it at the beginning of the next end step. Activate only as a sorcery."},
            {"oracle_id": "00000000-0000-4000-8000-000000903140", "name": "Crimson Courier", "type_line": "Creature — Scout",
             "mana_cost": "{2}{R}", "cmc": 3, "colors": ["R"], "color_identity": ["R"], "power": "4", "toughness": "5"},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        database = folder / "copy-workshop.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Figurine Workshop", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def _activate(self, game, subject, targets=()):
        offers = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = [row for row in offers if row["id"].startswith(f"activate:{subject.ref}:")]
        payload = {"action_id": action["id"], "pay": "auto"}
        if targets:
            payload["targets"] = list(targets)
        result = game.act("pilot:A", payload)
        self.assertTrue(result.ok, result.summary)
        return action

    def _token(self, game, seat, name, *, creature=True, phase=False):
        facts = {"type_line": "Token Creature — Scout", "power": "1", "toughness": "2", "colors": []}
        if not creature:
            facts = {"type_line": "Token Artifact — Treasure", "colors": []}
        ref, = game.engine.create_token(seat, name=name, characteristics=facts, reason="Workshop fixture")
        token = next(card for card in game.state.cards.values() if card.ref == ref)
        token.phased_out = phase
        return token

    def _cohort(self, seed):
        game = self.session(seed)
        source = self.add(game.engine, "Figurine Foreman")
        source.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 1})
        models = (self._token(game, "A", "Timber Scout"), self._token(game, "A", "Ivory Scout"))
        models[0].tapped = True
        models[0].counters["+1/+1"] = 1
        self._token(game, "A", "Workshop Treasure", creature=False)
        self._token(game, "C", "Foreign Scout")
        self._token(game, "A", "Vanished Scout", phase=True)
        self.checkpoint(game)
        snapshot = set(game.state.cards)
        self._activate(game, source)
        return game, source, models, snapshot

    def test_creature_only_batch_creates_one_copy_per_current_model_and_replays(self):
        game, source, models, snapshot = self._cohort(902177)
        program, = game.engine.semantics.programs_for_oracle(source.oracle_id)
        effect, = program.effects
        actual = TokenCopyBatchSpec.from_effect(effect)
        self.assertEqual((TokenCopyBatchKind.CONTROLLER_CREATURE_TOKENS, 6), (actual.kind, actual.schema_version))
        self.assertFalse(game.state.stack[-1].targets)
        for raw in ({**effect["copy_batch"], "schema_version": 1}, {**effect["copy_batch"], "kind": "controller_tokens"}):
            variant = replace(program, effects=({**effect, "copy_batch": raw},))
            binding = bind_semantic_program_runtime(variant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict"], binding)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        copies = [card for key, card in game.state.cards.items() if key not in snapshot and card.is_token]
        self.assertEqual({model.printed_name for model in models}, {card.printed_name for card in copies})
        self.assertEqual(2, len(copies))
        self.assertTrue(all(not card.tapped and not card.counters and card.controller == "A" for card in copies))
        self.replay(game, load=True)

    def test_mutation_using_old_all_tokens_query_creates_the_noncreature_token(self):
        game, _, _, snapshot = self._cohort(902178)
        original = TokenCopyBatchSpec.model_query

        def widen(spec, player, *, chosen_type=None):
            broad = TokenCopyBatchSpec(TokenCopyBatchKind.CONTROLLER_TOKENS)
            return original(broad, player)

        with patch.object(TokenCopyBatchSpec, "model_query", widen):
            self.assertIsNone(self.resolve(game))
        created = [card for key, card in game.state.cards.items() if key not in snapshot and card.is_token]
        self.assertTrue(any(card.printed_name == "Workshop Treasure" for card in created))
        self.assertEqual(3, len(created))

    def test_additive_color_copiable_stats_abilities_and_next_end_sacrifice(self):
        game = self.session(902140)
        source = self.add(game.engine, "Kite Foundry Director")
        source.acquired_control_turn_count = -1
        model = self.add(game.engine, "Crimson Courier", ref="RED-MODEL")
        foreign = self.add(game.engine, "Crimson Courier", seat="B", ref="FOREIGN-MODEL")
        model.tapped = True
        model.counters["+1/+1"] = 3
        scenario.prepare_checkpoint(self, game, source, mana={"C": 2})
        old_ids = set(game.state.cards)
        offer, = [row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                  if row["id"].startswith(f"activate:{source.ref}:")]
        self.assertEqual({model.ref}, set(offer["target_schema"]["legal_refs"]))
        before = authoritative_state_hash(game.state)
        for bad in (source.ref, foreign.ref):
            rejected = game.act("pilot:A", {"action_id": offer["id"], "targets": [bad], "pay": "auto"})
            self.assertFalse(rejected.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self._activate(game, source, [model.ref])
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertIsNone(self.resolve(game))
        created, = [card for key, card in game.state.cards.items() if key not in old_ids and card.is_token]
        self.assertFalse(created.tapped)
        self.assertFalse(created.counters)
        effective = game.engine._public_object_query_result(created)
        self.assertEqual({"U", "R"}, set(effective.colors))
        self.assertEqual({"illusion", "scout"}, set(effective.subtypes))
        self.assertTrue({"flying", "haste"} <= set(effective.keywords))
        self.assertEqual((2, 3), (effective.effective_power, effective.effective_toughness))
        game = self.replay(game, load=True)
        self.until(game, lambda value: value.state.phase == "ending" and value.state.step == "end_step")
        self.assertIsNone(self.resolve(game))
        self.assertFalse(any(card.is_token and card.ref == created.ref and card.zone == "battlefield" for card in game.state.cards.values()))
        self.assertEqual("battlefield", game.state.cards[model.object_id].zone)
        self.replay(game, load=True)

    def test_removing_additive_color_from_copiable_output_changes_balloon_result(self):
        from quorune import token_copy_runtime
        original = token_copy_runtime.apply_copy_exception

        def remove_additive_color(values, exception):
            changed = original(values, exception)
            if exception.schema_version == 10 and exception.add_colors:
                changed["colors"] = [color for color in changed["colors"] if color not in exception.add_colors]
            return changed

        with patch.object(token_copy_runtime, "apply_copy_exception", side_effect=remove_additive_color):
            with self.assertRaises(AssertionError):
                self.test_additive_color_copiable_stats_abilities_and_next_end_sacrifice()
