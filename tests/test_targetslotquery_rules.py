"""CR 115.9. Selection multiplicity, current information and sole identities."""

import json
import unittest
from types import SimpleNamespace

from common import make_rules_fixture_session
from inherited_composition_fixture import InheritedNativeFixture
import test_spell_targeting_counters as counters
from quorune.model import CardInstance, StackItem
from quorune.record import authoritative_state_hash
from quorune.selection.target_query import (
    TargetSlotQuery, current_spell_target_subjects, target_snapshot,
)
from quorune.stack_target_change_model import (
    matches_announced_stack_target, matches_single_announced_stack_target,
)


class TargetSlotTests(unittest.TestCase):
    def setUp(self):
        self.seats = ["A", "B", "C"]
        self.card = CardInstance("obj", "body", "id", "Body", "A", "A", "battlefield")
        self.host = SimpleNamespace(
            state=SimpleNamespace(
                players=dict.fromkeys(self.seats), active_seats=lambda: self.seats,
                cards={"obj": self.card}, stack=[],
            ),
            _effective_card_data=lambda card: {},
        )
        self.item = StackItem("id-1", "spell", "spell", "B", "Outer")

    def select(self, *refs):
        self.item.targets = list(refs)
        self.item.context = {
            "target_groups": {str(i): [ref] for i, ref in enumerate(refs)},
            "target_snapshots": {ref: target_snapshot(self.host, ref) for ref in refs},
        }
        return TargetSlotQuery.for_item(self.item)

    def test_repeated_slots_and_committed_redirection(self):
        repeated = self.select("body", "body")
        self.assertEqual(2, repeated.count)
        self.assertTrue(matches_announced_stack_target(self.item))
        self.assertFalse(matches_single_announced_stack_target(self.item))
        self.assertEqual([self.card, self.card], list(repeated.current(self.host)))
        self.card.controller = "C"
        self.assertTrue(repeated.matches_only(self.host, lambda c: c.controller == "C"))
        self.assertFalse(repeated.matches_only(self.host, lambda c: c.controller == "A"))
        mixed = self.select("body", "B")
        self.seats.remove("B")
        self.item.context["targets_revalidated"] = True
        self.item.targets = [None, None]
        self.assertTrue(matches_announced_stack_target(self.item))
        self.assertEqual(2, TargetSlotQuery.for_item(self.item).count)
        self.assertEqual([self.card], list(current_spell_target_subjects(self.host, self.item)))
        self.assertFalse(mixed.matches_only(self.host, lambda c: c is self.card))
        same_player = self.select("C", "C")
        self.assertEqual(["C"], list(same_player.current(self.host, only=True)))
        self.seats.remove("C")
        self.assertEqual([], list(same_player.current(self.host, only=True)))

    def test_blink_preserves_count_and_never_recovers_using_old_information(self):
        before = self.select("body")
        self.card.zone_change_counter += 2
        self.assertTrue(matches_single_announced_stack_target(self.item))
        self.assertEqual([], list(before.current(self.host)))
        self.assertEqual([], list(before.current(self.host, only=True)))
        after = self.select("body")
        self.assertEqual([self.card], list(after.current(self.host, only=True)))
        self.card.phased_out = True
        self.assertEqual([], list(after.current(self.host)))
        self.assertEqual(0, self.select().count)
        self.assertFalse(matches_announced_stack_target(self.item))

    def test_public_zone_and_stack_identity_are_checked_without_expanding_counter_scope(self):
        self.card.zone = "graveyard"
        grave = self.select("body")
        self.assertEqual([self.card], list(grave.current(self.host, only=True)))
        self.assertEqual([], list(current_spell_target_subjects(self.host, self.item)))
        self.card.zone = "exile"
        self.assertEqual([], list(grave.current(self.host)))
        exile = self.select("body")
        self.assertEqual([self.card], list(exile.current(self.host)))
        self.card.face_down = True
        self.assertEqual([], list(exile.current(self.host)))
        inner = StackItem("id-2", "inner", "activated_ability", "C", "Ability")
        self.host.state.stack.append(inner)
        stack = self.select("inner")
        self.assertEqual([inner], list(stack.current(self.host)))
        self.assertEqual([], list(current_spell_target_subjects(self.host, self.item)))
        self.host.state.stack[:] = [StackItem("id-3", "inner", "spell", "C", "New")]
        self.assertEqual([], list(stack.current(self.host, only=True)))
        self.assertEqual(1, stack.count)


class TargetSlotSessionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        counters.SpellTargetingCounterTests.setUpClass.__func__(cls)

    def test_three_seat_counter_rejection_and_replay(self):
        game = make_rules_fixture_session(self.db, self.deck, self.deck, players=3, seed=115909)
        spell = self.add(game.engine, "Shock", seat="B", zone="hand")
        answer = self.add(game.engine, "Outwit", zone="hand")
        secret = self.add(game.engine, "Walking Corpse", seat="C", zone="hand", ref="private-third")
        self.prepare(game, active="B", actor="B", mana={"R": 1})
        game.state.players["A"].mana_pool["U"] = 1
        self.checkpoint(game)
        self.cast(game, "B", spell, ["C"])
        ref = game.state.stack[-1].ref
        self.priority(game, "A")
        action = self.action(game, "A", answer)
        self.assertEqual([ref], action["target_schema"]["legal_refs"])
        before = authoritative_state_hash(game.state)
        denied = game.act("pilot:A", {"action_id": action["id"], "targets": ["B"], "pay": "auto"})
        self.assertFalse(denied.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.cast(game, "A", answer, [ref])
        for session in (game, self.replay(game, load=True)):
            inner, = (item for item in session.state.stack if item.ref == ref)
            query = TargetSlotQuery.for_item(inner)
            self.assertEqual(["C"], list(query.current(session.engine, only=True)))
            for seat in "AB":
                self.assertNotIn(secret.ref, json.dumps(session.packet("pilot:" + seat, full=True)))
            self.assertIn(secret.ref, json.dumps(session.packet("pilot:C", full=True)))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(40, game.state.players["C"].life)
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_shunt_replaces_the_sole_subject_and_rejects_keeping_the_old_one(self):
        game = make_rules_fixture_session(self.db, self.deck, self.deck, players=3, seed=115910)
        body = self.add(game.engine, "Walking Corpse")
        shock = self.add(game.engine, "Shock", seat="B", zone="hand")
        shunt = self.add(game.engine, "Shunt", seat="C", zone="hand")
        self.prepare(game, active="B", actor="B", mana={"R": 1})
        game.state.players["C"].mana_pool.update({"C": 1, "R": 2})
        self.checkpoint(game)
        self.cast(game, "B", shock, [body.ref])
        spell = game.state.stack[-1]
        original = TargetSlotQuery.for_item(spell)
        self.assertTrue(original.matches_only(game.engine, lambda c: c == game.state.cards[body.object_id]))
        self.cast(game, "C", shunt, [spell.ref])
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        digest = authoritative_state_hash(game.state)
        kept = game.act("pilot:C", {"action_id": "choose", "targets": [body.ref]})
        self.assertFalse(kept.ok)
        self.assertEqual(digest, authoritative_state_hash(game.state))
        changed = game.act("pilot:C", {"action_id": "choose", "targets": ["A"]})
        self.assertTrue(changed.ok, changed.summary)
        for session in (game, self.replay(game, load=True)):
            inner, = (item for item in session.state.stack if item.ref == spell.ref)
            query = TargetSlotQuery.for_item(inner)
            self.assertEqual(1, query.count)
            self.assertTrue(query.matches_only(session.engine, lambda c: c == "A"))
            self.assertFalse(query.matches_only(session.engine, lambda c: c == body))
        self.assertIsNone(self.resolve(game))
        self.assertEqual(38, game.state.players["A"].life)
        self.assertEqual(0, game.state.cards[body.object_id].marked_damage)
        self.replay(game, load=True)
