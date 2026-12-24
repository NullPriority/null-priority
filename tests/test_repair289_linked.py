from dataclasses import replace
from unittest import TestCase
from unittest.mock import patch

from quorune.compiler import linked_exile_activation_nodes as compiler
from quorune.errors import GameRuleError
from quorune.linked_exile_activation_model import LINKED_ACTIVATION_BINDING, self_descriptor_binding
from quorune.linked_exile_return import resolve_linked_exile_return
from quorune.rules.chosen_color_target_shapes import TARGET_SCHEMA
from tests import test_closure273_join_exile as printed
from tests import test_repair285_entry as entry
from tests import test_repair285_exile as exile


class PrintedSlots(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = printed.PrintedLinks()
        cls.case.registry = printed.load_default_capability_registry()

    def test_repeated_blink(self):
        line = ("{1}{W}: Exile this creature. Return it to the battlefield under its owner's "
                "control at the beginning of the next end step.")
        first, second = self.case.compile(line, line)
        self.assertEqual((first, second), self.case.compile(line, line))
        a, b = (node.effects[-1] for node in (first, second))
        self.assertNotEqual(a["binding_id"], b["binding_id"])
        for node in (first, second):
            self.assertEqual(node.effects[0]["binding_id"], node.effects[-1]["binding_id"])
        f = exile.ExileOrigins()
        f.setUp()
        slot = dict(spec=a["spec"], objects=[f.retain("a", f.pair).to_dict()], completed=False)
        journal = f.item.context["linked_exile_returns"] = {a["binding_id"]: slot}

        def resolve(effect):
            return resolve_linked_exile_return(
                f.host, dict(effect, _runtime_source={"stack_ref": "S"}),
                actor="A", operation=effect["op"], reason="return",
            )

        with patch("quorune.linked_exile_return.schedule_delayed_trigger") as schedule:
            with self.assertRaises(GameRuleError):
                resolve(b)
            self.assertFalse(slot["completed"])
            journal[b["binding_id"]] = dict(spec=b["spec"], objects=[], completed=False)
            self.assertEqual([], resolve(b))
            schedule.assert_not_called()
            self.assertEqual([], resolve(a))
            schedule.assert_called_once()
            self.assertEqual(("a",), schedule.call_args.kwargs["referred_object_ids"])

    def test_nested_transform_origin(self):
        case = self.case
        grant = f'This creature has "{case.local}"'
        writer, reader = case.compile(case.trigger, grant, layout="transform")
        self.assertEqual(writer.effects[0][LINKED_ACTIVATION_BINDING], self_descriptor_binding(reader.handlers[0]))
        original = compiler.compile_linked_exile_activation_faces

        def disable(faces, **kwargs):
            front, back = faces
            producer, = front.nodes
            return original((replace(front, nodes=(replace(producer, lowerable=False),)), back), **kwargs)

        with patch.object(compiler, "compile_linked_exile_activation_faces", disable):
            writer, reader = case.compile(case.trigger, grant, layout="transform")
            self.assertNotIn(LINKED_ACTIVATION_BINDING, writer.effects[0])
            self.assertFalse(reader.exact)

    def test_target_choice_pair(self):
        fixture = entry.EntryLinks()
        writer = fixture.node("w", "As this creature enters, choose a color.", kind="color")
        reader = replace(fixture.node("r", "Destroy target permanent of the chosen color."),
                         target_schema=TARGET_SCHEMA)
        self.assertTrue(fixture.scope(writer, reader).exact)
        for nodes in ((replace(writer, lowerable=False), reader), (writer, replace(reader, lowerable=False)),
                      (writer, replace(writer, node_id="other"), reader)):
            failed = fixture.scope(*nodes)
            self.assertFalse(any(node.lowerable for node in failed.nodes))
            self.assertIsNone(failed.nodes[-1].target_schema)
            self.assertEqual(failed, fixture.scope(*nodes))
