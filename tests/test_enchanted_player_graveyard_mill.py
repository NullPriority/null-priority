"""The enchanted player's actual all-origin graveyard arrivals drive Mill."""

import json
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture

from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.enchanted_player_graveyard_mill import (
    CAPABILITY, FIELD, enchantment_end_step_mill_capabilities,
)
from scripts.build_test_database import build_fixture_database


FRAYING = "Fraying Sanity"


class EnchantedPlayerGraveyardMillTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "enchanted-player-graveyard-mill-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            document["cards"] = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in document["cards"]}
            ids = {card["oracle_id"] for card in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "enchanted-player-graveyard-mill.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(FRAYING, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def tap_for_mana(self, game, seat, lands):
        self.priority(game, seat)
        for land in lands:
            rows = game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["legal"]["actions"]
            action, = (row for row in rows if land.ref in row["id"] and row.get("mana_ability"))
            result = game.act("pilot:" + seat, {"action_id": action["id"], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)

    def test_fraying_sanity_counts_current_arrivals_and_retains_the_enchanted_seat_at_departure(self):
        for remove_aura in (False, True):
            with self.subTest(remove_aura=remove_aura):
                game = self.session(311554 + int(remove_aura))
                fraying = self.add(game.engine, FRAYING, zone="hand", ref="fraying-source")
                millstone = self.add(game.engine, "Millstone", ref="fraying-millstone")
                old_card = self.add(game.engine, "Grizzly Bears", seat="B", zone="graveyard", ref="fraying-old-grave")
                answer = self.add(game.engine, "Disenchant" if remove_aura else "Cremate",
                                  seat="C" if remove_aura else "B", zone="hand", ref="fraying-response")
                mana_lands = [
                    self.add(game.engine, "Plains", seat="C", ref=f"fraying-response-land-{i}") for i in range(2)
                ] if remove_aura else [self.add(game.engine, "Swamp", seat="B", ref="fraying-response-land")]
                self.assert_closed(game, fraying)
                self.assert_closed(game, millstone)
                self.prepare(game, mana={"C": 4, "U": 1})
                self.checkpoint(game)
                self.cast_for(game, "A", fraying, ["B"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("player:B", game.state.cards[fraying.object_id].attached_to)
                self.priority(game, "A")
                actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                mill_action, = (row for row in actions if row["id"].startswith(f"activate:{millstone.ref}:"))
                result = game.act("pilot:A", {"action_id": mill_action["id"], "targets": ["B"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                milled = [game.state.cards[object_id] for object_id in game.state.players["B"].zones["graveyard"]
                          if object_id != old_card.object_id]
                self.assertEqual(2, len(milled))
                self.until(game, lambda current: self.trigger_count(current, fraying) == 1)
                self.assertEqual(("A", "end_step"), (game.state.active_player, game.state.step))
                responder = answer.owner
                self.tap_for_mana(game, responder, mana_lands)
                self.cast_for(game, responder, answer, [fraying.ref if remove_aura else milled[0].ref])
                self.resolve_top(game)
                before = {seat: len(game.state.players[seat].zones["library"]) for seat in "ABCD"}
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                expected = 2 if remove_aura else 3
                self.assertEqual({**before, "B": before["B"] - expected},
                                 {seat: len(game.state.players[seat].zones["library"]) for seat in "ABCD"})
                self.assertEqual("graveyard", game.state.cards[old_card.object_id].zone)
                self.replay(game, load=True)

    def test_fraying_sanity_rejects_non_arrival_counts_and_mutated_recipient_markers(self):
        row = self.db.lookup(FRAYING, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(row)
        self.assertEqual("exact", ir.status)
        trigger, = (node for node in ir.faces[0].nodes if node.event == "step.begin")
        self.assertIn(CAPABILITY, trigger.capability_dependencies)
        self.assertIsNone(trigger.target_schema)
        counterexample = replace(row, oracle_text=row.oracle_text.replace("from anywhere this turn", "from hand this turn"))
        self.assertNotEqual("exact", compile_card(counterexample).status)
        raw = trigger.effects[0]
        for effect in ({**raw, FIELD: True}, {**raw, "player": "$context.player"}, {**raw, "count": 2}):
            self.assertEqual((), enchantment_end_step_mill_capabilities(effect, None))
