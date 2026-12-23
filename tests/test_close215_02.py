"""CR 509.3g and 802.4. Exercise existing combat owners through native decisions."""
import scenario_protocol_fixture as scenario
import json
import unittest

from common import ROOT

from inherited_composition_fixture import InheritedNativeFixture
import test_declared_attacker_controller_life as recipients
import test_unblocked_attacker_native as timing
from quorune.record import authoritative_state_hash
from quorune.rules.attacking_card_entry import AttackingEntryRecipient
from quorune.zone_transitions import ZoneTransitionOwner


class EnteringUnblockedTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(timing.UnblockedAttackerNativeTests.setUpClass.__func__)

    def test_undeclared_attacking_entry_triggers_at_blockers(self):
        game = self.session(21502001)
        ordinary = self.add(game.engine, "Phyrexian Walker")
        ordinary.acquired_control_turn_count = -1
        entrant = self.add(game.engine, "Eternal of Harsh Truths", zone="graveyard")
        self.assert_closed(game, entrant)
        self.prepare(game)
        self.attack(game, [(ordinary, "B")])
        ZoneTransitionOwner(game.engine).move_cards_simultaneously(
            ((entrant.object_id, "battlefield"),), reason="CR 509.3g witness", tapped=True,
            destination_controllers={entrant.object_id: "A"},
            attacking_entries={entrant.object_id: AttackingEntryRecipient("C", None)},
        )
        self.assertEqual("battlefield", game.state.cards[entrant.object_id].zone)
        self.assertEqual("C", game.state.combat.attackers[entrant.object_id])
        self.assertEqual(("B",), game.state.combat.declared_player_attacks.players)
        self.assertFalse(game.state.stack)
        self.checkpoint(game)
        before = len(game.state.players["A"].zones["hand"])
        self.until(game, lambda s: bool(s.state.stack) and not s.state.pending_trigger_batches)
        self.assertEqual("declare_blockers", game.state.step)
        self.assertEqual([entrant.object_id], [item.source_object_id for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 1, len(game.state.players["A"].zones["hand"]))
        self.replay(game, load=True)


class DefenderScopeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(recipients.DeclaredAttackerControllerLifeTests.setUpClass.__func__)

    def test_permanent_defenders_reject_cross_blocks_and_commit_in_turn_order(self):
        game = self.session(21502002)
        walker = self.add(game.engine, "Jace Beleren", seat="B")
        walker.counters["loyalty"] = 3
        battle = self.add(game.engine, "Invasion of Zendikar", seat="D")
        battle.counters["defense"], battle.battle_protector = 3, "C"
        left, right, guard_b, guard_c, guard_d = [
            self.add(game.engine, "Grizzly Bears", seat=seat, ref=f"scope-bear-{i}")
            for i, seat in enumerate("AABCD")
        ]
        left.acquired_control_turn_count = right.acquired_control_turn_count = -1
        scenario.prepare_checkpoint(self, game)
        self.attack(game, [(right, battle.ref), (left, walker.ref)])
        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "combat.blockers")
        for seat, guard, local, foreign in (
            ("B", guard_b, left, right), ("C", guard_c, right, left)
        ):
            decision = game.state.pending_decision
            self.assertEqual([seat], decision.actors)
            self.assertEqual([local.ref], decision.payload_by_actor[seat]["attackers"])
            for blocker, attacker in ((guard, foreign), (guard_d, local)):
                before = authoritative_state_hash(game.state)
                result = game.act("pilot:" + seat, {"action_id": "block", "blocks": {blocker.ref: attacker.ref}})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
            result = game.act("pilot:" + seat, {"action_id": "block", "blocks": {guard.ref: local.ref}})
            self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.combat.blockers_declared)
        self.assertEqual({left.object_id: [guard_b.object_id], right.object_id: [guard_c.object_id]},
                         game.state.combat.blockers)
        self.replay(game, load=True)


class MultiplePlayerOptionStructureTests(unittest.TestCase):
    def test_multiple_player_heading_and_members(self):
        rows = json.loads((ROOT / "rules/rule-index.json").read_text(encoding="utf-8"))["rules"]
        section = [row for row in rows if row["section"]["id"] == "802"]
        title = "Attack Multiple Players Option"
        self.assertEqual(title, section[0]["heading"])
        self.assertEqual({title}, {row["section"]["title"] for row in section})
        self.assertEqual([
            ("802", None), ("802.1", "802"), ("802.2", "802"), ("802.2a", "802.2"),
            ("802.3", "802"), ("802.3a", "802.3"), ("802.3b", "802.3"),
            ("802.4", "802"), ("802.4a", "802.4"), ("802.4b", "802.4"), ("802.5", "802"),
        ], [(row["rule_id"], row["parent_rule_id"]) for row in section])
