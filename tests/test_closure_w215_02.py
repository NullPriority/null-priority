"""Combat declaration boundaries at the public decision and transition owners."""
import unittest

import test_attacking_player_quantities as counts
import test_combat_declaration_costs as costs
import test_combat_declaration_restrictions as restrictions
import test_declared_attacker_controller_life as recipients
import test_forced_block_status as effects
import test_source_chosen_triggered_mana as mana
import test_unblocked_attacker_native as timing
from inherited_composition_fixture import InheritedNativeFixture
from quorune.block_transition_engine_adapter import commit_engine_put_blocking
from quorune.combat_relationship_state import (
    BlockDeclarationAssignment,
    is_unblocked_attacker_after_declaration,
)
from quorune.declare_attack_cast_model import DeclareAttackCastSpec
from quorune.live_battlefield_quantities import current_live_battlefield_count
from quorune.record import authoritative_state_hash
from quorune.rules.attacking_card_entry import AttackingEntryRecipient
from quorune.zone_transitions import ZoneTransitionOwner


class EnteringUnblockedTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(timing.UnblockedAttackerNativeTests.setUpClass.__func__)

    def test_closure_w215_02_EnteringUnblockedTests_undeclared_attacking_entry_triggers_at_blockers(self):
        game = self.session(22302001)
        ordinary = self.add(game.engine, "Phyrexian Walker")
        ordinary.acquired_control_turn_count = -1
        entrant = self.add(game.engine, "Eternal of Harsh Truths", zone="graveyard")
        self.assert_closed(game, entrant)
        self.prepare(game)
        self.attack(game, [(ordinary, "B")])
        self.assertEqual({ordinary.object_id: "B"}, game.state.combat.attackers)
        self.assertEqual(("B",), game.state.combat.declared_player_attacks.players)
        query = counts.attack_spec()
        restriction = DeclareAttackCastSpec(require_attacked=True)
        self.assertEqual([1, 0], [current_live_battlefield_count(game.engine, s, query) for s in "BC"])
        self.assertEqual([True, False], [restriction.permits(game.state, s) for s in "BC"])
        zones = ZoneTransitionOwner(game.engine)
        zones.move_cards_simultaneously(
            ((entrant.object_id, "battlefield"),), reason="CR 509.3g witness", tapped=True,
            destination_controllers={entrant.object_id: "A"},
            attacking_entries={entrant.object_id: AttackingEntryRecipient("C", None)},
        )
        self.assertEqual("battlefield", game.state.cards[entrant.object_id].zone)
        self.assertEqual({ordinary.object_id: "B", entrant.object_id: "C"}, game.state.combat.attackers)
        self.assertEqual(("B",), game.state.combat.declared_player_attacks.players)
        self.assertEqual([1, 1], [current_live_battlefield_count(game.engine, s, query) for s in "BC"])
        self.assertEqual([True, False], [restriction.permits(game.state, s) for s in "BC"])
        zones.move_cards_simultaneously(
            ((ordinary.object_id, "exile"),), reason="Declared attacker departs",
        )
        self.assertEqual({entrant.object_id: "C"}, game.state.combat.attackers)
        self.assertEqual(["C"], game.engine._attacked_defending_players())
        self.assertEqual([0, 1], [current_live_battlefield_count(game.engine, s, query) for s in "BC"])
        self.assertEqual([True, False], [restriction.permits(game.state, s) for s in "BC"])
        self.assertEqual(("B",), game.state.combat.declared_player_attacks.players)
        self.assertFalse(game.state.stack)
        self.checkpoint(game)
        before = len(game.state.players["A"].zones["hand"])
        self.until(game, lambda s: bool(s.state.stack) and not s.state.pending_trigger_batches)
        self.assertEqual("declare_blockers", game.state.step)
        self.assertFalse(restriction.permits(game.state, "B"))
        self.assertEqual([entrant.object_id], [item.source_object_id for item in game.state.stack])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 1, len(game.state.players["A"].zones["hand"]))
        loaded = self.replay(game, load=True)
        self.assertEqual({entrant.object_id: "C"}, loaded.state.combat.attackers)
        self.assertEqual(("B",), loaded.state.combat.declared_player_attacks.players)


class DefenderScopeTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(recipients.DeclaredAttackerControllerLifeTests.setUpClass.__func__)

    def test_closure_w215_02_DefenderScopeTests_permanent_defenders_reject_cross_blocks_and_commit_in_turn_order(self):
        game = self.session(22302002)
        walker = self.add(game.engine, "Jace Beleren", seat="D")
        walker.counters["loyalty"] = 3
        battle = self.add(game.engine, "Invasion of Zendikar", seat="B")
        battle.counters["defense"], battle.battle_protector = 3, "A"
        left, right, guard_d, guard_a, guard_b = [
            self.add(game.engine, "Grizzly Bears", seat=seat, ref=f"scope-bear-{i}")
            for i, seat in enumerate("CCDAB")
        ]
        left.acquired_control_turn_count = right.acquired_control_turn_count = -1
        self.prepare(game, actor="C", active="C")
        self.checkpoint(game)
        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "combat.attackers")
        result = game.act("pilot:C", {"action_id": "attack",
                                      "attackers": {right.ref: battle.ref, left.ref: walker.ref}})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(["D", "A"], game.engine._attacked_defending_players())
        self.assertEqual((), game.state.combat.declared_player_attacks.players)
        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "combat.blockers")
        for seat, guard, local, foreign in (
            ("D", guard_d, left, right), ("A", guard_a, right, left)
        ):
            decision = game.state.pending_decision
            self.assertEqual([seat], decision.actors)
            self.assertFalse(game.state.combat.blockers_declared)
            self.assertEqual([local.ref], decision.payload_by_actor[seat]["attackers"])
            for blocker, attacker in ((guard, foreign), (guard_b, local)):
                before = authoritative_state_hash(game.state)
                result = game.act("pilot:" + seat, {"action_id": "block", "blocks": {blocker.ref: attacker.ref}})
                self.assertFalse(result.ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
            result = game.act("pilot:" + seat, {"action_id": "block", "blocks": {guard.ref: local.ref}})
            self.assertTrue(result.ok, result.summary)
        self.assertTrue(game.state.combat.blockers_declared)
        self.assertEqual({left.object_id: [guard_d.object_id], right.object_id: [guard_a.object_id]},
                         game.state.combat.blockers)
        self.replay(game, load=True)

    def test_foreign_block_does_not_satisfy_local_companion_requirement(self):
        game = self.session(22302003)
        left, right, first, ally = [
            self.add(game.engine, "Grizzly Bears", seat=seat, ref=f"alone-bear-{i}")
            for i, seat in enumerate("AABC")
        ]
        left.acquired_control_turn_count = right.acquired_control_turn_count = -1
        guard = restrictions.CombatDeclarationRestrictionTests.creature(
            game.engine, "C", "Group Blocker", oracle_text="This creature can't block alone.",
        )
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(left, "B"), (right, "C")])
        self.until(game, lambda s: s.state.pending_decision is not None
                   and s.state.pending_decision.kind == "combat.blockers")
        accepted = game.act("pilot:B", {"action_id": "block", "blocks": {first.ref: left.ref}})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(["C"], game.state.pending_decision.actors)
        before = authoritative_state_hash(game.state)
        refused = game.act("pilot:C", {"action_id": "block", "blocks": {guard.ref: right.ref}})
        self.assertFalse(refused.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertEqual({left.object_id: [first.object_id]}, game.state.combat.blockers)
        accepted = game.act("pilot:C", {"action_id": "block",
                                        "blocks": {guard.ref: right.ref, ally.ref: right.ref}})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertCountEqual([guard.object_id, ally.object_id], game.state.combat.blockers[right.object_id])
        self.assertEqual([first.object_id], game.state.combat.blockers[left.object_id])
        self.replay(game, load=True)


class PutBlockingTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(effects.ForcedBlockStatusTests.setUpClass.__func__)

    def test_first_put_blocker_triggers_bushido_and_second_only_adds_a_pair(self):
        game = self.session(22302004)
        attacker = self.add(game.engine, "Devoted Retainer")
        attacker.acquired_control_turn_count = -1
        self.assert_closed(game, attacker)
        self.prepare(game)
        self.attack(game, [(attacker, "B")])
        self.until(game, lambda s: s.state.step == "declare_blockers" and s.state.combat.blockers_declared)
        self.assertTrue(is_unblocked_attacker_after_declaration(game.state.combat, attacker))
        self.assertFalse(game.state.pending_trigger_batches)
        blocker_ids = []
        for i in range(2):
            blocker = self.add(game.engine, "Walking Corpse", seat="B", ref=f"put-block-{i}")
            relation = BlockDeclarationAssignment(blocker.object_id, attacker.object_id)
            self.assertEqual((relation,), commit_engine_put_blocking(
                game.engine, controller="B", assignments=(relation,),
            ))
            blocker_ids.append(blocker.object_id)
            self.assertFalse(is_unblocked_attacker_after_declaration(game.state.combat, attacker))
            self.assertEqual(blocker_ids, game.state.combat.blockers[attacker.object_id])
            trigger, = [item for batch in game.state.pending_trigger_batches for item in batch.items]
            self.assertEqual("bushido", trigger["context"]["block_keyword_trigger"]["kind"])
            self.assertEqual(attacker.object_id, trigger.source_object_id)

    def test_taxed_declarations_are_atomic_until_paid_then_bushido_fires(self):
        game = self.session(22302005)
        attacker = self.add(game.engine, "Devoted Retainer")
        attacker.acquired_control_turn_count = -1
        self.assert_closed(game, attacker)
        costs.CombatDeclarationCostTests.prison(game.engine, "B", "Attack toll", "{1}")
        blocker = costs.CombatDeclarationCostTests.creature(
            game.engine, "B", "Block toll", oracle_text="This creature can't attack or block unless you pay {1}.",
        )
        source_a, source_b = [
            self.add(game.engine, "Generic Bound Plains", seat=seat, ref=f"toll-{seat}")
            for seat in "AB"
        ]
        self.prepare(game)
        self.checkpoint(game)
        for seat, kind, proposal, own, foreign in (
            ("A", "combat.attackers", {"action_id": "attack", "attackers": {attacker.ref: "B"}},
             source_a, source_b),
            ("B", "combat.blockers", {"action_id": "block", "blocks": {blocker.ref: attacker.ref}},
             source_b, source_a),
        ):
            self.until(game, lambda s: s.state.pending_decision is not None
                       and s.state.pending_decision.kind == kind)
            self.assertEqual([seat], game.state.pending_decision.actors)
            before = authoritative_state_hash(game.state)
            for source, expected in ((foreign, False), (own, True)):
                result = game.act("pilot:" + seat, {
                    **proposal, "pay": "manual",
                    "mana": [{"source": source.ref, "bundle": {"W": 1}}],
                    "payment": {"W": 1},
                })
                self.assertEqual(expected, result.ok, result.summary)
                if not expected:
                    self.assertEqual(before, authoritative_state_hash(game.state))
                    self.assertFalse(game.state.cards[own.object_id].tapped)
                    self.assertFalse(game.state.stack)
            self.assertTrue(game.state.cards[own.object_id].tapped)
            self.assertTrue(game.state.cards[attacker.object_id].tapped)
            self.assertEqual({attacker.object_id: "B"}, game.state.combat.attackers)
            if seat == "A":
                self.assertFalse(game.state.stack)
                self.assertFalse(game.state.combat.blockers)
                self.assertEqual("A", game.state.priority_player)
        self.assertEqual({attacker.object_id: [blocker.object_id]}, game.state.combat.blockers)
        trigger, = game.state.stack
        self.assertEqual(attacker.object_id, trigger.source_object_id)
        self.assertEqual("bushido", trigger.context["block_keyword_trigger"]["kind"])
        self.replay(game, load=True)


class TriggeredDeclarationManaTests(InheritedNativeFixture, unittest.TestCase):
    setUpClass = classmethod(mana.TurnLandManaTriggerTests.setUpClass.__func__)

    def test_high_tide_one_island_pays_two_for_each_seats_declaration(self):
        game = self.session(22302006)
        game.state.config.semantic_policy = "trusted_only"
        tide = self.add(game.engine, "High Tide", zone="hand")
        attacker = costs.CombatDeclarationCostTests.creature(
            game.engine, "A", "Taxed attacker", keywords=("Haste",),
        )
        costs.CombatDeclarationCostTests.prison(game.engine, "B", "Toll", "{2}")
        blocker = costs.CombatDeclarationCostTests.creature(
            game.engine, "B", "Taxed blocker", oracle_text="This creature can't attack or block unless you pay {2}.",
        )
        islands = {seat: self.add(game.engine, "Island", seat=seat, ref=f"island-{seat}") for seat in "AB"}
        self.prepare(game, mana={"U": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", tide)
        self.assertIsNone(self.resolve(game))
        producers = []
        for seat, kind, proposal in (
            ("A", "combat.attackers", {"action_id": "attack", "attackers": {attacker.ref: "B"}}),
            ("B", "combat.blockers", {"action_id": "block", "blocks": {blocker.ref: attacker.ref}}),
        ):
            self.until(game, lambda s: s.state.pending_decision is not None
                       and s.state.pending_decision.kind == kind)
            self.assertEqual(0, game.state.players[seat].mana_pool["U"])
            self.assertFalse(game.state.cards[islands[seat].object_id].tapped)
            before = authoritative_state_hash(game.state)
            invalid = game.act("pilot:" + seat, {
                **proposal, "pay": "manual", "mana": [], "payment": {"U": 2},
            })
            self.assertFalse(invalid.ok)
            self.assertEqual(before, authoritative_state_hash(game.state))
            accepted = game.act("pilot:" + seat, {**proposal, "pay": "auto"})
            self.assertTrue(accepted.ok, accepted.summary)
            self.assertTrue(game.state.cards[islands[seat].object_id].tapped)
            self.assertEqual(0, game.state.players[seat].mana_pool["U"])
            self.assertFalse(game.state.stack)
            producers.append((islands[seat].ref, {"U": 1}))
            self.assertEqual(producers, [
                (event.details["producer"], event.details["bundle"])
                for event in game.state.events if event.code == "mana.triggered"
            ])
        self.assertEqual({attacker.object_id: [blocker.object_id]}, game.state.combat.blockers)
        self.replay(game, load=True)
