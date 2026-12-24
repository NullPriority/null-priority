from __future__ import annotations
import unittest
import common
import test_linked_exile_return as fixtures
from quorune.linked_exile_return import return_linked_exiled_objects
from quorune.linked_exile_return_model import LinkedExileReturnSpec
from quorune.errors import GameRuleError


class LinkedExileReturnRuntimeContractTests(unittest.TestCase):
    host = fixtures.LinkedExileReturnRuntimeContractTests.__dict__["host"]
    source = fixtures.LinkedExileReturnRuntimeContractTests.__dict__["source"]

    def test_transformed_entry_rejects_other_active_actor(self):
        host, card, item = self.host()
        card.zone = "exile"
        card.logical_object_id = "object@2"
        spec = LinkedExileReturnSpec(timing="immediate", controller="actor", transformed=True, schema_version=4)
        effect = {"op": "return_linked_exiled_objects", "spec": spec.to_dict(), "_runtime_source": self.source(),
                  "objects": [{"object_id": card.object_id, "ref": card.ref, "logical_object_id": card.logical_object_id}]}
        with self.assertRaisesRegex(GameRuleError, "resolving controller"):
            return_linked_exiled_objects(host, effect, actor="C", operation=effect["op"], reason="fixture")
        self.assertEqual(("exile", "object@2", "A"), (card.zone, card.logical_object_id, item.controller))
