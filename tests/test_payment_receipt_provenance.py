"""Cost provenance at the submitted action boundary (CR 118)."""
import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database
import test_extort_rules as extort

from inherited_composition_fixture import InheritedNativeFixture
import test_activation_paid_sacrifice_stats as sacrifice
from quorune.cost_payments import pay_for_cost
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules.mana_pool_payment import MANA_POOL_PAYMENT_FIELD


class PaymentReceiptTests(InheritedNativeFixture, unittest.TestCase):
    fixture = sacrifice.ActivationPaidSacrificeStatNativeTests
    scene = fixture.scene
    activation_id = fixture.activation_id
    activate = fixture.activate
    reject = fixture.reject
    finish = fixture.finish
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)

    def test_one_sacrifice_cannot_fund_two_activations(self):
        game, source, body, private, *_ = self.scene("Disciple of Griselbrand")
        self.activate(game, source, body)
        self.assertEqual("graveyard", game.state.cards[body.object_id].zone)
        self.assertEqual(40, game.state.players["A"].life)
        self.priority(game, "A")
        game = self.replay(game, load=True)
        command = {"action_id": self.activation_id(game, source),
                   "cost_objects": [body.ref], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual(1, len(game.state.stack))

        self.activate(game, source, source)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(2, len(game.state.stack))
        self.assertNotEqual(game.state.stack[0].ref, game.state.stack[1].ref)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        # Darksteel Myr had four counters at sacrifice. The Disciple had none.
        self.assertEqual([46, 40, 40, 40], [game.state.players[p].life for p in "ABCD"])
        self.finish(game, private)

    def test_zero_price_rejects_refusal_before_spend_or_activation(self):
        game, source, *_ = self.scene("Disciple of Griselbrand")
        before = authoritative_state_hash(game.state)
        for mode in ("decline", False, None, [], "unknown"):
            for fields in ({}, {MANA_POOL_PAYMENT_FIELD: []}, {"mana": [{"source": source.ref}]}):
                with self.subTest(mode=mode, fields=fields):
                    with self.assertRaisesRegex(GameRuleError, "automatic or manual"):
                        pay_for_cost(game.engine, "A", {"GENERIC": 0}, {"pay": mode, **fields})
                    self.assertEqual(before, authoritative_state_hash(game.state))
        for mode in ("manual", "auto"):
            receipt = pay_for_cost(game.engine, "A", {"GENERIC": 0}, {"pay": mode})
            self.assertEqual(0, sum(receipt.spent.values()))
            self.assertEqual([], receipt.activations)


class OptionalElectionTests(unittest.TestCase):
    def test_zero_upkeep_needs_an_explicit_boolean_to_keep_the_source(self):
        from quorune.semantic_choices.cumulative_alternative_mana_upkeep import (
            complete_cumulative_alternative_mana_upkeep as complete,
            prepare_cumulative_alternative_mana_upkeep as prepare,
        )
        from quorune.semantic_choices.model import SemanticChoiceError
        from test_cumulative_alternative_mana_upkeep import CumulativeAlternativeManaChoiceTests

        fixture = CumulativeAlternativeManaChoiceTests()
        context, source, effect = fixture.world(0)
        offer = prepare({**effect, "stage": "price"}, context)
        self.assertIsNone(offer.auto_continue)
        self.assertEqual((True, False), offer.request.choice.legal_values)
        continuation = fixture.continuation(offer)
        for reply in ({}, {"pay": 0}, {"pay": 1}, {"pay": "true"}, {"choice": "W"}):
            with self.subTest(reply=reply), self.assertRaises(SemanticChoiceError):
                complete(continuation, reply, context.query)
        accepted = complete(continuation, {"pay": True}, context.query)
        self.assertFalse(accepted.intents)
        declined = complete(continuation, {"pay": False}, context.query)
        sacrifice_intent, = declined.intents
        self.assertEqual((source.ref,), sacrifice_intent.object_refs)

    def test_extort_rechecks_the_elected_color_before_issuing_a_payment(self):
        from types import SimpleNamespace
        from quorune.semantic_choices.extort import ExtortChoiceHandler
        from quorune.semantic_choices.model import SemanticChoiceError

        handler = ExtortChoiceHandler()
        pool = {"W": 1}
        query = SimpleNamespace(active_seats=tuple("ABCD"), cost_is_affordable=lambda actor, cost:
                                all(pool.get(key, 0) >= amount for key, amount in cost.items()))
        context = SimpleNamespace(actor="A", query=query, stack_ref="trigger-2")
        effect = {"op": "extort", "schema_version": 1, "player": "A", "source": "one", "stage": "pay"}
        offer = handler.prepare(effect, context)
        self.assertEqual(("decline", "W"), offer.request.choice.legal_values)
        continuation = SimpleNamespace(effect=offer.continuation_effect,
                                       semantic_frame=SimpleNamespace(controller="A"))
        pool.clear()
        for reply in ({}, {"pay": "W"}, {"pay": "B"}, {"pay": ["W"]}, {"pay": "decline", "amount": 3}):
            with self.subTest(reply=reply), self.assertRaises(SemanticChoiceError):
                handler.complete(continuation, reply, query)
        declined = handler.complete(continuation, {"pay": "decline"}, query)
        self.assertFalse(declined.intents)
        self.assertFalse(declined.prepend_effects)


class ElectionTests(unittest.TestCase):
    session = extort.ExtortRuntimeTests.session
    add = extort.ExtortRuntimeTests.add
    ready = extort.ExtortRuntimeTests.ready
    checkpoint = extort.ExtortRuntimeTests.checkpoint
    replay = extort.ExtortRuntimeTests.replay
    resolve = extort.ExtortRuntimeTests.resolve
    order_triggers = extort.ExtortRuntimeTests.order_triggers

    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        path = Path(temp.name) / "elections.sqlite3"
        fixture = path.with_suffix(".json")
        common = dict(power=None, toughness=None, loyalty=None, defense=None, colors=[],
                      color_identity=[], produced_mana=[], layout="normal", type_line="Artifact",
                      released_at="2026-01-01", legalities={"commander": "legal"})
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [
            dict(common, oracle_id="election-zero", name="Election Zero", mana_cost="{0}",
                 cmc=0, keywords=[], oracle_text="{0}: Draw a card."),
            dict(common, oracle_id="election-two", name="Election Two", mana_cost="{2}",
                 cmc=2, keywords=["Extort"], oracle_text="Extort, extort"),
        ], "rulings": []}), encoding="utf-8")
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json",
                                ROOT / "tests/fixtures/extort-cards.json", fixture], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Elections", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                               DeckEntry("Generic Bound Plains", 30)],
                                  ["Generic Bound Commander"])

    def reject(self, game, actor, command):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + actor, command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_zero_spell_and_activation_wait_for_separate_actions(self):
        game = self.session(2411701)
        card = self.add(game.engine, "Election Zero", zone="hand")
        action = self.ready(game, card, {})
        self.checkpoint(game)
        game = self.replay(game, load=True)
        self.assertEqual("hand", game.state.cards[card.object_id].zone)
        self.assertFalse(game.state.stack)
        self.reject(game, "A", {"action_id": action["id"], "pay": "decline"})
        accepted = game.act("pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual([card.object_id], [item.card_object_id for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        self.assertFalse(game.state.stack)
        current = game.state.cards[card.object_id]
        self.assertEqual("battlefield", current.zone)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        ability, = [row["id"] for row in rows if row["id"].startswith("activate:" + current.ref + ":")]
        before = len(game.state.players["A"].zones["hand"])
        self.reject(game, "B", {"action_id": ability, "pay": "auto"})
        self.reject(game, "A", {"action_id": ability, "pay": False, MANA_POOL_PAYMENT_FIELD: []})
        accepted = game.act("pilot:A", {"action_id": ability, "pay": "manual", "payment": {}})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(1, len(game.state.stack))
        self.assertEqual(before, len(game.state.players["A"].zones["hand"]))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 1, len(game.state.players["A"].zones["hand"]))
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.replay(game, load=True)

    def test_extort_payment_is_scoped_to_each_trigger_on_one_permanent(self):
        for n, name in enumerate(("Syndic of Tithes", "Election Two"), 1):
            with self.subTest(name=name):
                game = self.session(2411710 + n)
                self.add(game.engine, name)
                target = self.add(game.engine, "Generic Bound Body", seat="B")
                spell = self.add(game.engine, "Unsummon", zone="hand")
                private = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand",
                                   ref="election-private-card")
                cast = self.ready(game, spell, {"U": 1, "W": 1, "B": 1})
                self.checkpoint(game)
                result = game.act("pilot:A", {"action_id": cast["id"], "targets": [target.ref], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual("semantic.choice", self.resolve(game).kind)
                seen = set()
                for choice in ("W", "decline")[:n]:
                    game = self.replay(game, load=True)
                    ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
                    self.assertEqual("extort", ctx["operation"])
                    self.assertNotIn(ctx["stack"], seen)
                    seen.add(ctx["stack"])
                    self.assertIn("B", ctx["legal_actions"][0]["choice_schema"]["legal_values"])
                    for seat in "BCD":
                        view = game.packet("pilot:" + seat, full=True)
                        self.assertIsNone(view["decision"])
                        self.assertEqual(seat == "C", private.ref in json.dumps(view))
                    self.reject(game, "A", {"action_id": "choose"})
                    self.reject(game, "D", {"action_id": "choose", "pay": "B"})
                    if choice == "decline":
                        self.reject(game, "A", {"action_id": "choose", "pay": "W"})
                    result = game.act("pilot:A", {"action_id": "choose", "pay": choice})
                    self.assertTrue(result.ok, result.summary)
                    pending = self.resolve(game)
                self.assertIsNone(pending)
                self.reject(game, "A", {"action_id": "choose", "pay": "B"})
                self.assertEqual([43, 39, 39, 39], [game.state.players[p].life for p in "ABCD"])
                self.assertEqual(1, game.state.players["A"].mana_pool["B"])
                self.assertEqual(0, game.state.players["A"].mana_pool["W"])
                self.assertEqual(1, sum(event.code == "effect.extort.paid" for event in game.state.events))
                self.replay(game, load=True)
