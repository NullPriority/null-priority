from dataclasses import replace
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from quorune.abilities import parse_activated_abilities
from quorune.characteristic_evaluation import (
    _base_characteristic_state, evaluate_card_characteristics, type_parts,
)
from quorune.characteristic_evaluation_host import CharacteristicEvaluationHostMixin
from quorune.characteristic_read_frames import characteristic_read_frame, read_object_query_characteristics
from quorune.compiler.characteristic_definition_nodes import has_compiled_changeling
from quorune.continuous_effects import ContinuousObjectIdentity as Identity
from quorune.model import CardInstance, OwnerControlledCommandCard, StackItem
from quorune.object_query import ObjectQueryError, object_query_result
from quorune.rules.announced_ability_copies import active_copy_scope, copy_prohibited
from quorune.semantic_runtime.stack_execution import CopyStackItemIntent, execute_stack_copy
from quorune.variant_setup import Card, CommandZone, Kind, Profile, VariantSetup
from quorune.zone_object_state import outside_entry_allowed
from tests.test_changeling_characteristics import changeling_base, changeling_card, focused_card_database
from tests.test_object_domains import card, facts
from tests.test_repair277_rules import edit


class Objects(TestCase):
    def test_abilities(self):
        obj = changeling_card(zone="outside")
        base = changeling_base()
        base["activated_abilities"] = [ability.to_dict() for ability in parse_activated_abilities(
            card_name=obj.printed_name, oracle_text="{T}: Add {G}.",
        )]

        class Host(CharacteristicEvaluationHostMixin):
            def _read_effective_card_data(self, value, **options):
                return evaluate_card_characteristics(value, base), None

        host = Host()
        with characteristic_read_frame(host):
            read_object_query_characteristics(host, obj)
            effective = read_object_query_characteristics(host, obj)
        row = object_query_result(obj, effective, type_parts=type_parts(effective["type_line"]),
                                  known_to_actor=True, attached_to_ref=None)
        programs = row.characteristics["abilities"]
        self.assertEqual(len(programs["ability_fragments"]), 1)
        self.assertEqual(len(programs["activated_abilities"]), 1)
        effective["activated_abilities"].clear()
        self.assertEqual(len(programs["activated_abilities"]), 1)
        self.assertEqual(row.characteristics, replace(row, tapped=True, owner="B").characteristics)
        hidden = object_query_result(obj, effective, type_parts=((), (), ()),
                                     known_to_actor=False, attached_to_ref=None)
        self.assertIsNone(hidden.abilities)
        with self.assertRaises(ObjectQueryError):
            _ = hidden.characteristics

    def test_pregame(self):
        with TemporaryDirectory() as folder:
            db = focused_card_database(folder)
            try:
                printed = db.lookup("Universal Automaton")
                self.assertTrue(has_compiled_changeling(printed))
                self.assertFalse(has_compiled_changeling(replace(printed, keywords=())))
            finally:
                db.close()
        obj = changeling_card(zone="outside")
        base = changeling_base()
        self.assertIn("elf", type_parts(evaluate_card_characteristics(obj, base)["type_line"])[1])
        base["ability_fragments"] = []
        self.assertNotIn("elf", type_parts(evaluate_card_characteristics(obj, base)["type_line"])[1])

    def test_repair279_objects_Objects_copy(self):
        obj = card("x", "stack")
        item = StackItem("id", "S", "spell", "A", "Spell", card_object_id="x")
        host = SimpleNamespace(state=SimpleNamespace(stack=[item], cards={"x": obj}))
        obj.annotations["cant_be_copied"] = True
        self.assertTrue(copy_prohibited(host, item))
        intent = CopyStackItemIntent("B", "B", "S", (), {}, "copy")
        self.assertIsNone(execute_stack_copy(host, intent))
        self.assertEqual(host.state.stack, [item])
        self.assertFalse(copy_prohibited(host, replace(item, stack_id="previous")))
        obj.zone = "graveyard"
        self.assertFalse(copy_prohibited(host, item))
        item.context.update(cant_be_copied=True, currently_resolving=True)
        self.assertTrue(copy_prohibited(host, item))
        self.assertIsNone(active_copy_scope(host, item, protected=True))

    def test_text(self):
        a, b = card("a", "battlefield"), card("b", "battlefield")
        x, y = Identity("a", a.logical_object_id), Identity("b", b.logical_object_id)
        plain = dict(name="Test", type_line="Creature", oracle_text="Plain")
        exchange = edit("transfer_text", dict(mode="exchange_boxes", recipient=x.to_dict(), donor=y.to_dict()))
        for recipient, donor, expected in ((plain, changeling_base(), True), (changeling_base(), plain, False)):
            subjects = {x: _base_characteristic_state(a, recipient), y: _base_characteristic_state(b, donor)}
            for visible in (True, False):
                current = evaluate_card_characteristics(
                    a, recipient, runtime_effects=[exchange],
                    text_subject_reader=lambda *_: subjects if visible else {},
                )
                self.assertEqual("elf" in type_parts(current["type_line"])[1], expected if visible else not expected)

    def test_repair279_objects_Objects_command(self):
        for name in ("Scheme", "Vanguard"):
            obj = OwnerControlledCommandCard("x", "X", "oracle", name, "A", "A", "command")
            restored = CardInstance.from_dict(obj.to_dict())
            self.assertEqual(facts(restored).controller, "A")
            self.assertEqual(restored.to_dict(), obj.to_dict())
            self.assertIsNone(facts(card("x", "command")).controller)

    def test_repair279_objects_Objects_variant(self):
        zone = CommandZone("A", (), (Card("x", "Example", Kind.SCHEME, True),), ())
        setup = VariantSetup(Profile.ARCHENEMY, "A", (), (), (), (), (zone,), ())
        obj = card("x", "command")
        def read():
            return object_query_result(obj, {}, type_parts=((), (), ()), known_to_actor=True,
                                       attached_to_ref=None, variant_setup=setup)
        self.assertEqual(read().controller, "A")
        obj.owner = "B"
        with self.assertRaises(ObjectQueryError):
            read()

    def test_repair279_objects_Objects_outside(self):
        for line, layout, expected in (
            ("Creature", "normal", True), ("Dungeon", "dungeon", True),
            ("Scheme", "normal", False), ("Vanguard", "vanguard", False),
            ("Artifact", "attraction", False), ("Plane", "planar", False),
        ):
            record = SimpleNamespace(type_line=line, layout=layout, faces=())
            self.assertEqual(outside_entry_allowed(record), expected, line)
