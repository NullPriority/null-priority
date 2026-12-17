"""November CR 506.3, 506.5–6, 508.6 and 509.3 integration witnesses."""
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from quorune.block_characteristic_model import BLOCK_CHARACTERISTIC_CONTEXT
from quorune.block_transition_engine_adapter import (
    commit_engine_blocked_status, commit_engine_put_blocking, enqueue_block_transition_triggers,
)
from quorune.combat_relationship_state import (
    AttackDeclarationAssignment, BlockDeclarationAssignment, CombatCounts,
    CombatRelationshipStateError, commit_attack_declaration, commit_block_declaration,
    is_unblocked_attacker_after_declaration, remove_combat_relationships,
)
from quorune.errors import StateInvariantError
from quorune.model import CombatState
from quorune.record import authoritative_state_hash
from quorune.rules.attacking_card_entry import AttackingEntryRecipient, commit_attacking_entry
from quorune.token_creation import create_tokens
from quorune.unblocked_attacker_model import UNBLOCKED_ATTACKER_EVENT


class CombatEntryTests(InheritedNativeFixture, unittest.TestCase):
    def setUp(self):
        self.game = self.session(50603012)
        self.engine = self.game.engine
        self.state = self.game.state
        self.state.active_player = "A"
        self.state.phase, self.state.step = "combat", "declare_attackers"
        self.state.combat = CombatState(attackers_declared=True)
        self.combat = self.state.combat

    def token(self, seat, line="Token Creature", *, attacking=None, protector=None, colors=()):
        data = {"type_line": line, "colors": list(colors)}
        if "Creature" in line:
            data.update(power="2", toughness="3")
        if "Battle" in line:
            data.update(defense="4")
        if "Planeswalker" in line:
            data.update(loyalty="4")
        ref, = create_tokens(
            self.engine, seat, name="Combat entrant", characteristics=data,
            attacking=attacking, tapped=True, battle_protector=protector,
        )
        return next(card for card in self.state.cards.values() if card.ref == ref)

    def put(self, attacker, *blockers):
        return commit_engine_put_blocking(
            self.engine, controller=blockers[0].controller,
            assignments=tuple(BlockDeclarationAssignment(b.object_id, attacker.object_id) for b in blockers),
        )

    def test_battle_creature_and_artifact_keep_entry_and_other_effects(self):
        for line in ("Token Artifact", "Token Battle Creature"):
            with self.subTest(line=line):
                card = self.token("A", line, attacking="C")
                self.assertIsNone(card.attacking)
                self.assertNotIn(card.object_id, self.combat.attack_target_context)
                self.assertEqual("battlefield", card.zone)
                self.assertTrue(card.tapped)
        inactive = self.token("B", attacking="C")
        self.assertIsNone(inactive.attacking)
        self.assertFalse(self.combat.attackers)
        artifact_target = self.token("D", "Token Artifact")
        self.assertIsNone(self.engine._attack_target_details("A", artifact_target.ref))

        battle = self.token("B", "Token Battle — Siege", protector="C")
        attacker = self.token("A", attacking=battle.ref)
        self.assertEqual(battle.ref, attacker.attacking)
        self.assertEqual("C", self.combat.attack_target_context[attacker.object_id]["defending_player"])
        self.assertEqual((), self.put(attacker, inactive))
        self.assertEqual((), self.put(attacker, self.token("D")))
        artifact = self.token("C", "Token Artifact")
        hybrid = self.token("C", "Token Battle Creature")
        ordinary = self.token("C")
        expected = BlockDeclarationAssignment(ordinary.object_id, attacker.object_id)
        self.assertEqual((expected,), self.put(attacker, artifact, hybrid, ordinary))
        self.assertEqual([ordinary.object_id], self.combat.blockers[attacker.object_id])
        for skipped in (artifact, hybrid, inactive):
            self.assertIsNone(skipped.blocking)
            self.assertTrue(skipped.tapped)
            self.assertEqual("battlefield", skipped.zone)

    def test_departed_or_replaced_walker_cannot_authorize_an_entry(self):
        walker = self.token("C", "Token Planeswalker")
        attacker = self.token("A", attacking=walker.ref)
        blocker = self.token("C")
        self.assertEqual(walker.ref, attacker.attacking)
        recipient = AttackingEntryRecipient(walker.ref, walker.logical_object_id)
        stale = self.token("A")
        commit_attacking_entry(self.engine, stale, AttackingEntryRecipient(walker.ref, "old@1"))
        self.assertIsNone(stale.attacking)
        self.engine.move_card(walker.object_id, "exile", log=False)
        self.assertEqual(walker.ref, self.combat.attackers[attacker.object_id])
        self.assertEqual((), self.put(attacker, blocker))
        commit_attacking_entry(self.engine, stale, recipient)
        self.assertIsNone(stale.attacking)
        self.assertIsNone(blocker.blocking)
        self.assertEqual("battlefield", blocker.zone)

    def test_departed_player_and_nonwalker_recipient_leave_the_entrant_in_play(self):
        candidate = self.token("A")
        recipient = AttackingEntryRecipient("D", None)
        self.state.players["D"].in_game = False
        commit_attacking_entry(self.engine, candidate, recipient)
        self.assertIsNone(candidate.attacking)
        self.assertEqual("battlefield", candidate.zone)
        artifact = self.token("B", "Token Artifact")
        commit_attacking_entry(
            self.engine, candidate, AttackingEntryRecipient(artifact.ref, artifact.logical_object_id),
        )
        self.assertNotIn(candidate.object_id, self.combat.attackers)
        commit_attacking_entry(self.engine, candidate, AttackingEntryRecipient("B", None))
        self.assertEqual("B", candidate.attacking)

    def test_invalid_second_assignment_does_not_commit_first(self):
        attacker = self.token("A")
        blocker = self.token("B")
        assignment = AttackDeclarationAssignment(attacker.object_id, "B", "player", "B")
        before = authoritative_state_hash(self.state)
        with self.assertRaises(CombatRelationshipStateError):
            commit_attack_declaration(
                self.combat, self.state.cards, controller="A", capture_declared_players=True,
                assignments=(assignment, AttackDeclarationAssignment("missing", "D", "player", "D")),
            )
        self.assertEqual(before, authoritative_state_hash(self.state))
        commit_attack_declaration(self.combat, self.state.cards, controller="A", assignments=(assignment,))
        before = authoritative_state_hash(self.state)
        with self.assertRaises(StateInvariantError):
            commit_engine_put_blocking(
                self.engine, controller="B",
                assignments=(BlockDeclarationAssignment(blocker.object_id, attacker.object_id),
                             BlockDeclarationAssignment("missing", attacker.object_id)),
            )
        self.assertEqual(before, authoritative_state_hash(self.state))

    def test_entry_changes_live_solitude_without_changing_declared_players(self):
        declared = self.token("A")
        rows = commit_attack_declaration(
            self.combat, self.state.cards, controller="A", capture_declared_players=True,
            assignments=(AttackDeclarationAssignment(declared.object_id, "B", "player", "B"),),
        )
        sealed = CombatCounts.from_assignments(rows, ())
        self.assertEqual(1, sealed.attackers)
        self.assertEqual(sealed, CombatCounts.live(self.combat))
        entrant = self.token("A", attacking="D")
        self.assertEqual(2, CombatCounts.live(self.combat).attackers)
        self.assertEqual(1, CombatCounts.live(self.combat).direct_count("D"))
        self.assertEqual(0, sealed.direct_count("D"))
        self.assertEqual(("B",), self.combat.declared_player_attacks.players)
        remove_combat_relationships(self.combat, declared.object_id)
        self.assertEqual((("D", 1),), CombatCounts.live(self.combat).direct)
        self.assertEqual(("B",), self.combat.declared_player_attacks.players)
        self.assertEqual("D", entrant.attacking)

    def test_split_recipients_exclude_permanents_and_multi_blocker_counts_once(self):
        walker = self.token("B", "Token Planeswalker")
        first, second, third = (self.token("A") for _ in range(3))
        rows = commit_attack_declaration(
            self.combat, self.state.cards, controller="A", capture_declared_players=True,
            assignments=(AttackDeclarationAssignment(first.object_id, "B", "player", "B"),
                         AttackDeclarationAssignment(second.object_id, "D", "player", "D"),
                         AttackDeclarationAssignment(third.object_id, walker.ref, "planeswalker", "B",
                                                     walker.logical_object_id)),
        )
        blocker = self.token("B")
        pairs = commit_block_declaration(
            self.combat, self.state.cards, controller="B",
            assignments=tuple(BlockDeclarationAssignment(blocker.object_id, card.object_id)
                              for card in (first, third)),
        )
        declared = CombatCounts.from_assignments(rows, pairs)
        self.assertEqual((("B", 1), ("D", 1)), declared.direct)
        self.assertEqual(1, declared.blockers)
        self.assertEqual(declared, CombatCounts.live(self.combat))
        self.token("A", attacking="B")
        self.put(first, self.token("B"))
        self.assertEqual(2, CombatCounts.live(self.combat).direct_count("B"))
        self.assertEqual(2, CombatCounts.live(self.combat).blockers)
        self.assertEqual(1, declared.direct_count("B"))
        self.assertEqual(1, declared.blockers)

    def test_late_entry_unblocked_even_when_blockers_were_skipped(self):
        for step, completed, expected in (
            ("declare_attackers", False, False),
            ("declare_blockers", True, True),
            ("combat_damage", True, True),
            ("end_combat", True, True),
            ("end_combat", False, True),
        ):
            with self.subTest(step=step, completed=completed):
                self.state.step = step
                self.state.combat = CombatState(attackers_declared=True, blockers_declared=completed)
                with patch.object(self.engine, "_dispatch_semantic_event",
                                  wraps=self.engine._dispatch_semantic_event) as events:
                    attacker = self.token("A", attacking="D")
                    self.assertEqual("D", attacker.attacking)
                    self.assertEqual(expected, is_unblocked_attacker_after_declaration(
                        self.state.combat, attacker, step=step,
                    ))
                    self.assertEqual(expected, commit_engine_blocked_status(self.engine, attacker))
                    self.assertFalse(commit_engine_blocked_status(self.engine, attacker))
                    if expected:
                        self.assertEqual([], self.state.combat.blockers[attacker.object_id])
                    kinds = [call.args[0] for call in events.call_args_list]
                    self.assertEqual(int(expected), kinds.count("creature.becomes_blocked"))
                    self.assertNotIn("creature.becomes_blocked_by", kinds)
                    self.assertNotIn(UNBLOCKED_ATTACKER_EVENT, kinds)

    def test_block_completion_and_added_pairs_preserve_original_characteristics(self):
        attacker = self.token("A", attacking="B")
        other = self.token("A", attacking="D")
        first = self.token("B", colors=("W",))
        second = self.token("B")
        third = self.token("B")
        self.state.step = "declare_blockers"
        self.combat.blockers_declared = True
        commit_block_declaration(
            self.combat, self.state.cards, controller="B",
            assignments=tuple(BlockDeclarationAssignment(card.object_id, attacker.object_id)
                              for card in (first, second)),
        )
        with patch.object(self.engine, "_dispatch_semantic_event",
                          wraps=self.engine._dispatch_semantic_event) as events:
            enqueue_block_transition_triggers(self.engine)
            kinds = [call.args[0] for call in events.call_args_list]
            self.assertEqual(1, kinds.count("creature.becomes_blocked"))
            self.assertEqual(2, kinds.count("creature.becomes_blocked_by"))
            self.assertEqual(1, kinds.count(UNBLOCKED_ATTACKER_EVENT))
            self.assertTrue(is_unblocked_attacker_after_declaration(self.combat, other))
            facts = {call.args[1]["blocking_creature_object_id"]: call.args[1][BLOCK_CHARACTERISTIC_CONTEXT]
                     for call in events.call_args_list if call.args[0] == "creature.becomes_blocked_by"}
            self.assertEqual(["W"], facts[first.object_id]["colors"])
            self.assertEqual([], facts[second.object_id]["colors"])
            events.reset_mock()
            self.assertEqual(1, len(self.put(attacker, third)))
            self.assertEqual((), self.put(attacker, third))
            self.assertEqual(["creature.becomes_blocked_by"], [call.args[0] for call in events.call_args_list])
            self.engine.move_card(first.object_id, "exile", log=False)
            self.assertEqual(["W"], facts[first.object_id]["colors"])
            self.assertEqual(2, CombatCounts.live(self.combat).blockers)
            self.assertFalse(is_unblocked_attacker_after_declaration(self.combat, attacker))
            self.assertNotIn(UNBLOCKED_ATTACKER_EVENT, [call.args[0] for call in events.call_args_list])
