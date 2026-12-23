"""Own-turn creature cards satisfy the first eligible graveyard arrival trigger."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase, CardRecord
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from scripts.compact_ci_dependencies import read_card_fixture


FIXTURES = ROOT / "tests" / "fixtures"
CARD = "Crawling Infestation"
MILL = "Fixture Mill Two"
ARRIVAL = "card.enter_graveyard"
LIMIT = "trigger.usage.once_per_turn"


class OwnTurnCreatureArrivalCompilerTests(unittest.TestCase):
    def test_full_own_turn_group_reuses_the_anywhere_event_and_closed_token_result(self):
        text = ("Whenever one or more creature cards are put into your graveyard from anywhere during your turn, "
                "create a 1/1 green Insect creature token. This ability triggers only once each turn.")
        record = CardRecord(
            oracle_id="fixture:own-turn-arrival", name="Fixture Arrival",
            mana_cost="{2}{G}", mana_value=3, type_line="Enchantment",
            oracle_text=text, power=None, toughness=None, loyalty=None, defense=None,
            colors=("G",), color_identity=("G",), keywords=(), produced_mana=(),
            layout="normal", released_at="2026-01-01", legalities={"commander": "legal"},
            faces=(), raw={},
        )
        registry = load_default_capability_registry()

        def compile_text(oracle):
            return compile_oracle_card(replace(record, oracle_text=oracle), capability_registry=registry,
                                       capability_profile="commander_review")

        ir = compile_text(text)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertEqual(text, node.text)
        self.assertEqual(ARRIVAL, node.event)
        self.assertIn({"field": "source_controller_is_active_player", "op": "eq", "value": True},
                      node.event_condition["all"])
        self.assertTrue({LIMIT, "trigger.event.normalized_anywhere_graveyard",
                         "token.creation.fixed_definition"} <= set(node.capability_dependencies))
        self.assertEqual({"schema_version": 1, "kind": "once_per_turn"}, node.trigger_limit)

        for oracle in (
            text.replace("during your turn", "during an opponent's turn"),
            text.replace("creature cards", "noncreature cards"),
            text.replace("create a 1/1 green Insect creature token", "draw a card"),
            text.replace(" This ability triggers only once each turn.", ""),
        ):
            with self.subTest(oracle=oracle):
                self.assertTrue(compile_text(oracle).material_residuals)


class OwnTurnCreatureArrivalNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        standard = FIXTURES / "bound-effect-program-cards.json"
        base = read_card_fixture(standard)
        body = next(row for row in base["cards"] if row["name"] == "Generic Bound Body")
        mill = {**body, "oracle_id": "00000000-0000-4000-8000-000027022801", "name": MILL,
                "type_line": "Instant", "mana_cost": "{0}", "cmc": 0,
                "power": None, "toughness": None, "oracle_text": "Mill two cards."}
        mill_fixture = folder / "mill.json"
        mill_fixture.write_text(json.dumps({**base, "cards": [mill], "rulings": []}), encoding="utf-8")
        path = folder / "own-turn-arrival.sqlite3"
        build_fixture_database([standard, FIXTURES / "crawling-infestation-cards.json", mill_fixture,
                                FIXTURES / "precons-wave4-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Own-turn arrivals", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def test_crawling_infestation_first_own_turn_creature_batch_and_off_turn_replay(self):
        game = self.session(70228101)
        first = self.add(game.engine, CARD, ref="infestation-a")
        off_turn = self.add(game.engine, CARD, seat="B", ref="infestation-b")
        spells = [
            self.add(game.engine, MILL, seat=seat, zone="hand", ref=f"mill-{index}")
            for index, seat in enumerate(("A", "A", "B"))
        ]
        cards = {
            seat: [
                self.add(game.engine, "Generic Bound Body", seat=seat, zone="library", ref=f"body-{seat}-{index}")
                for index in range(count)
            ]
            for seat, count in (("A", 4), ("B", 2))
        }
        for source in (first, off_turn, *spells):
            self.assert_closed(game, source)
        scenario.prepare_checkpoint(self, game)
        self.assertEqual("A", game.state.active_player)

        for seat, spell, observer, expected in zip(
            ("A", "A", "B"), spells, (first, first, off_turn), (1, 0, 0), strict=True,
        ):
            self.cast_for(game, seat, spell)
            self.resolve_top(game)
            self.assertEqual(expected, self.trigger_count(game, observer))
            game = self.replay(game, load=True)
            self.assertIsNone(self.resolve(game))

        for seat, bodies in cards.items():
            for body in bodies:
                self.assertIn(body.object_id, game.state.players[seat].zones["graveyard"])
        token, = (card for card in game.state.cards.values() if card.is_token and card.zone == "battlefield")
        self.assertEqual(("A", "A", "Insect Token"), (token.owner, token.controller, token.printed_name))
        self.replay(game, load=True)
