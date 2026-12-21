from __future__ import annotations

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.compiled_kicker import (
    KickerReceipt,
    KickerSource,
    _matches_printed_kicker,
    validate_kicker_commit,
)
from quorune.compiler.cycling_nodes import ordinary_cycling_keyword_node
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.paired_kicker_triggers import paired_kicker_trigger_node
from quorune.cycling_abilities import compile_ordinary_cycling_ability
from quorune.kicker import compile_fixed_mana_kicker
from quorune.paired_kicker import (
    PAID_PAIRED_KICKER_LINKS,
    PAID_PAIRED_KICKER_PRICES,
    PairedKickerPaid,
    PairedManaKickerSpec,
    paired_kicker_spec,
    paired_kicker_stack_context,
)
from quorune.rules.activation.query import activation_actor_allowed, activated_abilities
from quorune.rules.paired_kicker_triggers import (
    paired_kicker_trigger_condition,
    recheck_source_paired_kicker,
)


class Rw702KickerAndCyclingTests(unittest.TestCase):
    def test_rw702_kc_702_33a_kicker_cast_option_and_commit(self):
        spec = compile_fixed_mana_kicker(
            material_line="Kicker {1}{R}",
            oracle_line="Kicker {1}{R}",
            line_index=0,
        )
        self.assertIsNotNone(spec)
        card = SimpleNamespace(
            object_id="k1",
            logical_object_id="k1@1",
            oracle_id="oracle-k1",
            annotations={},
        )
        record = SimpleNamespace(
            layout="normal",
            faces=(),
            oracle_id="oracle-k1",
            keywords=("Kicker",),
            oracle_text="Kicker {1}{R}",
        )
        host = SimpleNamespace(
            card_record=lambda _card: record,
            state=SimpleNamespace(cards={"k1": card}),
        )
        option = spec.cast_cost_option()
        with patch("quorune.compiled_kicker.printed_kicker_spec", return_value=spec):
            receipt = validate_kicker_commit(host, card, option)
            self.assertEqual("ab1", receipt.ability_id)
            self.assertEqual((1,), receipt.ordinals)
            self.assertEqual(1, receipt.count)
            self.assertIsNone(validate_kicker_commit(host, card, {"kind": "normal"}))
            with self.assertRaises(ValueError):
                validate_kicker_commit(
                    host, card, {"kind": "normal", "kicker_fingerprint": spec.fingerprint}
                )

    def test_rw702_kc_702_33f_paired_kicker_links_distinct_and_equal_prices(self):
        source = SimpleNamespace(object_id="p1", logical_object_id="p1@1", oracle_id="oracle-p1")
        host = SimpleNamespace(state=SimpleNamespace(cards={"p1": source}))
        base_ctx = {
            "event": "spell.cast",
            "controller": "A",
            "object_id": "p1",
            "logical_object_id": "p1@1",
            "stack": "S1",
            "kicked": True,
        }

        # v1: distinct prices A={U}, B={R}
        spec_v1 = paired_kicker_spec("Kicker {U} and/or {R}")
        opt_a, opt_b, opt_both = spec_v1.cast_cost_options()
        prog_a = SimpleNamespace(
            oracle_id="oracle-p1",
            event_condition=paired_kicker_trigger_condition("{U}"),
        )
        prog_b = SimpleNamespace(
            oracle_id="oracle-p1",
            event_condition=paired_kicker_trigger_condition("{R}"),
        )
        with patch("quorune.compiled_kicker.printed_kicker_spec", return_value=spec_v1):
            for opt, prices, expect_a, expect_b in (
                (opt_a, ["{U}"], True, False),
                (opt_b, ["{R}"], False, True),
                (opt_both, ["{U}", "{R}"], True, True),
            ):
                ctx = {**base_ctx, **paired_kicker_stack_context(opt), PAID_PAIRED_KICKER_PRICES: prices}
                self.assertEqual(
                    expect_a,
                    recheck_source_paired_kicker(host, prog_a, ctx, controller="A", source_object_id="p1"),
                )
                self.assertEqual(
                    expect_b,
                    recheck_source_paired_kicker(host, prog_b, ctx, controller="A", source_object_id="p1"),
                )

        # Printed order matters.
        swapped = SimpleNamespace(keywords=("Kicker",), oracle_text="Kicker {R} and/or {U}")
        self.assertFalse(_matches_printed_kicker(swapped, spec_v1))

        # v2: identical prices A={R}, B={R} distinguished strictly by ordinal link
        spec_v2 = PairedManaKickerSpec(("{R}", "{R}"), schema_version=2)
        paid_1 = PairedKickerPaid(spec_v2.fingerprint, spec_v2.prices, 1, 2)
        paid_2 = PairedKickerPaid(spec_v2.fingerprint, spec_v2.prices, 2, 2)
        paid_both = PairedKickerPaid(spec_v2.fingerprint, spec_v2.prices, 3, 2)
        v2_prog_1 = SimpleNamespace(
            oracle_id="oracle-p1",
            event_condition=paired_kicker_trigger_condition("{R}", spec=spec_v2, ordinal=1),
        )
        v2_prog_2 = SimpleNamespace(
            oracle_id="oracle-p1",
            event_condition=paired_kicker_trigger_condition("{R}", spec=spec_v2, ordinal=2),
        )
        with patch("quorune.compiled_kicker.printed_kicker_spec", return_value=spec_v2):
            for paid, expect_1, expect_2 in (
                (paid_1, True, False),
                (paid_2, False, True),
                (paid_both, True, True),
            ):
                ctx = {
                    **base_ctx,
                    "paired_kicker_paid": paid.to_dict(),
                    PAID_PAIRED_KICKER_PRICES: list(paid.selected_prices),
                    PAID_PAIRED_KICKER_LINKS: list(paid.selected_links),
                }
                self.assertEqual(
                    expect_1,
                    recheck_source_paired_kicker(host, v2_prog_1, ctx, controller="A", source_object_id="p1"),
                )
                self.assertEqual(
                    expect_2,
                    recheck_source_paired_kicker(host, v2_prog_2, ctx, controller="A", source_object_id="p1"),
                )
            # Tampered ordinal links fail closed.
            tampered_ctx = {
                **base_ctx,
                "paired_kicker_paid": paid_1.to_dict(),
                PAID_PAIRED_KICKER_PRICES: list(paid_1.selected_prices),
                PAID_PAIRED_KICKER_LINKS: list(paid_2.selected_links),
            }
            with self.assertRaisesRegex(ValueError, "ordinal links"):
                recheck_source_paired_kicker(
                    host, v2_prog_1, tampered_ctx, controller="A", source_object_id="p1"
                )

        # Compiler emits linked spell.cast/stack trigger nodes for both supported phrases.
        residuals = []
        span = SourceSpan(line=2, start=0, end=90)
        bounce_line = (
            "When you cast this spell, if it was kicked with its {U} kicker, "
            "return target creature an opponent controls to its owner's hand."
        )
        exile_line = (
            "When you cast this spell, if it was kicked with its {R} kicker, "
            "exile target artifact or enchantment an opponent controls."
        )
        for line, expected_price in ((bounce_line, "{U}"), (exile_line, "{R}")):
            node = paired_kicker_trigger_node(
                node_id="n1",
                line=line,
                material_line=line,
                span=span,
                capability_registry=None,
                capability_profile="commander",
                residuals=residuals,
            )
            self.assertIsNotNone(node)
            self.assertEqual("spell.cast", node.event)
            self.assertEqual("stack", node.active_zone)
            self.assertEqual(
                paired_kicker_trigger_condition(expected_price),
                node.event_condition,
            )

    def test_rw702_kc_702_33h_sticker_kicker_fails_closed(self):
        spec = compile_fixed_mana_kicker(
            material_line="Kicker {G}",
            oracle_line="Kicker {G}",
            line_index=0,
        )
        rec_kw = SimpleNamespace(keywords=("Kicker", "Sticker  Kicker"), oracle_text="Kicker {G}")
        self.assertFalse(_matches_printed_kicker(rec_kw, spec))
        rec_text = SimpleNamespace(keywords=("Kicker",), oracle_text="Kicker {G}\nSticker kicker {R}")
        self.assertFalse(_matches_printed_kicker(rec_text, spec))

    def test_rw702_kc_702_29a_cycling_grammar_and_residuals(self):
        for line, expected_cost, expected_life, expected_x in (
            ("Cycling {2}", "{2}", 0, None),
            ("Cycling {W}", "{W}", 0, None),
            ("Cycling—Pay 2 life.", "Pay 2 life", 2, None),
            ("Cycling {U/B}", "{U/B}", 0, None),
            ("Cycling {X}{1}{U}", "{X}{1}{U}", 0, 1),
            ("Cycling {X}{2}{W}", "{X}{2}{W}", 0, 1),
        ):
            with self.subTest(line=line):
                spec = compile_ordinary_cycling_ability(
                    material_line=line,
                    oracle_line=line,
                    line_index=0,
                )
                self.assertIsNotNone(spec)
                self.assertEqual(expected_cost, spec.cost_text)
                ability = spec.to_activated_ability()
                self.assertEqual(("hand",), ability.zones)
                self.assertTrue(ability.discard_source)
                self.assertEqual(expected_life, ability.life_payment)
                self.assertEqual(expected_x, ability.announced_x_symbols)

        for unsupported in (
            "Cycling {G/P}",
            "Cycling {S}",
            "Cycling {X}{R}",
            "Cycling—Sacrifice a creature.",
        ):
            with self.subTest(unsupported=unsupported):
                self.assertIsNone(
                    compile_ordinary_cycling_ability(
                        material_line=unsupported,
                        oracle_line=unsupported,
                        line_index=0,
                    )
                )
                residuals = []
                node = ordinary_cycling_keyword_node(
                    node_id="c1",
                    line=unsupported,
                    material_line=unsupported,
                    span=SourceSpan(line=1, start=0, end=len(unsupported)),
                    mechanics=("cycling",),
                    capability_registry=None,
                    capability_profile="commander",
                    residuals=residuals,
                )
                self.assertIsNotNone(node)
                self.assertFalse(node.lowerable)
                self.assertEqual("unsupported_cycling_cost", residuals[0].kind)

    def test_rw702_kc_702_29b_cycling_exists_in_all_zones_activates_only_in_hand(self):
        spec = compile_ordinary_cycling_ability(
            material_line="Cycling {2}",
            oracle_line="Cycling {2}",
            line_index=0,
        )
        cycling_ability = spec.to_activated_ability()
        data = {
            "activated_abilities": (cycling_ability,),
            "ability_fragments": (),
            "keywords": ("Cycling",),
            "name": "Test Cycler",
            "executable_oracle_text": "Cycling {2}",
            "oracle_text": "Cycling {2}",
        }
        semantics = SimpleNamespace(
            runtime_handler_compatibility_enabled=False,
            programs_for_event=lambda _: (),
            get=lambda _key: None,
        )
        host = SimpleNamespace(
            semantics=semantics,
            state=SimpleNamespace(cards={}, players={}),
            _effective_card_data=lambda _card: data,
            _semantic_key_for_ability=lambda _card, _ability: "unused",
        )
        for zone in ("hand", "battlefield", "graveyard", "exile", "library", "stack", "command"):
            with self.subTest(zone=zone):
                card = SimpleNamespace(
                    object_id="cyc1", object_kind="card", is_token=False, face_down=False,
                    zone=zone,
                    owner="A",
                    controller="A",
                    phased_out=False,
                )
                with patch(
                    "quorune.rules.activation.query.read_characteristic_fields",
                    return_value=data,
                ), patch(
                    "quorune.rules.activation.battlefield_grants.battlefield_creature_activated_abilities",
                    return_value=(),
                ), patch(
                    "quorune.rules.activation.battlefield_grants.graveyard_creature_activated_abilities",
                    return_value=(),
                ), patch(
                    "quorune.rules.linked_exile_activations.linked_exile_activated_abilities",
                    return_value=(),
                ), patch(
                    "quorune.rules.linked_graveyard_entry.has_linked_graveyard_entry_source",
                    return_value=False,
                ):
                    abilities = activated_abilities(host, card)
                self.assertEqual((cycling_ability,), abilities)
                self.assertEqual(("hand",), abilities[0].zones)
                self.assertEqual(
                    zone == "hand",
                    activation_actor_allowed(host, "A", card, abilities[0]),
                )
                self.assertFalse(activation_actor_allowed(host, "B", card, abilities[0]))


if __name__ == "__main__":
    unittest.main()
