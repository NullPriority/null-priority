"""A declined optional Mill result leaves the next committed group eligible."""

import scenario_protocol_fixture as scenario
import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.committed_nonland_mill import MILL_COUNT, MILL_EVENT
from quorune.rules.trigger_limits import MILL_OPTIONAL_TOKEN_LIMIT_VERSION, OPTIONAL_RESULT_LIMIT_KIND
from scripts.build_test_database import build_fixture_database


SOURCE = "Screeching Scorchbeast"
MILL = "Tome Scour"
BODY = "Grizzly Bears"
COMMANDER = "Generic Bound Commander"
FILLER = "Generic Bound Plains"


class ScreechingScorchbeastTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        support["cards"] = [row for row in support["cards"] if row["name"] in {COMMANDER, FILLER}]
        support["rulings"] = []
        filtered = folder / "bound-support.json"
        filtered.write_text(json.dumps(support), encoding="utf-8")
        db = folder / "scorchbeast.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/screeching-scorchbeast-cards.json", filtered], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(SOURCE, [DeckEntry(COMMANDER, 1, "commander"),
                                             DeckEntry(FILLER, 30)], [COMMANDER])

    def _mill(self, game, spell, seat):
        self.cast_for(game, "A", spell, [seat])
        self.resolve_top(game)

    def _choose(self, game, value, count):
        decision = self.resolve(game)
        self.assertIsNotNone(decision)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        self.assertEqual(count, game.state.stack[-1].context[MILL_COUNT])
        before = authoritative_state_hash(game.state)
        command = {"action_id": "choose", "choice": value}
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        game = self.replay(game, load=True)
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.settle(game)
        return game

    def test_scorchbeast_declines_then_creates_the_next_committed_nonland_count_once(self):
        game = self.session(7123619)
        source = self.add(game.engine, SOURCE, ref="scorchbeast-source")
        spells = [self.add(game.engine, MILL, zone="hand", ref=f"scour-{index}")
                  for index in range(4)]
        later = self.add(game.engine, BODY, seat="B", zone="library", ref="scorchbeast-later-bear")
        for index in range(4):
            self.add(game.engine, FILLER, seat="B", zone="library", ref=f"scorchbeast-gap-{index}")
        earlier = self.add(game.engine, BODY, seat="B", zone="library", ref="scorchbeast-earlier-bear")
        pair = [self.add(game.engine, BODY, seat="C", zone="library", ref=f"scorchbeast-pair-{index}")
                for index in range(2)]
        self.assert_closed(game, source)
        self.assert_closed(game, spells[0])
        scenario.prepare_checkpoint(self, game, mana={"U": 4})

        self._mill(game, spells[0], "D")
        self.assertEqual(0, self.trigger_count(game, source))
        self._mill(game, spells[1], "B")
        self.assertEqual("graveyard", game.state.cards[earlier.object_id].zone)
        self.assertEqual("library", game.state.cards[later.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, source))
        game = self._choose(game, "decline", 1)
        self.assertFalse(any(card.is_token and card.zone == "battlefield" for card in game.state.cards.values()))

        self._mill(game, spells[2], "C")
        self.assertTrue(all(game.state.cards[card.object_id].zone == "graveyard" for card in pair))
        self.assertEqual(1, self.trigger_count(game, source))
        game = self._choose(game, "apply", 2)
        tokens = [card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield"]
        self.assertEqual(2, len(tokens))
        for token in tokens:
            self.assertEqual("A", token.controller)
            data = game.engine._effective_card_data(token)
            self.assertEqual({"zombie", "mutant"}, set(game.engine._type_parts(data["type_line"])[1]))
            self.assertEqual(["B"], list(data["colors"]))
            self.assertEqual((2, 2), tuple(game.engine._numeric_stat(token.object_id, kind)
                                          for kind in ("power", "toughness")))

        self._mill(game, spells[3], "B")
        self.assertEqual("graveyard", game.state.cards[later.object_id].zone)
        self.assertEqual(0, self.trigger_count(game, source))
        self.settle(game)
        self.replay(game, load=True)

    def test_scorchbeast_requires_the_exact_once_per_turn_optional_token_result(self):
        import _quorune_rules_native as native

        card = self.db.lookup(SOURCE, fuzzy=False)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(card, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        trigger, = (node for node in ir.faces[0].nodes if node.event == MILL_EVENT)
        self.assertEqual({"schema_version": MILL_OPTIONAL_TOKEN_LIMIT_VERSION,
                          "kind": OPTIONAL_RESULT_LIMIT_KIND}, trigger.trigger_limit)
        self.assertEqual({
            "op": "offer_optional_effect", "player": "$controller", "effects": [{
                "op": "create_token", "controller": "$controller", "name": "Zombie Mutant Token",
                "quantity": "$context." + MILL_COUNT, "characteristics": {
                    "type_line": "Token Creature — Zombie Mutant", "literal_token_name_version": 1,
                    "colors": ["B"], "power": "2", "toughness": "2",
                },
            }],
        }, trigger.effects[0])
        alternate = replace(card, oracle_text=card.oracle_text.replace("Do this only once each turn.",
                                                                      "This ability triggers only once each turn."))
        self.assertNotEqual("exact", compile_oracle_card(alternate, **options).status)
        compiler = native.OutcomeTemplates

        class WithdrawOptionalMillTokens:
            def __getattr__(self, name):
                return getattr(compiler, name)

            def committed_nonland_mill_optional_token_text(self, _):
                return False

        with patch.object(native, "OutcomeTemplates", WithdrawOptionalMillTokens()):
            self.assertNotEqual("exact", compile_oracle_card(card, **options).status)
