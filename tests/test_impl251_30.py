"""Crew payments survive priority changes and remain tied to their own activation."""

import scenario_protocol_fixture as scenario
from copy import deepcopy
import json
import unittest

import test_impl241_37 as previous
from quorune.ability_fragment_primitives import AbilityFragmentError, CrewProhibitionSpec
from quorune.ability_fragments import ability_fragment_to_dict
from quorune.crew import CrewAbilityError, CrewPaymentReceipt, crew_contribution_allowed
from quorune.record import authoritative_state_hash


class CrewStackTests(unittest.TestCase):
    fixture = previous.CrewPaymentTests
    register_fixture_cards_on_add = True
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    session = fixture.session
    add = fixture.add
    prepare = fixture.prepare
    offers = fixture.offers
    checkpoint = fixture.checkpoint
    replay = fixture.replay
    resolve = fixture.resolve
    action = fixture.action
    activate = fixture.activate
    counts = fixture.counts
    until = fixture.until
    cast = fixture.cast

    def test_reverse_resolution_uses_only_the_top_payment_for_first_crew(self):
        for pair_on_top in (False, True):
            with self.subTest(pair_on_top=pair_on_top):
                session = self.session(702122301)
                engine = session.engine
                vehicle = self.add(engine, "Mighty Servant of Leuk-o")
                pilot = self.add(engine, "Hotshot Mechanic")
                ox = self.add(engine, "Giant Ox")
                walker = self.add(engine, "Phyrexian Walker")
                scenario.prepare_checkpoint(self, session)
                bottom = (pilot,) if pair_on_top else (pilot, walker)
                top = (ox, walker) if pair_on_top else (ox,)
                first = self.activate(session, vehicle, *bottom)
                self.until(session, lambda s: s.state.priority_player == "A")
                self.assertEqual([], self.counts(session, vehicle))
                before = authoritative_state_hash(session.state)
                invalid = session.act("pilot:A", {"action_id": self.action(session, vehicle),
                                                  "cost_cards": [pilot.ref, ox.ref]})
                self.assertFalse(invalid.ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                second = self.activate(session, vehicle, *top)
                self.assertNotEqual(first.activation_ref, second.activation_ref)
                restored = self.replay(session, load=True)
                self.assertEqual([first, second], [
                    CrewPaymentReceipt.from_activation(item) for item in restored.state.stack
                ])
                for seat in "ABCD":
                    packet = json.dumps(restored.packet(f"pilot:{seat}", full=True))
                    for payer in (pilot, ox, walker):
                        self.assertNotIn(payer.object_id, packet)
                self.assertIsNone(self.resolve(restored))
                current = restored.state.cards[vehicle.object_id]
                self.assertEqual([len(top), len(bottom)], self.counts(restored, current))
                data = restored.engine._effective_card_data(current)
                self.assertEqual(pair_on_top, any(row["kind"] == "granted_triggered"
                                                  for row in data.get("ability_fragments", ())))
                self.replay(restored, load=True)

    def test_coordinated_source_substitution_rejected_even_for_copy(self):
        session = self.session(702122302)
        source = self.add(session.engine, "Mighty Servant of Leuk-o")
        other = self.add(session.engine, "Mobilizer Mech")
        pilot = self.add(session.engine, "Hotshot Mechanic")
        self.prepare(session)
        self.activate(session, source, pilot)
        for kind in ("activated_ability", "activated_ability_copy"):
            for identity in (other.logical_object_id, source.object_id + "@01",
                             source.object_id + "@-1", source.object_id + "@"):
                with self.subTest(kind=kind, identity=identity):
                    altered = deepcopy(session.state.stack[-1])
                    altered.kind = kind
                    altered.context["source_logical_object_id"] = identity
                    altered.context["crew"]["source_logical_object_id"] = identity
                    with self.assertRaisesRegex(CrewAbilityError, "incarnation"):
                        CrewPaymentReceipt.from_activation(altered)

    def test_granted_crew_rejects_restricted_pilot_and_records_only_paid_ox(self):
        session = self.session(702122303)
        engine = session.engine
        aura = self.add(engine, "Swift Reconfiguration", zone="hand")
        receiver = self.add(engine, "Hotshot Mechanic")
        forbidden = self.add(engine, "Giant Ox", ref="restricted-ox")
        payer = self.add(engine, "Giant Ox", ref="legal-ox")
        forbidden.annotations["granted_ability_fragments"] = [
            ability_fragment_to_dict(CrewProhibitionSpec())
        ]
        scenario.prepare_checkpoint(self, session, mana={"W": 1})
        self.cast(session, "A", aura, [receiver.ref])
        self.assertIsNone(self.resolve(session))
        before = authoritative_state_hash(session.state)
        result = session.act("pilot:A", {"action_id": self.action(session, receiver),
                                         "cost_cards": [forbidden.ref]})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.activate(session, receiver, payer)
        self.assertIsNone(self.resolve(session))
        self.assertEqual([1], self.counts(session, receiver))
        self.assertFalse(session.state.cards[forbidden.object_id].tapped)
        self.replay(session, load=True)

    def test_valid_prohibition_cannot_mask_invalid_second_fragment(self):
        valid = ability_fragment_to_dict(CrewProhibitionSpec())
        invalid = {"kind": valid["kind"], "value": {"schema_version": True}}
        self.assertFalse(crew_contribution_allowed([valid, valid]))
        for fragments in ([invalid, valid], [valid, invalid]):
            with self.assertRaises(AbilityFragmentError):
                crew_contribution_allowed(fragments)
