"""Modal announcements and resolution-only recipients (CR 115.10, 700.2, 707.10)."""

from dataclasses import replace
import unittest

from quorune.attachment_destruction_model import (
    AttachmentDestructionSetSpec, AttachedDestructionScope, select_attachment_destruction_rows,
)
from quorune.errors import GameRuleError
from quorune.selection.copy_targets import prepare_copy_targets
from quorune.targets import mode_effects, target_plan
from test_attached_destruction_sets import row


class ModeTargetTests(unittest.TestCase):
    def test_self_recipient_consumes_no_slot_before_targeted_branch(self):
        gain = {"op": "gain_life", "player": "$controller", "amount": 2}
        damage = {"op": "damage", "target": "$target.0", "amount": 1}
        schema = {"min_modes": 1, "max_modes": 2, "modes": {
            "self": {"effects": [gain]},
            "other": {"groups": [{"id": "recipient", "selector": "opponent"}], "effects": [damage]},
        }}
        self.assertEqual((), target_plan(schema, ("self",)).groups)
        plan = target_plan(schema, ("self", "other"))
        self.assertEqual(["recipient"], [group.group_id for group in plan.groups])
        self.assertEqual([gain, damage], mode_effects(schema, plan.modes))
        with self.assertRaisesRegex(ValueError, "same mode"):
            target_plan(schema, ("self", "self"))

    def test_only_anchor_is_announced_and_attachment_set_changes_at_resolution(self):
        schema = {"modes": {"strip": {"groups": [
            {"id": "anchor", "zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"]},
        ]}, "other": {"groups": []}}}
        plan = target_plan(schema, ("strip",))
        self.assertEqual(["anchor"], [group.group_id for group in plan.groups])
        body = row("body", seat="B")
        old = row("old", types=("enchantment",), subtypes=("aura",), attached="body", seat="C")
        new = row("new", types=("enchantment",), subtypes=("aura",), seat="D")
        spec = AttachmentDestructionSetSpec(AttachedDestructionScope.AURAS_EQUIPMENT_ON_CREATURE, "body")
        announced = (body, old, new)
        resolving = (body, replace(old, attached_to_ref=None), replace(new, attached_to_ref="body"))
        for rows, expected in ((announced, "old"), (resolving, "new")):
            affected = select_attachment_destruction_rows(rows, spec, actor="A")
            self.assertEqual([expected], [card.ref for card in affected])

    def test_grouped_copy_cannot_override_its_enclosing_slot(self):
        from types import SimpleNamespace
        schema = {"groups": [{"id": name, "selector": "opponent"} for name in ("first", "second")]}
        def prepare(submitted):
            return prepare_copy_targets(
                SimpleNamespace(state=SimpleNamespace(players=tuple("ABCD"))), actor="A", schema=schema, modes=(), source_ref=None,
                original_targets=("B", "C"), original_groups={"first": ["B"], "second": ["C"]},
                original_snapshots={}, submitted=submitted,
            )

        with self.assertRaisesRegex(GameRuleError, "enclosing group"):
            prepare({"first": [{"group": "second", "ref": "B"}],
                     "second": [{"group": "first", "ref": "C"}]})
        with self.assertRaisesRegex(GameRuleError, "group count"):
            prepare({"first": ["B", {"group": "second", "ref": "C"}]})
