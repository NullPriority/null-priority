"""Exact post-draw discard threshold through the ordinary combat trigger path."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture

from quorune.carddb import CardDatabase
from quorune.continuous_conditions import FixedPublicStateConditionKind
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.resolution_conditions import RESOLUTION_CONDITION_CAPABILITY, validate_resolution_condition_instruction
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


LOOTER = "Shoreline Looter"


class ThresholdLootingTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Generic Bound Growth"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "threshold-looting-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            document["cards"] = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in document["cards"]}
            ids = {card["oracle_id"] for card in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "threshold-looting.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(LOOTER, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_shoreline_looter_draws_before_checking_the_live_graveyard_and_replays(self):
        for remove_one in (False, True):
            with self.subTest(remove_one=remove_one):
                game = self.session(311420 + int(remove_one))
                source = self.add(game.engine, LOOTER, ref="looter-source")
                source.acquired_control_turn_count = -1
                graves = [self.add(game.engine, "Generic Bound Growth", zone="graveyard", ref=f"looter-grave-{index}")
                          for index in range(7)]
                discard = self.add(game.engine, "Generic Bound Growth", zone="hand", ref="looter-own")
                foreign = self.add(game.engine, "Generic Bound Growth", seat="D", zone="hand", ref="looter-foreign")
                answer = self.add(game.engine, "Cremate", seat="B", zone="hand", ref="looter-answer")
                swamp = self.add(game.engine, "Swamp", seat="B", ref="looter-response-mana")
                self.assert_closed(game, source)
                self.prepare(game, mana={})
                self.checkpoint(game)
                self.attack(game, [(source, "B")])
                self.until(game, lambda state: self.trigger_count(state, source) == 1)
                stack = game.state.stack[-1]
                self.assertEqual(("B", "player", True, []), (
                    stack.context["target"], stack.context["target_kind"], stack.context["combat"], stack.targets,
                ))
                if remove_one:
                    self.priority(game, "B")
                    actions = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    mana, = (row for row in actions if swamp.ref in row["id"] and row.get("mana_ability"))
                    tapped = game.act("pilot:B", {"action_id": mana["id"], "pay": "auto"})
                    self.assertTrue(tapped.ok, tapped.summary)
                    self.cast_for(game, "B", answer, [graves[0].ref])
                    self.resolve_top(game)
                    self.assertEqual("exile", game.state.cards[graves[0].object_id].zone)
                count = len(game.state.players["A"].zones["hand"])
                decision = self.resolve(game)
                self.assertEqual(count + 1, len(game.state.players["A"].zones["hand"]))
                if remove_one:
                    self.assertEqual(["A"], decision.actors)
                    self.assertIsNone(game.packet("pilot:D", full=True)["decision"])
                    self.assertNotIn(foreign.ref, json.dumps(game.packet("pilot:A", full=True)))
                    choice = {"action_id": "choose", "cards": [discard.ref]}
                    before = authoritative_state_hash(game.state)
                    rejected = game.act("pilot:D", choice)
                    self.assertFalse(rejected.ok)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    game = self.replay(game, load=True)
                    result = game.act("pilot:A", choice)
                    self.assertTrue(result.ok, result.summary)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("graveyard", game.state.cards[discard.object_id].zone)
                else:
                    self.assertIsNone(decision)
                    self.assertEqual("hand", game.state.cards[discard.object_id].zone)
                self.replay(game, load=True)

    def test_shoreline_looter_kills_omission_and_requires_the_exact_threshold(self):
        original = self.db.lookup(LOOTER, fuzzy=False)

        def compile_record(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_record(original)
        self.assertEqual("exact", ir.status)
        node, = (node for node in ir.faces[0].nodes if node.event == "damage.dealt.self")
        self.assertIn(RESOLUTION_CONDITION_CAPABILITY, node.capability_dependencies)
        draw, wrapper = node.effects
        self.assertEqual(("draw", 1, True), (draw["op"], draw["count"], draw["private"]))
        condition, (discard,) = validate_resolution_condition_instruction(wrapper)
        self.assertEqual((FixedPublicStateConditionKind.QUERY_COUNT_AT_MOST, 6), (condition.kind, condition.amount))
        self.assertEqual((("graveyard",), False), (condition.quantity.query.zones, condition.quantity.query.token))
        self.assertEqual(("choose_cards_apnap", 1, True), (discard["op"], discard["count"], discard["hidden"]))
        for wording in ("eight or more", "seven cards"):
            counterfeit = replace(original, oracle_text=original.oracle_text.replace("seven or more", wording))
            self.assertNotEqual("exact", compile_record(counterfeit).status)
        with patch("_quorune_rules_native.native_source_combat_threshold_loot", return_value=False):
            self.assertNotEqual("exact", compile_record(original).status)
