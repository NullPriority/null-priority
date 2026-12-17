"""Private, resolution-bound draw and discard transactions."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class VariableDrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "variable.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([fixtures / name for name in (
            "bound-effect-program-cards.json", "inherited-rule-composition-cards.json",
            "precons-finish-cards.json", "draw-rules-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Variable", [DeckEntry(commander, 1, "commander"),
                                               DeckEntry("Generic Bound Plains", 30)], [commander])

    def choose(self, game, **payload):
        command = {"action_id": "choose", **payload}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:D", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)

    def exercise(self, name, before, after, *, decline=False, restricted=False):
        record = self.db.lookup(name, fuzzy=False)
        self.assert_shared_capability_required(record.oracle_id, "choice.affected_player.fixed_controller_discard")
        changed = replace(record, oracle_text=record.oracle_text.replace(before, after))
        self.assertNotEqual(record.oracle_text, changed.oracle_text)
        self.assertNotEqual("exact", compile_oracle_card(
            changed, capability_registry=self.registry, capability_profile="commander_review").status)
        game = self.session(314150)
        source = self.add(game.engine, name, zone="hand")
        if restricted:
            self.add(game.engine, "Spirit of the Labyrinth")
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"C": 3, "U": 1, "B": 1})
        self.checkpoint(game)
        self.cast(game, "A", source)
        hand = set(game.state.players["A"].zones["hand"])
        self.assertGreater(len(hand), 1)
        if name == "Champion of Wits":
            self.resolve_top(game)
            self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
            self.resolve(game)
            self.choose(game, choice="decline" if decline else "apply")
            if decline:
                self.assertEqual(hand, set(game.state.players["A"].zones["hand"]))
                self.replay(game, load=True)
                return
            count = 2
        else:
            self.resolve(game)
            count = 1 if restricted else len(hand)
        current = set(game.state.players["A"].zones["hand"])
        self.assertEqual(len(hand) + count, len(current))
        self.assertEqual("choice.apnap", game.state.pending_decision.kind)
        self.assertIsNone(game.packet("pilot:D", full=True)["decision"])
        game = self.replay(game, load=True)
        chosen = sorted(current - hand)
        self.choose(game, cards=[game.state.cards[key].ref for key in chosen])
        self.assertEqual(hand, set(game.state.players["A"].zones["hand"]))
        self.assertTrue(all(game.state.cards[key].zone == "graveyard" for key in chosen))
        self.replay(game, load=True)

    def test_power(self):
        for decline in (False, True):
            self.exercise("Champion of Wits", "its power", "its toughness", decline=decline)

    def test_hand_program_order(self):
        from types import SimpleNamespace
        from quorune.compiler.fixed_controller_effect_sequences import fixed_controller_effect_sequence_template
        from quorune.rules.variable_private_draw import hand_program_dependencies

        text = self.db.lookup("Ancient Excavation", fuzzy=False).oracle_text.splitlines()[0]
        effects = fixed_controller_effect_sequence_template(text).effects
        program = SimpleNamespace(effects=effects, event="resolve", active_zone="stack",
                                  ability_id="spell:front", handlers=(), target_schema=None,
                                  event_condition=None, cost_schema=None)
        self.assertIn("choice.affected_player.fixed_controller_discard", hand_program_dependencies(program))
        for invalid in (effects[::-1], effects[:1], (effects[0], {**effects[1], "count": 2})):
            program.effects = invalid
            with self.assertRaises(ValueError):
                hand_program_dependencies(program)

    def test_hand(self):
        self.exercise("Ancient Excavation", "drawn this way", "drawn this turn")

    def test_restricted(self):
        self.exercise("Ancient Excavation", "drawn this way", "drawn this turn", restricted=True)

    def test_eternalized_power(self):
        from test_bound_effect_programs import BoundEffectProgramRuntimeTests

        game = self.session(314151)
        source = self.add(game.engine, "Champion of Wits", zone="graveyard")
        game.state.config.semantic_policy = "trusted_only"
        action = BoundEffectProgramRuntimeTests.ready(self, game, source, {"C": 5, "U": 2})
        self.checkpoint(game)
        accepted = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        before = set(game.state.players["A"].zones["hand"])
        self.resolve(game)
        self.choose(game, choice="apply")
        drawn = sorted(set(game.state.players["A"].zones["hand"]) - before)
        self.assertEqual(4, len(drawn))
        self.choose(game, cards=[game.state.cards[key].ref for key in drawn[:2]])
        self.assertEqual(len(before) + 2, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)

    def test_receipt_scope(self):
        from types import SimpleNamespace
        from quorune.drawing.model import CountControllerDraw, drawn_card_action_from_dict
        from quorune.rules.variable_private_draw import RECEIPT, record_draw, receipt_count

        observer = CountControllerDraw("spell-1", "A")
        self.assertEqual(observer, drawn_card_action_from_dict(observer.to_dict()))
        item = SimpleNamespace(ref="spell-1", kind="spell", controller="A", context={
            "currently_resolving": True, RECEIPT: {**observer.to_dict(), "count": 0},
        })
        state = SimpleNamespace(stack=[item])
        record_draw(state, observer, "B")
        self.assertEqual(0, receipt_count(item, observer))
        record_draw(state, observer, "A")
        self.assertEqual(1, receipt_count(item, observer))
        with self.assertRaises(ValueError):
            record_draw(state, CountControllerDraw("spell-2", "A"), "A")
        self.assertEqual(1, receipt_count(item, observer))
