"""Native copy, last-known attachment, and post-copy name-count witnesses."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachment_references import SourceAttachmentSnapshot
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.fixed_token_production import TREASURE_TOKEN_CHARACTERISTICS, predefined_token_identity
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.upkeep_game_win import ARTIFACT_COPY_UPKEEP_WIN_CAPABILITY
from quorune.token_copy_references import COPY_REFERENCE_CONTEXT
from scripts.build_test_database import build_fixture_database
import test_match_outcome_rules as outcome_fixture


class AttachedArtifactCopyAndNameCountTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "attached-artifact-copy.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/attached-artifact-copy-and-name-count-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Artifact copy witness", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def position(self, seed, artifact="Sol Ring"):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        aura = self.add(game.engine, "Mechanized Production")
        model = self.add(game.engine, artifact)
        self.assert_closed(game, aura)
        attach_objects(game.state.cards, aura, model, source_timestamp=aura.zone_timestamp, players=game.state.players)
        return game, aura, model

    def upkeep_trigger(self, game, aura):
        game.state.started = True
        outcome_fixture.MatchOutcomeRulesTests.begin_upkeep(self, game, "A")
        self.assertEqual(1, self.trigger_count(game, aura))
        self.assertFalse(game.state.game_over)
        return game.state.stack[-1]

    def artifacts(self, game, name, seat="A"):
        return [
            card for card in game.state.cards.values()
            if card.zone == "battlefield" and card.controller == seat
            and game.engine._effective_card_data(card)["name"] == name
        ]

    def create_treasures(self, game, quantity, seat="A"):
        name, characteristics = predefined_token_identity("Treasure", TREASURE_TOKEN_CHARACTERISTICS)
        game.engine.create_token(seat, name=name, characteristics=characteristics, quantity=quantity)

    def test_mechanized_checks_names_after_token_replacement_and_separates_different_names(self):
        for winning in (False, True):
            with self.subTest(winning=winning):
                game, aura, model = self.position(83968310 + winning)
                model.tapped = True
                model.counters["charge"] = 1
                game.engine.create_token("A", name="", copy_of=model.ref, quantity=4 + winning)
                if not winning:
                    self.create_treasures(game, 1)
                    game.engine.create_token("B", name="", copy_of=model.ref, quantity=1)
                self.assert_closed(game, self.add(game.engine, "Parallel Lives"))
                self.upkeep_trigger(game, aura)
                before = {card.object_id for card in self.artifacts(game, "Sol Ring")}
                self.assertEqual(5 + winning, len(before))
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                copies = self.artifacts(game, "Sol Ring")
                self.assertEqual(7 + winning, len(copies))
                self.assertEqual(2, len([card for card in copies if card.object_id not in before]))
                for copy in copies:
                    if copy.object_id not in before:
                        self.assertFalse(copy.tapped)
                        self.assertFalse(copy.counters)
                self.assertEqual("A" if winning else None, game.state.winner)
                self.assertEqual(winning, game.state.game_over)
                self.replay(game, load=True)

    def test_mechanized_still_wins_for_an_unrelated_name_after_its_artifact_leaves_first(self):
        game, aura, model = self.position(83968320)
        self.create_treasures(game, 8)
        answer = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        self.add(game.engine, "Plains", seat="B", ref="first-white")
        self.add(game.engine, "Plains", seat="B", ref="second-white")
        private = game.state.cards[game.state.players["D"].zones["hand"][0]].ref
        self.upkeep_trigger(game, aura)
        self.cast_for(game, "B", answer, [model.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[model.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, aura))
        self.assertFalse(game.state.game_over)
        for seat in "ABC":
            view = game.packet("pilot:" + seat, full=True)
            self.assertNotIn("hand", view["state"]["players"]["D"])
            self.assertNotIn(json.dumps(private), json.dumps(view))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual([], self.artifacts(game, "Sol Ring"))
        self.assertEqual("A", game.state.winner)
        self.replay(game, load=True)

    def test_mechanized_copies_the_last_attached_artifact_when_both_depart_together(self):
        game, aura, model = self.position(83968330, "Thran Dynamo")
        original_incarnation = model.logical_object_id
        bomb = self.add(game.engine, "Ratchet Bomb", seat="B")
        bomb.counters["charge"] = 4
        self.upkeep_trigger(game, aura)
        self.priority(game, "B")
        offered = next(row for row in game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                       if row["id"].startswith("activate:" + bomb.ref + ":") and "destroy " in row["label"].casefold())
        result = game.act("pilot:B", {"action_id": offered["id"], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[model.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        trigger, = game.state.stack
        self.assertEqual(original_incarnation,
                         trigger.context[COPY_REFERENCE_CONTEXT]["source_attachment"]["logical_object_id"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        copy, = self.artifacts(game, "Thran Dynamo")
        self.assertTrue(copy.is_token)
        self.assertFalse(game.state.game_over)
        self.replay(game, load=True)

    def test_mechanized_binder_requires_the_exact_compound_upkeep_and_its_authority(self):
        game, aura, _ = self.position(83968340)
        program, = (program for program in game.engine.semantics.programs_for_oracle(aura.oracle_id)
                    if ARTIFACT_COPY_UPKEEP_WIN_CAPABILITY in program.capability_dependencies)
        deps = tuple(cap for cap in program.capability_dependencies if cap != ARTIFACT_COPY_UPKEEP_WIN_CAPABILITY)
        closure = self.registry.closure(deps, profile="commander_review").to_dict()
        uncovered = replace(program, capability_dependencies=deps, capability_closure=closure)
        invalid = (
            uncovered, replace(program, effects=tuple(reversed(program.effects))),
            replace(program, event_condition=None),
            replace(program, effects=(program.effects[0], {**program.effects[1], "shared_artifact_name_win_threshold": 7})),
        )
        for mutated in invalid:
            result = bind_semantic_program_runtime(mutated, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"], result)
        record = self.db.lookup(aura.printed_name)
        mutation = "quorune.compiler.trigger_result_templates._artifact_copy_upkeep_win_result"
        with patch(mutation, return_value=None):
            self.assertTrue(compile_oracle_card(record, capability_registry=self.registry).material_residuals)

    def test_mechanized_copied_trigger_creates_and_checks_for_the_copy_controller(self):
        game, aura, model = self.position(83968350, "Thran Dynamo")
        game.engine.create_token("B", name="", copy_of=model.ref, quantity=7)
        favor = self.add(game.engine, "Return the Favor", seat="B", zone="hand")
        for index in range(3):
            self.add(game.engine, "Mountain", seat="B", ref=f"copy-mana-{index}")
        answer = self.add(game.engine, "Disenchant", seat="C", zone="hand")
        for index in range(2):
            self.add(game.engine, "Plains", seat="C", ref=f"disenchant-mana-{index}")
        self.assert_closed(game, favor)
        original = self.upkeep_trigger(game, aura)
        self.priority(game, "B")
        result = game.act("pilot:B", {"action_id": "cast:" + favor.ref, "modes": ["mode_1"],
                                     "targets": [original.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        copied = game.state.stack[-1]
        self.assertEqual(("triggered_ability", "B", "A", aura.object_id),
                         (copied.kind, copied.controller, copied.context["player"], copied.source_object_id))
        self.assertEqual(original.ref, copied.context["copied_from_stack"])
        self.assertEqual(aura.logical_object_id, copied.context["source_logical_object_id"])
        self.cast_for(game, "C", answer, [aura.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[model.object_id].zone)
        copied = game.state.stack[-1]
        snapshot = SourceAttachmentSnapshot.from_dict(copied.context["source_attachment_snapshot"])
        self.assertEqual(model.logical_object_id, snapshot.attached_object.logical_object_id)
        self.assertFalse(game.state.game_over)
        self.assertEqual(7, len(self.artifacts(game, "Thran Dynamo", seat="B")))
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertEqual(8, len(self.artifacts(game, "Thran Dynamo", seat="B")))
        self.assertEqual([model.object_id], [card.object_id for card in self.artifacts(game, "Thran Dynamo")])
        self.assertEqual("B", game.state.winner)
        self.replay(game, load=True)
