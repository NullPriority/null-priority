from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from quorune.rules.activation.model import ActivationProposalError, ActivationProposalRequest
from quorune.rules.activation.proposal import _bind_activation_role, build_activation_offer
from quorune.rules.casting.proposal import AnnouncementRole


class ActivationRoutes(TestCase):
    def test_missing_roster(self):
        request = ActivationProposalRequest("B", "p1", ("battlefield",), "tap")
        source = SimpleNamespace(ref="p1", logical_object_id="old")
        role = AnnouncementRole.begin(request, source, "one", ("A", "C"),
                                      (("targets", False), ("targets", True)))
        active = ("A", "B", "C")
        for seat, field, value in (("B", "opponent", "C"), ("B", "targets", ["A"]),
                                    ("C", "targets", ["B"])):
            role = role.answer(seat, role.cursor, active, field, value)
        host = SimpleNamespace(pending_announcement=lambda *_: (role, "one"))
        with self.assertRaises(ActivationProposalError):
            _bind_activation_role(host, request, source)
        host.active_seats = active
        self.assertEqual(_bind_activation_role(host, request, source)[0].response()["targets"], ["A", "B"])

    def test_route(self):
        from tests.test_repair283_loyalty import EntryAndCraft
        session, blade, material = EntryAndCraft.setUpCraft(self)
        engine = session.engine
        original = engine._activated_abilities
        route = next(a for a in original(blade) if a.ability_id == "craft_graveyard")
        self.assertIsNotNone(build_activation_offer(engine, "A", blade, route).offer)
        for malformed in (replace(route, exile_source=False), replace(route, sorcery_speed=False),
                          replace(route, ability_id="craft_battlefield"), replace(route, choices=())):
            with patch.object(engine, "_activated_abilities",
                              side_effect=lambda card: (malformed,) if card is blade else original(card)):
                result = build_activation_offer(engine, "A", blade, malformed)
                self.assertIsNone(result.offer)
                self.assertEqual(result.reason, "invalid_craft_route")

    def test_public_payment(self):
        from tests.test_repair283_loyalty import EntryAndCraft
        session, blade, material = EntryAndCraft.setUpCraft(self)
        engine = session.engine
        engine._grant_priority("A")
        engine.pump()
        command = {"a": "x", "source": blade.ref, "ability": "craft_graveyard",
                   "cost_cards": [material.ref], "pay": "manual", "payment": {"C": 4, "B": 1}}
        before = dict(engine.state.players["A"].mana_pool)
        for extra in ({"exile_cards": [blade.ref]}, {"modes": ["unknown"]}):
            self.assertFalse(session.act("pilot:A", dict(command, **extra)).ok)
            state = session.engine.state
            self.assertEqual(dict(state.players["A"].mana_pool), before)
            self.assertFalse(state.stack)
            self.assertEqual(state.cards[material.object_id].zone, "graveyard")
        self.assertTrue(session.act("pilot:A", command).ok)
        self.assertEqual(session.engine.state.cards[material.object_id].zone, "exile")
