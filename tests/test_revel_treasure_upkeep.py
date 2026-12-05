"""Native opponent death and live Treasure upkeep threshold witnesses."""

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
from quorune.continuous_conditions import FixedPublicStateConditionSpec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import TurnEntry
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.upkeep_game_win import UPKEEP_TREASURE_THRESHOLD_CAPABILITY, treasure_count_win_condition
from scripts.build_test_database import build_fixture_database


CARD = "Revel in Riches"
FIXTURE = "revel-treasure-upkeep-cards.json"
CONTROLS = {
    "ability-source-counter-cards.json": {"Sol Ring"},
    "activation-result-views-cards.json": {"Mountain"},
    "match-outcome-cards.json": {"Platinum Angel", "Shatter"},
}


class RevelTreasureUpkeepTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        controls = []
        for filename, names in CONTROLS.items():
            data = json.loads((fixtures / filename).read_text(encoding="utf-8"))
            data["cards"] = [card for card in data["cards"] if card["name"] in names]
            assert names == {card["name"] for card in data["cards"]}
            ids = {card["oracle_id"] for card in data["cards"]}
            data["rulings"] = [ruling for ruling in data.get("rulings", []) if ruling["oracle_id"] in ids]
            path = folder / filename
            path.write_text(json.dumps(data), encoding="utf-8")
            controls.append(path)
        database = folder / "revel.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", *controls, fixtures / FIXTURE], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Treasure upkeep", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def next_upkeep(self, game, seat):
        order = game.state.turn_order
        predecessor = order[order.index(seat) - 1]
        game.state.current_turn = TurnEntry("before-revel-upkeep", predecessor)
        game.state.last_normal_turn_player = predecessor
        self.prepare(game, active=predecessor, actor=predecessor)
        self.checkpoint(game)

        def is_upkeep(current):
            return current.state.active_player == seat and current.state.step == "upkeep"

        self.until(game, lambda current: is_upkeep(current) or current.state.pending_decision.kind == "cleanup.discard")
        if not is_upkeep(game):
            principal, = game.pending_principals()
            choice = game.packet(principal, full=True)["decision"]["ctx"]
            result = game.act(principal, {"action_id": "discard",
                "cards": [row["id"] for row in choice["hand"][:choice["count"]]]})
            self.assertTrue(result.ok, result.summary)
            self.until(game, is_upkeep)

    @staticmethod
    def create_treasures(game, owner, count):
        return game.engine.create_token(owner, name="Treasure", quantity=count,
                                        characteristics={"type_line": "Token Artifact — Treasure"})

    @staticmethod
    def controlled_treasures(game, actor):
        rows = []
        for card in game.state.cards.values():
            if card.zone == "battlefield" and card.controller == actor:
                kinds, subtypes, _ = game.engine._type_parts(game.engine._effective_card_data(card)["type_line"])
                if "artifact" in kinds and "treasure" in subtypes:
                    rows.append(card)
        return rows

    def test_revel_cast_and_opponent_death_keep_the_original_treasure_trigger(self):
        game = self.session(60304070)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, CARD, zone="hand")
        enemy = self.add(game.engine, "Grizzly Bears", seat="B", ref="revel-opposing-bear")
        friendly = self.add(game.engine, "Grizzly Bears", ref="revel-own-bear")
        first = self.add(game.engine, "Murder", zone="hand", ref="revel-first-murder")
        second = self.add(game.engine, "Murder", zone="hand", ref="revel-second-murder")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 6, "B": 5})
        self.checkpoint(game)
        self.cast_for(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", first, [enemy.ref])
        self.assertIsNone(self.resolve(game))
        treasures = self.controlled_treasures(game, "A")
        self.assertEqual(1, len(treasures))
        self.assertTrue(treasures[0].is_token)
        game = self.replay(game, load=True)
        self.cast_for(game, "A", second, [friendly.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[friendly.object_id].zone)
        creations = [event for event in game.state.events if event.code == "token.create"
                     and event.details["reason"].startswith(CARD)]
        self.assertEqual(1, len(creations))
        self.assertEqual([treasures[0].ref], creations[0].details["objects"])
        self.replay(game, load=True)

    def test_revel_exact_ten_on_actual_controllers_upkeep_wins_and_replays(self):
        game = self.session(60304071)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, CARD, seat="B")
        self.assert_closed(game, source)
        self.create_treasures(game, "B", 9)
        borrowed = self.add(game.engine, "Glittering Stockpile")
        game.engine.change_control(borrowed.object_id, "B", reason="Prepared borrowed Treasure")
        self.assertEqual(("A", "B", False), (borrowed.owner, borrowed.controller, borrowed.is_token))
        self.assertEqual(10, len(self.controlled_treasures(game, "B")))
        self.next_upkeep(game, "B")
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertFalse(game.state.game_over)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("B", game.state.winner)
        self.assertTrue(game.state.game_over)
        self.replay(game, load=True)

    def test_revel_rechecks_ten_and_honors_current_win_prohibition(self):
        for mode in ("removed", "prohibited"):
            with self.subTest(mode=mode):
                game = self.session(60304072 + len(mode))
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, CARD, seat="B")
                treasures = self.create_treasures(game, "B", 10)
                if mode == "removed":
                    answer = self.add(game.engine, "Shatter", zone="hand")
                    self.add(game.engine, "Sol Ring")
                    self.add(game.engine, "Mountain")
                else:
                    self.add(game.engine, "Platinum Angel")
                self.next_upkeep(game, "B")
                self.assertEqual(1, self.trigger_count(game, source))
                if mode == "removed":
                    self.cast_for(game, "A", answer, [treasures[0]])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertIsNone(game.state.winner)
                if mode == "removed":
                    self.assertEqual(9, sum(card.zone == "battlefield" and card.ref in treasures
                                            for card in game.state.cards.values()))
                self.replay(game, load=True)

    def test_revel_excludes_other_artifacts_other_seats_and_nine_threshold(self):
        game = self.session(60304084)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, CARD, seat="B")
        self.create_treasures(game, "B", 9)
        self.create_treasures(game, "A", 2)
        game.engine.create_token("B", name="Treasure", characteristics={"type_line": "Token Artifact — Food"})
        self.next_upkeep(game, "B")
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game, load=True)

    def test_revel_runtime_omission_of_treasure_authority_fails_closed(self):
        game = self.session(60304085)
        source = self.add(game.engine, CARD, seat="B")
        capability = UPKEEP_TREASURE_THRESHOLD_CAPABILITY
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        program, = (row for row in programs if capability in row.capability_dependencies)
        dependencies = tuple(row for row in program.capability_dependencies if row != capability)
        changed = replace(program, capability_dependencies=dependencies,
                          capability_closure=self.registry.closure(dependencies, profile="commander_review").to_dict())
        proof = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(proof["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + capability, proof["blockers"])

    def test_revel_nine_threshold_mutation_fails_original_no_trigger_witness(self):
        original = FixedPublicStateConditionSpec.matches
        exact = treasure_count_win_condition()

        def at_nine(condition, snapshot):
            return original(replace(condition, amount=9) if condition == exact else condition, snapshot)

        with patch.object(FixedPublicStateConditionSpec, "matches", at_nine), self.assertRaises(AssertionError):
            self.test_revel_excludes_other_artifacts_other_seats_and_nine_threshold()


class OpposingMonarchUpkeepTokenNativeTests(InheritedNativeFixture, unittest.TestCase):
    next_upkeep = RevelTreasureUpkeepTests.next_upkeep

    @classmethod
    def setUpClass(cls):
        from scripts.compact_ci_dependencies import read_card_fixture

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        original = ROOT / "tests/fixtures/bound-effect-program-cards.json"
        data = read_card_fixture(original)
        base = next(row for row in data["cards"] if row["name"] == "Generic Bound Body")
        cards = [
            {**base, "oracle_id": "00000000-0000-4000-8000-000000012242", "name": "Wharf Delegate",
             "oracle_text": "At the beginning of your upkeep, if an opponent is the monarch, create a 2/2 blue Scout creature token."},
            {**base, "oracle_id": "00000000-0000-4000-8000-000000012243", "name": "Sudden Proclamation",
             "type_line": "Instant", "power": None, "toughness": None, "mana_cost": "{0}", "cmc": 0,
             "oracle_text": "You become the monarch."},
        ]
        synthetic = folder / "opponent-monarch-original.json"
        synthetic.write_text(json.dumps({**data, "cards": cards, "rulings": []}), encoding="utf-8")
        database = folder / "opponent-monarch.sqlite3"
        build_fixture_database([original, synthetic], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Original opposing monarchy", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                  DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def _begin_upkeep(self, seed, holder):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Wharf Delegate")
        crown = self.add(game.engine, "Sudden Proclamation", zone="hand")
        game.state.monarch = holder
        self.assert_closed(game, source)
        self.assert_closed(game, crown)
        self.next_upkeep(game, "A")
        return game, source, crown

    def _original_monarch_requirement(self, holder, expected):
        game, source, _ = self._begin_upkeep(122421, holder)
        self.assertEqual(expected, self.trigger_count(game, source), "An opposing active holder must exist at the original upkeep")
        self.resolve(game)
        tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(expected, len(tokens))
        if tokens:
            card, = tokens
            data = game.engine._effective_card_data(card)
            self.assertEqual(("A", "2", "2"), (card.controller, data["power"], data["toughness"]))
            self.assertEqual({"U"}, set(data["colors"]))
        self.replay(game, load=True)

    def test_upkeep_token_requires_opposing_holder_and_exact_controller(self):
        self._original_monarch_requirement(None, 0)
        self._original_monarch_requirement("A", 0)
        self._original_monarch_requirement("C", 1)

    def test_upkeep_token_rechecks_public_holder_after_response_and_replay(self):
        game, source, crown = self._begin_upkeep(122422, "C")
        self.assertEqual(1, self.trigger_count(game, source))
        self.cast_for(game, "A", crown)
        self.resolve_top(game)
        self.assertEqual("A", game.state.monarch)
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.assertFalse(any(card.is_token and card.zone == "battlefield" for card in game.state.cards.values()))
        self.replay(game, load=True)

    def test_treating_no_monarchy_as_opposing_holder_mutation_is_killed(self):
        from quorune.native_rules import native

        self._original_monarch_requirement(None, 0)
        original = native.opposing_active_monarch
        with patch.object(native, "opposing_active_monarch", side_effect=lambda controller, monarch, active:
                          monarch is None or original(controller, monarch, active)):
            with self.assertRaisesRegex(AssertionError, "An opposing active holder must exist"):
                self._original_monarch_requirement(None, 0)
