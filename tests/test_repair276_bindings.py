import unittest
from types import SimpleNamespace as NS

from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.errors import GameRuleError
from quorune.linked_ability_exile_state import (
    _pending_exile_links, _write_exile_links, current_linked_ability_exile,
)
from quorune.linked_exile_activation_model import LINKED_ACTIVATION_BINDING, descriptor_binding
from quorune.linked_exile_return_model import ExiledObjectIdentity
from quorune.model import CardInstance
from quorune.rules.resolved_land_name import DESIGNATION_FIELD, MECHANIC, land_name_designation_fact
from quorune.semantic_runtime.activation_restrictions import _restriction_name
from quorune.zone_object_state import (
    DECLARED_CAST_COSTS_FIELD, KICKER_ANNOTATION, reset_card_after_zone_change, stack_entry_cast_facts,
)
from tests import test_closure273_join_exile as printed


class Bindings(unittest.TestCase):
    def test_reservation(self):
        cards = {key: CardInstance(key, key, "oracle", "Fixture", "A", "A", "exile")
                 for key in ("a", "b")}
        host = NS(state=NS(cards=cards))
        source = ContinuousObjectIdentity("s", "s:1")

        def reserve(pair):
            return _pending_exile_links(host, source, pair, tuple(
                ExiledObjectIdentity(k, k, card.logical_object_id) for k, card in cards.items()))

        pending = reserve("self")
        cards["b"].zone_change_counter += 2
        with self.assertRaises(GameRuleError):
            _write_exile_links(pending)
        self.assertFalse(cards["a"].annotations)
        pending = reserve("self")
        sibling = _write_exile_links(reserve("other")[1:])
        with self.assertRaises(GameRuleError):
            _write_exile_links(pending)
        self.assertFalse(cards["a"].annotations)
        expected = _write_exile_links(reserve("self"))
        for key, result in (("other", sibling), ("self", expected)):
            self.assertEqual(result, current_linked_ability_exile(host, source=source, ability_pair=key))

    def test_repair276_bindings_Bindings_printed(self):
        case = printed.PrintedLinks()
        case.setUpClass()
        nested = f'This creature has "{case.food}"'
        front, back = case.compile(case.trigger, nested, layout="transform")
        self.assertEqual(front.effects[0][LINKED_ACTIVATION_BINDING], descriptor_binding(back.handlers[0]))
        for text, layout in ((nested, "modal_dfc"), (f'Another creature has "{case.food}"', "transform")):
            front, back = case.compile(case.trigger, text, layout=layout)
            self.assertNotIn(LINKED_ACTIVATION_BINDING, front.effects[0])
            self.assertFalse(back.exact)

    def test_designation(self):
        source = NS(logical_object_id="obj", annotations={})
        program = NS(coverage=(MECHANIC,), oracle_id="id", provenance={})
        for provenance, expected in (({}, ""), ({"face_id": "front"}, "Forest")):
            program.provenance = provenance
            source.annotations[DESIGNATION_FIELD] = land_name_designation_fact(source, program, "Forest")
            self.assertEqual(expected, _restriction_name(source, program, "Forest"))
        program.provenance = {"face_id": "back"}
        self.assertEqual("", _restriction_name(source, program, "Forest"))

    def test_cast(self):
        card = CardInstance("id", "ref", "oracle", "Fixture", "A", "A", "stack")
        card.tapped = True
        choice = dict(kind="bargain", instance_id="first", chosen=True)
        facts = dict(schema_version=1, choices=[choice, choice])
        card.annotations.update({KICKER_ANNOTATION: True, DECLARED_CAST_COSTS_FIELD: facts})
        with self.assertRaises(ValueError):
            reset_card_after_zone_change(card, destination="battlefield", stack_to_battlefield=True)
        self.assertTrue(card.tapped)
        facts["choices"].pop()
        self.assertEqual("kicked", stack_entry_cast_facts(card)["cast_option"])
        with self.assertRaises(ValueError):
            reset_card_after_zone_change(card, destination="exile", stack_to_battlefield=True)
        reset_card_after_zone_change(card, destination="battlefield", stack_to_battlefield=True)
        card.zone = "battlefield"
        self.assertEqual(facts, card.annotations[DECLARED_CAST_COSTS_FIELD])
        card.annotations[KICKER_ANNOTATION] = True
        self.assertIsNone(stack_entry_cast_facts(card)["cast_option"])
