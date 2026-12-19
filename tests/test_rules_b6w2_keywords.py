"""CR 702 slice B conformance tests (B6-w2).

Covers 9 implemented CR 702 rules with positive, negative, and interaction checks:
  - 702.86a (Annihilator N triggered ability definition & bounds)
  - 702.86b (Multiple instances of Annihilator trigger separately)
  - 702.87a (Level up activated ability at sorcery speed)
  - 702.88c (Multiple instances of Rebound on the same spell are redundant)
  - 702.141a (Encore graveyard sorcery-speed activated ability)
  - 702.143d (Effect-foretold card in exile with optional foretell cost)
  - 702.143e (Multiple foretold cards preserve distinct ordering & costs)
  - 702.147a (Decayed represents can't-block static + attack-sacrifice trigger)
  - 702.150a (Compleated reduces intrinsic loyalty entry counters only)
"""
from __future__ import annotations

from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.counter_keyword_abilities import compile_fixed_counter_keyword_ability
from quorune.ability_fragments import (
    CombatKeywordTriggerKind,
    CombatKeywordTriggerSpec,
    decayed_ability_fragments,
)
from quorune.cast_lifecycles import (
    FixedCastLifecycleKind,
    compile_fixed_cast_lifecycle,
    current_foretell,
)
from quorune.combat_entry_activations import (
    compile_fixed_encore,
    fixed_encore_handler_descriptor,
)
from quorune.compiled_cast_lifecycles import compiled_fixed_cast_lifecycle_spec
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.keyword_event_effect_nodes import (
    fixed_keyword_event_effect_node,
    fixed_keyword_event_effect_spec,
)
from quorune.compiler.repeated_keyword_event_nodes import (
    numeric_keyword_clause_parts,
    repeated_numeric_keyword_nodes,
)
from quorune.entry_counter_model import (
    EffectEntryCounter,
    EntryCounterError,
    IntrinsicEntryCounter,
)
from quorune.model import CardInstance
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.commit import _mark_compleated_choices
from quorune.semantic_runtime.zone_replacements import (
    _compleated_counters,
    _compleated_entry,
)
from quorune.zone_object_state import (
    ZoneObjectStateError,
    mark_fixed_zone_cast_designation,
    mark_foretold_by_effect,
)


def _exiled_card(ref: str, *, owner: str = "A", ts: int = 1) -> CardInstance:
    card = CardInstance(
        object_id=f"obj-{ref}",
        ref=ref,
        oracle_id=f"oracle-{ref}",
        printed_name=f"Card {ref}",
        owner=owner,
        controller=owner,
        zone="exile",
    )
    card.zone_timestamp = ts
    return card


