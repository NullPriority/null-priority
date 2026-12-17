import unittest
from types import SimpleNamespace

from quorune.compiler.conditional_exile_templates import SelectedConditionalExileTemplate
from quorune.linked_exile_return_model import (
    SELECTED_EXILE_QUANTITY_KIND, SelectedConditionalExileScope, conditional_exile_soldier_token,
)
from quorune.semantic_runtime.values import _bind_conditional_exile_token, SemanticNodeError


class LinkedResults(unittest.TestCase):
    def test_soldier_quantity_requires_consistent_own_history(self):
        scope = SelectedConditionalExileScope.OTHER_NONLAND_PERMANENTS_WITH_SOLDIERS
        _, (effect,), _, _ = SelectedConditionalExileTemplate(scope).compiled()
        identity = dict(object_id="a", ref="A", logical_object_id="a2")
        entry = dict(spec=effect["selected_conditional_exile"], completed=True,
                     objects=[identity], committed_exile_count=2)
        item = SimpleNamespace(controller="P2", context={"linked_exile_returns": {scope.binding_id: entry}})
        token = dict(conditional_exile_soldier_token(), quantity=dict(
            kind=SELECTED_EXILE_QUANTITY_KIND, schema_version=1, binding_id=scope.binding_id))
        self.assertEqual(_bind_conditional_exile_token(token, item)["quantity"], 2)
        for change in (dict(committed_exile_count=0), dict(completed=False),
                       dict(objects=[identity, dict(identity, object_id="b")]),
                       dict(objects=[identity, identity]), dict(objects=None)):
            with self.subTest(change=change), self.assertRaises(SemanticNodeError):
                item.context["linked_exile_returns"][scope.binding_id] = {**entry, **change}
                _bind_conditional_exile_token(token, item)
        entry.update(objects=[], committed_exile_count=0)
        item.context["linked_exile_returns"] = {scope.binding_id: entry}
        self.assertEqual(_bind_conditional_exile_token(token, item)["quantity"], 0)
        token["quantity"]["binding_id"] = SelectedConditionalExileScope.NON_ANGEL_CREATURES.binding_id
        with self.assertRaises(SemanticNodeError):
            _bind_conditional_exile_token(token, item)
