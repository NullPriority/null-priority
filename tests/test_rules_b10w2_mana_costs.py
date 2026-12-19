"""Focused B10-w2 conformance tests for CR 106/107/116/117/118 rules."""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from quorune.errors import GameRuleError
from quorune.leveler_bands import (
    LevelerBandError,
    LevelerBandSpec,
    LevelerBandsSpec,
)
from quorune.mana_provenance import add_mana, mana_origin_lots
from quorune.model import CardInstance, DelayedTrigger, PlayerState, StackItem
from quorune.power_up_model import _symbol_reductions
from quorune.printed_mana_cost_model import PrintedSymbol
from quorune.rules.action_catalog import _granted_actions, commit_granted_special
from quorune.rules.mana_pool_payment import (
    ManaPoolAllocation,
    ManaPoolPaymentError,
    PoolManaUnit,
    decode_pool_payment,
    mana_pool_choice_context,
    mana_pool_units,
    payable_mana_pool_rows,
)
from quorune.rules.special_action_journal import special_action_zone_selections
from quorune.rules.step_mana_retention import (
    ALL_PLAYERS,
    COLORLESS_REPLACEMENT,
    retention_descriptor,
    validate_retention_descriptor,
)
from quorune.rules.symbol_mana_value import mana_value_of_cost
from quorune.semantic_runtime.action_permissions import GrantedKind, GrantedSpecial
from quorune.triggered_mana import ability_mana_source, tap_mana_source


def _make_granted_host():
    seats = ["A", "B", "C"]
    card = CardInstance("obj", "ref", "oracle", "Source", "B", "B", "battlefield")
    trigger = DelayedTrigger(
        "wait", "t1", "B", "Later", "obj", "step", {}, {},
        source_logical_object_id=card.logical_object_id,
        created_turn_sequence=4, expires_turn_sequence=4,
    )
    state = SimpleNamespace(
        revision=23, turn_sequence=4, priority_player="A", game_over=False,
        players={seat: PlayerState(seat, seat) for seat in seats},
        cards={"obj": card}, delayed_triggers=[trigger],
        stack=[StackItem("stack", "s1", "spell", "C", "Pending")],
    )
    state.players["B"].zones["battlefield"].append("obj")
    grant = GrantedSpecial(GrantedKind.STOP, "A", "obj", card.logical_object_id, "wait", 4)
    host = SimpleNamespace(
        state=state, active_seats=seats,
        turn_priority=SimpleNamespace(
            granted_special_permissions=lambda seat: (grant,),
            complete_special_action=Mock(),
        ),
        _check_priority=Mock(), _cost_is_affordable=Mock(return_value=True),
        _pay_for_cost=Mock(), _log=Mock(),
    )
    return host, card, trigger, grant