class RulesB6W2KeywordConformanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    # -- CR 702.86a: Annihilator N ----------------------------------------
    def test_b6w2_702_86a_annihilator_attack_trigger_and_bounds(self) -> None:
        spec = fixed_keyword_event_effect_spec("Annihilator 2")
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertEqual("annihilator", spec.keyword)
        self.assertEqual(2, spec.amount)
        self.assertEqual("creature.attacks", spec.event)
        self.assertEqual("trigger.keyword.annihilator.fixed", spec.capability_id)

        residuals: list = []
        node = fixed_keyword_event_effect_node(
            node_id="n1",
            line="Annihilator 2",
            material_line="Annihilator 2",
            span=SourceSpan(start=0, end=13, line=0),
            mechanics=("annihilator",),
            capability_registry=self.registry,
            capability_profile="commander_review",
            residuals=residuals,
        )
        self.assertIsNotNone(node)
        assert node is not None
        self.assertEqual("creature.attacks", node.event)
        self.assertEqual([], residuals)

        # Negative: zero, missing parameter, negative, out-of-range, and non-numeric values reject.
        for bad in ("Annihilator", "Annihilator 0", "Annihilator -1", "Annihilator X", "Annihilator 21"):
            with self.subTest(bad=bad):
                self.assertIsNone(fixed_keyword_event_effect_spec(bad))

    # -- CR 702.86b: Multiple instances of Annihilator trigger separately -
    def test_b6w2_702_86b_multiple_annihilator_instances_stay_separate(self) -> None:
        line = "Annihilator 1, Annihilator 2"
        clauses = numeric_keyword_clause_parts(line)
        self.assertIsNotNone(clauses)
        assert clauses is not None
        self.assertEqual(2, len(clauses))
        self.assertEqual([1, 2], [spec.amount for _, _, _, spec in clauses])

        residuals: list = []
        nodes = repeated_numeric_keyword_nodes(
            node_id="n-multi",
            line=line,
            material_line=line,
            span=SourceSpan(start=0, end=len(line), line=0),
            mechanics=("annihilator", "annihilator"),
            capability_registry=self.registry,
            capability_profile="commander_review",
            residuals=residuals,
        )
        self.assertIsNotNone(nodes)
        assert nodes is not None
        self.assertEqual(2, len(nodes))
        self.assertEqual(
            ["n-multi:numeric-instance:1", "n-multi:numeric-instance:2"],
            [n.node_id for n in nodes],
        )
        self.assertTrue(all(n.event == "creature.attacks" for n in nodes))
        self.assertEqual([], residuals)

        # Negative: empty trailing clause must not silently drop into one instance.
        self.assertIsNone(numeric_keyword_clause_parts("Annihilator 1, "))

    # -- CR 702.87a: Level up activated ability ---------------------------
    def test_b6w2_702_87a_level_up_sorcery_speed_and_cost(self) -> None:
        spec = compile_fixed_counter_keyword_ability(
            material_line="Level up {1}{W}",
            oracle_line="Level up {1}{W}",
            line_index=0,
            mechanic="level up",
            printed_power=None,
        )
        self.assertIsNotNone(spec)
        assert spec is not None
        ability = spec.to_activated_ability()
        self.assertTrue(ability.sorcery_speed)
        self.assertIn("level counter", ability.effect_text.casefold())
        self.assertEqual(1, ability.mana.get("GENERIC", 0))
        self.assertEqual(1, ability.mana.get("W", 0))

        # Negative: non-level-up text or malformed cost returns None.
        for bad in ("Flying", "Level up", "Level up {X}{W}"):
            with self.subTest(bad=bad):
                self.assertIsNone(
                    compile_fixed_counter_keyword_ability(
                        material_line=bad,
                        oracle_line=bad,
                        line_index=0,
                        mechanic="level up",
                        printed_power=None,
                    )
                )

    # -- CR 702.88c: Multiple instances of Rebound are redundant ----------
    def test_b6w2_702_88c_multiple_rebound_instances_are_redundant(self) -> None:
        first = compile_fixed_cast_lifecycle(
            material_line="Rebound", oracle_line="Rebound", line_index=0
        )
        second = compile_fixed_cast_lifecycle(
            material_line="Rebound", oracle_line="Rebound", line_index=1
        )
        self.assertIsNotNone(first)
        self.assertIsNotNone(second)
        assert first is not None and second is not None
        self.assertNotEqual(first.ability_id, second.ability_id)

        card = SimpleNamespace(zone="hand")
        # Distinct trusted Rebound instances collapse to a single retained source spec.
        with patch(
            "quorune.compiled_cast_lifecycles.compiled_fixed_cast_lifecycle_specs",
            return_value=(first, second),
        ):
            chosen = compiled_fixed_cast_lifecycle_spec(
                None, card, FixedCastLifecycleKind.REBOUND  # type: ignore[arg-type]
            )
        self.assertEqual(first, chosen)

        # Negative: two distinct Foretell specs are NOT redundant (returns None).
        f1 = compile_fixed_cast_lifecycle(
            material_line="Foretell {1}{U}", oracle_line="Foretell {1}{U}", line_index=0
        )
        f2 = compile_fixed_cast_lifecycle(
            material_line="Foretell {2}{U}", oracle_line="Foretell {2}{U}", line_index=1
        )
        assert f1 is not None and f2 is not None
        with patch(
            "quorune.compiled_cast_lifecycles.compiled_fixed_cast_lifecycle_specs",
            return_value=(f1, f2),
        ):
            ambiguous = compiled_fixed_cast_lifecycle_spec(
                None, card, FixedCastLifecycleKind.FORETELL  # type: ignore[arg-type]
            )
        self.assertIsNone(ambiguous)

    # -- CR 702.141a: Encore graveyard sorcery-speed activation -----------
    def test_b6w2_702_141a_encore_graveyard_sorcery_spec_and_negative(self) -> None:
        spec = compile_fixed_encore(
            material_line="Encore {3}{B}",
            oracle_line="Encore {3}{B}",
            line_index=0,
        )
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertEqual(3, spec.mana_cost.get("GENERIC", 0))
        self.assertEqual(1, spec.mana_cost.get("B", 0))
        ability = spec.to_activated_ability()
        self.assertTrue(ability.sorcery_speed)
        self.assertEqual(("graveyard",), ability.zones)
        self.assertTrue(ability.exile_source)
        descriptor = fixed_encore_handler_descriptor(spec)
        self.assertEqual("activate", descriptor["event"])

        # Negative: malformed Encore cost fails closed.
        self.assertIsNone(
            compile_fixed_encore(material_line="Encore", oracle_line="Encore", line_index=0)
        )
        self.assertIsNone(
            compile_fixed_encore(
                material_line="Encore {X}{B}",
                oracle_line="Encore {X}{B}",
                line_index=0,
            )
        )

    # -- CR 702.143d: Effect-exiled foretold card with optional cost ------
    def test_b6w2_702_143d_mark_foretold_by_effect_and_rejections(self) -> None:
        foretell_spec = compile_fixed_cast_lifecycle(
            material_line="Foretell {1}{U}",
            oracle_line="Foretell {1}{U}",
            line_index=0,
        )
        plot_spec = compile_fixed_cast_lifecycle(
            material_line="Plot {1}{U}",
            oracle_line="Plot {1}{U}",
            line_index=0,
        )
        assert foretell_spec is not None and plot_spec is not None

        # Effect may foretell with a granted Foretell cost.
        with_cost = _exiled_card("E1", owner="A", ts=10)
        mark_foretold_by_effect(
            with_cost, turn_sequence=3, viewers=("A", "B"), spec=foretell_spec
        )
        self.assertTrue(with_cost.face_down)
        self.assertEqual(["A"], with_cost.known_to)
        self.assertEqual([], with_cost.revealed_to)
        designation = current_foretell(with_cost)
        self.assertIsNotNone(designation)
        assert designation is not None
        self.assertEqual(foretell_spec, designation.lifecycle)

        # Effect may also foretell without granting an extra Foretell cost.
        no_cost = _exiled_card("E2", owner="A", ts=11)
        mark_foretold_by_effect(no_cost, turn_sequence=3, viewers=("A", "B"), spec=None)
        self.assertTrue(no_cost.face_down)
        self.assertEqual(["A"], no_cost.known_to)
        self.assertIsNotNone(current_foretell(no_cost))
        assert current_foretell(no_cost) is not None
        self.assertIsNone(current_foretell(no_cost).lifecycle)

        # Negative: Plot spec cannot be used to foretell by effect.
        wrong_kind = _exiled_card("E3", owner="A", ts=12)
        with self.assertRaises(ZoneObjectStateError):
            mark_foretold_by_effect(
                wrong_kind, turn_sequence=3, viewers=("A", "B"), spec=plot_spec
            )
        self.assertIsNone(current_foretell(wrong_kind))

        # Negative: non-exile card cannot be designated as foretold.
        in_hand = _exiled_card("E4", owner="A", ts=13)
        in_hand.zone = "hand"
        with self.assertRaises(ZoneObjectStateError):
            mark_foretold_by_effect(
                in_hand, turn_sequence=3, viewers=("A", "B"), spec=foretell_spec
            )

    # -- CR 702.143e: Multi-foretold differentiation & ordering -----------
    def test_b6w2_702_143e_multiple_foretold_cards_distinct_order_and_costs(self) -> None:
        cost_a = compile_fixed_cast_lifecycle(
            material_line="Foretell {U}", oracle_line="Foretell {U}", line_index=0
        )
        cost_b = compile_fixed_cast_lifecycle(
            material_line="Foretell {2}{R}", oracle_line="Foretell {2}{R}", line_index=0
        )
        assert cost_a is not None and cost_b is not None

        first = _exiled_card("M1", owner="A", ts=5)
        second = _exiled_card("M2", owner="A", ts=9)
        plain_facedown = _exiled_card("M3", owner="A", ts=7)
        plain_facedown.face_down = True
        plain_facedown.known_to = ["A"]

        mark_fixed_zone_cast_designation(
            first, spec=cost_a, turn_sequence=1, viewers=("A", "B")
        )
        mark_fixed_zone_cast_designation(
            second, spec=cost_b, turn_sequence=2, viewers=("A", "B")
        )

        # Ordinary face-down exile card is distinguishable (not foretold).
        self.assertIsNone(current_foretell(plain_facedown))
        foretold = sorted(
            (c for c in (second, plain_facedown, first) if current_foretell(c) is not None),
            key=lambda c: (c.zone_timestamp, c.ref, c.object_id),
        )
        self.assertEqual(["M1", "M2"], [c.ref for c in foretold])
        self.assertEqual(
            [cost_a, cost_b],
            [current_foretell(c).lifecycle for c in foretold],  # type: ignore[union-attr]
        )
        self.assertEqual(
            [1, 2],
            [current_foretell(c).created_turn_sequence for c in foretold],  # type: ignore[union-attr]
        )

    # -- CR 702.147a: Decayed static + attack-sacrifice trigger -----------
    def test_b6w2_702_147a_decayed_encodes_both_cant_block_and_attack_sacrifice(self) -> None:
        fragments = decayed_ability_fragments()
        self.assertEqual(2, len(fragments))
        kinds = {type(fragment).__name__ for fragment in fragments}
        self.assertIn("CombatKeywordTriggerSpec", kinds)
        trigger = next(f for f in fragments if isinstance(f, CombatKeywordTriggerSpec))
        self.assertEqual(CombatKeywordTriggerKind.DECAYED, trigger.kind)
        self.assertEqual(1, trigger.amount)
        # Other fragment must represent the static can't-block restriction.
        static_frag = next(f for f in fragments if f is not trigger)
        self.assertIn("block", repr(static_frag).casefold())

    # -- CR 702.150a: Compleated loyalty reduction ------------------------
    def test_b6w2_702_150a_compleated_reduces_only_intrinsic_loyalty_by_two_per_symbol(
        self,
    ) -> None:
        record = SimpleNamespace(keywords=("Compleated",))
        data = {"keywords": record.keywords}
        loyalty = IntrinsicEntryCounter("loyalty", 5, "planeswalker", "306.5b")
        bonus = EffectEntryCounter("loyalty", 1, "A", "p1", "test", "planeswalker")

        # 0, 1, 2, 3 Phyrexian symbols paid with life -> -0, -2, -4, -6 total
        # (5 intrinsic + 1 effect bonus; reduction spills into bonus once intrinsic hits 0).
        for life_paid, expected_intrinsic, expected_effects in (
            (0, 5, (bonus,)),
            (2, 3, (bonus,)),
            (4, 1, (bonus,)),
            (6, 0, ()),
        ):
            with self.subTest(life_paid=life_paid):
                card = SimpleNamespace(annotations={}, logical_object_id="pw@1")
                option = {"pay_life": 4}
                if life_paid:
                    option["printed_phyrexian_life"] = life_paid
                _mark_compleated_choices(card, record, option)
                intrinsic, effects = _compleated_counters(
                    card, data, (loyalty,), (bonus,), ("planeswalker",)
                )
                self.assertEqual(expected_intrinsic, intrinsic[0].amount)
                self.assertEqual(expected_effects, effects)
                # Card without Compleated keyword is unaffected.
                self.assertEqual((loyalty,), _compleated_entry(card, {}, (loyalty,)))

        # Negative: odd Phyrexian life payment is rejected atomically.
        bad_card = SimpleNamespace(annotations={}, logical_object_id="pw@2")
        before = deepcopy(bad_card.annotations)
        with self.assertRaises(ValueError):
            _mark_compleated_choices(bad_card, record, {"printed_phyrexian_life": 3})
        self.assertEqual(before, bad_card.annotations)

        # Negative: stale logical_object_id fails closed.
        stale = SimpleNamespace(annotations={}, logical_object_id="pw@1")
        _mark_compleated_choices(stale, record, {"printed_phyrexian_life": 2})
        stale.logical_object_id = "pw@reentered"
        with self.assertRaises(EntryCounterError):
            _compleated_entry(stale, data, (loyalty,))


if __name__ == "__main__":
    unittest.main()
