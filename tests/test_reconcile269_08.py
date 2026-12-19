import json
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from quorune.errors import GameRuleError
from quorune.selection.exile_cast import OneShotExileCastChoiceOwnerMixin


class ExileResumeTests(unittest.TestCase):
    def setUp(self):
        self.host = OneShotExileCastChoiceOwnerMixin()
        self.row = dict(object_id="1", logical_object_id="2", ref="3", owner="4")
        self.card = SimpleNamespace(zone="exile", **self.row)
        self.host.state = SimpleNamespace(cards={"1": self.card})

    def test_reject_before_lookup(self):
        cards = self.host.state.cards = Mock()
        for key, text in self.row.items():
            for bad in (int(text), False, None, [], "", " "):
                with self.subTest(key=key, value=bad), self.assertRaisesRegex(
                    GameRuleError, "^Exiled object identity is malformed$"
                ):
                    self.host._current_exiled_identity({**self.row, key: bad})
        cards.get.assert_not_called()

    def test_cascade_resume_rechecks_cleanup(self):
        item = SimpleNamespace(ref="trigger", stack_id="stack", semantic_key="builtin:cascade", controller="A")
        self.host.state.stack = [item]
        selection = SimpleNamespace(stack_ref="trigger", source_ref="3")
        extra = dict(self.row, object_id="5", ref="6", logical_object_id="7")
        other = self.host.state.cards["5"] = SimpleNamespace(zone="exile", **extra)
        payload = dict(resolution_stack_id="stack", candidate=self.row, cleanup=[self.row, extra])
        snapshot = json.dumps(payload)

        def resume():
            return self.host._one_shot_exile_selection(
                selection, payload, "A", "cascade", linked_copy=False, legendary_prefix=False
            )

        expected = (item, self.card, (self.card, other))
        self.assertEqual(expected, resume())
        for card, field in ((self.card, "object_id"), (other, "object_id"), (other, "logical_object_id")):
            before = vars(card).copy()
            setattr(card, field, "private-stale-id")
            with self.assertRaisesRegex(GameRuleError, "^Exiled object identity changed$"):
                resume()
            self.assertEqual(snapshot, json.dumps(payload))
            self.assertEqual([item], self.host.state.stack)
            setattr(card, field, before[field])
            self.assertEqual(expected, resume())
