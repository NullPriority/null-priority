import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune.model import StackItem
from quorune.semantic_runtime.stack_instruction_preparation import prepare_source_bound_resolution


class Resolution(unittest.TestCase):
    def test_craft_resume(self):
        from quorune.stack_resolution import prepare_resolving_stack_effects

        source = NS(object_id="c", logical_object_id="c@2", ref="C2", zone="exile", is_token=False)
        host = NS(semantics={}, state=NS(cards={"c": source}))
        item = StackItem("id", "S1", "activated_ability", "A", "craft", source_object_id="c",
                         context={"craft_exile_identity": "c@2", "craft_materials": []})
        effect = {"op": "return_transformed", "card": "$source"}
        prepare_resolving_stack_effects(host, item, [effect])
        source.name = "Changed"
        self.assertEqual((True, dict(effect, card="C2")), prepare_source_bound_resolution(host, item, effect, 0))
        source.logical_object_id = "c@4"
        self.assertEqual((True, None), prepare_source_bound_resolution(host, item, effect, 0))
        self.assertNotIn("resolving_craft", item.context)

    def test_repair288_resolve_Resolution_instant(self):
        from tests.test_stack_rules import StackRuleTests

        StackRuleTests.setUpClass()
        self.addCleanup(StackRuleTests.tearDownClass)
        fixture = StackRuleTests()
        engine = fixture.make_session(30402).engine
        name = next(c.printed_name for c in engine.state.cards.values()
                    if c.owner == "A" and c.is_card_object and c.zone in {"library", "hand"}
                    and engine.card_record(c.object_id).type_line == "Instant")
        item = fixture.put_spell_on_stack(engine, "A", name, ref="S-draw")
        card = engine.state.cards[item.card_object_id]
        card.controller = item.controller = "B"
        def hands():
            return tuple(sum(c.owner == seat and c.zone == "hand" for c in engine.state.cards.values())
                         for seat in ("A", "B"))
        a, b = hands()
        observed = []
        move = engine.move_card
        def watch(object_id, destination, **kwargs):
            if object_id == card.object_id:
                observed.append((hands(), card.zone, destination))
            return move(object_id, destination, **kwargs)
        with patch.object(engine, "move_card", side_effect=watch):
            engine._begin_resolve_item(item, [{"op": "draw", "player": "$controller",
                                               "count": 1, "private": True}], "graveyard")
        self.assertEqual([((a, b + 1), "stack", "graveyard")], observed)
        self.assertEqual(("A", "graveyard"), (card.owner, card.zone))

    def test_mutate(self):
        from quorune.errors import GameRuleError
        from quorune.mutate_model import MutateSpec
        from quorune.rules.mutate_resolution import mutating_spell_spec

        spec = MutateSpec("{2}{U/R}")
        option = spec.cast_cost_options()[0]
        item = StackItem("id", "S1", "spell", "B", "mutate", targets=["O1"], context={
            "mutate_payment": spec.to_dict(), "cost_option": option["id"],
            "target_schema_override": option["target_schema"], "cast_option_effects": option["effects"]})
        self.assertEqual(spec, mutating_spell_spec(item))
        item.context["target_schema_override"] = list(option["target_schema"].items())
        with self.assertRaises(GameRuleError):
            mutating_spell_spec(item)

    def test_repair288_resolve_Resolution_fire(self):
        from tests.test_stack_rules import StackRuleTests
        from quorune.compiler.keyword_event_effect_nodes import FixedKeywordEventEffectSpec
        from quorune.stack_resolution import complete_stack_resolution

        StackRuleTests.setUpClass()
        self.addCleanup(StackRuleTests.tearDownClass)
        engine = StackRuleTests().make_session(702189).engine
        spec = FixedKeywordEventEffectSpec("firebending", 2)
        program = NS(event=spec.event, effects=spec.effects, event_condition=spec.event_condition,
                     capability_dependencies=(spec.capability_id,))
        for enabled in (True, False):
            item = StackItem("id", "S1", "triggered_ability", "B", "fire")
            engine.state.stack.append(item)
            item.semantic_key = "fire"
            if not enabled:
                program.capability_dependencies = ()
            get = engine.semantics.get
            with patch.object(type(engine.semantics), "get", side_effect=lambda key: program if key == "fire" else get(key)), \
                 patch.object(type(engine.semantics), "programs_for_event", side_effect=lambda event: (program,) if event == "player.firebends" else ()), \
                 patch.object(engine, "_dispatch_semantic_event") as dispatch:
                complete_stack_resolution(engine, item=item, destination=None, prepared_replacement=None)
            self.assertFalse(engine.state.stack)
            self.assertEqual([call.args[:2] for call in dispatch.call_args_list if call.args[0] == "player.firebends"],
                             [("player.firebends", {"player": "B", "stack_id": "id"})] if enabled else [])
