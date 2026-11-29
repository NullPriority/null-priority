"""Native witness for the reusable linked creature choice and departure pair."""

from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.chosen_creature_departure import LINKED_CREATURE_CAPABILITY, read_chosen_creature_departure_links
from scripts.build_test_database import build_fixture_database


SOURCE = "Ascent Tracker // Ascent Dragon"


class ChosenCreatureDepartureTests(InheritedNativeFixture, TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "linked-creature.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/priority-concession-stabilization-cards.json",
            ROOT / "tests/fixtures/current-life-effect-amount-cards.json",
            ROOT / "tests/fixtures/chosen-creature-departure-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Linked creature witness", [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    def native_scene(self, seed, *, opposing):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, SOURCE, zone="hand", ref="linked-creature-source")
        other = self.add(game.engine, "Grizzly Bears", ref="affected-bear")
        chosen = self.add(game.engine, "Grizzly Bears", seat="B", ref="chosen-bear") if opposing else None
        shock = self.add(game.engine, "Shock", zone="hand", ref="chosen-bear-answer")
        self.assert_closed(game, source)
        self.prepare(game, mana={"R": 2})
        self.checkpoint(game)
        self.cast_for(game, "A", source, reserve={"R": 1})
        self.resolve_top(game)
        return game, source, other, chosen, shock

    def test_native_choice_leaves_one_creature_and_transforms_when_it_departs(self):
        game, source, other, chosen, shock = self.native_scene(144001, opposing=True)
        decision = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        game = self.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        answer = {"action_id": "choose", "objects": [chosen.ref]}
        self.assertFalse(game.act("pilot:B", answer).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertTrue(game.act("pilot:A", answer).ok)
        self.settle(game)
        link, = read_chosen_creature_departure_links(game.state.cards[source.object_id])
        self.assertEqual(chosen.logical_object_id, link.selected.logical_object_id)
        self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[chosen.object_id].zone)
        self.assertEqual(0, game.state.cards[source.object_id].transform_count)
        self.cast_for(game, "A", game.state.cards[shock.object_id], [chosen.ref])
        self.settle(game)
        self.assertEqual("Ascent Dragon", game.state.cards[source.object_id].active_face)
        self.assertEqual(1, game.state.cards[source.object_id].transform_count)
        self.replay(game, load=True)

    def test_empty_opposing_set_still_applies_the_fixed_modifier(self):
        game, source, other, _, _ = self.native_scene(144002, opposing=False)
        self.settle(game)
        self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self.assertEqual((), read_chosen_creature_departure_links(game.state.cards[source.object_id]))
        self.replay(game, load=True)

    def test_compiler_requires_the_complete_original_pair(self):
        record = self.db.lookup(SOURCE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        front = ir.faces[0].nodes
        self.assertEqual(2, len(front))
        self.assertTrue(all(LINKED_CREATURE_CAPABILITY in node.capability_dependencies for node in front))
        faces = list(record.faces)
        faces[0] = {**faces[0], "oracle_text": faces[0]["oracle_text"].replace("-2/-2", "-2/-1")}
        mutated = compile_oracle_card(replace(record, faces=faces), **options)
        self.assertNotEqual("exact", mutated.status)

    def test_removing_the_linked_departure_observer_breaks_the_native_witness(self):
        with patch("quorune.rules.chosen_creature_departure.chosen_creature_departure_matches", return_value=False):
            with self.assertRaisesRegex(AssertionError, "Ascent Dragon"):
                self.test_native_choice_leaves_one_creature_and_transforms_when_it_departs()
