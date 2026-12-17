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
from quorune.rules.graveyard_self_return import GRAVEYARD_SELF_RETURN_CAPABILITY
from scripts.build_test_database import build_fixture_database

SOURCE = "Centaur Vinecrasher"


class LandArrivalReturnTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import json

        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "land-return.sqlite3"
        fixtures = {
            "bound-effect-program-cards": {"Generic Bound Commander", "Generic Bound Plains", "Generic Bound Body"},
            "additional-conditional-modifier-cards": {"Stone Rain"},
            "enchanted-player-graveyard-mill-cards": {"Millstone"},
            "precons-finish-cards": {SOURCE},
        }
        paths = []
        for name, needed in fixtures.items():
            data = json.loads((ROOT / f"tests/fixtures/{name}.json").read_bytes())
            data["cards"] = [row for row in data["cards"] if row["name"] in needed]
            ids = {row["oracle_id"] for row in data["cards"]}
            data["rulings"] = [row for row in data.get("rulings", []) if row["oracle_id"] in ids]
            subset = path.with_name(f"{name}.json")
            subset.write_text(json.dumps(data), encoding="utf-8")
            paths.append(subset)
        build_fixture_database(paths, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Land return", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_opponent_land_pay_decline(self):
        for pay in (False, True):
            with self.subTest(pay=pay):
                game = self.session(603965 + pay)
                source = self.add(game.engine, SOURCE, zone="graveyard")
                land = self.add(game.engine, "Generic Bound Plains", seat="B", ref="foreign-land")
                rain = self.add(game.engine, "Stone Rain", zone="hand")
                self.assert_closed(game, source)
                self.prepare(game, mana={"R": 1, "G": 4})
                self.checkpoint(game)
                self.cast(game, "A", rain, [land.ref])
                decision = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
                game = self.replay(game, load=True)
                command = {"action_id":"choose", "pay":pay}
                before = authoritative_state_hash(game.state)
                self.assertFalse(game.act("pilot:B", command).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertTrue(game.act("pilot:A", command).ok)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand" if pay else "graveyard", game.state.cards[source.object_id].zone)
                self.assertEqual(0 if pay else 2, game.state.players["A"].mana_pool.get("G", 0))
                self.replay(game, load=True)

    def test_payment_and_dependency(self):
        card = self.db.lookup(SOURCE, fuzzy=False)
        def compile_card(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assert_shared_capability_required(card.oracle_id, GRAVEYARD_SELF_RETURN_CAPABILITY)
        self.assert_shared_capability_required(card.oracle_id, "trigger.event.normalized_anywhere_graveyard")
        ir = compile_card(card)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        (node,) = (n for face in ir.faces for n in face.nodes
                   if GRAVEYARD_SELF_RETURN_CAPABILITY in n.capability_dependencies)
        self.assertEqual(("card.enter_graveyard", "graveyard"), (node.event, node.active_zone))
        self.assertIn("trigger.event.normalized_anywhere_graveyard", node.capability_dependencies)
        changed = replace(card, oracle_text=card.oracle_text.replace("pay {G}{G}", "pay {G}"))
        self.assertNotEqual("exact", compile_card(changed).status)

    def test_entry_counts_all_land_cards(self):
        game = self.session(603967)
        source = self.add(game.engine, SOURCE, zone="hand")
        for seat in "AB":
            self.add(game.engine, "Generic Bound Plains", seat=seat, zone="graveyard", ref="land-" + seat)
        self.add(game.engine, "Generic Bound Body", zone="graveyard")
        self.prepare(game, mana={"C": 3, "G": 1})
        self.checkpoint(game)
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        live = game.state.cards[source.object_id]
        self.assertEqual(("battlefield", 2), (live.zone, live.counters.get("+1/+1")))
        self.assertIn("trample", game.engine._combat_keywords(live))

    def test_simultaneous_mill_and_nonland(self):
        import json
        for land in (True, False):
            game = self.session(603968 + land)
            mill = self.add(game.engine, "Millstone")
            source = self.add(game.engine, SOURCE, zone="library")
            other = self.add(game.engine, "Generic Bound Plains" if land else "Generic Bound Body",
                             zone="library", ref="other-milled")
            library = game.state.players["A"].zones["library"]
            for card in (source, other):
                library.remove(card.object_id)
                library.append(card.object_id)
            self.prepare(game, mana={"G": 4})
            self.checkpoint(game)
            self.assertNotIn(source.ref, json.dumps(game.packet("pilot:B", full=True)))
            self.priority(game, "A")
            actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            action, = (row for row in actions if row["id"].startswith(f"activate:{mill.ref}:"))
            result = game.act("pilot:A", {"action_id": action["id"], "targets": ["A"], "pay": "auto"})
            self.assertTrue(result.ok, result.summary)
            decision = self.resolve(game)
            self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
            if land:
                self.assertEqual("semantic.choice", decision.kind)
                self.assertTrue(game.act("pilot:A", {"action_id": "choose", "pay": True}).ok)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand", game.state.cards[source.object_id].zone)
            else:
                self.assertIsNone(decision)
            self.replay(game, load=True)

    def test_land_condition_mutation(self):
        from unittest.mock import patch
        with patch("quorune.rules.graveyard_self_return.land_arrival_condition", return_value={}):
            self.assert_mutation_detected(type(self)("test_payment_and_dependency"))
