from __future__ import annotations

"""Focused live conformance tests for CR 702.122 (Crew), 702.85 (Cascade), and 702.29 (Cycling).

All test method names use the globally unique ``test_b1f5_`` prefix.
"""

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.crew import (
    CrewAbilityError,
    CrewCostPlan,
    CrewPaymentReceipt,
    has_crewed_source_this_turn,
    prepare_crew_cost,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.static_cast_rules import default_static_cast_rule_registry
from quorune.tap_state import set_permanent_tapped
from quorune.turn_history_model import CREW_PAYMENT_HISTORY, CREW_RESOLVED_HISTORY
from scripts.build_test_database import build_fixture_database
import test_cascade_rules as cascade_cases
import test_cycle_or_discard_events as cycle_discard_cases
import test_impl241_37 as crew_payments
import test_self_cycling_and_dies_optional_results as self_cycling_cases


class RulesB1F5CrewTests(unittest.TestCase):
    """CR 702.122b and 702.122c (plus boundary witness for 702.122a)."""

    fixture = crew_payments.CrewPaymentTests
    register_fixture_cards_on_add = True
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    session = fixture.session
    add = fixture.add
    prepare = fixture.prepare
    offers = fixture.offers
    cast = fixture.cast
    resolve = fixture.resolve
    checkpoint = fixture.checkpoint
    replay = fixture.replay
    until = fixture.until
    action = fixture.action
    activate = fixture.activate
    paid = fixture.paid
    counts = fixture.counts
    creature = staticmethod(fixture.creature)
    types = staticmethod(fixture.types)

    def test_b1f5_702_122b_crew_payment_records_zero_and_positive_payers_not_saddle_or_tap(self):
        session = self.session(70212291)
        engine = session.engine
        vehicle = self.add(engine, "Mighty Servant of Leuk-o")
        other_vehicle = self.add(engine, "Reaver Titan")
        mount = self.add(engine, "Brightfield Glider")
        strong = self.add(engine, "Giant Ox")
        zero_power = self.add(engine, "Phyrexian Walker")
        saddle_pilot = self.creature(engine, "A", "Saddle Pilot", 3)
        bystander = self.creature(engine, "A", "Ordinary Tapper", 3)
        set_permanent_tapped(
            engine,
            bystander.ref,
            actor="A",
            tapped=True,
            reason="Non-crew tap",
            logical_object_id=bystander.logical_object_id,
        )
        self.prepare(session)
        self.checkpoint(session)

        # Activating Saddle does NOT record a CREW_PAYMENT_HISTORY event.
        saddle_offer = next(
            row
            for row in self.offers(session, mount)
            if any(c["k"] == "saddle" for c in row.get("cost_summary", {}).get("choose_cost", ()))
        )
        saddle_res = session.act("pilot:A", {"action_id": saddle_offer["id"], "cost_cards": [saddle_pilot.ref]})
        self.assertTrue(saddle_res.ok, saddle_res.summary)
        self.assertFalse(any(e.kind == CREW_PAYMENT_HISTORY for e in session.state.turn_history.events))
        self.assertIsNone(self.resolve(session))

        # Paying Crew with both a 0-power creature and a positive-power creature records both.
        receipt = self.activate(session, vehicle, strong, zero_power)
        self.assertTrue(self.paid(session, vehicle, strong))
        self.assertTrue(self.paid(session, vehicle, zero_power))
        self.assertFalse(self.paid(session, vehicle, bystander))
        self.assertFalse(self.paid(session, vehicle, saddle_pilot))
        self.assertFalse(self.paid(session, other_vehicle, strong))
        self.assertEqual(2, len(receipt.payers))

        self.assertIsNone(self.resolve(session))
        self.assertEqual([2], self.counts(session, vehicle))
        session = self.replay(session, load=True)
        engine = session.engine
        zero_power = session.state.cards[zero_power.object_id]
        vehicle = session.state.cards[vehicle.object_id]

        # Blinking resets both logical identities so old history does not match new incarnations.
        old_payer_id = zero_power.logical_object_id
        old_vehicle_id = vehicle.logical_object_id
        engine.move_card(zero_power.object_id, "exile", log=False)
        engine.move_card(zero_power.object_id, "battlefield", controller="A", log=False)
        self.assertNotEqual(old_payer_id, zero_power.logical_object_id)
        self.assertFalse(has_crewed_source_this_turn(
            session.state,
            crew_member=zero_power.logical_object_id,
            source_incarnation=old_vehicle_id,
        ))
        self.assertTrue(has_crewed_source_this_turn(
            session.state,
            crew_member=old_payer_id,
            source_incarnation=old_vehicle_id,
        ))

    def test_b1f5_702_122b_failed_crew_payment_rolls_back_history(self):
        session = self.session(70212292)
        engine = session.engine
        vehicle = self.add(engine, "Reaver Titan")
        small = self.creature(engine, "A", "Small Pilot", 1)
        _enough = self.creature(engine, "A", "Big Pilot", 4)
        self.prepare(session)
        self.checkpoint(session)
        before = authoritative_state_hash(session.state)
        res = session.act("pilot:A", {"action_id": self.action(session, vehicle), "cost_cards": [small.ref]})
        self.assertFalse(res.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertFalse(session.state.cards[small.object_id].tapped)
        self.assertFalse(any(e.kind == CREW_PAYMENT_HISTORY for e in session.state.turn_history.events))

    def test_b1f5_702_122c_crewed_by_receipt_isolates_copies_and_powers_target_filter(self):
        session = self.session(70212293)
        engine = session.engine
        vehicle = self.add(engine, "Mindlink Mech")
        early = self.add(engine, "Hotshot Mechanic")
        later = self.add(engine, "Giant Ox")
        unpaid = self.add(engine, "Phyrexian Walker")
        counter = self.add(engine, "Stifle", seat="B", zone="hand")
        self.prepare(session)
        session.state.players["B"].mana_pool.update({"U": 1})
        self.checkpoint(session)

        # First activation is countered by Stifle; early still crewed Mindlink Mech this turn.
        first_receipt = self.activate(session, vehicle, early)
        stack_item = session.state.stack[-1]
        copied_item = deepcopy(stack_item)
        copied_item.kind = "activated_ability_copy"
        copied_item.ref = "S-b1f5-copy"
        self.assertEqual((), CrewPaymentReceipt.from_activation(copied_item).payers)

        malformed = deepcopy(stack_item)
        malformed.context["crew"]["crewed_by"] = []
        with self.assertRaises(CrewAbilityError):
            CrewPaymentReceipt.from_activation(malformed)

        self.cast(session, "B", counter, (first_receipt.activation_ref,))
        self.assertIsNone(self.resolve(session))
        self.assertEqual([], self.counts(session, vehicle))
        self.assertTrue(self.paid(session, vehicle, early))

        # Second activation resolves; "target nonlegendary creature that crewed it this turn"
        # accepts early (from the countered payment) and rejects unpaid.
        self.until(session, lambda g: g.state.priority_player == "A")
        self.activate(session, vehicle, later)
        decision = self.resolve(session)
        self.assertEqual(("semantic.target", ["A"]), (decision.kind, decision.actors))
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", {"action_id": "choose", "targets": [unpaid.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        chosen = session.act("pilot:A", {"action_id": "choose", "targets": [early.ref]})
        self.assertTrue(chosen.ok, chosen.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual([1], self.counts(session, vehicle))
        copied = session.engine._effective_card_data(session.state.cards[vehicle.object_id])
        self.assertEqual({"artifact", "creature"}, session.engine._type_parts(copied["type_line"])[0])
        self.assertIn("pilot", session.engine._type_parts(copied["type_line"])[1])
        self.assertEqual((4, 3), tuple(
            session.engine._numeric_stat(vehicle.object_id, stat) for stat in ("power", "toughness")
        ))
        self.replay(session, load=True)


class RulesB1F5CascadeTests(unittest.TestCase):
    """CR 702.85c (plus honest capability-registry witness for 702.85b)."""

    fixture = cascade_cases.CascadeRuntimeTests
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    session = fixture.session
    add_card = fixture.add_card
    register = fixture.register
    deck_card = fixture.deck_card
    arrange_library = fixture.arrange_library
    cast_cascade_source = fixture.cast_cascade_source
    begin_top_resolution = staticmethod(fixture.begin_top_resolution)

    def test_b1f5_702_85c_multiple_printed_cascade_instances_trigger_and_resolve_independently(self):
        session = self.session(70285901, players=4)
        engine = session.engine
        self.register(engine, "Apex Devastator")
        source = self.add_card(engine, seat="A", name="Apex Devastator", ref="b1f5-apex", zone="hand")
        engine.state.active_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.priority_player = "A"
        engine.state.players["A"].mana_pool.update({"C": 8, "G": 2})

        engine._cast("A", {"card": source.ref, "pay": "auto"})
        if engine.state.pending_decision is not None and engine.state.pending_decision.kind == "trigger.order":
            packet = session.packet("pilot:A", full=True)["decision"]["ctx"]
            ids = [row["id"] for row in packet["triggers"]]
            self.assertEqual(4, len(ids))
            ordered = session.act("pilot:A", {"action_id": "order", "triggers": ids})
            self.assertTrue(ordered.ok, ordered.summary)
        triggers = [item for item in engine.state.stack if item.semantic_key == "builtin:cascade"]
        self.assertEqual(4, len(triggers))
        self.assertEqual(4, len({item.ref for item in triggers}))
        self.assertEqual(4, len({item.stack_id for item in triggers}))
        self.assertEqual([1, 2, 3, 4], sorted(item.context["cascade_instance"] for item in triggers))
        self.assertTrue(all(item.context["source_spell_mana_value"] == 10 for item in triggers))
        self.assertTrue(all(item.source_object_id == source.object_id for item in triggers))

        # Negative case: a spell_copy added directly to the stack is NOT cast and triggers 0 Cascade.
        from quorune.cascade import cascade_trigger_items
        spell_item = next(item for item in engine.state.stack if item.kind == "spell")
        fake_copy = replace(
            spell_item,
            ref="S-copy-fake",
            stack_id="stack-copy-fake",
            kind="spell_copy",
            mana_spent_counts=None,
        )
        self.assertEqual((), cascade_trigger_items(engine, spell=fake_copy, card=source))

        # Countering one Cascade instance leaves the other 3 intact on the stack.
        top_ref = triggers[-1].ref
        engine._counter_stack_item(top_ref, countered_by="B")
        remaining = [item for item in engine.state.stack if item.semantic_key == "builtin:cascade"]
        self.assertEqual(3, len(remaining))
        self.assertNotIn(top_ref, [item.ref for item in remaining])

        # First remaining trigger resolves independently with a cast/decline choice.
        self.begin_top_resolution(engine)
        self.assertEqual("selection.exile_cast", engine.state.pending_decision.kind)
        res = session.act("pilot:A", {"action_id": "decline"})
        self.assertTrue(res.ok, res.summary)
        after_one = [item for item in engine.state.stack if item.semantic_key == "builtin:cascade"]
        self.assertEqual(2, len(after_one))

    def test_b1f5_702_85b_land_handler_registered_with_capability_registry_entry(self):
        # CascadeLandHandler in quorune/cascade.py is now active in
        # default_static_cast_rule_registry() because selection.cascade.land_tapped
        # is registered and trusted in quorune/rules/capability-registry.json.
        from quorune.cascade import CascadeLandHandler
        handler = CascadeLandHandler()
        caps = load_default_capability_registry()
        self.assertIsNotNone(caps.capability("selection.cascade.land_tapped"))
        self.assertIsNotNone(default_static_cast_rule_registry().describe(handler.handler_id))


class RulesB1F5SelfCyclingTests(InheritedNativeFixture, unittest.TestCase):
    """CR 702.29c: 'When you cycle this card' triggers from any destination zone."""

    fixture = self_cycling_cases.SelfCyclingAndDiesOptionalResultsTests
    cycle = fixture.cycle
    choose_result = fixture.choose_result
    assert_result = fixture.assert_result
    target_ref = fixture.target_ref

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "b1f5-70229c.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            fixtures / "bound-effect-program-cards.json",
            fixtures / "self-cycling-and-dies-optional-results-cards.json",
            fixtures / "cycle-or-discard-event-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("b1f5-70229c", [
            DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_b1f5_702_29c_self_cycling_triggers_from_exile_when_discard_replaced(self):
        game = self.session(70229301)
        engine = game.engine
        source = self.add(engine, "Bant Sojourners", zone="hand", ref="b1f5-bant")
        self.add(engine, "Dauthi Voidwalker", seat="B", ref="b1f5-voidwalker")
        self.assert_closed(game, source)
        self.prepare(game, mana={"C": 2, "W": 1})
        draws_before = len(game.state.players["A"].draw_history)
        self.checkpoint(game)

        self.priority(game, "A")
        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action, = [row["id"] for row in rows if row["id"].startswith("activate:" + source.ref + ":")]
        cycled = game.act("pilot:A", {"action_id": action, "pay": "auto"})
        self.assertTrue(cycled.ok, cycled.summary)
        # Discard was replaced: card wound up in exile, NOT graveyard!
        self.assertEqual("exile", game.state.cards[source.object_id].zone)
        self.assertEqual(1, game.state.cards[source.object_id].counters.get("void"))
        # CR 702.29c: 'When you cycle this card' still triggers from exile!
        self.assertEqual(
            ["activated_ability", "triggered_ability"],
            [item.kind for item in game.state.stack],
        )
        game = self.choose_result(
            game, source, actor="A", event="card.cycled", target=None, choice="apply"
        )
        tokens = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.assertEqual(1, len(tokens))
        self.assertEqual(draws_before, len(game.state.players["A"].draw_history))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(draws_before + 1, len(game.state.players["A"].draw_history))
        self.replay(game, load=True)

    def test_b1f5_702_29c_non_cycling_discard_does_not_trigger_when_you_cycle(self):
        game = self.session(70229302)
        engine = game.engine
        source = self.add(engine, "Bant Sojourners", zone="hand", ref="b1f5-bant-discard")
        spell = self.add(engine, "One with Nothing", zone="hand", ref="b1f5-own")
        self.assert_closed(game, source)
        self.assert_closed(game, spell)
        self.prepare(game, mana={"B": 1})
        self.checkpoint(game)
        res = game.act("pilot:A", {"action_id": "cast:" + spell.ref, "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        # Non-cycling discard must NOT create a Soldier token from "When you cycle this card".
        tokens = [c for c in game.state.cards.values() if c.is_token and c.zone == "battlefield"]
        self.assertEqual([], tokens)
        self.replay(game, load=True)


class RulesB1F5CycleOrDiscardTests(unittest.TestCase):
    """CR 702.29d: 'cycles or discards' triggers only once when a card is cycled."""

    fixture = cycle_discard_cases.CycleOrDiscardRuntimeTests
    register_fixture_cards_on_add = True
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    session = fixture.session
    add = fixture.add
    checkpoint = fixture.checkpoint
    resolve = fixture.resolve
    replay = fixture.replay
    prepare = fixture.prepare
    assert_closed = fixture.assert_closed
    reject = fixture.reject
    finish = fixture.finish
    stats = staticmethod(fixture.stats)

    def test_b1f5_702_29d_cycle_or_discard_triggers_exactly_once_and_respects_another(self):
        session = self.session(70229491)
        engine = session.engine
        observer = self.add(engine, "Hekma Sentinels", ref="b1f5-hekma-own")
        opponent_observer = self.add(engine, "Hekma Sentinels", seat="B", ref="b1f5-hekma-opp")
        cycled = self.add(engine, "Curator of Mysteries", zone="hand", ref="b1f5-cycled")
        self.assert_closed(session, observer)
        self.assert_closed(session, cycled)
        self.prepare(session, mana={"U": 1})
        action = next(
            row["id"]
            for row in session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            if row["id"].startswith("activate:" + cycled.ref + ":")
        )
        self.checkpoint(session)
        res = session.act("pilot:A", {"action_id": action, "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        # Exactly 1 activated ability + 1 triggered ability (NOT 2 triggers!).
        self.assertEqual(
            ["activated_ability", "triggered_ability"],
            [item.kind for item in session.state.stack],
        )
        self.finish(session)
        self.assertEqual((3, 4), self.stats(engine, observer))
        self.assertEqual((2, 3), self.stats(engine, opponent_observer))
        self.replay(session, load=True)

        # Compiler boundary: "another card" adds card != $source.ref exclusion on card.discarded.
        from quorune.compiler.cycle_or_discard_bindings import cycle_or_discard_binding_spec
        binding = cycle_or_discard_binding_spec("Whenever you cycle or discard another card, draw a card.")
        self.assertEqual("card.discarded", binding.event)
        self.assertEqual(
            {
                "all": [
                    {"field": "previous_controller", "op": "eq", "value": "$source.controller"},
                    {"field": "card", "op": "ne", "value": "$source.ref"},
                ]
            },
            binding.condition,
        )

    def test_b1f5_702_29d_replaced_cycling_discard_still_triggers_once(self):
        session = self.session(70229492)
        engine = session.engine
        observer = self.add(engine, "Hekma Sentinels", ref="b1f5-hekma-rep")
        cycled = self.add(engine, "Curator of Mysteries", zone="hand", ref="b1f5-cycled-rep")
        self.add(engine, "Dauthi Voidwalker", seat="B", ref="b1f5-void-rep")
        self.assert_closed(session, observer)
        self.prepare(session, mana={"U": 1})
        self.checkpoint(session)
        action = next(
            row["id"]
            for row in session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
            if row["id"].startswith("activate:" + cycled.ref + ":")
        )
        res = session.act("pilot:A", {"action_id": action, "pay": "auto"})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual("exile", session.state.cards[cycled.object_id].zone)
        self.assertEqual(
            ["activated_ability", "triggered_ability"],
            [item.kind for item in session.state.stack],
        )
        self.finish(session)
        self.assertEqual((3, 4), self.stats(engine, observer))
        self.replay(session, load=True)


if __name__ == "__main__":
    unittest.main()
