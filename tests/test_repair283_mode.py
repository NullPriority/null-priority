from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from quorune.errors import GameRuleError
from quorune.selection.copy_targets import TargetChange, prepare_copy_targets
from quorune.selection.targeting import TargetSelectionOwnerMixin


class ModeTests(TestCase):
    def test_repeated_choice(self):
        host = Mock()
        host.state = SimpleNamespace(players=())
        host._target_snapshot.side_effect = lambda ref: {"ref": ref}
        schema = {"groups": [{"id": "g", "zones": ["battlefield"], "count": 2,
                              "distinct": False, "allow_reuse": True}]}

        def validate(actor, program, selected, **options):
            retained = options["copy_targets"].retained_groups["g"]
            self.assertEqual(tuple(retained), ("a",))
            raise GameRuleError("second occurrence requires a legal candidate")

        host._validate_semantic_targets.side_effect = validate
        for policy, values in (
            (TargetChange.RESELECT, ["a", "a"]),
            (TargetChange.RESELECT, ["a", {"retain": 1}]),
            (TargetChange.ONE, ["a", "a"]),
            (TargetChange.ANY, ["a", "a"]),
        ):
            with self.subTest(policy=policy, values=values), self.assertRaisesRegex(
                GameRuleError, "second occurrence"
            ):
                prepare_copy_targets(
                    host, actor="P1", schema=schema, modes=[], source_ref=None,
                    original_targets=["b", "a"], original_groups={"g": ["b", "a"]},
                    original_snapshots={"a": {"ref": "a"}, "b": {"ref": "b"}},
                    submitted=values, change=policy,
                )

    def test_resolution_source(self):
        host = Mock()
        host.state = SimpleNamespace(players=("A", "B"), active_player="B")
        host.semantics = {}
        item = SimpleNamespace(controller="A", ref="s", semantic_key=None, modes=[],
                               targets=[], context={})
        resolve = TargetSelectionOwnerMixin._revalidate_resolution_targets
        with patch("quorune.selection.targeting.stack_targeting_source") as source:
            host._stack_target_schema.return_value = None
            self.assertTrue(resolve(host, item))
            source.assert_not_called()
            item.context = {"target_groups": {"seat": ["B"]}}
            item.targets = ["B"]
            host._stack_target_schema.return_value = {
                "id": "seat", "zones": ["player"], "categories": ["player"],
            }
            host._resolution_target_candidates.return_value = {"seat": ["B"]}
            host._target_identity_matches_snapshot.return_value = True
            host._invalidate_changed_target_pair.return_value = 0
            self.assertTrue(resolve(host, item))
            source.assert_called_once_with(host, item, phased_out_lki=True)
            self.assertEqual(item.context["target_groups_current"], {"seat": ["B"]})
            self.assertTrue(resolve(host, item))
            source.assert_called_once()
