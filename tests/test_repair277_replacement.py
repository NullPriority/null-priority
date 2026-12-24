import unittest

from quorune.replacement_effects import (
    AffectedObject, EntryReplacementScope, ReplaceableEvent, ReplacementClass,
    ReplacementEffect, resolve_replacements,
)
from quorune.rules.linked_graveyard_play import EXILE_LINK_FIELD


class ReplacementProposalTests(unittest.TestCase):
    def setUp(self):
        self.root = ReplaceableEvent(
            "root", "damage", "A", {"amount": 2},
            entry_scope=EntryReplacementScope(("a", "b", "c"), ("a", "b"), ("paid",)),
        )

    def propose(self, child):
        effect = ReplacementEffect(
            effect_id="make", source_id="source", event_kind="damage",
            replacement_class=ReplacementClass.OTHER, conditions={},
            operations=({"op": "nested_event", "event": child},), optional=False, label="Make",
        )
        return resolve_replacements(self.root, (effect,), selections=("make",))

    def test_repair277_replacement_ReplacementProposalTests_scope(self):
        before = self.root.to_dict()
        def move(card):
            return {"kind": "zone.change", "affected_object": AffectedObject(card, "B").to_dict(),
                    "payload": {"destination": "exile"}}
        for card in ("a", "b", "c", "paid"):
            with self.subTest(card=card), self.assertRaisesRegex(ValueError, "entering"):
                self.propose({"kind": "counter.add", "children": [move(card)]})
        with self.assertRaisesRegex(ValueError, "affected object"):
            self.propose({"kind": "zone.change"})
        result = self.propose(move("other"))
        self.assertEqual("B", result.children[0].chooser)
        self.assertEqual(self.root.entry_scope, result.children[0].entry_scope)
        self.assertEqual(before, self.root.to_dict())

    def test_history(self):
        for extra in ({"applied_effects": ["shield"]}, {"payload": {"replacement_choosers": {"shield": "B"}}}):
            with self.assertRaisesRegex(ValueError, "history"):
                self.propose({"kind": "counter.add", **extra})
        result = self.propose({"kind": "counter.add", "applied_effects": []})
        self.assertEqual(result.to_dict(), ReplaceableEvent.from_dict(result.to_dict()).to_dict())

    def test_link(self):
        move = {"kind": "zone.change", "affected_object": AffectedObject("other", "B").to_dict(),
                "payload": {"destination": "exile"}}
        self.assertNotIn(EXILE_LINK_FIELD, self.propose(move).children[0].payload)
        move["payload"][EXILE_LINK_FIELD] = {"effect_id": "make"}
        with self.assertRaisesRegex(ValueError, "exile link"):
            self.propose(move)

    def test_origin(self):
        for kind in ("token.create", "counter.place"):
            child = {"kind": kind, "payload": {"effect_generated": False}}
            result = self.propose(child)
            self.assertIs(True, result.children[0].payload["effect_generated"])
            self.assertNotIn("effect_generated", result.payload)
            self.assertEqual(result.to_dict(), self.propose(child).to_dict())