class RulesB10w2ManaCostsTests(unittest.TestCase):
    # --- CR 106: Mana ---

    def test_b10w2_cr106_4_mana_pool_retains_unspent_and_validates_retention(self):
        # Positive: added mana enters the pool and stays available as unspent mana.
        player = PlayerState("A", "A", life=40)
        add_mana(player, {"G": 2, "R": 1}, retention="end_of_turn")
        self.assertEqual(2, player.mana_pool["G"])
        self.assertEqual(1, player.mana_pool["R"])
        self.assertEqual(retention_descriptor("R"), {"handler_id": "rule.mana.step-color-retention.v1", "schema_version": 1, "event": "mana.step.retention", "color": "R"})
        self.assertEqual(ALL_PLAYERS, validate_retention_descriptor(retention_descriptor(ALL_PLAYERS)))
        self.assertEqual(COLORLESS_REPLACEMENT, validate_retention_descriptor(retention_descriptor(COLORLESS_REPLACEMENT)))
        # Negative: invalid retention colors or modes fail closed.
        for bad in ("U", "W", "B", "invalid"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate_retention_descriptor(retention_descriptor(bad))
        # Interaction: retained lot metadata preserves exact color quantities.
        lot, = mana_origin_lots(player)
        self.assertEqual("end_of_turn", lot.retention)
        self.assertEqual((("R", 1), ("G", 2)), lot.bundle)

    def test_b10w2_cr106_4a_remaining_mana_pool_announced_and_validated(self):
        # Positive: pool units and choice context expose remaining mana with traits.
        player = PlayerState("A", "A", life=40)
        add_mana(player, {"U": 2}, snow=True)
        add_mana(player, {"C": 1})
        units = mana_pool_units(player)
        self.assertEqual(2, units[PoolManaUnit("U", snow=True)])
        self.assertEqual(1, units[PoolManaUnit("C")])
        rows = payable_mana_pool_rows(player, lambda r, c: True, None)
        self.assertEqual(2, len(rows))
        state = SimpleNamespace(players={"A": player})
        ctx = mana_pool_choice_context(state, "A", "priority", {"base": 1})
        self.assertIn("mana_pool_rows", ctx)
        self.assertEqual(2, len(ctx["mana_pool_rows"]))
        # Negative: selecting more mana than available in pool fails closed.
        snow_u = PoolManaUnit("U", snow=True)
        with self.assertRaises(ManaPoolPaymentError):
            ManaPoolAllocation(((snow_u, 3),)).require_available(player, lambda r, c: True, None)
        # Interaction: valid partial allocation decodes cleanly and preserves snow flag.
        alloc = decode_pool_payment({snow_u.key: 1}, player)
        total, snow = alloc.bundles()
        self.assertEqual(1, total["U"])
        self.assertEqual(1, snow["U"])
        with self.assertRaises(ManaPoolPaymentError):
            decode_pool_payment({"pool-missing": 1}, player)

    def test_b10w2_cr106_8_hybrid_mana_production_chooses_one_half(self):
        # Positive: colored hybrid gives one of either color; 2/B gives 2 colorless or 1 black.
        self.assertEqual((("W", 1), ("U", 1)), PrintedSymbol("W/U").production_arms())
        self.assertEqual((("C", 2), ("B", 1)), PrintedSymbol("2/B").production_arms())
        self.assertEqual((("C", 1), ("G", 1)), PrintedSymbol("C/G").production_arms())
        # Negative: unresolved X cannot produce mana; malformed hybrid rejected.
        with self.assertRaises(ValueError):
            PrintedSymbol("X").production_arms()
        for bad in ("W/W", "W/U/R", "3/B"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                PrintedSymbol(bad)
        # Interaction: mana value of hybrid uses the largest production arm.
        self.assertEqual(2.0, mana_value_of_cost("{2/B}"))
        self.assertEqual(1.0, mana_value_of_cost("{W/U}"))

    def test_b10w2_cr106_9_phyrexian_mana_production_adds_colored_mana_only(self):
        # Positive: Phyrexian symbols produce 1 mana of their color(s), never life.
        self.assertEqual((("B", 1),), PrintedSymbol("B/P").production_arms())
        self.assertEqual((("W", 1), ("U", 1)), PrintedSymbol("W/U/P").production_arms())
        # Negative: invalid Phyrexian tokens fail closed.
        for bad in ("P", "C/P", "2/P"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                PrintedSymbol(bad)
        # Interaction: payment choices include life, while production arms strip /P.
        self.assertIn(("life", 2), PrintedSymbol("B/P").complex_payment_choices())
        self.assertNotIn(("life", 2), PrintedSymbol("B/P").production_arms())

    def test_b10w2_cr106_10_generic_mana_production_adds_colorless(self):
        # Positive: generic mana symbols produce that much colorless mana.
        self.assertEqual((("C", 0),), PrintedSymbol("0").production_arms())
        self.assertEqual((("C", 3),), PrintedSymbol("3").production_arms())
        self.assertEqual((("C", 10),), PrintedSymbol("10").production_arms())
        # Negative: negative or leading-zero generic tokens are invalid.
        for bad in ("-1", "01", "GENERIC"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                PrintedSymbol(bad)
        # Interaction: combined generic and colored cost evaluates exact mana value.
        self.assertEqual(5.0, mana_value_of_cost("{3}{R}{G}"))

    def test_b10w2_cr106_11_snow_mana_production_adds_colorless(self):
        # Positive: snow mana symbol adds 1 colorless mana.
        self.assertEqual((("C", 1),), PrintedSymbol("S").production_arms())
        # Negative: snow hybrid symbols are invalid.
        for bad in ("S/W", "S/P", "2/S"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                PrintedSymbol(bad)
        # Interaction: snow symbol reduces generic in cost reductions and counts as 1 MV.
        self.assertEqual((("GENERIC", 1),), _symbol_reductions("S"))
        self.assertEqual(1.0, mana_value_of_cost("{S}"))

    def test_b10w2_cr106_12a_tap_mana_source_requires_paid_tap_on_battlefield(self):
        from quorune.triggered_mana_model import FIXED_TRIGGERED_MANA_EVENT

        card = CardInstance("land-1", "L1", "oracle", "Forest", "A", "A", "battlefield")
        host = SimpleNamespace(
            semantics=SimpleNamespace(programs_for_event=lambda ev: ("p1",) if ev == FIXED_TRIGGERED_MANA_EVENT else ()),
            state=SimpleNamespace(continuous_effects=()),
            _type_parts=lambda line: ({"land"}, {"forest"}, set()),
            _effective_card_data=lambda c: {"type_line": "Basic Land — Forest"},
        )
        # Positive: tapping an unphased battlefield permanent returns a TapManaSource snapshot.
        snap = tap_mana_source(host, card, tap_source=True)
        self.assertIsNotNone(snap)
        self.assertTrue(snap.paid_tap)
        self.assertIn("land", snap.types)
        # Negative: non-tap activation or phased-out/off-battlefield source returns None.
        self.assertIsNone(tap_mana_source(host, card, tap_source=False))
        phased = replace(card, phased_out=True)
        self.assertIsNone(tap_mana_source(host, phased, tap_source=True))
        in_hand = replace(card, zone="hand")
        self.assertIsNone(tap_mana_source(host, in_hand, tap_source=True))
        # Interaction: ability_mana_source records non-tap producer with paid_tap=False.
        nontap = ability_mana_source(host, card, tap_source=False)
        self.assertIsNotNone(nontap)
        self.assertFalse(nontap.paid_tap)

    # --- CR 107: Numbers and Symbols ---

    def test_b10w2_cr107_4h_snow_symbol_cost_is_snow_only_not_generic(self):
        # Positive: {S} in a cost produces a snow payment choice.
        self.assertEqual((("snow", 1),), PrintedSymbol("S").complex_payment_choices())
        # Negative: ordinary generic symbol has no snow payment choice.
        self.assertEqual((), PrintedSymbol("1").complex_payment_choices())
        # Interaction: snow mana pool units are tracked separately from ordinary mana.
        player = PlayerState("A", "A", life=40)
        add_mana(player, {"G": 1}, snow=True)
        add_mana(player, {"G": 1}, snow=False)
        units = mana_pool_units(player)
        self.assertEqual(1, units[PoolManaUnit("G", snow=True)])
        self.assertEqual(1, units[PoolManaUnit("G", snow=False)])

    def test_b10w2_cr107_8_8a_8b_leveler_band_ranges_and_bounds(self):
        # Positive: CR 107.8a bounded band [N1-N2] and CR 107.8b open band [N3+].
        mid = LevelerBandSpec(minimum_level=2, maximum_level=4, power=3, toughness=4, keywords=("Flying",))
        top = LevelerBandSpec(minimum_level=5, maximum_level=None, power=6, toughness=6, keywords=("Flying", "Trample"))
        bands = LevelerBandsSpec(bands=(mid, top))
        self.assertFalse(mid.permits(1))
        self.assertTrue(mid.permits(2))
        self.assertTrue(mid.permits(4))
        self.assertFalse(mid.permits(5))
        self.assertFalse(top.permits(4))
        self.assertTrue(top.permits(5))
        self.assertTrue(top.permits(12))
        # Negative: invalid level ranges and negative counters fail closed.
        for bad_min, bad_max in ((0, 2), (4, 2), (-1, 1)):
            with self.subTest(bad=(bad_min, bad_max)), self.assertRaises(LevelerBandError):
                LevelerBandSpec(minimum_level=bad_min, maximum_level=bad_max, power=1, toughness=1)
        with self.assertRaises(LevelerBandError):
            mid.permits(-1)
        # Interaction: overlapping bands are rejected by LevelerBandsSpec.
        self.assertEqual(2, len(bands.bands))
        with self.assertRaises(LevelerBandError):
            LevelerBandsSpec(bands=(mid, LevelerBandSpec(minimum_level=4, maximum_level=6, power=4, toughness=4)))

    # --- CR 116: Special Actions ---

    def test_b10w2_cr116_2c_stop_delayed_trigger_special_action(self):
        # Positive: player stops a delayed trigger as a special action even with a non-empty stack.
        host, _card, trigger, _grant = _make_granted_host()
        other = replace(trigger, trigger_id="other")
        host.state.delayed_triggers.append(other)
        ((_, offer),) = _granted_actions(host, "A").values()
        reply = {k: v for k, v in offer.to_dict().items() if k not in {"id", "action"}}
        commit_granted_special(host, seat="A", response=reply)
        self.assertFalse(trigger.active)
        self.assertTrue(other.active)
        # Negative: repeating the stopped action or acting with wrong seat fails closed.
        with self.assertRaises(GameRuleError):
            commit_granted_special(host, seat="A", response=reply)
        host.state.priority_player = "C"
        with self.assertRaises(GameRuleError):
            commit_granted_special(host, seat="C", response=reply)
        # Interaction: CR 116.3 priority is returned to the actor after the special action.
        host.turn_priority.complete_special_action.assert_called_once_with("A")

    def test_b10w2_cr116_2d_ignore_static_ability_special_action(self):
        # Positive: player pays to ignore a static effect for the turn (per-ability/payer/turn).
        host, _card, _trigger, grant = _make_granted_host()
        ignore_grant = replace(grant, kind=GrantedKind.IGNORE, generic=2, authority="tax")
        host.turn_priority.granted_special_permissions = lambda seat: (ignore_grant,)
        ((_, offer),) = _granted_actions(host, "A").values()
        reply = {k: v for k, v in offer.to_dict().items() if k not in {"id", "action"}}
        # Negative: unaffordable cost refuses action and does not invoke payment.
        host._cost_is_affordable.return_value = False
        with self.assertRaises(GameRuleError):
            commit_granted_special(host, seat="A", response=reply)
        host._pay_for_cost.assert_not_called()
        # Positive + interaction: affordable cost pays, marks ignored, and removes duplicate offer.
        host._cost_is_affordable.return_value = True
        commit_granted_special(host, seat="A", response=reply)
        host._pay_for_cost.assert_called_once_with("A", ignore_grant.requirements, {"auto_pay": True}, spend_context=None)
        self.assertTrue(ignore_grant.ignored(host.state))
        self.assertFalse(replace(ignore_grant, actor="C").ignored(host.state))
        self.assertFalse(replace(ignore_grant, authority="other").ignored(host.state))
        host.turn_priority.complete_special_action.assert_called_once_with("A")

    def test_b10w2_cr116_3_special_action_journal_and_priority_retention(self):
        # Positive: zone replacement journal selects the single matching card movement.
        selected = special_action_zone_selections(
            {"_mana_replacement_selections": {"zone.change:1:2:C1": ["repl-1"]}},
            card_ref="C1",
        )
        self.assertEqual(("repl-1",), selected)
        # Negative: unrelated event or ambiguous multiple movements fail closed.
        with self.assertRaises(GameRuleError):
            special_action_zone_selections(
                {"_mana_replacement_selections": {"zone.change:1:2:OTHER": ["repl-1"]}},
                card_ref="C1",
            )
        with self.assertRaises(GameRuleError):
            special_action_zone_selections(
                {"_mana_replacement_selections": {
                    "zone.change:1:2:C1": ["repl-1"],
                    "zone.change:1:3:C1": ["repl-2"],
                }},
                card_ref="C1",
            )
        # Interaction: priority returns to actor after special action completes.
        host, _card, _trigger, _grant = _make_granted_host()
        ((_, offer),) = _granted_actions(host, "A").values()
        reply = {k: v for k, v in offer.to_dict().items() if k not in {"id", "action"}}
        commit_granted_special(host, seat="A", response=reply)
        host.turn_priority.complete_special_action.assert_called_once_with("A")

    # --- CR 118: Costs ---

    def test_b10w2_cr118_8d_additional_costs_do_not_change_mana_value(self):
        # Positive: printed mana cost determines mana value regardless of additional costs.
        self.assertEqual(2.0, mana_value_of_cost("{1}{R}"))
        self.assertEqual(4.0, mana_value_of_cost("{1}{R}{X}", x_value=2))
        # Negative: negative or boolean X fails closed.
        for bad_x in (-1, True):
            with self.subTest(bad_x=bad_x), self.assertRaises(GameRuleError):
                mana_value_of_cost("{X}{R}", x_value=bad_x)
        # Interaction: base cost {1}{R} keeps MV=2 even when paired with hybrid/Phyrexian symbols.
        self.assertEqual(2.0, mana_value_of_cost("{R/W}{B/P}"))

    def test_b10w2_cr118_13a_hybrid_and_phyrexian_payment_choices_enumerated(self):
        # Positive: multi-way mana symbols expose every legal payment option before paying.
        self.assertEqual((("mana", "W"), ("mana", "U")), PrintedSymbol("W/U").complex_payment_choices())
        self.assertEqual((("generic", 2), ("mana", "B")), PrintedSymbol("2/B").complex_payment_choices())
        self.assertEqual((("mana", "G"), ("life", 2)), PrintedSymbol("G/P").complex_payment_choices())
        self.assertEqual((("mana", "W"), ("mana", "U"), ("life", 2)), PrintedSymbol("W/U/P").complex_payment_choices())
        # Negative: single-way symbols have no multi-way complex payment choice tuple.
        for simple in ("W", "U", "B", "R", "G", "C", "3", "X"):
            with self.subTest(simple=simple):
                self.assertEqual((), PrintedSymbol(simple).complex_payment_choices())
        # Interaction: invalid braced cost string fails closed.
        with self.assertRaises(ValueError):
            PrintedSymbol.parse_cost("{W/U}extra")

    def test_b10w2_cr106_12b_tap_mana_multiplier_descriptors_and_runtime_check(self):
        from quorune.semantic_runtime.action_permissions import ACTION_PERMISSION_EVENT, ActionPermissionKind
        from quorune.semantic_runtime.mana_spending import (
            LAND_MANA_REPLACEMENT_HANDLER,
            TAP_MANA_PRODUCTION_MULTIPLIERS,
            _is_tap_mana_multiplier_descriptor,
            has_tap_mana_multiplier_program,
            tap_mana_multiplier_handlers,
        )

        # Positive: double/triple/basic-triple and land-mana replacement handlers exist and cite CR 106.12b.
        handlers = tap_mana_multiplier_handlers()
        self.assertEqual(4, len(handlers))
        for handler in handlers:
            self.assertIn("106.12b", handler.rule_references)
        self.assertTrue(_is_tap_mana_multiplier_descriptor({"permission": ActionPermissionKind.DOUBLE_TAP_MANA.value}))
        self.assertTrue(_is_tap_mana_multiplier_descriptor({"permission": ActionPermissionKind.LAND_MANA_REPLACEMENT.value}))
        self.assertEqual(3, TAP_MANA_PRODUCTION_MULTIPLIERS[ActionPermissionKind.TRIPLE_TAP_MANA][1])
        self.assertEqual(LAND_MANA_REPLACEMENT_HANDLER, handlers[-1].handler_id)
        # Negative: unrelated or non-string permission descriptors are rejected.
        self.assertFalse(_is_tap_mana_multiplier_descriptor({"permission": "unrelated"}))
        self.assertFalse(_is_tap_mana_multiplier_descriptor({"permission": 123}))
        # Interaction: host detection reflects active battlefield permission programs only.
        host_with = SimpleNamespace(
            semantics=SimpleNamespace(
                programs_for_event=lambda ev: (SimpleNamespace(handlers=({"permission": ActionPermissionKind.DOUBLE_TAP_MANA.value},)),)
                if ev == ACTION_PERMISSION_EVENT else ()
            )
        )
        host_without = SimpleNamespace(semantics=SimpleNamespace(programs_for_event=lambda ev: ()))
        self.assertTrue(has_tap_mana_multiplier_program(host_with))
        self.assertFalse(has_tap_mana_multiplier_program(host_without))

    def test_b10w2_cr107_5_tap_symbol_parsed_as_activation_cost(self):
        from quorune.abilities import parse_activated_abilities

        # Positive: {T} sets tap_source=True on activated ability.
        tap_ab, = parse_activated_abilities(
            card_name="Tap Probe", oracle_text="{T}: Draw a card.", keywords=(),
        )
        self.assertTrue(tap_ab.tap_source)
        self.assertFalse(tap_ab.mana_ability)
        # Negative: ability without {T} has tap_source=False.
        no_tap, = parse_activated_abilities(
            card_name="No Tap Probe", oracle_text="{1}: Draw a card.", keywords=(),
        )
        self.assertFalse(no_tap.tap_source)
        # Interaction: {T}: Add {G}. is both a tap cost and a mana ability.
        mana_ab, = parse_activated_abilities(
            card_name="Elf Probe", oracle_text="{T}: Add {G}.", keywords=(),
        )
        self.assertTrue(mana_ab.tap_source)
        self.assertTrue(mana_ab.mana_ability)

    def test_b10w2_cr107_7_loyalty_symbol_costs_parsed_for_planeswalker(self):
        from quorune.abilities import parse_activated_abilities

        # Positive: [+1], [0], and [-2] parse with exact signed loyalty counter deltas.
        text = "+1: Draw a card.\n0: Scry 1.\n−2: Deal 2 damage to any target."
        abilities = parse_activated_abilities(
            card_name="Loyalty Probe", oracle_text=text, keywords=(),
        )
        self.assertEqual(3, len(abilities))
        self.assertEqual([1, 0, -2], [ab.loyalty_delta for ab in abilities])
        # Negative: non-loyalty activated ability has loyalty_delta=None and loyalty_x=False.
        plain, = parse_activated_abilities(
            card_name="Plain Probe", oracle_text="{2}: Draw a card.", keywords=(),
        )
        self.assertIsNone(plain.loyalty_delta)
        self.assertFalse(plain.loyalty_x)
        # Interaction: [-X] sets loyalty_x=True without a fixed integer delta.
        lx_ab, = parse_activated_abilities(
            card_name="Loyalty X Probe", oracle_text="−X: Deal X damage to any target.", keywords=(),
        )
        self.assertTrue(lx_ab.loyalty_x)

    def test_b10w2_cr107_15_saga_chapter_symbols_canonical_and_final(self):
        from quorune.saga_lifecycle import CurrentChapters, SagaLifecycleError

        # Positive: chapter symbols are unique positive integers with exact final chapter.
        chapters = CurrentChapters((1, 2, 3))
        self.assertEqual(3, chapters.final_chapter_number)
        self.assertFalse(chapters.is_final(1))
        self.assertTrue(chapters.is_final(3))
        # Negative: unsorted, duplicate, zero, or negative chapter symbols fail closed.
        for bad in ((2, 1), (1, 1, 2), (0, 1), (-1, 2)):
            with self.subTest(bad=bad), self.assertRaises(SagaLifecycleError):
                CurrentChapters(bad)
        # Interaction: non-int or zero queries to is_final return False safely.
        self.assertFalse(chapters.is_final(0))
        self.assertFalse(chapters.is_final(True))

    def test_b10w2_cr107_16_class_level_bars_and_capability_closure(self):
        from quorune.class_levels import (
            CLASS_LIFECYCLE_CAPABILITY_ID,
            CLASS_MECHANIC_ID,
            ClassLevelError,
            FixedClassLevelAbilitySpec,
        )
        from quorune.replacement.immutable import FrozenMap
        from quorune.rules.class_level_capability_shapes import class_level_node_capabilities

        # Positive: level 2 effect with exact mechanic ID grants class lifecycle capability.
        effect = {"op": "gain_class_level", "card": "$source.zone_object", "level": 2}
        self.assertEqual(
            (CLASS_LIFECYCLE_CAPABILITY_ID,),
            class_level_node_capabilities(
                effects=(effect,), target_schema=None, mechanic_ids=(CLASS_MECHANIC_ID,),
            ),
        )
        spec = FixedClassLevelAbilitySpec(
            ability_id="ab1", line_index=2, oracle_line="{1}{W}: Level 2",
            cost_text="{1}{W}", mana_cost=FrozenMap({"GENERIC": 1, "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0}),
            level=2,
        )
        self.assertEqual(2, spec.level)
        # Negative: missing mechanic ID, target schema, or invalid level fails closed.
        self.assertEqual(
            (),
            class_level_node_capabilities(effects=(effect,), target_schema=None, mechanic_ids=()),
        )
        self.assertEqual(
            (),
            class_level_node_capabilities(
                effects=({**effect, "level": 4},), target_schema=None, mechanic_ids=(CLASS_MECHANIC_ID,),
            ),
        )
        # Interaction: malformed ability ID is rejected by FixedClassLevelAbilitySpec.
        with self.assertRaises(ClassLevelError):
            FixedClassLevelAbilitySpec(
                ability_id="bad", line_index=2, oracle_line="{1}{W}: Level 2",
                cost_text="{1}{W}", mana_cost=spec.mana_cost, level=2,
            )


if __name__ == "__main__":
    unittest.main()
