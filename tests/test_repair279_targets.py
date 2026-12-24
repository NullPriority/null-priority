import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from quorune.errors import GameRuleError
from quorune.rules.casting.spell_text import CAST_TEXT_COPY_CHARACTERISTICS
from quorune.selection.copy_targets import TargetChange, prepare_copy_targets
from quorune.selection.targeting import TargetSelectionOwnerMixin
from quorune.target_source import spell_copy_targeting_source


class TargetHistoryTests(unittest.TestCase):
    schema = {"id": "seat", "zones": ["player"], "categories": ["player"]}

    def test_resolution_rejects_substitution_before_mutation(self):
        host = Mock()
        host.state = SimpleNamespace(active_player="A", players=("A", "B", "C"))
        host.semantics = {}
        host._stack_target_schema.return_value = self.schema
        item = SimpleNamespace(controller="A", ref="s", semantic_key=None, targets=["B"],
                               modes=[], context={"target_groups": {"seat": ["C"]}})
        from unittest.mock import patch
        with patch("quorune.selection.targeting.stack_targeting_source", return_value=None):
            self.assertFalse(TargetSelectionOwnerMixin._revalidate_resolution_targets(host, item))
        host._counter_stack_item.assert_called_once()
        self.assertEqual(item.targets, ["B"])
        self.assertNotIn("target_groups_current", item.context)

    def test_all_change_modes_require_group_mapping(self):
        for change in TargetChange:
            with self.subTest(change=change), self.assertRaises(GameRuleError):
                prepare_copy_targets(Mock(), actor="A", schema=self.schema, modes=[],
                    source_ref=None, original_targets=["B"], original_groups=["seat"],
                    original_snapshots={}, submitted=["C"], change=change)

    def test_untargeted_copy_cannot_inherit_group(self):
        options = dict(actor="A", schema=None, modes=[], source_ref=None,
                       original_targets=[], original_snapshots={}, submitted=None)
        self.assertEqual(prepare_copy_targets(None, original_groups={}, **options).targets, ())
        with self.assertRaises(GameRuleError):
            prepare_copy_targets(None, original_groups={"seat": ["A"]}, **options)

    def test_retained_copy_uses_controller_and_chosen_x(self):
        template = {"controller": "B", "x_value": 3, CAST_TEXT_COPY_CHARACTERISTICS:
                    {"type_line": "Creature", "colors": ["G"], "mana_cost": "{X}{G}"}}
        source = spell_copy_targeting_source(None, template)
        self.assertEqual(source.spell_owner, "B")
        self.assertEqual(source.protection_source.source_controller, "B")
        self.assertEqual(source.protection_source.mana_value, 4)
