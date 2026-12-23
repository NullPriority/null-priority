"""Committed noncombat damage excess and its locked resolution follow-up."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.excess_damage import EXCESS_TRAMPLE_CAPABILITY, committed_recipient_excess
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
from native_database_fixture import native_database_teardown


CARD = "Overwhelming Victory"
FIXTURE = ROOT / "tests/fixtures/committed-excess-damage-cards.json"


class CommittedExcessDamageTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = TemporaryDirectory()
        db = Path(cls.temp.name) / "committed-excess.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json", FIXTURE], db)
        cls.db = CardDatabase(db)
        cls.registry = load_default_capability_registry()
        command = "Generic Bound Commander"
        cls.deck = DeckDefinition("Committed excess", [
            DeckEntry(command, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [command])

    tearDownClass = native_database_teardown(temporary_attribute='temp')

    def test_exact_excess_instruction_rejects_wrong_target_or_result(self):
        card = self.db.lookup(CARD, fuzzy=False)

        def compile(record):
            return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

        ir = compile(card)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIn(EXCESS_TRAMPLE_CAPABILITY, node.capability_dependencies)
        for old, new in (("to target creature", "to any target"),
                         ("+X/+0", "+X/+X"), ("excess damage", "prevented damage")):
            with self.subTest(new=new):
                self.assertNotEqual("exact", compile(
                    replace(card, oracle_text=card.oracle_text.replace(old, new)),
                ).status)

    def test_local_excess_reads_pre_damage_threshold_and_actual_multitype_recipient(self):
        card = SimpleNamespace(object_id="recipient", logical_object_id="recipient@1", zone="battlefield",
                               marked_damage=1, deathtouch_damage=False, counters={"loyalty": 2})
        host = SimpleNamespace(state=SimpleNamespace(cards={"recipient": card}),
                               _effective_card_data=lambda _c: {"type_line": "Creature Planeswalker"},
                               _type_parts=lambda _: ({"creature", "planeswalker"}, set(), set()),
                               _numeric_stat=lambda _id, _stat: 4)
        event = SimpleNamespace(target_kind="permanent", target_object_id="recipient", target_logical_object_id="recipient@1",
                                dealt_amount=5, source_keywords=())
        self.assertEqual([3], [row.amount for row in committed_recipient_excess(host, (event,))])
        event.source_keywords = ("deathtouch",)
        self.assertEqual([4], [row.amount for row in committed_recipient_excess(host, (event,))])
        event.dealt_amount = 0
        self.assertEqual((), committed_recipient_excess(host, (event,)))
        event.dealt_amount = 5
        event.target_logical_object_id = "recipient@0"
        with self.assertRaises(ValueError):
            committed_recipient_excess(host, (event,))

    def test_defense_loyalty_excess_after_prevention(self):
        card = SimpleNamespace(object_id="x", logical_object_id="x@1", zone="battlefield",
                               counters={"loyalty": 4, "defense": 2})
        types = {"planeswalker", "battle"}
        host = SimpleNamespace(state=SimpleNamespace(cards={"x": card}),
                               _effective_card_data=lambda _: {"type_line": "Planeswalker Battle"},
                               _type_parts=lambda _: (types, set(), set()))

        def excess(prevented):
            hits = tuple(SimpleNamespace(
                target_kind="permanent", target_object_id="x", target_logical_object_id="x@1",
                source_logical_object_id=source, source_keywords=(), dealt_amount=amount,
            ) for source, amount in (("a", 3), ("b", 3 - prevented)))
            result, = committed_recipient_excess(host, hits)
            return result.amount

        self.assertEqual((4, 2), (excess(0), excess(2)))
        types.remove("battle")
        self.assertEqual((2, 0), (excess(0), excess(2)))
        self.assertEqual({"loyalty": 4, "defense": 2}, card.counters)


    def test_defense_and_prevented_deathtouch_in_simultaneous_damage(self):
        types = {"creature", "planeswalker", "battle"}
        card = SimpleNamespace(object_id="x", logical_object_id="x@1", zone="battlefield",
                       counters={"loyalty": 4, "defense": 2}, marked_damage=1,
                       deathtouch_damage=False)
        host = SimpleNamespace(state=SimpleNamespace(cards={"x": card}),
                       _effective_card_data=lambda _: {"type_line": "Creature Planeswalker Battle"},
                       _type_parts=lambda _: (types, set(), set()),
                       _numeric_stat=lambda *_: 6)

        def event(source, amount, keywords=()):
            return SimpleNamespace(target_kind="permanent", target_object_id="x",
                  target_logical_object_id="x@1", source_logical_object_id=source,
                  dealt_amount=amount, source_keywords=keywords)

        for second, keywords, expected in (
            (0, ("deathtouch",), 0), (3, (), 3), (3, ("deathtouch",), 4)
        ):
            batch = (event("a", 2), event("b", second, keywords))
            for order in (batch, batch[::-1]):
                with self.subTest(order=order):
                    rows = committed_recipient_excess(host, order)
                    self.assertEqual([(r.logical_object_id, r.amount) for r in rows],
                                     [("x@1", expected)])
        self.assertEqual(card.counters, {"loyalty": 4, "defense": 2})

    def test_simultaneous_final_amounts_use_one_threshold_per_recipient(self):
        from unittest.mock import patch
        from quorune import excess_damage

        cards = {
            key: SimpleNamespace(object_id=key, logical_object_id=key + "@1", zone="battlefield",
                                 marked_damage=1, deathtouch_damage=False, counters={})
            for key in ("exact", "over")
        }
        host = SimpleNamespace(state=SimpleNamespace(cards=cards),
                               _effective_card_data=lambda _: {"type_line": "Creature"},
                               _type_parts=lambda _: ({"creature"}, set(), set()),
                               _numeric_stat=lambda _id, _stat: 4)

        def event(key, dealt):
            return SimpleNamespace(target_kind="permanent", target_object_id=key,
                                   target_logical_object_id=key + "@1", dealt_amount=dealt,
                                   source_keywords=())

        events = (event("exact", 2), event("over", 2), event("exact", 1), event("over", 2))

        def observe(batch):
            return [(r.logical_object_id, r.amount) for r in committed_recipient_excess(host, batch)]

        self.assertEqual([("exact@1", 0), ("over@1", 1)], observe(events))
        self.assertEqual([("over@1", 1), ("exact@1", 0)], observe(events[::-1]))
        original = excess_damage.committed_lethal_excess

        def ignore_marked(dealt, creature, *args):
            toughness, _, deathtouch = creature
            return original(dealt, (toughness, 0, deathtouch), *args)

        with patch.object(excess_damage, "committed_lethal_excess", ignore_marked):
            self.assertEqual([("exact@1", 0), ("over@1", 0)], observe(events))
        self.assertEqual([1, 1], [card.marked_damage for card in cards.values()])

    def test_committed_totals_keep_first_recipient_order_and_accumulate_each_incarnation(self):
        from _quorune_rules_native import committed_lethal_excess, committed_permanent_damage_totals

        def hit(ref, amount, *, keywords=(), kind="permanent"):
            return SimpleNamespace(target_kind=kind, target_object_id=ref,
                                   target_logical_object_id=f"{ref}@1", dealt_amount=amount,
                                   source_keywords=keywords)

        huge = 1 << 96
        events = iter((hit("b", 2), hit("ignored", 99, kind="player"), hit("a", 5),
                       hit("b", huge, keywords=("deathtouch",)), hit("prevented", 0)))
        totals = committed_permanent_damage_totals(events)
        self.assertEqual([("b", "b@1", huge + 2, True), ("a", "a@1", 5, False)], totals)
        self.assertEqual(huge + 1, committed_lethal_excess(huge + 2, (4, 1, False), None, None, True))
        self.assertEqual(5, committed_lethal_excess(5, (4, 0, True), 6, None, False))
        self.assertIsNone(committed_lethal_excess(5, None, None, None, False))

    def test_actual_victory_uses_marked_damage_and_keeps_trample_when_damage_is_prevented(self):
        for seed, shield, delta in ((12010091, False, 4), (12010092, True, 0)):
            with self.subTest(shield=shield):
                game = self.session(seed)
                game.state.config.semantic_policy = "trusted_only"
                spell = self.add(game.engine, CARD, zone="hand")
                team = self.add(game.engine, "Grizzly Bears", ref="victory-team")
                target = self.add(game.engine, "Grizzly Bears", seat="B", ref="victory-original-target")
                other = self.add(game.engine, "Grizzly Bears", seat="B", ref="victory-opposing-nontarget")
                target.marked_damage = 1
                if shield:
                    target.counters["shield"] = 1
                scenario.prepare_checkpoint(self, game, spell, mana={"C": 4, "R": 1})
                self.cast_for(game, "A", spell, [target.ref])
                game = self.replay(game, load=True)
                self.assertIsNone(self.resolve(game))
                self.assertEqual((2 + delta, 2), tuple(
                    game.engine._numeric_stat(team.object_id, key) for key in ("power", "toughness")
                ))
                self.assertIn("trample", game.engine._combat_keywords(game.state.cards[team.object_id]))
                self.assertNotIn("trample", game.engine._combat_keywords(game.state.cards[other.object_id]))
                self.assertEqual("battlefield" if shield else "graveyard", game.state.cards[target.object_id].zone)
                self.replay(game, load=True)
