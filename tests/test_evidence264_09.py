"""Declaration and attacking entry take different paths through combat."""
import unittest

from common import load_assets
import test_declare_attackers_rules as attacks
import test_declare_blockers_rules as blocks
from quorune.combat_relationship_state import is_unblocked_attacker_after_declaration
from quorune.record import authoritative_state_hash
from quorune.rules.attacking_card_entry import AttackingEntryRecipient, commit_attacking_entry


class CombatBoundaryTests(unittest.TestCase):
    token = staticmethod(blocks.DeclareBlockersRuleTests.token)

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.addClassCleanup(cls.db.close)

    def test_recipient_revalidation_preserves_entry(self):
        for case in ("player", "departed", "protected", "self_protected"):
            with self.subTest(case=case):
                game = attacks.DeclareAttackersRuleTests.make_session(self, 2640901)
                engine = game.engine
                game.state.active_player = "A"
                game.state.combat.attackers_declared = True
                if case in ("protected", "self_protected"):
                    siege = attacks.DeclareAttackersRuleTests.token(
                        engine, "Siege", type_line="Token Battle \u2014 Siege", keywords=(),
                    )
                    recipient = AttackingEntryRecipient(siege.ref, siege.logical_object_id)
                    if case == "self_protected":
                        siege.battle_protector = "A"
                else:
                    recipient = AttackingEntryRecipient("B", None)
                    if case == "departed":
                        game.state.players["B"].in_game = False
                entrant = self.token(engine, "A", "Entrant", tapped=True)
                commit_attacking_entry(engine, entrant, recipient)
                combat = game.state.combat
                self.assertEqual("battlefield", entrant.zone)
                self.assertTrue(entrant.tapped)
                if case in ("player", "protected"):
                    self.assertEqual(recipient.reference, entrant.attacking)
                    self.assertEqual({entrant.object_id: recipient.reference}, combat.attackers)
                    self.assertEqual("B", combat.attack_target_context[entrant.object_id]["defending_player"])
                else:
                    self.assertIsNone(entrant.attacking)
                    self.assertEqual({}, combat.attackers)
                    self.assertEqual({}, combat.attack_target_context)

    def test_cannot_attack_restricts_declaration_only(self):
        game = attacks.DeclareAttackersRuleTests.make_session(self, 2640902)
        engine = game.engine
        restriction = "This creature can't attack."
        grounded = self.token(engine, "A", "Grounded", keywords=("Haste",), oracle_text=restriction)
        ally = self.token(engine, "A", "Ally", keywords=("Haste",))
        engine._issue_attackers()
        before = authoritative_state_hash(game.state)
        bad = game.act("pilot:A", {"a": "attack", "atk": {ally.ref: "B", grounded.ref: "B"}})
        self.assertFalse(bad.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        good = game.act("pilot:A", {"a": "attack", "atk": {ally.ref: "B"}})
        self.assertTrue(good.ok, good.summary)
        self.assertEqual("A", game.state.priority_player)
        self.assertFalse(game.state.stack)
        entrant = self.token(game.engine, "A", "Late", oracle_text=restriction)
        commit_attacking_entry(game.engine, entrant, AttackingEntryRecipient("B", None))
        self.assertEqual("B", entrant.attacking)
        self.assertFalse(entrant.tapped)
        self.assertEqual({ally.object_id: "B", entrant.object_id: "B"}, game.state.combat.attackers)
        self.assertFalse(game.state.stack)

    def test_rejected_block_then_retry_has_no_stack_action(self):
        for block in (True, False):
            with self.subTest(block=block):
                game = blocks.DeclareBlockersRuleTests.make_session(self, 2640903)
                attacker, blocker = blocks.DeclareBlockersRuleTests.set_up_blocker_decision(self, game)
                self.assertFalse(game.state.stack)
                before = authoritative_state_hash(game.state)
                bad = game.act("pilot:B", {"a": "block", "blk": {blocker.ref: blocker.ref}})
                self.assertFalse(bad.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                self.assertEqual("combat.blockers", game.state.pending_decision.kind)
                choice = {blocker.ref: attacker.ref} if block else {}
                accepted = game.act("pilot:B", {"a": "block", "blk": choice})
                self.assertTrue(accepted.ok, accepted.summary)
                self.assertTrue(game.state.combat.blockers_declared)
                self.assertFalse(game.state.stack)
                self.assertEqual("A", game.state.priority_player)
                current = game.state.cards[attacker.object_id]
                self.assertEqual(not block, is_unblocked_attacker_after_declaration(game.state.combat, current))
                self.assertEqual(attacker.object_id if block else None, game.state.cards[blocker.object_id].blocking)
