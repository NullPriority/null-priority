"""Native linked opponent wins through transform and actual elimination."""
import scenario_protocol_fixture as scenario
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import test_zenos_linked_card as linked
from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.transform_opponent_designation import current_transform_opponent
from scripts.build_test_database import build_fixture_database


class ZenosTransformWinTests(InheritedNativeFixture, unittest.TestCase):
    accept = linked.ZenosLinkedCardTests.accept
    deny = linked.ZenosLinkedCardTests.deny
    current = staticmethod(linked.ZenosLinkedCardTests.current)
    triggers = staticmethod(linked.ZenosLinkedCardTests.triggers)
    cast_paid = linked.ZenosLinkedCardTests.cast_paid
    pick_opponent = linked.ZenosLinkedCardTests.pick_opponent
    concede = linked.ZenosLinkedCardTests.concede

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        local = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        inputs = [
            ("bound-effect-program-cards.json", {"Generic Bound Commander", "Generic Bound Plains"}),
            ("creature-subtype-set-results-cards.json", {"Amoeboid Changeling"}),
            ("mutate-casting-cards.json", {"Sea-Dasher Octopus"}),
        ]
        subsets = []
        for filename, names in inputs:
            data = json.loads((fixtures / filename).read_bytes())
            data["cards"] = [row for row in data["cards"] if row["name"] in names]
            ids = {row["oracle_id"] for row in data["cards"]}
            data["rulings"] = [row for row in data["rulings"] if row["oracle_id"] in ids]
            subset = local / filename
            subset.write_text(json.dumps(data), encoding="utf-8")
            subsets.append(subset)
        database = local / "zenos-transform-win.sqlite3"
        build_fixture_database([*subsets, fixtures / "zenos-linked-card-cards.json"], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Zenos transform win", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def start(self, seed, *, zone="battlefield"):
        game = self.session(seed)
        source = self.add(game.engine, linked.ZENOS, zone=zone)
        if zone == "battlefield":
            source.active_face = linked.FRONT
        moonmist = self.add(game.engine, "Moonmist", zone="hand")
        return game, source, moonmist

    def creature_types(self, game, source):
        return {subtype.casefold() for subtype in game.engine._effective_type_parts(self.current(game, source))[1]}

    def change_creature_types(self, game, amoeboid, source, instruction):
        self.priority(game, "A")
        ability, = [row for row in game.engine._activated_abilities(self.current(game, amoeboid))
                    if instruction in row.effect_text.casefold()]
        self.accept(game, "A", {"action_id": "activate:" + amoeboid.ref + ":" + ability.ability_id,
                                "targets": [source.ref], "pay": "auto"})
        self.assertIsNone(self.resolve(game))

    def test_merged_physical_top_transforms_chooses_and_wins(self):
        game, source, moonmist = self.start(104021451)
        remove = self.add(game.engine, "Amoeboid Changeling", ref="remove-source-types")
        add = self.add(game.engine, "Amoeboid Changeling", ref="add-source-types")
        remove.acquired_control_turn_count = add.acquired_control_turn_count = -1
        octopus = self.add(game.engine, "Sea-Dasher Octopus", zone="hand")
        for card in (source, moonmist, remove, add, octopus):
            self.assert_closed(game, card)
        scenario.prepare_checkpoint(self, game, mana={"C": 5, "G": 1, "U": 2})
        self.assertIn("human", self.creature_types(game, source))
        self.change_creature_types(game, remove, source, "loses all creature types")
        self.assertNotIn("human", self.creature_types(game, source))
        self.priority(game, "A")
        action = self.action(game, "A", octopus)
        option, = [row for row in action["cost_options"] if row["id"].startswith("mutate")]
        self.accept(game, "A", {"action_id": action["id"], "cost_option": option["id"],
                                "targets": [source.ref], "pay": "auto"})
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        self.accept(game, "A", {"action_id": "choose", "choice": "bottom"})
        current = self.current(game, source)
        top = current.permanent_composition.parts[0]
        self.assertEqual(source.object_id, top.identity.object_id)
        self.assertEqual(linked.FRONT, top.card_state["active_face"])
        identity = current.logical_object_id
        self.change_creature_types(game, add, source, "gains all creature types")
        self.assertIn("human", self.creature_types(game, source))
        self.cast_paid(game, "A", moonmist, {"C": 1, "G": 1})
        pending = self.resolve(game)
        self.assertEqual(("permanent.transform_opponent", ["A"]), (pending.kind, pending.actors))
        self.assertEqual(0, self.current(game, source).transform_count)
        game = self.replay(game, load=True)
        self.accept(game, "A", {"action_id": "choose", "choice": "B"})
        current = self.current(game, source)
        top = current.permanent_composition.parts[0]
        self.assertEqual((identity, 1), (current.logical_object_id, current.transform_count))
        self.assertEqual((source.object_id, linked.BACK), (top.identity.object_id, top.card_state["active_face"]))
        self.assertEqual("B", current_transform_opponent(current))
        self.assertIn("flying", game.engine._combat_keywords(current))
        self.concede(game, "B")
        win, = self.triggers(game, source)
        self.assertEqual(("A", "player.lost_game", "B"), (win.controller, win.context["event"], win.context["player"]))
        self.assertIsNone(game.state.winner)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.winner)
        self.replay(game, load=True)

    def test_back_face_entry_has_no_choice_and_cannot_trigger_on_loss(self):
        game, source, _ = self.start(104021452, zone="exile")
        entered = game.engine.move_card(source.object_id, "battlefield", controller="A", enter_face=linked.BACK,
                                        semantic_events=True, reason="Fixture enters directly on its back face")
        self.assertEqual((linked.BACK, 0), (entered.active_face, entered.transform_count))
        self.assertIsNone(current_transform_opponent(entered))
        self.assertNotEqual("permanent.transform_opponent", getattr(game.state.pending_decision, "kind", None))
        scenario.prepare_checkpoint(self, game, mana={})
        self.concede(game, "B")
        self.assertFalse(game.state.players["B"].in_game)
        self.assertFalse(self.triggers(game, source))
        self.assertIsNone(game.state.winner)
        self.replay(game, load=True)

    def test_last_opponent_loss_ends_game_before_trigger_placement(self):
        game, source, moonmist = self.start(104021453)
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "G": 1})
        self.cast_paid(game, "A", moonmist, {"C": 1, "G": 1})
        game = self.pick_opponent(game, "A", source, "B")
        self.concede(game, "C")
        self.concede(game, "D")
        self.assertIsNone(game.state.winner)
        self.assertFalse(self.triggers(game, source))
        self.concede(game, "B")
        self.assertEqual("A", game.state.winner)
        self.assertFalse(self.triggers(game, source))
        self.replay(game, load=True)

    def test_disabling_the_exact_loss_match_breaks_the_native_witness(self):
        game, source, moonmist = self.start(104021454)
        scenario.prepare_checkpoint(self, game, mana={"C": 1, "G": 1})
        self.cast_paid(game, "A", moonmist, {"C": 1, "G": 1})
        game = self.pick_opponent(game, "A", source, "B")
        with patch("quorune.rules.transform_opponent_win.chosen_transform_opponent_lost", return_value=False):
            self.concede(game, "B")
        self.assertFalse(game.state.players["B"].in_game)
        self.assertFalse(self.triggers(game, source))
        self.assertIsNone(game.state.winner)
