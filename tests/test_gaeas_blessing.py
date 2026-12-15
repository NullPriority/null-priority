"""Native evidence for the selected-graveyard shuffle and library arrival trigger."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.event_card_return import GRAVEYARD_SOURCE_ARRIVAL_EVENT, graveyard_source_arrival_condition
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


NAME = "Gaea's Blessing"


class GaeasBlessingTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "gaeas-blessing.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "gaeas-blessing-cards.json",
            fixtures / "self-graveyard-arrival-owner-shuffle-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Graveyard shuffle", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_exact_source_and_malformed_library_scope(self):
        card = self.db.lookup(NAME, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        binding, semantics = register_card(self.db, self.registry, NAME)
        self.assertTrue(binding["strict_capability_ready"], binding["blockers"])
        trigger, = [
            program for program in semantics.programs_for_oracle(card.oracle_id)
            if program.event == GRAVEYARD_SOURCE_ARRIVAL_EVENT
        ]
        self.assertEqual(graveyard_source_arrival_condition(from_library=True), trigger.event_condition)
        invalid = replace(trigger, event_condition=graveyard_source_arrival_condition())
        report = bind_semantic_program_runtime(invalid, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(report["strict"], report)
        near = replace(card, oracle_text=card.oracle_text.replace("from your library,", "from your hand,"))
        ir = compile_oracle_card(near, **options)
        self.assertFalse(any(node.exact and node.event == GRAVEYARD_SOURCE_ARRIVAL_EVENT
                             for face in ir.faces for node in face.nodes))

    def test_selected_and_empty_sets_shuffle_target_before_caster_draw(self):
        for select_card in (False, True):
            with self.subTest(select_card=select_card):
                game = self.session(47100 + select_card)
                spell = self.add(game.engine, NAME, zone="hand")
                owned = self.add(game.engine, "Plains", seat="B", zone="graveyard", ref="blessing-B")
                foreign = self.add(game.engine, "Plains", seat="C", zone="graveyard", ref="blessing-C")
                self.assert_closed(game, spell)
                game.state.config.semantic_policy = "trusted_only"
                self.prepare(game, mana={"G": 1, "C": 1})
                self.checkpoint(game)
                self.priority(game, "A")
                legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                action = next(row for row in legal if row["id"].startswith("cast:" + spell.ref))
                command = {"action_id": action["id"], "targets": {"player": ["B"], "cards": [foreign.ref]},
                           "pay": "auto"}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:A", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                command["targets"]["cards"] = [owned.ref] if select_card else []
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                game = self.replay(game, load=True)
                hand_size = len(game.state.players["A"].zones["hand"])
                shuffles = game.state.players["B"].stats.get("shuffle_count", 0)
                before_resolution = game.state.event_sequence
                self.resolve_top(game)
                shuffle, = [event for event in game.state.events
                            if event.event_id > before_resolution and event.code == "library.shuffle"]
                draw, = [event for event in game.state.events
                         if event.event_id > before_resolution and event.code == "card.draw"]
                self.assertLess(shuffle.event_id, draw.event_id)
                self.assertEqual(shuffles + 1, game.state.players["B"].stats.get("shuffle_count", 0))
                self.assertEqual(hand_size + 1, len(game.state.players["A"].zones["hand"]))
                self.assertEqual("library" if select_card else "graveyard", game.state.cards[owned.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[foreign.object_id].zone)
                self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
                self.assertFalse(game.state.stack)
                self.replay(game, load=True)

    def test_real_mill_shuffles_all_arrivals_but_discard_does_not_trigger(self):
        for origin in ("library", "hand"):
            with self.subTest(origin=origin):
                game = self.session(47110 + len(origin))
                source = self.add(game.engine, NAME, zone=origin)
                existing = self.add(game.engine, "Plains", zone="graveyard", ref="blessing-existing")
                other = self.add(game.engine, "Plains", zone=origin, ref="blessing-other")
                spell = self.add(game.engine, "Thought Scour" if origin == "library" else "Mind Rot",
                                 seat="B", zone="hand")
                if origin == "library":
                    library = game.state.players["A"].zones["library"]
                    for card in (other, source):
                        library.remove(card.object_id)
                        library.append(card.object_id)
                self.assert_closed(game, source)
                self.assert_closed(game, spell)
                game.state.config.semantic_policy = "trusted_only"
                self.prepare(game, actor="B", active="B", mana={"B": 1, "C": 2, "U": 1})
                self.checkpoint(game)
                self.cast_for(game, "B", spell, ["A"])
                if origin == "hand":
                    pending = self.resolve(game)
                    self.assertEqual(["A"], pending.actors)
                    result = game.act("pilot:A", {"action_id": "choose", "cards": [source.ref, other.ref]})
                    self.assertTrue(result.ok, result.summary)
                    self.assertFalse(any(item.context.get("event") == GRAVEYARD_SOURCE_ARRIVAL_EVENT
                                         for item in game.state.stack))
                else:
                    self.resolve_top(game)
                    trigger, = game.state.stack
                    self.assertEqual(("A", GRAVEYARD_SOURCE_ARRIVAL_EVENT, "library"),
                                     (trigger.controller, trigger.context.get("event"), trigger.context.get("from")))
                members = {source.object_id, existing.object_id, other.object_id}
                self.assertEqual(members, set(game.state.players["A"].zones["graveyard"]))
                game = self.replay(game, load=True)
                if origin == "library":
                    self.resolve_top(game)
                    self.assertFalse(game.state.players["A"].zones["graveyard"])
                    self.assertTrue(members <= set(game.state.players["A"].zones["library"]))
                self.replay(game, load=True)
