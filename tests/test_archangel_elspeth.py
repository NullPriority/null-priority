"""CR 205.1b, 205.3m, 606.3, 608.2b-c, 611.2a, and 613.1d/f."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card

NAME = "Archangel Elspeth"
PROFILE = "commander_review"
COMMANDER = "Isamaru, Hound of Konda"


class ArchangelElspethTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "archangel-elspeth.sqlite3"
        build_fixture_database(ROOT / "tests/fixtures/archangel-elspeth-cards.json", database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(NAME, [DeckEntry(COMMANDER, 1, "commander"), DeckEntry("Plains", 30)],
                                  [COMMANDER])

    def test_loyalty_requires_the_original_target_and_complete_result(self):
        card = self.db.lookup(NAME, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": PROFILE}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        report, semantics = register_card(self.db, self.registry, NAME)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        ability, = (program for program in semantics.programs_for_oracle(card.oracle_id)
                    if (program.cost_schema or {}).get("loyalty_delta") == -2)
        self.assertEqual(("place_counters", "apply_source_characteristics_until_end_of_turn"),
                         tuple(effect["op"] for effect in ability.effects))
        self.assertEqual(2, ability.effects[0]["amount"])
        modified = replace(ability, effects=tuple(reversed(ability.effects)))
        self.assertFalse(bind_semantic_program_runtime(modified, capability_registry=self.registry,
                                                       profile=PROFILE)["strict"])
        unsupported = replace(card, oracle_text=card.oracle_text.replace(
            "and gains flying.", "and gains flying while you control an Angel.",
        ))
        self.assertNotEqual("exact", compile_oracle_card(unsupported, **options).status)

    def activate(self, game, source, target, *, invalid=None):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        offer, = (action for action in actions
                  if action["id"].startswith(f"activate:{source.ref}:") and action.get("target_schema"))
        command = {"action_id": offer["id"], "targets": [target.ref], "pay": "auto"}
        if invalid is not None:
            before = authoritative_state_hash(game.state)
            self.assertFalse(game.act("pilot:A", {**command, "targets": [invalid.ref]}).ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)

    def test_opponents_creature_keeps_indefinite_effects_until_it_leaves(self):
        game = self.session(60620501)
        source = self.add(game.engine, NAME)
        source.counters["loyalty"] = 4
        bear = self.add(game.engine, "Grizzly Bears", seat="B")
        land = self.add(game.engine, "Plains", ref="invalid-land")
        flicker = self.add(game.engine, "Ephemerate", seat="B", zone="hand")
        self.add(game.engine, "Plains", seat="B", ref="blink-mana")
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)

        self.activate(game, source, bear, invalid=land)
        self.assertEqual(2, game.state.cards[source.object_id].counters["loyalty"])
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        turn = game.state.turn_sequence
        self.until(game, lambda current: current.state.turn_sequence > turn
                   and current.state.pending_decision is not None
                   and current.state.pending_decision.kind == "priority")
        current = game.state.cards[bear.object_id]
        self.assertEqual(2, current.counters.get("+1/+1"))
        self.assertEqual({"bear", "angel"}, game.engine._effective_type_parts(current)[1])
        self.assertIn("flying", game.engine._combat_keywords(current))
        copiable = game.engine._copyable_characteristics(current)
        self.assertEqual({"bear"}, game.engine._type_parts(copiable["type_line"])[1])

        incarnation = current.logical_object_id
        self.cast_for(game, "B", flicker, [current.ref])
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[bear.object_id]
        self.assertNotEqual(incarnation, current.logical_object_id)
        self.assertEqual({"bear"}, game.engine._effective_type_parts(current)[1])
        self.assertNotIn("flying", game.engine._combat_keywords(current))
        self.assertEqual(0, current.counters.get("+1/+1", 0))
        self.replay(game, load=True)

    def test_only_subtype_suspends_when_the_recipient_ceases_to_be_a_creature(self):
        game = self.session(60620502)
        source = self.add(game.engine, NAME)
        source.counters["loyalty"] = 4
        speaker = self.add(game.engine, "Llanowar Loamspeaker")
        speaker.acquired_control_turn_count = -1
        land = self.add(game.engine, "Plains")
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, source)
        self.assert_closed(game, speaker)
        self.prepare(game)
        self.checkpoint(game)
        self.activate(game, speaker, land)
        self.assertIsNone(self.resolve(game))
        self.activate(game, source, land)
        self.assertIsNone(self.resolve(game))
        self.assertEqual({"elemental", "angel", "plains"},
                         game.engine._effective_type_parts(game.state.cards[land.object_id])[1])

        turn = game.state.turn_sequence
        self.until(game, lambda current: current.state.turn_sequence > turn
                   and current.state.pending_decision is not None
                   and current.state.pending_decision.kind == "priority")
        current = game.state.cards[land.object_id]
        self.assertEqual({"plains"}, game.engine._effective_type_parts(current)[1])
        self.assertIn("flying", game.engine._combat_keywords(current))
        self.assertEqual(2, current.counters.get("+1/+1"))
        self.replay(game, load=True)
