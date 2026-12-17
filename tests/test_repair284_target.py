from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import test_impl247_11 as wording
import test_source_directed_redirect as redirects
from quorune.compiler.life_templates import fixed_life_effect_template
from quorune.errors import GameRuleError
from quorune.selection import source_directed_redirect
from quorune.selection.copy_targets import TargetChange
from quorune.selection.targeting import TargetSelectionOwnerMixin


class TargetTests(TestCase):
    def test_grouped_redirect(self):
        fixture = redirects.SourceDirectedRedirectTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        case = fixture("test_meddler_can_replace_one_grouped_target_or_decline_after_reload")
        self.addCleanup(case.doCleanups)
        with patch.object(source_directed_redirect, "prepare_copy_targets",
                          wraps=source_directed_redirect.prepare_copy_targets) as observed:
            case.test_meddler_can_replace_one_grouped_target_or_decline_after_reload()
        self.assertTrue(observed.called)
        for call in observed.call_args_list:
            self.assertIs(call.kwargs["change"], TargetChange.ONE)
            self.assertEqual(1, sum("ref" in value for value in call.kwargs["submitted"]))

    def test_override_shape(self):
        for malformed in (None, [], [("groups", [])]):
            item = SimpleNamespace(context={"target_schema_override": malformed})
            with self.assertRaisesRegex(GameRuleError, "must be a mapping"):
                TargetSelectionOwnerMixin._stack_target_schema(None, item, None)

    def test_player_wording(self):
        case = wording.PlayerWordingTests("test_you_draw_under_shroud_but_target_player_cannot_be_you")
        self.addCleanup(case.doCleanups)
        ready = case.ready
        seen = []

        def inspect(game, *args, **kwargs):
            action = ready(game, *args, **kwargs)
            for verb in ("gain", "lose"):
                template = fixed_life_effect_template(f"You {verb} 3 life.")
                self.assertIsNone(template.target_schema)
                self.assertEqual("$controller", template.effect["player"])
            target = fixed_life_effect_template("Target player loses 3 life.")
            public = game.engine._public_target_schema("A", target.target_schema, source_ref=None)
            self.assertNotIn("A", public["legal_refs"])
            self.assertIn("C", public["legal_refs"])
            seen.append(True)
            return action

        with patch.object(case, "ready", inspect):
            case.test_you_draw_under_shroud_but_target_player_cannot_be_you()
        self.assertEqual(2, len(seen))
