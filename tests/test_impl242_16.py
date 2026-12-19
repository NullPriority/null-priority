"""CR 702.154. Exercise the real declaration, tap, trigger and replay paths."""

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
import test_counter_placement_events as counters
import test_enlist_rules as combat
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import enlist
from quorune.rules.capabilities import load_default_capability_registry
from quorune.scalar_effect_amount_model import SCALAR_REFERENCE_CONTEXT, ScalarAmountOrigin
from scripts.build_test_database import build_fixture_database


class EnlistLinkTests(unittest.TestCase):
    session = combat.EnlistRuntimeTests.session
    add = combat.EnlistRuntimeTests.add
    attacks = combat.EnlistRuntimeTests.attacks
    checkpoint = combat.EnlistRuntimeTests.checkpoint
    replay = combat.EnlistRuntimeTests.replay
    resolve = combat.EnlistRuntimeTests.resolve
    order_triggers = counters.CounterPlacementEventRuntimeTests.order_triggers

    @classmethod
    def setUpClass(cls):
        directory = TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        fixtures = ROOT / "tests/fixtures"
        original = fixtures / "enlist-cards.json"
        cards = json.loads(original.read_text(encoding="utf-8"))["cards"]
        base = next(card for card in cards if card.get("name") == "Benalish Faithbonder")
        # Exercise the real compiler and registry for a repeated printed keyword.
        dual = dict(base, oracle_id="579ee511-e839-48f1-a96e-fa867f33ff16",
                    name="Fixture Double Enlist", keywords=["Enlist"], oracle_text="Enlist, enlist")
        extra = Path(directory.name) / "double.json"
        extra.write_text(json.dumps({"schema_version": 1, "cards": [dual]}), encoding="utf-8")
        path = Path(directory.name) / "links.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", original,
                                fixtures / "enlist-scry-cards.json", extra], path)
        cls.db = CardDatabase(path)
        cls.addClassCleanup(cls.db.close)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Enlist", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def setup_attack(self, seed, name="Fixture Double Enlist"):
        game = self.session(seed)
        source = self.add(game.engine, name)
        first = self.add(game.engine, "Generic Bound Body", ref="first-donor")
        second = self.add(game.engine, "Generic Bound Body", ref="second-donor")
        for card in (source, first, second):
            card.acquired_control_turn_count = -1
        return game, source, first, second

    def offer(self, game, source):
        self.attacks(game)
        self.checkpoint(game)
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["enlist"]
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        return next(row for row in rows if row["value"] == source.ref)

    def declare(self, game, source, selection, *, other=None, reject=False):
        attack = {"action_id": "attack", "attackers": {source.ref: "D"}}
        if other is not None:
            attack["attackers"][other.ref] = "C"
        if selection is not None:
            attack["enlist"] = {source.ref: selection}
        before = authoritative_state_hash(game.state)
        result = game.act("pilot:A", attack)
        if reject:
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
        else:
            self.assertTrue(result.ok, result.summary)

    def assert_trigger_log(self, game, source, expected):
        entries = [event.details for event in game.state.events
                   if event.code == "stack.trigger" and event.details.get("source") == source.ref]
        self.assertCountEqual(list(expected), [entry["semantic_program"] for entry in entries])
        self.assertCountEqual([item.ref for item in game.state.stack], [entry["stack"] for entry in entries])

    def stats(self, game, source):
        data = game.engine._effective_card_data(game.state.cards[source.object_id])
        return int(data["power"]), int(data["toughness"])

    def test_fresh_hasty_donor_only_and_cleanup(self):
        game, source, fast, slow = self.setup_attack(154201, "Benalish Faithbonder")
        fast.acquired_control_turn_count = slow.acquired_control_turn_count = game.state.players["A"].turns_begun
        fast.temporary_keywords.append("Haste")
        row = self.offer(game, source)
        self.assertEqual([fast.ref], [option["value"] for option in row["options"]])
        self.declare(game, source, slow.ref, reject=True)
        self.declare(game, source, fast.ref)
        self.assertTrue(game.state.cards[fast.object_id].tapped)
        self.assertFalse(game.state.cards[slow.object_id].tapped)
        self.assertEqual((1, 3), self.stats(game, source))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((3, 3), self.stats(game, source))
        game = self.replay(game, load=True)
        game.engine.permissions.invalidate_current()
        game.engine.state.pending_decision = None
        game.engine._finish_cleanup()
        self.assertEqual((1, 3), self.stats(game, source))

    def test_only_second_instance_paid_or_both_in_reverse_input_order(self):
        for both in (False, True):
            with self.subTest(both=both):
                game, source, left, right = self.setup_attack(154202 + both)
                row = self.offer(game, source)
                self.assertEqual(2, row["maximum"])
                first, second = row["instance_keys"]
                expected_keys = sorted(p.key for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                                       if p.provenance.get("template_id") == "printed-enlist-reflexive-growth-v1")
                self.assertEqual(expected_keys, [first, second])
                self.assertNotEqual(first, second)
                for bad in ({second: source.ref}, {first: left.ref, second: left.ref},
                            {"unknown": right.ref}, {}, {first: [left.ref]}, [right.ref, right.ref]):
                    self.declare(game, source, bad, reject=True)
                paid = {second: right.ref}
                if both:
                    paid[first] = left.ref
                self.declare(game, source, paid)
                self.assertEqual(both, game.state.cards[left.object_id].tapped)
                self.assertTrue(game.state.cards[right.object_id].tapped)
                game = self.replay(game, load=True)
                if both:
                    options = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
                    self.assertCountEqual([f"Enlist {source.ref} with {ref}" for ref in paid.values()],
                                          [option["label"] for option in options])
                self.order_triggers(game)
                self.assertEqual(len(paid), len(game.state.stack))
                self.assert_trigger_log(game, source, paid)
                self.assertEqual(paid, {
                    item.semantic_key: item.context[SCALAR_REFERENCE_CONTEXT][ScalarAmountOrigin.EVENT_OBJECT.value]["ref"]
                    for item in game.state.stack
                })
                self.assertEqual(len(paid), sum(e.code == "cost.tap_selected" for e in game.state.events))
                self.assertIsNone(self.resolve(game))
                self.assertEqual((5 if both else 3, 3), self.stats(game, source))
                self.replay(game, load=True)

    def test_unrelated_attack_tap_does_not_enlist_and_paid_observer_survives_counter(self):
        for pay in (False, True):
            with self.subTest(pay=pay):
                game, source, donor, _ = self.setup_attack(154204 + pay, "Guardian of New Benalia")
                other = self.add(game.engine, "Coalition Warbrute")
                other.acquired_control_turn_count = -1
                self.offer(game, source)
                for illegal in (source, other):
                    self.declare(game, source, illegal.ref, other=other, reject=True)
                self.declare(game, source, donor.ref if pay else None, other=other)
                self.assertTrue(game.state.cards[other.object_id].tapped)
                self.assertEqual(pay, game.state.cards[donor.object_id].tapped)
                self.assertEqual(int(pay), sum(e.code == "cost.tap_selected" for e in game.state.events))
                self.order_triggers(game)
                game = self.replay(game, load=True)
                if not pay:
                    self.assertFalse(game.state.stack)
                    self.assertFalse(game.state.pending_trigger_batches)
                    self.assert_trigger_log(game, source, ())
                    continue
                self.assertEqual(2, len(game.state.stack))
                by_template = {game.engine.semantics.get(item.semantic_key).provenance["template_id"]: item
                               for item in game.state.stack}
                self.assertEqual({"printed-enlist-reflexive-growth-v1", "enlist-source-scry-v1"}, set(by_template))
                growth = by_template["printed-enlist-reflexive-growth-v1"]
                observer = by_template["enlist-source-scry-v1"]
                self.assert_trigger_log(game, source, (growth.semantic_key, observer.semantic_key))
                self.assertEqual(source.object_id, observer.source_object_id)
                self.assertEqual(source.object_id, growth.source_object_id)
                # Counter at the stack owner boundary. Checkpoint this direct
                # mutation separately from the verified declaration replay.
                game.engine._counter_stack_item(growth.ref)
                self.assertEqual([observer.ref], [item.ref for item in game.state.stack])
                self.checkpoint(game)
                decision = self.resolve(game)
                self.assertEqual("semantic.choice", decision.kind)
                cards = decision.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_refs"]
                self.assertEqual(2, len(cards))
                for seat in "BCD":
                    packet = game.packet("pilot:" + seat, full=True)
                    self.assertIsNone(packet["decision"])
                    for ref in cards:
                        self.assertNotIn(json.dumps(ref), json.dumps(packet))
                game = self.replay(game, load=True)
                result = game.act("pilot:A", {"action_id": "choose", "cards": {"top": cards, "bottom": []}})
                self.assertTrue(result.ok, result.summary)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(1, sum(e.code == "library.scry" for e in game.state.events))
                self.assertEqual(2, self.stats(game, source)[0])
                self.replay(game, load=True)

    def test_partial_program_set_cannot_reuse_one_link(self):
        game, source, left, right = self.setup_attack(154206)
        row = self.offer(game, source)
        engine = game.engine
        first, second = row["instance_keys"]
        trusted = engine.semantic_program_is_current_trusted
        chosen = [(source, "D")]
        before = authoritative_state_hash(game.state)
        with patch.object(engine, "semantic_program_is_current_trusted",
                          side_effect=lambda p: trusted(p) and p.key != second):
            self.assertFalse(enlist.enlist_offer_rows(engine, "A", [{"id": source.ref}]))
            for selection in ([left.ref, right.ref], {first: left.ref}, {second: right.ref}):
                with self.assertRaises(GameRuleError):
                    enlist.prepare_enlist_costs(engine, "A", chosen, {source.ref: selection})
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_stale_second_payment_rolls_back_and_legacy_pair_matches_explicit(self):
        game, source, left, right = self.setup_attack(154207)
        first, second = self.offer(game, source)["instance_keys"]
        engine = game.engine
        chosen = [(source, "D")]
        legacy = enlist.prepare_enlist_costs(engine, "A", chosen, {source.ref: [left.ref, right.ref]})
        explicit = enlist.prepare_enlist_costs(engine, "A", chosen, {
            source.ref: {second: right.ref, first: left.ref},
        })
        self.assertEqual(legacy, tuple(replace(plan, identify_donor=False) for plan in explicit))
        a, b = legacy
        candidate, = b.tap.selected
        stale = replace(candidate, logical_object_id="former-object")
        for invalid in (replace(b, tap=replace(b.tap, selected=(stale,))),
                        replace(b, trigger_key=first), replace(b, trigger_key="stale-key")):
            before = authoritative_state_hash(game.state)
            with self.assertRaises(GameRuleError):
                enlist.commit_enlist_costs(engine, (a, invalid))
            self.assertEqual(before, authoritative_state_hash(game.state))
            self.assertFalse(left.tapped or right.tapped)
        enlist.commit_enlist_costs(engine, legacy)
        self.assertTrue(left.tapped and right.tapped)
        # No post-payment lookup may reassign either trigger.
        with patch.object(enlist, "_linked_trigger_keys", side_effect=AssertionError):
            items = enlist.enlist_trigger_items(engine, legacy)
        self.assertEqual([first, second], [item.semantic_key for item in items])

    def test_separate_copies_can_each_pay_the_same_printed_key(self):
        game, first, left, right = self.setup_attack(154208, "Benalish Faithbonder")
        second = self.add(game.engine, "Benalish Faithbonder", ref="another-copy")
        second.acquired_control_turn_count = -1
        self.offer(game, first)
        attack = {"action_id": "attack", "attackers": {first.ref: "B", second.ref: "C"},
                  "enlist": {second.ref: right.ref, first.ref: left.ref}}
        result = game.act("pilot:A", attack)
        self.assertTrue(result.ok, result.summary)
        self.order_triggers(game)
        game = self.replay(game, load=True)
        self.assertEqual(2, len(game.state.stack))
        self.assertEqual(1, len({item.semantic_key for item in game.state.stack}))
        self.assertEqual({first.object_id: left.ref, second.object_id: right.ref}, {
            item.source_object_id: item.context[SCALAR_REFERENCE_CONTEXT][ScalarAmountOrigin.EVENT_OBJECT.value]["ref"]
            for item in game.state.stack
        })
        self.assertIsNone(self.resolve(game))
        for card in (first, second):
            self.assertEqual((3, 3), self.stats(game, card))
        self.replay(game, load=True)

    def test_donor_that_changes_zones_before_batch_retains_original_reference(self):
        game, source, donor, _ = self.setup_attack(154209, "Benalish Faithbonder")
        self.offer(game, source)
        engine = game.engine
        original = donor.logical_object_id
        plans = enlist.prepare_enlist_costs(engine, "A", [(source, "B")], {source.ref: donor.ref})
        enlist.commit_enlist_costs(engine, plans)
        engine.move_card(donor.object_id, "graveyard")
        engine.move_card(donor.object_id, "battlefield", controller="A")
        self.assertNotEqual(original, game.state.cards[donor.object_id].logical_object_id)
        item, = enlist.enlist_trigger_items(engine, plans)
        snapshot = item.context[SCALAR_REFERENCE_CONTEXT][ScalarAmountOrigin.EVENT_OBJECT.value]
        self.assertEqual(original, snapshot["logical_object_id"])
        self.assertEqual((2, 6), (snapshot["power"], snapshot["toughness"]))
