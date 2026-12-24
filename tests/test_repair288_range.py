from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

from quorune.combat_damage_assignment import CombatDamageAssignmentProposal, CombatDamageSourceSpec
from quorune.combat_damage_sequence import CombatDamageAssignmentSequence
from quorune.combat_damage_trample import TrampleDestinations
from quorune.counter_removal import entry_counter_objects
from quorune.engine import CommanderEngine
from quorune.errors import GameRuleError
from quorune.rules.influence_snapshot import InfluenceSnapshot


class RangeTests(TestCase):
    def test_public_assignments(self):
        first = CombatDamageAssignmentProposal("step", "A", (
            CombatDamageSourceSpec("one", "A", "id1", 2, ("walker",)),
        ), frozenset({"one"}), frozenset(), ())
        second = CombatDamageAssignmentProposal("step", "B", (
            CombatDamageSourceSpec("two", "B", "id2", 5, ("walker", "C")),
        ), frozenset({"two"}), frozenset(), (TrampleDestinations("two", "walker", (), "C", 4),))
        seq = CombatDamageAssignmentSequence(("A", "B")).announce(
            actor="A", proposal_id=first.proposal_id, automatic=True, assignments=first.automatic_assignments())
        host = NS(_damage_actors=lambda snapshot: seq.actors, _record_combat_damage_announcement=Mock(),
                  _continue_combat_damage_assignments=Mock())
        def respond(amount):
            decision = NS(actors=["B"], continuation={"combat_damage_sequence": seq.to_dict()},
                          responses={"B": {"assignments": [
                              dict(source="two", target="walker", amount=amount),
                              dict(source="two", target="C", amount=5 - amount)]}})
            CommanderEngine._complete_combat_damage(host, decision)

        with patch("quorune.engine.current_combat_damage_snapshot"), patch(
                "quorune.engine.build_combat_damage_assignment_proposal", return_value=second), patch(
                "quorune.combat_damage_assignment.build_combat_damage_assignment_proposal", return_value=first):
            with self.assertRaisesRegex(GameRuleError, "loyalty"):
                respond(1)
            host._record_combat_damage_announcement.assert_not_called()
            respond(2)
            respond(2)
            calls = host._continue_combat_damage_assignments.call_args_list
            self.assertEqual(calls[0].args, calls[1].args)
            self.assertEqual([row.amount for row in calls[0].args[0].collected_assignments], [2, 2, 3])

    def test_resolving_command(self):
        source = NS(zone="command", face_down=False, controller="A", object_id="plane",
                    logical_object_id="old", object_kind="card")
        target = NS(zone="battlefield", controller="C", phased_out=False, object_id="target")
        frame = NS(controller="A", source_object_id="plane", context={
            "currently_resolving": True, "source_zone": "command", "source_logical_object_id": "old"})
        state = NS(stack=[frame], cards={"plane": source, "target": target})
        host = NS(state=state, card_record=lambda card: NS(type_line="Phenomenon"),
                  _type_parts=CommanderEngine._type_parts)
        for melee in (True, False):
            state.influence_snapshot = InfluenceSnapshot(tuple("ABCD"), (1,) * 4, True, melee)
            self.assertEqual("target" in entry_counter_objects(host, "C"), not melee)
        source.logical_object_id = "new"
        self.assertFalse(entry_counter_objects(host, "C"))
        source.logical_object_id = "old"
        source.face_down = True
        self.assertFalse(entry_counter_objects(host, "C"))

    def test_player_dispatch(self):
        roster = tuple(NS(controller=s) for s in "DCBA")
        host = NS(state=NS(influence_snapshot=InfluenceSnapshot(tuple("ABCD"), (1,) * 4)),
                  active_seats=tuple("ABCD"), _semantic_event_sources=lambda: roster)
        with patch("quorune.rules.city_blessing.synchronize_citys_blessing", return_value=False), patch(
                "quorune.rules.state_triggers.observe_public_state_triggers", return_value=[]), patch(
                "quorune.engine.dispatch_semantic_event", return_value=[]) as discover, patch(
                "quorune.engine.characteristic_read_frame"):
            for event in ("card.drawn", "card.second_draw", "life.gained"):
                CommanderEngine._dispatch_semantic_event(host, event, {"player": "A"})
                self.assertEqual(discover.call_args.kwargs["sources"], (roster[0], *roster[2:]))
                CommanderEngine._dispatch_semantic_event(host, event, {"player": "C"}, sources=roster[:2])
                self.assertEqual(discover.call_args.kwargs["sources"], roster[:2])
