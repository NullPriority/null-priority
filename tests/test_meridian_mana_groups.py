"""A batch of CR 605.3b activations spends one priority command."""

import scenario_protocol_fixture as scenario
from dataclasses import replace
from copy import deepcopy
import unittest

from common import add_fixture_permanent, load_assets, make_rules_fixture_session, prepare_fixture_main_phase
from quorune.protocol import PROTOCOL_VERSION
from quorune.record import authoritative_state_hash
from quorune.service import CommandEnvelope, GameService
from native_database_fixture import native_database_teardown


class MeridianManaGroupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def game(self, count, name="Forest"):
        session = make_rules_fixture_session(self.db, self.mishra, self.zimone, seed=1337, players=2)
        first = add_fixture_permanent(session.engine, self.db, seat="A", name=name, ref="t-0")
        cards = [first]
        for index in range(1, count):
            ref = f"t-{index}"
            card = replace(deepcopy(first), ref=ref, object_id=f"fixture:{ref}")
            session.state.cards[card.object_id] = card
            session.state.players["A"].zones["battlefield"].append(card.object_id)
            cards.append(card)
        different = add_fixture_permanent(session.engine, self.db, seat="A", name="Swamp", ref="different")
        prepare_fixture_main_phase(session, "A")
        service = GameService(session)
        decision = session.state.pending_decision
        capability = session.engine.permissions.capability_for("pilot:A")
        actions = decision.payload_by_actor["A"]["legal"]["actions"]
        action = next(row for row in actions if row.get("source") == cards[0].ref and row["action"] == "activate")
        envelope = CommandEnvelope(PROTOCOL_VERSION, session.state.game_id, "mass-mana", decision.decision_id,
                                   action["id"], capability.token, session.state.revision, {})
        return session, service, cards, different, envelope

    def test_rejects_duplicate_and_different_sources_without_partial_taps(self):
        session, service, cards, different, envelope = self.game(3)
        before = authoritative_state_hash(session.state)
        for index, refs in enumerate(([cards[0].ref] * 2, [cards[0].ref, cards[1].ref, different.ref])):
            submitted = replace(envelope, command_id=f"bad-{index}", choices={"mana_group_refs": refs})
            receipt = scenario.rejected_action_without_message(self, service.command, submitted, principal="pilot:A")
            self.assertEqual(before, authoritative_state_hash(session.state))

    def test_taps_a_selected_subset_immediately_and_retries_once(self):
        session, service, cards, different, envelope = self.game(6)
        refs = [card.ref for card in cards[:4]]
        submitted = replace(envelope, choices={"mana_group_refs": refs})
        pending = session.state.pending_decision
        projected = session.projector._decision("pilot:A")
        self.assertEqual(pending.decision_id, projected["id"])
        self.assertEqual(set(card.ref for card in cards),
                         {offer["source"] for offer in projected["legal_actions"] if offer.get("bulk_mana")})
        self.assertIsNone(session.projector._decision("pilot:B"))
        receipt = scenario.accepted_action(self, service.command, submitted, principal="pilot:A")
        self.assertEqual(4, session.state.players["A"].mana_pool["G"])
        self.assertEqual([], session.state.stack)
        self.assertFalse(session.state.cards[different.object_id].tapped)
        self.assertEqual(refs, [card.ref for card in cards if session.state.cards[card.object_id].tapped])
        retry = service.command(submitted, principal="pilot:A")
        self.assertTrue(retry.replayed)
        self.assertEqual(4, session.state.players["A"].mana_pool["G"])

    def test_taps_500_mana_creatures_in_one_command(self):
        session, service, cards, _, envelope = self.game(500, "Llanowar Elves")
        submitted = replace(envelope, choices={"mana_group_refs": [card.ref for card in cards]})
        receipt = scenario.accepted_action(self, service.command, submitted, principal="pilot:A")
        self.assertEqual(500, session.state.players["A"].mana_pool["G"])
        self.assertTrue(all(session.state.cards[card.object_id].tapped for card in cards))
        self.assertEqual([], session.state.stack)
