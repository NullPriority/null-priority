"""Blocked effects on a declared band (CR 702.22i)."""
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from quorune import block_transition_engine_adapter as adapter
from quorune.banding_model import AttackBand
from quorune.block_transitions import BlockTransitionEvent
from quorune.combat_relationship_state import AttackDeclarationAssignment, commit_attack_declaration
from quorune.model import CombatState
from quorune.record import authoritative_state_hash
from quorune.token_creation import create_tokens


class BandEffectTests(InheritedNativeFixture, unittest.TestCase):
    def setUp(self):
        self.game = self.session(7022209)
        self.engine = self.game.engine
        state = self.engine.state
        state.active_player = "A"
        state.phase, state.step = "combat", "declare_attackers"
        state.combat = CombatState()
        cards = []
        for _ in range(4):
            ref, = create_tokens(self.engine, "A", name="Band test", characteristics={
                "type_line": "Token Creature", "power": "2", "toughness": "2",
                "keywords": ["Banding"],
            })
            cards.append(next(card for card in state.cards.values() if card.ref == ref))
        commit_attack_declaration(
            state.combat, state.cards, controller="A",
            assignments=tuple(AttackDeclarationAssignment(card.object_id, seat, "player", seat)
                              for card, seat in zip(cards, "BBCC")),
            bands=tuple(AttackBand(tuple((card.object_id, card.logical_object_id) for card in pair))
                        for pair in (cards[:2], cards[2:])),
        )
        state.step = "declare_blockers"
        state.combat.attackers_declared = state.combat.blockers_declared = True
        self.ids = sorted(card.object_id for card in cards[:2])

    def test_simultaneous_status_and_rollback(self):
        before = authoritative_state_hash(self.engine.state)
        expected = {oid: [] for oid in self.ids}
        collect = adapter._block_transition_trigger_items

        def observe(engine, event, **kwargs):
            self.assertEqual(expected, engine.state.combat.blockers)
            if event.participants[0].object_id == self.ids[1]:
                raise RuntimeError("second trigger")
            return collect(engine, event, **kwargs)

        with patch.object(adapter, "_block_transition_trigger_items", observe):
            with self.assertRaisesRegex(RuntimeError, "second trigger"):
                adapter.commit_engine_blocked_status(self.engine, self.engine.state.cards[self.ids[1]])
        state = self.engine.state
        self.assertEqual(before, authoritative_state_hash(state))
        self.assertTrue(adapter.commit_engine_blocked_status(self.engine, state.cards[self.ids[1]]))
        self.assertFalse(adapter.commit_engine_blocked_status(self.engine, state.cards[self.ids[0]]))
        self.assertEqual(expected, CombatState.from_dict(state.combat.to_dict()).blockers)
        events = [BlockTransitionEvent.from_dict(row.details["transition"])
                  for row in state.events if row.code == "combat.block_transition"]
        self.assertEqual([(oid,) for oid in self.ids],
                         [tuple(p.object_id for p in event.participants) for event in events])
        self.assertTrue(all(not event.assignments for event in events))
