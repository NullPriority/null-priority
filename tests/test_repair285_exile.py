from dataclasses import replace
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from quorune.compiler import linked_exile_activation_nodes as compiler
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.errors import GameRuleError
from quorune.linked_ability_exile_state import current_linked_ability_exile, record_linked_ability_exile
from quorune.linked_exile_activation_model import LINKED_ACTIVATION_BINDING, self_descriptor_binding
from quorune.linked_exile_return import resolve_linked_exile_return
from quorune.linked_exile_return_model import (
    ExiledObjectIdentity, LINKED_ABILITY_BINDING_PREFIX, LinkedExileReturnSpec,
)
from quorune.rules import linked_exile_owner_tokens as tokens
from tests import test_closure273_join_exile as fixtures


class ExileOrigins(TestCase):
    def setUp(self):
        self.source = ContinuousObjectIdentity("s", "s:1")
        self.pair = LINKED_ABILITY_BINDING_PREFIX + "1" * 24
        self.cards = {key: NS(object_id=key, ref=key.upper(), logical_object_id=key + ":2",
                              is_spell_copy=False, is_token=False, zone="exile", owner=owner,
                              face_down=False, annotations={}, mana_value=mv)
                      for key, owner, mv in (("a", "B", 2), ("b", "C", 4))}
        self.item = NS(ref="S", controller="A", kind="triggered_ability", source_object_id="s",
                       semantic_key="k", context={"source_logical_object_id": "s:1", "currently_resolving": True})
        self.host = NS(state=NS(cards=self.cards, stack=[self.item]), card_record=lambda card: card,
                       apnap_order=lambda: ("C", "A", "B"), semantic_program_is_current_trusted=lambda p: True)

    def retain(self, key, pair):
        card = self.cards[key]
        arrival = ExiledObjectIdentity(card.object_id, card.ref, card.logical_object_id)
        record_linked_ability_exile(self.host, source=self.source, ability_pair=pair, objects=(arrival,))
        return arrival

    def test_cross_commit(self):
        first = self.retain("a", self.pair)
        self.cards["b"].ref = "A"
        with self.assertRaises(GameRuleError):
            self.retain("b", self.pair)
        self.assertEqual({}, self.cards["b"].annotations)
        self.cards["b"].ref = "B"
        self.retain("a", "another")
        for pair in (self.pair, "another"):
            self.assertEqual((first,), current_linked_ability_exile(self.host, source=self.source, ability_pair=pair))

    def test_token_size(self):
        effect = tokens.source_linked_token_effect(self.pair)
        self.host.semantics = {"k": NS(event="permanent.leave.self", active_zone="battlefield",
            provenance={"template_id": tokens.TEMPLATE}, effects=(effect,), capability_dependencies=tokens.REQUIREMENTS,
            target_schema=None, cost_schema=None, handlers=(), event_condition=None, trigger_limit=None)}

        def read():
            result = tokens.bind_linked_exile_owner_tokens(self.host, self.item, effect)
            return result[tokens.OWNERS_FIELD], result["token"]["characteristics"]["power"]

        self.retain("b", "sibling")
        self.retain("a", self.pair)
        self.assertEqual((["B"], "2"), read())
        self.retain("b", self.pair)
        self.assertEqual((["C", "B"], "6"), read())
        self.cards["b"].face_down = True
        self.assertEqual((["C", "B"], "2"), read())
        self.cards["a"].zone = "hand"
        self.assertEqual((["C"], "0"), read())

    def test_repair285_exile_ExileOrigins_journal(self):
        spec = LinkedExileReturnSpec(timing="next_end_step").to_dict()
        common = dict(op="linked_exile_return", binding_id="blink:one", spec=spec,
                      _runtime_source={"stack_ref": "S"})

        def resolve(**changes):
            return resolve_linked_exile_return(self.host, {**common, **changes},
                                              actor="A", operation=common["op"], reason="test")

        with self.assertRaises(GameRuleError):
            resolve(phase="exile", cards=["A", "A"])
        self.assertNotIn("linked_exile_returns", self.item.context)
        arrival = self.retain("a", self.pair).to_dict()
        slot = dict(spec=spec, objects=[arrival], completed=False)
        journal = self.item.context["linked_exile_returns"] = {"blink:one": slot, "blink:other": dict(slot)}
        with patch("quorune.linked_exile_return.schedule_delayed_trigger") as schedule:
            with self.assertRaises(GameRuleError):
                resolve(phase="return")
            journal.pop("blink:other")
            slot["objects"].append(arrival)
            with self.assertRaises(GameRuleError):
                resolve(phase="return")
            slot["objects"].pop()
            self.assertFalse(slot["completed"])
            schedule.assert_not_called()
            self.assertEqual([], resolve(phase="return"))
            captured = schedule.call_args.kwargs["stack_template"]["context"]["dynamic_effects"][0]["objects"]
            arrival["ref"] = "changed"
            self.assertEqual("A", captured[0]["ref"])
            self.assertTrue(slot["completed"])

    def test_printed_origin(self):
        case = fixtures.PrintedLinks()
        case.registry = fixtures.load_default_capability_registry()
        inner = f'This creature has "{case.local}"'
        writer, reader = case.compile(case.trigger, inner, layout="transform")
        self.assertEqual(writer.effects[0][LINKED_ACTIVATION_BINDING], self_descriptor_binding(reader.handlers[0]))
        original = compiler.compile_linked_exile_activation_faces

        def corrupt(faces, **kwargs):
            front, back = faces
            row = back.residuals[0]
            wrong = replace(row, span=replace(row.span, line=row.span.line + 1))
            return original((front, replace(back, residuals=(wrong, *back.residuals[1:]))), **kwargs)

        with patch.object(compiler, "compile_linked_exile_activation_faces", corrupt):
            writer, reader = case.compile(case.trigger, inner, layout="transform")
            self.assertNotIn(LINKED_ACTIVATION_BINDING, writer.effects[0])
            self.assertFalse(reader.exact)
