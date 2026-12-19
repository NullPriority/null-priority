import unittest
from dataclasses import dataclass, field
from types import SimpleNamespace as NS

from quorune.composition_characteristics import (
    StaticComponentSpec, copied_static_fragments, copied_static_component_instances,
)
from quorune.copy_value_types import CopySnapshot
from quorune.entry_copy import COPIABLE_ORACLE_FIELD, copied_entry_preview
from quorune.errors import GameRuleError
from quorune.effect_runtime.persistent_public_copy import _capture_targets, original_copy_permanent
from quorune.linked_ability_exile_model import LINKED_ABILITY_EXILE_ANNOTATION as LINKS


@dataclass
class Entrant:
    object_id: str = "card"
    logical_object_id: str = "card@1"
    active_face: str = "front"
    annotations: dict = field(default_factory=dict)
    name: str = "Old"


class CopyJoinTests(unittest.TestCase):
    def setUp(self):
        self.values = {COPIABLE_ORACLE_FIELD: "model"}
        self.card = Entrant()
        self.plan = NS(object_id="card", logical_object_id="card@1",
                       event=NS(payload={"entry_copy": self.values}))

    def test_links(self):
        self.card.annotations[LINKS] = ["old"]
        preview = copied_entry_preview(self.card, self.plan)
        self.assertNotIn(LINKS, preview.annotations)
        self.assertEqual(["old"], self.card.annotations[LINKS])
        for key in (LINKS, "linked_exile"):
            with self.assertRaises(ValueError):
                CopySnapshot({**self.values, key: []})

    def test_subject(self):
        self.card.name = "New"
        self.assertEqual("New", copied_entry_preview(self.card, self.plan).name)
        self.card.logical_object_id = "card@2"
        with self.assertRaises(ValueError):
            copied_entry_preview(self.card, self.plan)

    def test_alias(self):
        card = self.card
        card.zone_change_counter = 1
        card.phased_out = False
        host = NS(_resolve_object=lambda *args, **kwargs: card)
        snap = dict(object_id="card", zone_change_counter=1)
        item = NS(controller="A", context={"target_snapshots": {"a": snap, "b": snap}})
        self.assertIs(card, original_copy_permanent(host, item, "a"))
        with self.assertRaises(GameRuleError):
            _capture_targets(host, item, "a", "b")
        snap["logical_object_id"] = "card@0"
        with self.assertRaises(GameRuleError):
            original_copy_permanent(host, item, "a")

    def test_indicator(self):
        self.values["color_indicator"] = ["G"]
        first = CopySnapshot(self.values).materialize()
        self.assertEqual(["G"], CopySnapshot(first).materialize()["colors"])
        self.assertEqual([], CopySnapshot({**first, "colors": []}).materialize()["colors"])
        with self.assertRaises(ValueError):
            CopySnapshot({**self.values, "color_indicator": ["X"]})

    def test_instance(self):
        first = copied_static_fragments([StaticComponentSpec("model")], 3, participating=True)
        second = copied_static_fragments(first, 8)
        for fragments, stamp in ((first, 3), (second, 8)):
            self.assertEqual((("model", stamp),),
                             copied_static_component_instances(fragments, ["model"]))
        with self.assertRaises(ValueError):
            copied_static_fragments(first, True)
