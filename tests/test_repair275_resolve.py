import unittest
from types import SimpleNamespace as Row
from unittest.mock import Mock, patch

from quorune.semantic_choices.engine_coordination import SemanticChoiceCoordinationMixin, SemanticChoiceError
from quorune.semantic_runtime.stack_instruction_preparation import SemanticNodeError, prepare_source_bound_resolution
from quorune.semantic_runtime.values import resolve_semantic_value
from quorune.target_player_query_amount_model import target_player_creature_count_amount


class ResolveTests(unittest.TestCase):
    def test_quantity(self):
        from dataclasses import replace
        from quorune.target_player_query_amount_model import TargetPlayerQueryAmountSpec

        spec = target_player_creature_count_amount()
        item = Row(targets=[None, "C"], context={
            "targets_revalidated": True,
            "target_groups": {"target_1": ["B"], "target_2": ["C"]},
            "target_groups_current": {"target_1": [None], "target_2": ["C"]},
        })
        host = Row(state=Row(active_seats=lambda: ("A", "B", "C")))
        with patch("quorune.semantic_runtime.target_player_query_amounts.resolve_public_query_amount",
                   return_value=3) as count:
            for slot, quantity in (("amount", TargetPlayerQueryAmountSpec(spec.amount)), ("quantity", spec)):
                effect = {"op": "lose_life" if slot == "amount" else "create_token", slot: quantity.to_dict()}
                self.assertEqual((True, None), prepare_source_bound_resolution(host, item, effect, 0))
            count.assert_not_called()
            self.assertEqual("C", resolve_semantic_value(host, "$target_group.target_2.0", item))
            other = replace(spec, target_ref="$target.1").to_dict()
            self.assertEqual(3, resolve_semantic_value(host, other, item))
            count.assert_called_once_with(host, spec.amount.to_dict(), item, query_player="C")
            for change in ({"target_ref": "$target.2"}, {"schema_version": True}):
                with self.assertRaises(SemanticNodeError):
                    prepare_source_bound_resolution(host, item, {"op": "create_token",
                        "quantity": {**spec.to_dict(), **change}}, 0)

    def test_repair275_resolve_ResolveTests_sources(self):
        from quorune.object_query import ObjectQueryResult
        from quorune.semantic_choices.damage_prevention import _candidates, _source_predicate

        cards = {}
        rows = []
        for oid, zone in (("z", "graveyard"), ("b", "battlefield"), ("a", "stack"), ("x", "exile")):
            ref = oid.upper()
            cards[oid] = Row(object_id=oid, logical_object_id=oid, ref=ref, zone=zone,
                             face_down=False, phased_out=False)
            rows.append(ObjectQueryResult(oid, ref, "Sample", "A", "A", zone, logical_object_id=oid,
                known_to_actor=True, colors=("R", "U") if oid != "z" else ()))
        shield = Row(subject=None, chosen_source=Row(object_id="z"))
        spell = Row(card_object_id="a", ref="A", source_object_id=None, referred_object_ids=(), targets=())
        state = Row(cards=cards, stack=[spell], delayed_triggers=[], damage_redirections=[],
                    damage_prevention_shields=[shield])
        host = Row(state=state)
        def refs():
            return SemanticChoiceCoordinationMixin._semantic_choice_damage_source_candidates(host, "A", tuple(rows))
        self.assertEqual(("A", "B", "Z"), refs())
        query = Row(objects=lambda **kw: tuple(rows), damage_source_candidates_are_complete=True,
                    damage_source_candidate_refs=refs)
        red = _source_predicate({"required_colors": ["R"]})
        self.assertEqual(["A", "B"], [row.ref for row in _candidates(query, predicate=red)])
        cards["z"].logical_object_id = "other"
        self.assertEqual(("A", "B"), refs())
        cards["z"].logical_object_id = "z"
        state.damage_prevention_shields.clear()
        self.assertEqual(("A", "B"), refs())

    def test_parent(self):
        from quorune.resolving_cast_budget_model import OPERATION
        parent = Row(ref="S1")
        child = Row(ref="S2")
        host = Row(state=Row(stack=[parent, child]))
        offer = SemanticChoiceCoordinationMixin._semantic_choice_authorized_cast_options
        with patch("quorune.rules.budgeted_resolving_cast.options", return_value=()) as options:
            self.assertEqual((), offer(host, "A", {"op": OPERATION}, None, parent))
            for stack in ([child], [Row(ref="S1")], [parent, parent]):
                host.state.stack = stack
                with self.assertRaises(SemanticChoiceError):
                    offer(host, "A", {"op": OPERATION}, None, parent)
            options.assert_called_once()

    def test_reverse_cast(self):
        from test_budgeted_resolving_cast import BudgetedResolvingCastTests, SOURCE

        class Fixture(BudgetedResolvingCastTests):
            pass

        Fixture.setUpClass()
        self.addCleanup(Fixture.tearDownClass)
        fixture = Fixture()
        game = fixture.session(2756082)
        host = game.engine
        spell = fixture.add(host, SOURCE, zone="hand", ref="parent")
        first = fixture.add(host, "Cathartic Reunion", zone="hand", ref="hand-child")
        second = fixture.add(host, "Harmonize", zone="graveyard", ref="grave-child")
        costs = [fixture.add(host, "Plains", zone="hand", ref=f"price-{n}") for n in range(2)]
        fixture.cast_invoke(game, spell)
        options = {option["card"]: option for option in fixture.options(game)}
        fixture.select(game, options[second.ref])
        remaining, = fixture.options(game)
        self.assertEqual(first.ref, remaining["card"])
        fixture.select(game, remaining, discard_cards=[costs[0].ref], succeeds=False)
        game = fixture.replay(game, load=True)
        fixture.select(game, remaining, discard_cards=[cost.ref for cost in costs])
        self.assertEqual("exile", game.state.cards[spell.object_id].zone)
        self.assertEqual([second.object_id, first.object_id], [item.card_object_id for item in game.state.stack])
        fixture.replay(game, load=True)

    def test_counter_rider(self):
        from quorune.rules.stack_counter_followup import library_counter_position_followup
        from quorune.semantic_choices.stack_counter_followup import StackCounterFollowupHandler

        effect, _ = library_counter_position_followup()
        items = {"S": Row(ref="S", controller="A"), "T": Row(ref="T", controller="B")}
        continuation = Row(stack_ref="S", semantic_frame=Row(controller="A"),
                           effect={**effect, "stack": "T", "needs_position": True})
        query = Row(stack_object=items.get, active_seats=("A", "B", "C"))
        answer = {"position": "top"}
        handler = StackCounterFollowupHandler()
        instruction, = handler.complete(continuation, answer, query).prepend_effects
        self.assertEqual(("T", "library_top"), (instruction["stack"], instruction["counter_destination"]))
        items["S"].controller = "B"
        with self.assertRaises(SemanticChoiceError):
            handler.complete(continuation, answer, query)

    def test_destroy_scope(self):
        from quorune.effect_runtime.zones_and_attachments import (
            _apply_bounce_or_destroy_or_discard_or_exile_or_move_or_sacrifice as apply,
        )
        from quorune.errors import GameRuleError

        host = Mock()
        card = Row(ref="R", object_id="id")
        host._resolve_object.side_effect = (card, GameRuleError("Not a permanent"))
        with patch("quorune.effect_runtime.zones_and_attachments.destroy_permanent_refs",
                   return_value=Row(destroyed_object_ids=("id",))) as destroy:
            def resolve():
                return apply(host, {"op": "destroy", "card": "R"}, operation="destroy", actor="A", reason="test")
            self.assertIs(card, resolve())
            with self.assertRaises(GameRuleError):
                resolve()
            self.assertEqual([{"battlefield"}] * 2,
                             [call.kwargs["zones"] for call in host._resolve_object.call_args_list])
            destroy.assert_called_once()
