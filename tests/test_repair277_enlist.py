import unittest
from types import SimpleNamespace as Row
from unittest.mock import patch

import test_impl242_16 as links
from quorune import crew
from quorune.errors import GameRuleError
from quorune.rules import enlist
from quorune.saddle import SaddlePayment
from quorune.semantic_choices.attacking_tokens import MyriadTokenDestinationChoiceHandler
from quorune.semantic_choices.model import SemanticChoiceError


class PaymentTests(unittest.TestCase):
    def test_saddle(self):
        event = Row(event_id=1, actor="A", changed_players=["A"], code="cost.saddle",
                    changed_objects=["first", "second"],
                    details=dict(objects=["z", "a"], source="mount", threshold=2, total_power=3))
        self.assertEqual(["z", "a"], [p.payer_ref for p in SaddlePayment.from_event(event)])
        event.changed_players = ["B"]
        with self.assertRaises(GameRuleError):
            SaddlePayment.from_event(event)
        event.code = "stack.counter"
        self.assertFalse(SaddlePayment.from_event(event))

    def test_crew(self):
        def receipt(payer, **overrides):
            candidate = crew.CrewCandidate(payer, payer, payer + "@1", 2)
            plan = crew.CrewCostPlan("A", "v", "v@0", 2, (candidate,), 2)
            snapshot = dict(object_id=payer, ref=payer, zone_change_counter=1,
                            controller="A", category="permanent", zone="battlefield")
            snapshot.update(overrides)
            return crew.CrewPaymentReceipt.from_activation(Row(
                ref="s", kind="activated_ability", controller="A", source_object_id="v",
                context=dict(source_logical_object_id="v@0", crew=plan.context_dict(),
                             cost_objects=[payer], cost_object_snapshots=[snapshot])))
        self.assertNotEqual(receipt("x").payers, receipt("y").payers)
        for invalid in (dict(controller="B"), dict(category="player"), dict(zone="graveyard"),
                        dict(zone_change_counter=2)):
            with self.assertRaises(crew.CrewAbilityError):
                receipt("x", **invalid)

    def test_repair277_enlist_PaymentTests_prohibition(self):
        from quorune.compiler.crew_nodes import crew_prohibition_handler
        from quorune.semantic_runtime.ability_fragments import CrewProhibitionHandler
        from quorune.ability_fragments import ability_fragment_to_dict
        handler = CrewProhibitionHandler()
        _, descriptor, capability = crew_prohibition_handler("This creature can't crew Vehicles.")
        self.assertEqual((capability,), handler.capability_dependencies)
        spec, = handler.lower(descriptor, None)
        self.assertFalse(crew.crew_contribution_allowed([ability_fragment_to_dict(spec)]))
        self.assertTrue(crew.crew_contribution_allowed([]))
        self.assertIsNone(crew_prohibition_handler("This creature can't crew Vehicles this turn."))

    def test_myriad(self):
        handler = MyriadTokenDestinationChoiceHandler()
        query = Row(active_seats=tuple("ABCD"))
        ctx = Row(actor="A", stack_ref="first", stack_label="Myriad", query=query)
        effect = dict(op=handler.operation, player="A", copy_of="attacker",
                      defending_player="B", copy_snapshot={})
        saved = handler.prepare(effect, ctx).continuation_effect
        response = {"attacking": {"myriad:C": "create", "myriad:D": "decline"}}
        complete = lambda data: handler.complete(Row(stack_ref="first", effect=data), response, query)
        self.assertEqual(("C",), tuple(complete(saved).prepend_effects[0]["opponents"]))
        for bad in (("D", "C"), ("C", "C", "D")):
            with self.assertRaises(SemanticChoiceError):
                complete({**saved, "_opponents": bad})

    def test_enlist(self):
        fixture = links.EnlistLinkTests()
        fixture.setUpClass()
        game, source, left, right = fixture.setup_attack(154277)
        first, second = fixture.offer(game, source)["instance_keys"]
        plans = enlist.prepare_enlist_costs(game.engine, "A", [(source, "D")],
                                            {source.ref: {second: right.ref}})
        with patch.object(enlist, "_linked_trigger_keys", return_value=(second,)):
            with self.assertRaises(GameRuleError):
                enlist.commit_enlist_costs(game.engine, plans)
        self.assertFalse(left.tapped or right.tapped)
        enlist.commit_enlist_costs(game.engine, plans)
        self.assertTrue(right.tapped)
        self.assertFalse(left.tapped)
