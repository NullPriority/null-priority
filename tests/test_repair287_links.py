from dataclasses import replace
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from quorune.compiler import linked_exile_activation_nodes as compiler
from quorune.errors import GameRuleError
from quorune.linked_ability_exile_state import commit_linked_graveyard_entry
from quorune.linked_exile_activation_model import LINKED_ACTIVATION_BINDING
from quorune.linked_exile_return import resolve_linked_exile_return
from quorune.linked_exile_return_model import ExiledObjectIdentity
from quorune.rules import linked_graveyard_entry as entry
from quorune.rules import linked_return_subtype_counter as counter
from quorune.rules.linked_graveyard_aura import LINK_ANNOTATION
from quorune.token_creation_identity import _preview_token_object, TokenCreationError
from tests import test_closure273_join_exile as fixtures
from tests import test_repair285_exile as origins


class Links(TestCase):
    def setUp(self):
        self.fixture = origins.ExileOrigins()
        self.fixture.setUp()

    def test_entry_publication(self):
        f = self.fixture
        source = NS(zone="battlefield", object_id="s", logical_object_id="s:1", annotations={})
        receipt = NS(selection=NS(version=1), actual_exiled=(ExiledObjectIdentity("a", "A", "a:2"),))
        prepared = NS(event={}, graveyard_copy_exiles=())
        with patch.object(entry, "linked_graveyard_entry_receipts", return_value=(receipt,)), \
                patch.object(entry, "linked_graveyard_entry_scope", return_value={"expiry": None}):
            f.cards["b"].ref = "A"
            with self.assertRaises(GameRuleError):
                commit_linked_graveyard_entry(f.host, prepared, source)
            self.assertEqual({}, source.annotations)
            self.assertEqual({}, f.cards["a"].annotations)
            f.cards["b"].ref = "B"
            commit_linked_graveyard_entry(f.host, prepared, source)
            self.assertIn(entry.LINKED_GRAVEYARD_ENTRY_SOURCE_FIELD, source.annotations)
            self.assertTrue(f.cards["a"].annotations)

    def test_counter_continuation(self):
        f = self.fixture
        effect = dict(counter.linked_subtype_counter_effects()[-1], _runtime_source={"stack_ref": "S"})
        f.item.kind = "spell"
        f.item.targets = ["A"]
        f.host.semantics = {"k": NS(capability_dependencies=(counter.LINKED_RETURN_SUBTYPE_COUNTER_CAPABILITY,))}
        slot = dict(spec=effect["spec"], objects=[f.retain("a", f.pair).to_dict()],
                    completed=True, returned=None, counter_completed=False)
        journal = f.item.context["linked_exile_returns"] = {effect["binding_id"]: slot, "other": dict(slot)}

        def resolve():
            return resolve_linked_exile_return(f.host, effect, actor="A", operation=effect["op"], reason="test")

        with self.assertRaises(GameRuleError):
            resolve()
        self.assertFalse(slot["counter_completed"])
        journal.pop("other")
        self.assertEqual([], resolve())
        self.assertTrue(slot["counter_completed"])

    def test_aura_snapshot(self):
        snapshot = dict(oracle_id="custom-token:test", printed_name="Test", annotations={}, characteristics={})
        spec = dict(copy_of="A", copy_snapshot=snapshot)
        host = self.fixture.host
        host.seats = ["A", "B"]
        self.assertEqual("Test", _preview_token_object(host, "A", spec).printed_name)
        snapshot["annotations"][LINK_ANNOTATION] = {"object_id": "a", "logical_object_id": "a:2"}
        with self.assertRaises(TokenCreationError):
            _preview_token_object(host, "A", spec)

    def test_same_line_foreign_span(self):
        case = fixtures.PrintedLinks()
        case.registry = fixtures.load_default_capability_registry()
        inner = f'This creature has "{case.local}"'
        original = compiler.compile_linked_exile_activation_faces

        def corrupt(faces, **kwargs):
            front, back = faces
            row = back.residuals[0]
            foreign = replace(row, span=replace(row.span, end=row.span.end + 500))
            return original((front, replace(back, residuals=(foreign, *back.residuals[1:]))), **kwargs)

        writer, reader = case.compile(case.trigger, inner, layout="transform")
        self.assertIn(LINKED_ACTIVATION_BINDING, writer.effects[0])
        with patch.object(compiler, "compile_linked_exile_activation_faces", corrupt):
            writer, reader = case.compile(case.trigger, inner, layout="transform")
            self.assertNotIn(LINKED_ACTIVATION_BINDING, writer.effects[0])
            self.assertFalse(reader.exact)
