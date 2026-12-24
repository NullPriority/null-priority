from types import SimpleNamespace
from unittest import TestCase

from quorune.errors import StateInvariantError
from quorune.model import StackItem
from quorune.semantic_choices.completed_choice import choice_parent
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.stack_resolution import require_live_resolution_item


class ResolutionTests(TestCase):
    def test_parent_claim_before_resume(self):
        parent = StackItem("1", "S1", "spell", "B", "parent", card_object_id="p")
        child = StackItem("2", "S2", "spell_copy", "A", "child", card_object_id="c")
        validated = []
        host = SimpleNamespace(state=SimpleNamespace(stack=[parent, child]),
                               _validate_semantic_frame=lambda frame, item: validated.append(item.ref))
        frame = SimpleNamespace(controller="B", to_dict=lambda: {"stack_object": "S1"})
        continuation = SimpleNamespace(stack_ref="S1", semantic_frame=frame)
        self.assertIs(parent, choice_parent(host, continuation))
        require_live_resolution_item(host, parent)
        child.card_object_id = "p"
        with self.assertRaisesRegex(SemanticChoiceError, "same physical"):
            choice_parent(host, continuation)
        with self.assertRaisesRegex(StateInvariantError, "same physical"):
            require_live_resolution_item(host, parent)
        self.assertEqual(["S1"], validated)
        self.assertEqual([parent, child], host.state.stack)

    def test_memory_lapse_one_move(self):
        from tests.test_targeted_counter_effect_clauses import StackControllerPaymentActionTests

        class Fixture(StackControllerPaymentActionTests):
            pass

        Fixture.setUpClass()
        self.addCleanup(Fixture.tearDownClass)
        fixture = Fixture()
        session, _, victim, target = fixture._destination_case(2826082, "Memory Lapse", {"C": 1})
        before = fixture.current(session, victim).zone_change_counter
        fixture.resolve_all(session)
        card = fixture.current(session, victim)
        self.assertEqual(("library", before + 1), (card.zone, card.zone_change_counter))
        self.assertEqual(card.object_id, session.state.players["B"].zones["library"][-1])
        self.assertEqual(["library"], [event.details["destination"] for event in session.state.events
                                       if event.code == "stack.counter" and event.details.get("stack") == target])
        fixture.replay(session)

    def test_scaled_occurrence_requires_complete_dependencies(self):
        from unittest.mock import Mock
        from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
        from quorune.rules import source_power_firebending as fire
        from quorune.stack_resolution import FirebendingResolved

        host = Mock()
        item = StackItem("1", "S1", "triggered_ability", "B", "Firebending", semantic_key="fire")
        program = SimpleNamespace(
            event="creature.attacks", active_zone="battlefield", event_condition=fire.ATTACK_CONDITION,
            effects=(fire.source_power_firebending_effect(),), handlers={}, target_schema=None,
            cost_schema=None, trigger_limit=None, coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, fire.MECHANIC),
            capability_dependencies=fire.DEPENDENCIES,
        )
        host.semantics.get.return_value = program
        FirebendingResolved.observe(host, item)
        host._dispatch_semantic_event.assert_called_once_with(
            "player.firebends", {"player": "B", "stack_id": "1"},
            sources=host._semantic_event_sources.return_value,
        )
        for missing in fire.DEPENDENCIES:
            program.capability_dependencies = tuple(dep for dep in fire.DEPENDENCIES if dep != missing)
            FirebendingResolved.observe(host, item)
        self.assertEqual(1, host._dispatch_semantic_event.call_count)
