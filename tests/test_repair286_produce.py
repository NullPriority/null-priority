from types import SimpleNamespace as Obj
from unittest import TestCase
from unittest.mock import Mock, patch

from quorune.abilities import ActivatedAbility
from quorune.errors import GameRuleError
from quorune.fixed_mana_abilities import FixedManaMode
from quorune.mana import ManaMode
from quorune.mana_activation import _observe_resolved_production, _mana_plan_modes, pending_mana_ability
from quorune.mana_ability_runtime import mana_output_for_ability, payable_mana_modes
from quorune.triggered_mana import TapManaSource, _ManaProvider
from quorune.triggered_mana_model import FixedTriggeredManaSpec, TriggeredManaChoice, TriggeredManaOption


class Production(TestCase):
    def test_repair286_produce_Production_choice(self):
        host = Obj(state=Obj())
        for color, count in (("C", 3), ("C", 2), ("R", 1), ("W", 1)):
            output = FixedManaMode.from_bundle({color: count})
            ability = ActivatedAbility("a", 0, "{T}: Add mana.", "{T}", "Add mana.", ("battlefield",), {},
                                     mana_ability=True, tap_source=True, fixed_mana_outputs=(output,))
            def resolve(**response):
                return mana_output_for_ability(host, "A", Obj(counters={}), ability, response)
            self.assertEqual(resolve(mana_output={color: count}), output.bundle)
            from dataclasses import replace
            with self.assertRaises(ValueError):
                replace(ability, target_schema={})
            malformed = replace(ability)
            object.__setattr__(malformed, "target_schema", {})
            with self.assertRaises(GameRuleError):
                mana_output_for_ability(host, "A", Obj(counters={}), malformed, {})
            with self.assertRaises(GameRuleError):
                resolve(mana_choice=color, mana_output={color: count - 1})
            with self.assertRaises(GameRuleError):
                payable_mana_modes((ManaMode({color: True}),))

    def test_repair286_produce_Production_pending(self):
        card = Obj(object_id="c", logical_object_id="v")
        host = Obj(card_record=lambda _: None, _activation_condition_status=lambda *_: ("payable",))
        with patch("quorune.mana_activation.mana_plan_abilities",
                   return_value=(Obj(ability_id="a"), Obj(ability_id="b"))), patch(
                "quorune.mana_activation.typed_mana_modes_for_abilities",
                return_value=(ManaMode({"G": 1}),)) as modes:
            with pending_mana_ability(host, card, "a"):
                _mana_plan_modes(host, "A", card)
                self.assertEqual([a.ability_id for a in modes.call_args.args[-1]], ["b"])
            _mana_plan_modes(host, "A", card)
            self.assertEqual(len(modes.call_args.args[-1]), 2)

    @patch("quorune.mana_activation.queue_mana_tap_triggers")
    def test_scaled_trigger(self, queue):
        host = Obj(_log=Mock(), _add_mana_to_pool=Mock(), state=Obj(stack=[], priority_player="C"))
        tap = TapManaSource("p", "p1", "p", frozenset({"land"}), frozenset(), frozenset())
        spec = FixedTriggeredManaSpec("any", "land", TriggeredManaChoice("produced_type", 1))
        provider = _ManaProvider("B", spec, "q", "q", False, None, None)
        base = FixedManaMode.from_bundle({"R": 1, "G": 1})
        token = TriggeredManaOption(base, (FixedManaMode(green=1),)).encode()
        def resolve(bundle, declared):
            return _observe_resolved_production(host, "A", tap, bundle, token, base_bundle=declared)
        with patch("quorune.triggered_mana.fixed_mana_providers", return_value=(provider,)):
            final = {"R": 2, "G": 2}
            with self.assertRaises(GameRuleError):
                resolve(final, final)
            with self.assertRaises(GameRuleError):
                resolve({"R": 2, "W": 2}, base.bundle)
            host._add_mana_to_pool.assert_not_called()
            queue.assert_not_called()
            self.assertTrue(resolve(final, base.bundle))
            self.assertEqual(host._add_mana_to_pool.call_args.args, ("A", FixedManaMode(green=1).bundle))
            self.assertEqual(host._log.call_args.args[0], "B")
            self.assertEqual((host.state.stack, host.state.priority_player), ([], "C"))
