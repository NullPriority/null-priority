"""CR 702.122a–e. Exercise the real four-seat activation and resolution paths."""

from copy import deepcopy
import json
import unittest

import test_ordinary_crew as crew
import test_ordinary_saddle as saddle
from quorune.ability_fragment_primitives import AbilityFragmentError, CrewProhibitionSpec
from quorune.ability_fragments import ability_fragment_from_dict, ability_fragment_to_dict
from quorune.crew import (
    CrewAbilityError, CrewPaymentReceipt, commit_crew_cost, crew_candidates,
    has_crewed_source_this_turn, prepare_crew_cost,
)
from quorune.record import authoritative_state_hash
from quorune.tap_state import set_permanent_tapped
from quorune.turn_history_model import CREW_PAYMENT_HISTORY, CREW_RESOLVED_HISTORY


class CrewPaymentTests(unittest.TestCase):
    # Share the existing isolated fixture database without collecting Saddle tests twice.
    register_fixture_cards_on_add = True
    setUpClass = classmethod(saddle.SaddleNativeTests.setUpClass.__func__)
    tearDownClass = classmethod(saddle.SaddleNativeTests.tearDownClass.__func__)
    session = saddle.SaddleNativeTests.session
    add = saddle.SaddleNativeTests.add
    prepare = saddle.SaddleNativeTests.prepare
    offers = saddle.SaddleNativeTests.offers
    cast = saddle.SaddleNativeTests.cast
    resolve = saddle.SaddleNativeTests.resolve
    checkpoint = saddle.SaddleNativeTests.checkpoint
    replay = saddle.SaddleNativeTests.replay
    until = saddle.SaddleNativeTests.until
    types = staticmethod(crew.OrdinaryCrewRuntimeTests.effective_types)
    creature = staticmethod(crew.OrdinaryCrewRuntimeTests.creature)

    def action(self, session, source):
        offer, = (row for row in self.offers(session, source)
                  if any(choice["k"] == "crew"
                         for choice in row.get("cost_summary", {}).get("choose_cost", ())))
        return offer["id"]

    def activate(self, session, source, *payers):
        result = session.act("pilot:A", {"action_id": self.action(session, source),
                                         "cost_cards": [payer.ref for payer in payers]})
        self.assertTrue(result.ok, result.summary)
        item = session.state.stack[-1]
        receipt = CrewPaymentReceipt.from_activation(item)
        self.assertEqual((item.ref, source.logical_object_id),
                         (receipt.activation_ref, receipt.source_incarnation))
        self.assertCountEqual([payer.logical_object_id for payer in payers],
                              [row.logical_object_id for row in receipt.payers])
        return receipt

    def counts(self, session, source):
        return [event.amount for event in session.state.turn_history.events
                if event.kind == CREW_RESOLVED_HISTORY
                and event.object_incarnation == source.logical_object_id]

    def paid(self, session, source, payer):
        return has_crewed_source_this_turn(
            session.state, crew_member=payer.logical_object_id,
            source_incarnation=source.logical_object_id,
        )

    def test_stifle_preserves_payment_but_not_a_resolution(self):
        session = self.session(702122371)
        engine = session.engine
        source = self.add(engine, "Mighty Servant of Leuk-o")
        early = self.add(engine, "Hotshot Mechanic")
        later = self.add(engine, "Giant Ox")
        other = self.add(engine, "Mobilizer Mech")
        unrelated = self.add(engine, "Phyrexian Walker")
        counter = self.add(engine, "Stifle", seat="B", zone="hand")
        set_permanent_tapped(engine, unrelated.ref, actor="A", tapped=True,
                             reason="Ordinary tap", logical_object_id=unrelated.logical_object_id)
        self.prepare(session)
        session.state.players["B"].mana_pool.update({"U": 1})
        self.checkpoint(session)
        receipt = self.activate(session, source, early)
        self.assertTrue(self.paid(session, source, early))
        self.assertFalse(self.paid(session, other, early))
        self.assertFalse(self.paid(session, source, unrelated))
        self.assertEqual([], self.counts(session, source))
        self.cast(session, "B", counter, (receipt.activation_ref,))
        self.assertIsNone(self.resolve(session))
        self.assertTrue(self.paid(session, source, early))
        self.assertTrue(early.tapped)
        self.assertEqual([], self.counts(session, source))
        self.assertNotIn("creature", self.types(engine, source))
        self.until(session, lambda game: game.state.priority_player == "A")
        self.activate(session, source, later)
        self.assertIsNone(self.resolve(session))
        self.assertEqual([1], self.counts(session, source))
        self.assertIn("creature", self.types(engine, source))
        # Two turn-wide payers, but only one paid for the first resolution.
        self.assertTrue(all(self.paid(session, source, c) for c in (early, later)))
        self.assertFalse(any(row["kind"] == "granted_triggered"
                             for row in engine._effective_card_data(source).get("ability_fragments", ())))
        self.replay(session, load=True)

    def test_each_resolution_on_the_same_vehicle_triggers_with_its_own_payers(self):
        session = self.session(702122372)
        engine = session.engine
        source = self.add(engine, "Mobilizer Mech")
        targets = (self.add(engine, "Cultivator's Caravan"), self.add(engine, "Peacewalker Colossus"))
        first = self.add(engine, "Hotshot Mechanic")
        second = self.add(engine, "Giant Ox")
        extra = self.add(engine, "Phyrexian Walker")
        self.prepare(session)
        self.checkpoint(session)
        receipts = []
        for index, payers in enumerate(((first,), (second, extra))):
            self.assertEqual(bool(index), "creature" in self.types(engine, source))
            receipts.append(self.activate(session, source, *payers))
            self.assertEqual([1][:index], self.counts(session, source))
            choice = self.resolve(session)
            self.assertEqual(("semantic.target", ["A"]), (choice.kind, choice.actors))
            self.assertEqual([1, 2][:index + 1], self.counts(session, source))
            result = session.act("pilot:A", {"action_id": "choose", "targets": [targets[index].ref]})
            self.assertTrue(result.ok, result.summary)
            self.assertIsNone(self.resolve(session))
            self.assertIn("creature", self.types(engine, targets[index]))
        self.assertNotEqual(receipts[0].activation_ref, receipts[1].activation_ref)
        self.replay(session, load=True)

    def test_payment_is_bound_to_both_original_incarnations(self):
        session = self.session(702122373)
        engine = session.engine
        source = self.add(engine, "Reaver Titan")
        payer = self.add(engine, "Hotshot Mechanic")
        self.prepare(session)
        receipt = self.activate(session, source, payer)
        self.assertTrue(self.paid(session, source, payer))
        for card in (payer, source):
            old = card.logical_object_id
            engine.move_card(card.object_id, "graveyard", log=False)
            engine.move_card(card.object_id, "battlefield", controller="A", log=False)
            self.assertNotEqual(old, card.logical_object_id)
            self.assertFalse(self.paid(session, source, payer))
        self.assertTrue(has_crewed_source_this_turn(
            session.state, crew_member=receipt.payers[0].logical_object_id,
            source_incarnation=receipt.source_incarnation,
        ))
        self.assertFalse(has_crewed_source_this_turn(
            session.state, crew_member=receipt.payers[0].logical_object_id,
            source_incarnation=source.logical_object_id,
        ))
        self.assertEqual(receipt, CrewPaymentReceipt.from_activation(session.state.stack[-1]))
        self.assertIsNone(self.resolve(session))
        self.assertNotIn("creature", self.types(engine, source))
        self.assertFalse(any(event.kind == CREW_RESOLVED_HISTORY
                             for event in session.state.turn_history.events))

    def test_receipt_rejects_crossed_or_malformed_payment_and_excludes_copies(self):
        session = self.session(702122374)
        engine = session.engine
        source = self.add(engine, "Mighty Servant of Leuk-o")
        payer = self.add(engine, "Hotshot Mechanic")
        extra = self.add(engine, "Phyrexian Walker")
        self.prepare(session)
        self.checkpoint(session)
        receipt = self.activate(session, source, payer, extra)
        original = session.state.stack[-1]
        for key, value in (("source_logical_object_id", extra.logical_object_id),
                           ("total_power", True), ("crewed_by", []),
                           ("crewed_by", original.context["crew"]["crewed_by"][:1] * 2)):
            with self.subTest(key=key, value=value):
                altered = deepcopy(original)
                altered.context["crew"][key] = value
                with self.assertRaises(CrewAbilityError):
                    CrewPaymentReceipt.from_activation(altered)
        stale = deepcopy(original)
        stale.context["cost_object_snapshots"][0]["zone_change_counter"] += 1
        with self.assertRaisesRegex(CrewAbilityError, "snapshot"):
            CrewPaymentReceipt.from_activation(stale)
        copied = deepcopy(original)
        copied.kind = "activated_ability_copy"
        copied.ref = "S-copy"
        self.assertEqual((), CrewPaymentReceipt.from_activation(copied).payers)
        resumed = self.replay(session, load=True)
        self.assertEqual(receipt, CrewPaymentReceipt.from_activation(resumed.state.stack[-1]))
        self.assertIsNone(self.resolve(resumed))
        self.assertEqual([2], self.counts(resumed, source))
        current = resumed.state.cards[source.object_id]
        self.assertTrue(any(row["kind"] == "granted_triggered"
                            for row in resumed.engine._effective_card_data(current)["ability_fragments"]))
        self.replay(resumed, load=True)

    def test_crew_four_rolls_back_invalid_selections_and_expires_after_cleanup(self):
        session = self.session(702122375)
        engine = session.engine
        source = self.add(engine, "Reaver Titan")
        a = self.creature(engine, "A", "Port Pilot", 2)
        b = self.creature(engine, "A", "Starboard Pilot", 2)
        tapped = self.creature(engine, "A", "Busy Pilot", 2)
        set_permanent_tapped(engine, tapped.ref, actor="A", tapped=True,
                             reason="Already tapped", logical_object_id=tapped.logical_object_id)
        self.prepare(session)
        self.checkpoint(session)
        action = self.action(session, source)
        before = authoritative_state_hash(session.state)
        for actor, cards in (("A", (a,)), ("A", (a, tapped)), ("A", (a, source)), ("D", (a, b))):
            result = session.act("pilot:" + actor, {"action_id": action,
                                                    "cost_cards": [c.ref for c in cards]})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertFalse(any(event.kind == CREW_PAYMENT_HISTORY
                             for event in session.state.turn_history.events))
        receipt = self.activate(session, source, b, a)
        self.assertEqual([a.ref, b.ref], [row.ref for row in receipt.payers])
        self.assertEqual(4, session.state.stack[-1].context["crew"]["total_power"])
        self.assertTrue(all(session.state.cards[c.object_id].tapped for c in (a, b)))
        for seat in "BCD":
            packet = json.dumps(session.packet("pilot:" + seat, full=True))
            self.assertNotIn(session.state.players["A"].zones["library"][-1], packet)
            for payer in receipt.payers:
                self.assertIn(payer.ref, packet)
                self.assertNotIn(payer.object_id, packet)
        self.assertIsNone(self.resolve(session))
        current = session.state.cards[source.object_id]
        self.assertTrue({"artifact", "creature"} <= self.types(engine, current))
        self.assertNotIn(source.ref, [row.ref for row in crew_candidates(engine, "A", current)])
        self.until(session, lambda game: game.state.active_player == "B" and game.state.step == "upkeep")
        self.assertNotIn("creature", self.types(engine, current))
        self.assertFalse(self.paid(session, source, a))
        self.replay(session, load=True)

    def test_effective_prohibition_rechecked_at_commit_and_independent_of_saddle(self):
        session = self.session(702122376)
        engine = session.engine
        source = self.add(engine, "Reaver Titan")
        mount = self.add(engine, "Brightfield Glider")
        pilot = self.creature(engine, "A", "Restricted Pilot", 5)
        self.prepare(session)
        cost = {"seat": "A", "source": source, "threshold": 4,
                "response": {"cost_cards": [pilot.ref]}}
        plan = prepare_crew_cost(engine, **cost)
        self.assertEqual(5, plan.total_power)
        restriction = ability_fragment_to_dict(CrewProhibitionSpec())
        self.assertEqual({"kind": "cant_crew_vehicles", "value": {"schema_version": 1}}, restriction)
        self.assertEqual(CrewProhibitionSpec(), ability_fragment_from_dict(restriction))
        for invalid in ({}, {"schema_version": True}, {"schema_version": 2},
                        {"schema_version": 1, "saddle_mounts": True}):
            with self.assertRaises(AbilityFragmentError):
                ability_fragment_from_dict({"kind": "cant_crew_vehicles", "value": invalid})

        pilot.annotations["granted_ability_fragments"] = [restriction]
        self.assertNotIn(pilot.ref, [c.ref for c in crew_candidates(engine, "A", source)])
        self.assertIn(pilot.ref, [c.ref for c in crew_candidates(engine, "A", mount, kind="saddle")])
        before = authoritative_state_hash(session.state)
        with self.assertRaises(CrewAbilityError):
            prepare_crew_cost(engine, **cost)
        with self.assertRaisesRegex(CrewAbilityError, "changed"):
            commit_crew_cost(engine, plan)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertFalse(pilot.tapped)
        self.assertFalse(self.paid(session, source, pilot))
        del pilot.annotations["granted_ability_fragments"]
        self.assertEqual(plan, prepare_crew_cost(engine, **cost))
        self.assertEqual([pilot.object_id], commit_crew_cost(engine, plan))
        self.assertTrue(pilot.tapped)
        self.assertTrue(self.paid(session, source, pilot))

    def test_restricted_power_cannot_support_an_offer_or_submitted_payment(self):
        session = self.session(702122377)
        engine = session.engine
        source = self.add(engine, "Reaver Titan")
        pilot = self.creature(engine, "A", "Prohibited Pilot", 8)
        alternate = self.creature(engine, "A", "Alternate Pilot", 4)
        pilot.annotations["granted_ability_fragments"] = [
            ability_fragment_to_dict(CrewProhibitionSpec())
        ]
        self.prepare(session)
        self.checkpoint(session)
        action = self.action(session, source)
        offer = next(row for row in self.offers(session, source) if row["id"] == action)
        self.assertEqual([alternate.ref], offer["cost_summary"]["choose_cost"][0]["legal_refs"])
        before = authoritative_state_hash(session.state)
        rejected = session.act("pilot:A", {"action_id": action, "cost_cards": [pilot.ref]})
        self.assertFalse(rejected.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.activate(session, source, alternate)
        self.assertIsNone(self.resolve(session))
        self.assertFalse(self.offers(session, source))
        self.assertFalse(self.paid(session, source, pilot))
        self.replay(session, load=True)
