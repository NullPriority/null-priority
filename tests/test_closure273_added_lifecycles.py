from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.cast_lifecycles import SUSPEND_HASTE_CONTEXT_FIELD, compile_fixed_cast_lifecycle
from quorune.control_effects import _apply_stack_control_history, StackSpellControlHistory


class LifecycleConnections(unittest.TestCase):
    def test_suspend_control_break(self):
        line = "Suspend 3—{1}{U}"
        spec = compile_fixed_cast_lifecycle(material_line=line, oracle_line=line, line_index=0)
        for marker in (spec.to_dict(), {"grants_suspend": True}):
            card = SimpleNamespace(zone="stack", controller="A")
            host = SimpleNamespace(state=SimpleNamespace(cards={"s": card}))
            spell = SimpleNamespace(card_object_id="s", controller="A",
                                    context={SUSPEND_HASTE_CONTEXT_FIELD: marker})
            _apply_stack_control_history(host, spell, StackSpellControlHistory("A"))
            self.assertEqual(marker, spell.context[SUSPEND_HASTE_CONTEXT_FIELD])
            for player in ("B", "A"):
                _apply_stack_control_history(host, spell, StackSpellControlHistory(player))
                self.assertEqual(player, card.controller)
                self.assertNotIn(SUSPEND_HASTE_CONTEXT_FIELD, spell.context)

    def test_rebound_source_instances(self):
        import test_fixed_zone_cast_lifecycles as zones
        fixture = zones.FixedZoneCastLifecycleCompilerTests
        fixture.setUpClass()
        self.addCleanup(fixture.tearDownClass)
        record = fixture.db.lookup("Rebound Lifecycle Fixture")
        def compile_lines(text):
            return zones.compile_oracle_card(
                replace(record, oracle_text=text), capability_registry=fixture.capabilities,
                capability_profile="commander_review",
            )
        doubled = compile_lines(record.oracle_text + "\nRebound")
        self.assertEqual("exact", doubled.status, doubled.to_dict())
        specs = [handler["lifecycle"] for face in doubled.faces for node in face.nodes
                 for handler in node.handlers if handler.get("lifecycle", {}).get("kind") == "rebound"]
        self.assertEqual(2, len({spec["ability_id"] for spec in specs}))
        self.assertNotEqual("exact", compile_lines(record.oracle_text + "\nRebound {1}").status)

    def test_warp_copy_and_exile_incarnation(self):
        from quorune.cast_lifecycles import _complete_dash_or_warp_resolution, is_warped_in_exile
        from quorune.effect_runtime import linked_zone_movement as linked
        from quorune.errors import GameRuleError

        card = SimpleNamespace(ref="P", object_id="p", logical_object_id="p@1",
                               zone_change_counter=1, owner="B", controller="C",
                               object_kind="card", zone="battlefield", phased_out=False, annotations={})
        host = SimpleNamespace(state=SimpleNamespace(turn_sequence=3),
                               _resolve_object=lambda actor, ref: card)
        spec = compile_fixed_cast_lifecycle(material_line="Warp {1}", oracle_line="Warp {1}", line_index=0)
        with patch("quorune.cast_lifecycles.schedule_delayed_trigger") as schedule:
            _complete_dash_or_warp_resolution(host, item=SimpleNamespace(controller="C"), card=card, spec=spec)
        effect, = schedule.call_args.kwargs["stack_template"]["context"]["dynamic_effects"]
        host.state.turn_sequence = 7

        def resolve():
            linked._apply_move_if_in_zone(host, effect, actor="A", operation="move_if_in_zone", reason="copy")

        def exile(*args, **kwargs):
            card.zone, card.zone_change_counter, card.logical_object_id = "exile", 2, "p@2"
            return card

        with patch.object(linked, "commit_resolved_zone_movement", side_effect=exile) as move, \
                patch.object(linked, "grant_temporary_cast_permission") as grant:
            card.annotations.clear()
            with self.assertRaises(GameRuleError):
                resolve()
            move.assert_not_called()
            card.annotations["pending_warp_identity"] = "p@1"
            resolve()
            permission = grant.call_args.kwargs["grant"]
            self.assertEqual(("B", 8), (permission.player, permission.not_before_turn_sequence))
            self.assertTrue(is_warped_in_exile(card))
            card.logical_object_id = "p@4"
            self.assertFalse(is_warped_in_exile(card))
            resolve()
            grant.assert_called_once()

    def test_sneak_window(self):
        from quorune.rules.casting import lifecycle_costs as costs
        from quorune.compiled_cast_lifecycles import compiled_sneak_timing_permissions
        state = SimpleNamespace(active_player="B", phase="combat", step="declare_blockers",
                                combat=SimpleNamespace(blockers_declared=True))
        host = SimpleNamespace(state=state)
        card = SimpleNamespace(zone="hand", owner="A")
        spec = compile_fixed_cast_lifecycle(material_line="Sneak {B}", oracle_line="Sneak {B}", line_index=0)
        with patch("quorune.compiled_cast_lifecycles.compiled_fixed_cast_lifecycle_spec", return_value=spec), \
                patch.object(costs, "compiled_fixed_cast_lifecycle_specs", return_value=(spec,)):
            for player, declared, expected in (("B", True, False), ("A", False, False), ("A", True, True)):
                state.active_player = player
                state.combat.blockers_declared = declared
                schema = costs.with_fixed_cast_lifecycle_costs(host, card, {}, suppress_source_costs=False)
                self.assertEqual(expected, bool(schema["alternate_costs"]))
                self.assertEqual(expected, bool(compiled_sneak_timing_permissions(host, card)))
