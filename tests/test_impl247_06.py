"""Current combat selection, CR 506.3d, 506.4c, 506.5–6, 508.4d and 508.6."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from quorune.block_transition_engine_adapter import (
    commit_engine_blocked_status, commit_engine_put_blocking, enqueue_block_transition_triggers,
)
from quorune.block_transitions import BlockTransitionEvent
from quorune.cast_lifecycles import combat_return_cost_descriptor
from quorune.combat_relationship_state import (
    AttackDeclarationAssignment, BlockDeclarationAssignment, CombatCounts,
    commit_attack_declaration, commit_block_declaration, remove_combat_relationships,
)
from quorune.delayed_object_model import forced_block_status_target_schema
from quorune.errors import GameRuleError
from quorune.model import CombatState
from quorune.record import authoritative_state_hash
from quorune.rules.attacking_card_entry import attacking_card_entry_choice_facts, attacking_entry_choice
from quorune.rules.casting_additional_costs import (
    FixedZoneChangeAdditionalCost, fixed_zone_change_cost_candidates,
)
from quorune.targets import target_plan
from quorune.token_creation import create_tokens


class CombatSelectionTests(InheritedNativeFixture, unittest.TestCase):
    def setUp(self):
        self.game = self.session(50603047)
        self.engine = self.game.engine
        self.state = self.game.state
        self.state.active_player = "A"
        self.state.phase, self.state.step = "combat", "declare_attackers"
        self.state.combat = CombatState(attackers_declared=True)

    def token(self, seat, *, attacking=None, line="Token Creature", protector=None):
        data = {"type_line": line}
        if "Creature" in line:
            data.update(power="2", toughness="3")
        if "Battle" in line:
            data["defense"] = "4"
        if "Planeswalker" in line:
            data["loyalty"] = "4"
        ref, = create_tokens(
            self.engine, seat, name="Combat test", characteristics=data,
            attacking=attacking, battle_protector=protector,
        )
        return next(card for card in self.state.cards.values() if card.ref == ref)

    def assert_targets(self, actor, predicate, *expected):
        schema = {**forced_block_status_target_schema(), "combat_state": predicate}
        plan = target_plan(schema)
        group, = plan.groups
        refs = {card.ref for card in expected}
        public = self.engine._public_target_schema(actor, schema, source_ref=None)
        self.assertEqual(refs, set(public["legal_refs"]) if public else set())
        self.assertEqual(refs, set(self.engine._target_candidates(actor, group)))
        resolution = self.engine._resolution_target_candidates(actor, plan, None, None)
        self.assertEqual(refs, set(resolution[group.group_id]))
        for ref in sorted(refs):
            selected, _ = self.engine._validate_semantic_targets(
                actor, None, [ref], source_ref=None, target_schema=schema,
            )
            self.assertEqual([ref], selected)

    def reject(self, actor, predicate, card):
        schema = {**forced_block_status_target_schema(), "combat_state": predicate}
        before = authoritative_state_hash(self.state)
        with self.assertRaises(GameRuleError):
            self.engine._validate_semantic_targets(
                actor, None, [card.ref], source_ref=None, target_schema=schema,
                record_optimization=False,
            )
        self.assertEqual(before, authoritative_state_hash(self.state))

    def test_skipped_blockers_agree_for_offers_submission_resolution_and_return_cost(self):
        self.state.step = "end_combat"
        entrant = self.token("A", attacking="C")
        cost = FixedZoneChangeAdditionalCost.from_descriptor(
            combat_return_cost_descriptor(unblocked_attacker=True),
        )
        self.assertFalse(self.state.combat.blockers_declared)
        for actor in "ABCD":
            self.assert_targets(actor, "unblocked_attacking", entrant)
        self.assertEqual((entrant.ref,), fixed_zone_change_cost_candidates(self.engine, actor="A", cost=cost))
        self.assertEqual((), fixed_zone_change_cost_candidates(self.engine, actor="C", cost=cost))
        self.assertTrue(commit_engine_blocked_status(self.engine, entrant))
        self.assertFalse(commit_engine_blocked_status(self.engine, entrant))
        self.assertEqual([], self.state.combat.blockers[entrant.object_id])
        self.assert_targets("B", "unblocked_attacking")
        self.assert_targets("B", "blocked_attacking", entrant)
        self.reject("B", "unblocked_attacking", entrant)
        self.assertEqual((), fixed_zone_change_cost_candidates(self.engine, actor="A", cost=cost))

    def test_status_requires_a_live_edge_and_the_correct_step(self):
        attacker = self.token("A", attacking="B")
        self.assert_targets("B", "unblocked_attacking")
        self.reject("B", "unblocked_attacking", attacker)
        self.state.step = "declare_blockers"
        self.state.combat.blockers_declared = True
        late = self.token("A", attacking="C")
        self.assert_targets("B", "unblocked_attacking", attacker, late)
        self.state.step = "combat_damage"
        latest = self.token("A", attacking="D")
        self.assert_targets("B", "unblocked_attacking", attacker, late, latest)
        # Query in the gap after the canonical edge disappears, before the
        # old card projection is cleared. No selector may resurrect that edge.
        remove_combat_relationships(self.state.combat, late.object_id)
        self.assertEqual("C", late.attacking)
        self.assert_targets("B", "attacking", attacker, latest)
        self.assert_targets("C", "attacking_actor")
        self.assert_targets("D", "unblocked_attacking", attacker, latest)
        self.reject("C", "attacking_actor", late)
        self.assertFalse(commit_engine_blocked_status(self.engine, late))

    def test_live_player_recipients_and_solitude_do_not_rewrite_history(self):
        first = self.token("A")
        combat = self.state.combat
        declared = commit_attack_declaration(
            combat, self.state.cards, controller="A", capture_declared_players=True,
            assignments=(AttackDeclarationAssignment(first.object_id, "B", "player", "B"),),
        )
        self.assert_targets("B", "attacking_alone", first)
        self.assert_targets("B", "attacking_actor", first)
        other = self.token("A", attacking="C")
        self.assert_targets("B", "attacking_alone")
        self.reject("B", "attacking_alone", first)
        self.assert_targets("C", "attacking_actor", other)
        self.assertEqual((("B", 1), ("C", 1)), CombatCounts.live(combat).direct)
        second = self.token("A", attacking="B")
        walker = self.token("B", line="Token Planeswalker")
        at_walker = self.token("A", attacking=walker.ref)
        self.assert_targets("B", "attacking_actor", first, second)
        self.assert_targets("B", "attacking_actor_or_planeswalker", first, second, at_walker)
        self.reject("B", "attacking_actor", at_walker)
        self.assertEqual((("B", 2), ("C", 1)), CombatCounts.live(combat).direct)
        self.assertEqual((("B", 1),), CombatCounts.from_assignments(declared, ()).direct)
        self.engine.move_card(first.object_id, "exile", log=False)
        self.engine.move_card(second.object_id, "exile", log=False)
        self.assert_targets("B", "attacking_actor")
        self.assertEqual(("B",), self.state.combat.declared_player_attacks.players)
        self.assertEqual((("C", 1),), CombatCounts.live(self.state.combat).direct)
        restored = CombatState.from_dict(self.state.combat.to_dict())
        self.assertEqual(("B",), restored.declared_player_attacks.players)
        self.assertEqual(CombatCounts.live(self.state.combat), CombatCounts.live(restored))
        self.state.combat = restored
        self.assert_targets("B", "attacking_actor_or_planeswalker", at_walker)
        self.engine.move_card(walker.object_id, "exile", log=False)
        self.assert_targets("B", "attacking_actor_or_planeswalker")
        self.assert_targets("B", "attacking", at_walker, other)

    def test_sealed_blockers_are_distinct_and_departure_only_changes_current_roles(self):
        first = self.token("A", attacking="B")
        second = self.token("A", attacking="B")
        multi = self.token("B")
        other = self.token("B")
        self.state.step = "declare_blockers"
        combat = self.state.combat
        commit_block_declaration(
            combat, self.state.cards, controller="B",
            assignments=tuple(BlockDeclarationAssignment(b.object_id, a.object_id)
                              for b, a in ((multi, first), (multi, second), (other, second))),
        )
        combat.blockers_declared = True
        enqueue_block_transition_triggers(self.engine)
        event, = [row for row in self.state.events if row.code == "combat.block_transition"]
        self.engine.move_card(other.object_id, "exile", log=False)
        self.assertEqual(1, CombatCounts.live(combat).blockers)
        self.assert_targets("B", "blocking", multi)
        sealed = BlockTransitionEvent.from_dict(event.details["transition"])
        self.assertEqual(3, len(sealed.assignments))
        rows = tuple(BlockDeclarationAssignment(pair.blocker_object_id, pair.attacker_object_id)
                     for pair in sealed.assignments)
        self.assertEqual(2, CombatCounts.from_assignments((), rows).blockers)
        self.assertEqual(1, CombatCounts.from_assignments(
            (), tuple(row for row in rows if row.blocker_object_id == multi.object_id),
        ).blockers)
        self.engine.move_card(multi.object_id, "exile", log=False)
        self.assertEqual(0, CombatCounts.live(combat).blockers)
        self.assert_targets("B", "blocked_attacking", first, second)
        self.assert_targets("B", "unblocked_attacking")

    def test_lost_battle_keeps_ordinary_block_domain_but_no_damage_recipient(self):
        battle = self.token("D", line="Token Battle — Siege", protector="C")
        attacker = self.token("A", attacking=battle.ref)
        blocker = self.token("C")
        self.assertTrue(self.engine._combat_damage_target_exists(battle.ref, attacker_id=attacker.object_id))
        self.engine.move_card(battle.object_id, "exile", log=False)
        self.state.step = "declare_blockers"
        self.assert_targets("C", "attacking_alone", attacker)
        self.assert_targets("C", "attacking_actor")
        self.assert_targets("C", "attacking_actor_or_planeswalker")
        self.assertEqual("C", self.engine._defending_player_for_attacker(attacker.object_id, battle.ref))
        self.assertEqual((attacker.ref,), self.engine._block_declaration_problem("C").domains[blocker.ref])
        self.assertFalse(self.engine._combat_damage_target_exists(battle.ref, attacker_id=attacker.object_id))
        self.assertEqual([], self.engine._combat_damage_source_options("A")[attacker.ref]["targets"])

    def test_put_blocking_ignores_stale_changed_controller_without_losing_valid_pair(self):
        stale = self.token("A", attacking="B")
        live = self.token("A", attacking="B")
        first = self.token("B")
        second = self.token("B")
        stale.controller = "C"
        self.state.players["A"].zones["battlefield"].remove(stale.object_id)
        self.state.players["C"].zones["battlefield"].append(stale.object_id)
        pairs = (
            BlockDeclarationAssignment(first.object_id, stale.object_id),
            BlockDeclarationAssignment(second.object_id, live.object_id),
        )
        with patch.object(self.engine, "_dispatch_semantic_event",
                          wraps=self.engine._dispatch_semantic_event) as dispatch:
            committed = commit_engine_put_blocking(self.engine, controller="B", assignments=pairs)
        self.assertEqual((pairs[1],), committed)
        self.assertIsNone(first.blocking)
        self.assertEqual(live.object_id, second.blocking)
        self.assertEqual({live.object_id: [second.object_id]}, self.state.combat.blockers)
        self.assertEqual(["creature.becomes_blocked_by", "creature.becomes_blocked"],
                         [call.args[0] for call in dispatch.call_args_list])

    def test_copied_battle_creature_suppresses_recipient_prompt_before_commit(self):
        card = self.add(self.engine, "Generic Bound Plains", zone="graveyard", ref="preview")
        choice = attacking_entry_choice({
            "op": "move", "controller": "A", "from": "graveyard", "destination": "battlefield",
            "tapped": True, "card": card.ref, "source_identity": card.logical_object_id,
        })
        for line, expected in (("Creature", "attacking"), ("Battle Creature", "ordinary"),
                               ("Artifact", "ordinary")):
            with self.subTest(line=line):
                preview = SimpleNamespace(
                    destination="battlefield", destination_controller="A",
                    event=SimpleNamespace(payload={"entry_copy": {"type_line": line}}),
                )
                with patch("quorune.semantic_runtime.zone_replacements.prepare_zone_change_replacement",
                           return_value=preview):
                    facts = attacking_card_entry_choice_facts(self.engine, "A", choice)
                self.assertEqual({"attacking_card_entry_status": expected}, facts)
                self.assertEqual("graveyard", card.zone)
                self.assertFalse(self.state.combat.attackers)

    def test_detached_blocker_remains_blocking_without_a_current_pair(self):
        combat = self.state.combat
        attacker = self.token("A", attacking="B")
        blocker = self.token("B")
        commit_block_declaration(
            combat, self.state.cards, controller="B",
            assignments=(BlockDeclarationAssignment(blocker.object_id, attacker.object_id),),
        )
        schema = {**forced_block_status_target_schema(), "combat_state": "blocking_source"}
        group, = target_plan(schema).groups
        self.assertEqual([blocker.ref], self.engine._target_candidates("B", group, source_ref=attacker.ref))
        self.engine._remove_object_from_combat(attacker, reason="lost attacker role")
        self.assert_targets("B", "blocking", blocker)
        self.assertEqual([], self.engine._target_candidates("B", group, source_ref=attacker.ref))
        commit_attack_declaration(
            combat, self.state.cards, controller="A", preserve_bands=True,
            assignments=(AttackDeclarationAssignment(attacker.object_id, "D", "player", "D"),),
        )
        self.assertEqual([blocker.object_id], combat.detached_blocker_ids)
        self.assertEqual(1, CombatCounts.live(combat).blockers)
        self.assert_targets("B", "blocking", blocker)
        self.assertEqual([], self.engine._target_candidates("B", group, source_ref=attacker.ref))
        remove_combat_relationships(combat, blocker.object_id)
        self.assertIsNotNone(blocker.blocking)
        self.assert_targets("B", "blocking")
        self.reject("B", "blocking", blocker)
