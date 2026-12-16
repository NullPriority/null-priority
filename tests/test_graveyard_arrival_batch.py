from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.graveyard_arrival_batch import arrival_batch_spec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.native_rules import native
from quorune.public_zone_moves import PublicZoneMoveError, PublicZoneMoveSetSpec
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database

SPELL = "Thrilling Encore"
ETB = "Twilight Shepherd"


class ArrivalBatchTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "arrival.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures" / name for name in (
            "precons-finish-cards.json",
            "same-turn-graveyard-return-sets-cards.json", "precons-wave2-cards.json",
        )], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Arrival", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def scenario(self, name):
        game = self.session(410705)
        source = self.add(game.engine, name, zone="hand")
        wrath = self.add(game.engine, "Wrath of God", zone="hand")
        own = self.add(game.engine, "Grizzly Bears", ref="arrive-own")
        enemy = self.add(game.engine, "Grizzly Bears", seat="B", ref="arrive-other")
        old = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="arrive-old")
        self.assert_closed(game, source)
        reserve = {"C": 4, "B": 1} if name == SPELL else {"C": 3, "W": 3}
        self.prepare(game, mana={**reserve, "C": reserve["C"] + 2, "W": reserve.get("W", 0) + 2})
        self.checkpoint(game)
        self.cast_for(game, "A", wrath, reserve=reserve)
        self.resolve_top(game)
        self.priority(game, "A")
        offer = self.action(game, "A", source)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": offer["id"], "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast_for(game, "A", source)
        game = self.replay(game, load=True)
        self.settle(game)
        a, b, prior, spent = (game.state.cards[c.object_id] for c in (own, enemy, old, wrath))
        self.assertEqual(("graveyard", "graveyard"), (prior.zone, spent.zone))
        if name == SPELL:
            self.assertEqual(("battlefield", "A", "battlefield", "A", "B"),
                             (a.zone, a.controller, b.zone, b.controller, b.owner))
        else:
            self.assertEqual(("hand", "graveyard"), (a.zone, b.zone))
        self.replay(game, load=True)

    def test_death_arrivals_rollback_replay(self):
        game = self.session(410706)
        source = self.add(game.engine, "Gerrard, Weatherlight Hero", ref="death-source")
        own = self.add(game.engine, "Grizzly Bears", ref="death-own")
        other = self.add(game.engine, "Grizzly Bears", seat="B", ref="death-other")
        old = self.add(game.engine, "Grizzly Bears", zone="graveyard", ref="death-old")
        wrath = self.add(game.engine, "Wrath of God", zone="hand")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 2, "W": 2})
        self.checkpoint(game)
        offer = self.action(game, "A", wrath)
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": offer["id"], "pay": "auto"}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast_for(game, "A", wrath)
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.settle(game)
        self.assertEqual(
            ["exile", "battlefield", "graveyard", "graveyard", "graveyard"],
            [game.state.cards[c.object_id].zone for c in (source, own, other, old, wrath)],
        )
        self.replay(game, load=True)

    def test_death_arrivals_withdrawal(self):
        for capability in ("zone.move.current_turn_graveyard_arrivals", "zone.reanimate.after_source_death_exile"):
            self.assert_requires_capability("8a1e8435-16f2-475b-a8a9-7b9f0cf4594a", capability)

    def test_death_arrivals_order_and_rejection(self):
        from quorune.compiler.event_card_return_templates import _source_death_exile_then_owned_return
        from quorune.event_card_return import death_exile_then_return_node_capabilities

        body = self.db.lookup("Gerrard, Weatherlight Hero", fuzzy=False).oracle_text.split("dies, ")[1]
        _, effects, schema, _ = _source_death_exile_then_owned_return(body)
        self.assertIsNone(schema)
        self.assertTrue(death_exile_then_return_node_capabilities(effects, schema))
        self.assertFalse(death_exile_then_return_node_capabilities(effects[::-1], schema))
        self.assertIsNone(_source_death_exile_then_owned_return(body.replace("this turn", "last turn")))
        self.assertIsNone(_source_death_exile_then_owned_return(body.replace("your graveyard", "all graveyards")))

    def test_death_arrivals_mutation(self):
        with patch.object(native, "death_exile_arrival_batch", return_value=False):
            self.assert_mutation_detected(type(self)("test_death_arrivals_withdrawal"))

    def test_arrive_normal_action(self):
        self.scenario(SPELL)

    def test_arrive_rollback_replay(self):
        self.scenario(ETB)

    def test_arrive_withdrawal(self):
        for name in (SPELL, ETB):
            self.assert_requires_capability(self.db.lookup(name, fuzzy=False).oracle_id, "zone.move.current_turn_graveyard_arrivals")

    def test_arrive_native_parity(self):
        for name, expected in ((SPELL, ("any", "battlefield", "actor", ["creature"])),
                               (ETB, ("actor", "hand", None, []))):
            text = self.db.lookup(name, fuzzy=False).oracle_text.splitlines()[int(name == ETB)]
            body = text.removeprefix("When this creature enters, ").casefold()
            self.assertEqual(expected, native.graveyard_arrival_batch(body))
            spec = arrival_batch_spec(body)
            self.assertEqual(spec, PublicZoneMoveSetSpec.from_dict(spec.to_dict()))
            self.assertEqual(expected[:2], (spec.seat_relation.value, spec.destination.value))
            self.assertIsNone(arrival_batch_spec(body.replace("this turn", "last turn")))

    def test_arrive_mutation(self):
        with patch.object(native, "graveyard_arrival_batch", return_value=None):
            self.assert_mutation_detected(type(self)("test_arrive_native_parity"))

    def test_arrive_rejection(self):
        text = self.db.lookup(SPELL, fuzzy=False).oracle_text.casefold()
        with self.assertRaises(PublicZoneMoveError):
            replace(arrival_batch_spec(text), battlefield_tapped=True)
        self.assertIsNone(arrival_batch_spec(
            "exile it and return to the battlefield all artifact and creature cards in your graveyard "
            "that were put there from the battlefield this turn."
        ))
