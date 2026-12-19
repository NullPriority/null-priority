from types import SimpleNamespace as NS
from unittest import TestCase

from quorune.errors import GameRuleError
from quorune.rules.cast_source_spell_copy import fixed_cast_copy_receivers
from quorune.selection.copy_targets import TargetChange, prepare_copy_targets, stack_copy_context
from quorune.stack_resolution import _record_ability_resolution_ordinal


class RetargetTests(TestCase):
    from types import SimpleNamespace
    state = SimpleNamespace(players={}, cards={}, stack=[])
    schema = {"groups": [{"id": key, "zones": ["battlefield"], "count": 1} for key in "xyz"]}
    groups = {key: [ref] for key, ref in zip("xyz", "abc")}

    def _validate_semantic_targets(self, actor, program, selected, **options):
        self.assertEqual(actor, "P2")
        if selected[1]["ref"] == "illegal":
            raise GameRuleError("Illegal second target")
        return [v["ref"] for v in selected], {v["group"]: [v["ref"]] for v in selected}

    def _target_snapshot(self, ref):
        return {"ref": ref}

    def assign(self, policy, values):
        return prepare_copy_targets(
            self, actor="P2", schema=self.schema, modes=(), source_ref=None,
            original_targets=list("abc"), original_groups=self.groups,
            original_snapshots={ref: {"ref": ref} for ref in "abc"}, submitted=values, change=policy,
        ).targets

    def test_atomic(self):
        self.assertEqual(self.assign(TargetChange.ALL, list("bca")), tuple("bca"))
        for values in (list("dbc"), ["d", "illegal", "f"]):
            with self.assertRaises(GameRuleError):
                self.assign(TargetChange.ALL, values)
        self.assertEqual(self.groups["x"], ["a"])

    def test_one(self):
        self.assertEqual(self.assign(TargetChange.ONE, list("adc")), tuple("adc"))
        for values in (list("abc"), list("ade")):
            with self.assertRaises(GameRuleError):
                self.assign(TargetChange.ONE, values)

    def test_subset(self):
        self.assertEqual(self.assign(TargetChange.ANY, list("ade")), tuple("ade"))
        same = [{"ref": "a"}, "b", "c"]
        self.assertEqual(self.assign(TargetChange.RESELECT, same), tuple("abc"))
        with self.assertRaises(GameRuleError):
            self.assign(TargetChange.ANY, same)

    def test_receivers(self):
        spell = NS(targets=list("abc"), modes=(), context={"target_groups": self.groups})
        options = fixed_cast_copy_receivers(
            self, spell, self.schema, ["f", "illegal", "e", "f"], actor="P2", acting_source=None,
        )
        self.assertEqual(list(options), ["f", "e"])
        self.assertEqual(options["f"].targets, ("f",) * 3)
        self.assertEqual(options["e"].targets, ("e",) * 3)

    def test_ordinal(self):
        events = []
        host = NS(state=NS(turn_sequence=2, turn_history=NS(schema_version=1, turn_sequence=2)),
                  _current_turn_history=lambda kind: events,
                  _record_turn_history=lambda kind, **fields: events.append(NS(**fields)))
        original = NS(kind="activated_ability", ref="s1", semantic_key="ability", label="same",
                      controller="P1", context={"source_logical_object_id": "old"})
        context = stack_copy_context(original, {}, {}, permanent_spell=False, characteristics={})
        copied = NS(ref="s2", context=context, semantic_key=original.semantic_key, controller="P3")
        with self.assertRaises(GameRuleError):
            _record_ability_resolution_ordinal(host, copied)
        self.assertFalse(events)
        copied.context["targets_revalidated"] = True
        self.assertEqual(_record_ability_resolution_ordinal(host, copied), 1)
        original.context["targets_revalidated"] = True
        self.assertEqual(_record_ability_resolution_ordinal(host, original), 2)
        original.context["source_logical_object_id"] = "returned"
        self.assertEqual(_record_ability_resolution_ordinal(host, original), 1)
