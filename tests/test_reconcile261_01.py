"""CR 112.2 across candidate generation, ownership filtering and snapshots."""
import json
import unittest
from types import SimpleNamespace

from common import ROOT
from quorune.model import CardInstance, StackItem
from quorune.selection.target_query import target_snapshot
from quorune.selection.targeting import TargetSelectionOwnerMixin
from quorune.stack_target_change_model import STACK_SPELL_CONTROL_CONTEXT, StackSpellControlHistory
from quorune.targets import TargetGroup


class Host(TargetSelectionOwnerMixin):
    def _effective_card_data(self, card):
        return {"type_line": "Instant"}

    def _type_parts(self, line):
        return set(line.lower().split()), set(), set()


class StackOwnershipTests(unittest.TestCase):
    def test_owner_filter_after_control_and_reload(self):
        host = Host()
        card = CardInstance("obj", "card", "oid", "Original", "A", "C", "stack")
        original = StackItem("1", "original", "spell", "C", "Original", card_object_id="obj")
        copy = StackItem("2", "copy", "spell_copy", "C", "Copy")
        copy.context[STACK_SPELL_CONTROL_CONTEXT] = StackSpellControlHistory("B").acquire("C").to_dict()
        host.state = SimpleNamespace(
            players=dict.fromkeys("ABC"), cards={"obj": card}, stack=[original, copy],
        )
        saved = json.dumps([item.to_dict() for item in host.state.stack], sort_keys=True)
        for reload in (False, True):
            if reload:
                host.state.stack = [StackItem.from_dict(data) for data in json.loads(saved)]
            for seat, expected in (("A", ["original"]), ("B", ["copy"]), ("C", [])):
                group = TargetGroup(zones=("stack",), categories=("spell",), owner_seat=seat)
                rows = host._target_candidate_rows("A", group)
                self.assertEqual(["original", "copy"], [row["ref"] for row in rows])
                for row, owner in zip(rows, ("A", "B")):
                    for facts in (row, target_snapshot(host, row["ref"])):
                        self.assertEqual((owner, "C"), (facts["owner"], facts["controller"]))
                self.assertEqual(expected, [
                    row["ref"] for row in rows
                    if host._target_row_player_relations_match("A", group, row, None)
                ])
            self.assertEqual(saved, json.dumps([item.to_dict() for item in host.state.stack], sort_keys=True))
