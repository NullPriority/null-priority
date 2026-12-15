"""Exercise Survival at the actual second main phase and its response boundary."""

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
from quorune.rules.second_main_tapped_hand_entry import CAPABILITY, second_main_tapped_hand_entry_condition
from scripts.build_test_database import build_fixture_database


KONA = "Kona, Rescue Beastie"


class SecondMainTappedHandEntryTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda"},
        }
        files = [ROOT / "tests" / "fixtures" / "second-main-tapped-hand-entry-cards.json"]
        for filename, names in support.items():
            document = json.loads((ROOT / "tests" / "fixtures" / filename).read_bytes())
            document["cards"] = [card for card in document["cards"] if card["name"] in names]
            assert names == {card["name"] for card in document["cards"]}
            ids = {card["oracle_id"] for card in document["cards"]}
            document["rulings"] = [row for row in document.get("rulings", ()) if row["oracle_id"] in ids]
            file = folder / filename
            file.write_text(json.dumps(document), encoding="utf-8")
            files.append(file)
        path = folder / "second-main-hand-entry.sqlite3"
        build_fixture_database(files, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(KONA, [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_kona_checks_the_second_main_tap_state_then_rechecks_or_uses_departure_history(self):
        for index, mode in enumerate(("no_attack", "ordinary", "untapped", "departed")):
            with self.subTest(mode=mode):
                game = self.session(311593 + index)
                source = self.add(game.engine, KONA, ref="kona-source")
                source.acquired_control_turn_count = -1
                land = self.add(game.engine, "Generic Bound Plains", zone="hand", ref="kona-chosen")
                nonpermanent = self.add(game.engine, "Unsummon", zone="hand", ref="kona-nonpermanent")
                foreign = self.add(game.engine, "Generic Bound Plains", seat="D", zone="hand", ref="kona-private")
                reply = None
                if mode in {"untapped", "departed"}:
                    reply = self.add(game.engine, "Unsummon" if mode == "departed" else "Burst of Strength",
                                     seat="B", zone="hand", ref="kona-response")
                    mana_land = self.add(game.engine, "Island" if mode == "departed" else "Forest",
                                         seat="B", ref="kona-response-land")
                self.assert_closed(game, source)
                self.prepare(game, mana={})
                self.checkpoint(game)
                self.attack(game, [] if mode == "no_attack" else [(source, "B")])
                self.until(game, lambda current: current.state.phase == "postcombat_main")
                if mode == "no_attack":
                    self.assertEqual(0, self.trigger_count(game, source))
                    self.assertFalse(game.state.cards[source.object_id].tapped)
                    self.replay(game, load=True)
                    continue
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertTrue(game.state.cards[source.object_id].tapped)
                if reply is not None:
                    self.priority(game, "B")
                    rows = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
                    mana, = (row for row in rows if mana_land.ref in row["id"] and row.get("mana_ability"))
                    result = game.act("pilot:B", {"action_id": mana["id"], "pay": "auto"})
                    self.assertTrue(result.ok, result.summary)
                    self.cast_for(game, "B", reply, [source.ref])
                    self.resolve_top(game)
                    if mode == "departed":
                        self.assertEqual("hand", game.state.cards[source.object_id].zone)
                    else:
                        self.assertFalse(game.state.cards[source.object_id].tapped)
                game = self.replay(game, load=True)
                decision = self.resolve(game)
                if mode == "untapped":
                    self.assertIsNone(decision)
                    self.assertEqual("hand", game.state.cards[land.object_id].zone)
                    self.replay(game, load=True)
                    continue
                self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                self.assertIsNone(game.packet("pilot:D", full=True)["decision"])
                self.assertNotIn(foreign.ref, json.dumps(game.packet("pilot:A", full=True)))
                before = authoritative_state_hash(game.state)
                for seat, card in (("D", foreign), ("A", nonpermanent)):
                    result = game.act("pilot:" + seat, {"action_id": "choose", "card": card.ref})
                    self.assertFalse(result.ok, result.summary)
                    self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                remaining_plays = game.state.players["A"].land_plays_remaining
                result = game.act("pilot:A", {"action_id": "choose", "card": land.ref})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
                self.assertEqual(remaining_plays, game.state.players["A"].land_plays_remaining)
                self.replay(game, load=True)

    def test_kona_kills_omitted_native_scope_and_keeps_the_second_main_condition(self):
        row = self.db.lookup(KONA, fuzzy=False)

        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile_card(row)
        self.assertEqual("exact", ir.status)
        trigger, = ir.faces[0].nodes
        self.assertIn(CAPABILITY, trigger.capability_dependencies)
        self.assertEqual(second_main_tapped_hand_entry_condition(), trigger.event_condition)
        self.assertNotEqual("exact", compile_card(replace(
            row, oracle_text=row.oracle_text.replace("if Kona is tapped", "if an opponent is tapped"),
        )).status)
        with patch("_quorune_rules_native.native_survival_hand_entry_body", return_value=False):
            without_shape = compile_card(row)
            self.assertFalse(any(CAPABILITY in node.capability_dependencies
                                 for face in without_shape.faces for node in face.nodes))
