"""Focused Rule-Close-2 conformance tests for CR 107.3f, 107.3j, 109.2c, and 208.2b.

Every test method is uniquely prefixed ``test_rc2_``.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace
import unittest

from common import load_assets, make_session
from quorune.activation_mana_cost import ActivationManaCostOption, current_activation_mana_options
from quorune.characteristic_evaluation import _base_characteristic_state, evaluate_card_characteristics
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousOperation,
    Layer,
)
from quorune.damage_modifier_state import (
    DamageModifierDuration,
    DamagePreventionShield,
    DamageSubject,
    PreventionMode,
)
from quorune.damage_prevention_creation import DamageSourceReferences
from quorune.damage_source import REPRESENTED_DAMAGE_SOURCE_ZONES
from quorune.errors import GameRuleError
from quorune.model import DelayedTrigger, StackItem
from quorune.replacement.immutable import FrozenMap
from quorune.rules.casting_additional_costs import CostXBinding, valid_announced_x
from quorune.rules.cross_zone_characteristics import project_live_stats
from quorune.rules.stack_controller_payment_cost import referenced_cost_x
from quorune.rules.symbol_mana_value import mana_value_of_cost
from native_database_fixture import native_database_teardown


class _MinimalManaHost:
    def __init__(self) -> None:
        self.state = SimpleNamespace(
            cards={},
            players={"A": SimpleNamespace(zones={"battlefield": []})},
        )


def _dummy_option(option_id: str, generic: int, colored: dict[str, int] | None = None) -> ActivationManaCostOption:
    reqs = {"GENERIC": generic}
    if colored:
        reqs.update(colored)
    return ActivationManaCostOption(option_id, FrozenMap(reqs))


class RulesRc2Matrix4Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _new_session(self, seed: int = 20261219):
        return make_session(self.db, self.mishra, self.zimone, seed=seed)

    def _first_card_matching(self, session, seat: str, predicate, *, zone: str = "library"):
        for oid in list(session.state.players[seat].zones[zone]):
            card = session.state.cards[oid]
            rec = self.db.lookup(card.printed_name)
            if predicate(rec):
                return card, rec
        raise AssertionError(f"No matching card found in {seat}'s {zone}")

    # ------------------------------------------------------------------
    # CR 107.3f: X in text not in a cost; choosing/validating X
    # ------------------------------------------------------------------
    def test_rc2_cr107_3f_uncosted_x_scalar_and_mana_value_semantics(self) -> None:
        # Positive: explicit X values evaluate cleanly for {X} costs, defaulting to 0.
        self.assertEqual(1.0, mana_value_of_cost("{X}{R}"))
        self.assertEqual(4.0, mana_value_of_cost("{X}{R}", x_value=3))
        self.assertEqual(5.0, mana_value_of_cost("{X}{X}{U}", x_value=2))
        self.assertTrue(valid_announced_x(0))
        self.assertTrue(valid_announced_x(4))
        self.assertTrue(valid_announced_x(2, minimum=2))

        # Positive: CostXBinding keeps omission (None) distinct from an explicit choice of 0.
        omitted = CostXBinding(value=None)
        zero = CostXBinding(value=0)
        self.assertIsNone(omitted.value)
        self.assertEqual(0, zero.value)
        self.assertNotEqual(omitted, zero)

        # Positive: live StackItem announced X is read back cleanly for spell, copy, and activated ability.
        session = self._new_session(10730601)
        engine = session.engine
        card, _ = self._first_card_matching(session, "A", lambda r: "Instant" in (r.type_line or "") or "Sorcery" in (r.type_line or ""))
        moved = replace(card, zone="stack")
        session.state.cards[moved.object_id] = moved
        for kind, chosen in (("spell", 3), ("spell_copy", 5), ("activated_ability", 0)):
            item = StackItem(
                stack_id=f"s:{kind}",
                ref=f"stk:{kind}",
                kind=kind,
                controller="A",
                source_object_id=moved.object_id,
                card_object_id=moved.object_id if kind != "activated_ability" else None,
                label=moved.printed_name,
                x_value=chosen,
            )
            session.state.stack = [item]
            self.assertEqual(chosen, referenced_cost_x(engine, ref=item.ref, stack_id=item.stack_id))

        # Negative: invalid X inputs and malformed costs fail closed.
        for bad_x in (-1, True, False, 1.5, "2", None):
            with self.subTest(bad_x=bad_x):
                with self.assertRaises(GameRuleError):
                    mana_value_of_cost("{X}{R}", x_value=bad_x)  # type: ignore[arg-type]
                self.assertFalse(valid_announced_x(bad_x))
        self.assertFalse(valid_announced_x(1, minimum=2))
        with self.assertRaises(GameRuleError):
            mana_value_of_cost("not-a-cost", x_value=1)

        # Negative: non-spell/non-ability stack item or invalid x_value fails closed in referenced_cost_x.
        bad_item = StackItem(
            stack_id="s:trig",
            ref="stk:trig",
            kind="triggered_ability",
            controller="A",
            source_object_id=moved.object_id,
            card_object_id=None,
            label="Trigger",
            x_value=2,
        )
        session.state.stack = [bad_item]
        with self.assertRaises(ValueError):
            referenced_cost_x(engine, ref=bad_item.ref, stack_id=bad_item.stack_id)

        # Interaction: a cost without {X} is invariant to x_value while an {X} cost scales strictly.
        self.assertEqual(3.0, mana_value_of_cost("{2}{U}", x_value=0))
        self.assertEqual(3.0, mana_value_of_cost("{2}{U}", x_value=7))
        self.assertEqual(2.0, mana_value_of_cost("{X}{1}{U}", x_value=0))
        self.assertEqual(9.0, mana_value_of_cost("{X}{1}{U}", x_value=7))

    # ------------------------------------------------------------------
    # CR 107.3j: Gained ability X is its own defined value or 0
    # ------------------------------------------------------------------
    def test_rc2_cr107_3j_gained_ability_x_is_isolated_and_defaults_to_zero(self) -> None:
        host = _MinimalManaHost()
        base_opt = _dummy_option("opt:0", 1, {"R": 1})

        # Positive: an ability defining X (announced_x_symbols=1) adds its own announced_x.
        x_ability = SimpleNamespace(
            mana_cost_options=(base_opt,),
            announced_x_symbols=1,
            power_up=None,
        )
        priced_x = current_activation_mana_options(host, "A", x_ability, announced_x=3)
        self.assertEqual(4, priced_x[0].requirements["GENERIC"])
        self.assertEqual(1, priced_x[0].requirements["R"])
        # Base option is not mutated.
        self.assertEqual(1, base_opt.requirements["GENERIC"])

        # Positive: an ability that does NOT define X ignores any ambient announced_x (treated as 0).
        gained_no_x = SimpleNamespace(
            mana_cost_options=(base_opt,),
            announced_x_symbols=None,
            power_up=None,
        )
        priced_no_x = current_activation_mana_options(host, "A", gained_no_x, announced_x=5)
        self.assertEqual(1, priced_no_x[0].requirements["GENERIC"])
        self.assertEqual(1, priced_no_x[0].requirements["R"])

        # Negative: zero announced_x leaves {X} ability at its base generic cost (no negative or leaked value).
        priced_zero = current_activation_mana_options(host, "A", x_ability, announced_x=0)
        self.assertEqual(1, priced_zero[0].requirements["GENERIC"])

        # Negative: a cost without {X} is unaffected by any caller-supplied x_value.
        self.assertEqual(2.0, mana_value_of_cost("{1}{R}", x_value=5))
        # A cost with {X} whose ability did not define X uses 0.
        self.assertEqual(1.0, mana_value_of_cost("{X}{G}", x_value=0))

        # Interaction: two abilities on the same object (one with {X}, one gained with {X}{X})
        # evaluate completely independently — exception to CR 107.3i.
        gained_double_x = SimpleNamespace(
            mana_cost_options=(_dummy_option("opt:double", 0, {"U": 1}),),
            announced_x_symbols=2,
            power_up=None,
        )
        host_res = current_activation_mana_options(host, "A", x_ability, announced_x=1)
        gained_res = current_activation_mana_options(host, "A", gained_double_x, announced_x=3)
        self.assertEqual(2, host_res[0].requirements["GENERIC"])
        self.assertEqual(6, gained_res[0].requirements["GENERIC"])
        # Default (undefined) X on the gained ability resolves to 0.
        gained_default = current_activation_mana_options(host, "A", gained_double_x)
        self.assertEqual(0, gained_default[0].requirements["GENERIC"])

    # ------------------------------------------------------------------
    # CR 109.2c: "source" matches sources across any zone
    # ------------------------------------------------------------------
    def test_rc2_cr109_2c_source_description_matches_sources_across_zones(self) -> None:
        session = self._new_session(10920301)
        engine = session.engine
        state = session.state

        # Verify represented damage source zones cover battlefield, command, exile, graveyard, stack.
        self.assertEqual(
            {"battlefield", "command", "exile", "graveyard", "stack"},
            set(REPRESENTED_DAMAGE_SOURCE_ZONES),
        )

        # Prepare objects in distinct zones.
        bf_raw, _ = self._first_card_matching(session, "A", lambda r: "Creature" in (r.type_line or ""))
        bf_card = engine.move_card(bf_raw.object_id, "battlefield", controller="A", log=False)

        gy_raw, _ = self._first_card_matching(session, "A", lambda r: "Creature" in (r.type_line or ""))
        gy_card = engine.move_card(gy_raw.object_id, "graveyard", controller="A", log=False)

        ex_raw, _ = self._first_card_matching(session, "A", lambda r: "Artifact" in (r.type_line or "") or "Creature" in (r.type_line or ""))
        ex_card = engine.move_card(ex_raw.object_id, "exile", controller="A", log=False)

        unreferenced_gy_raw, _ = self._first_card_matching(session, "B", lambda r: "Creature" in (r.type_line or ""))
        unreferenced_gy = engine.move_card(unreferenced_gy_raw.object_id, "graveyard", controller="B", log=False)

        hidden_hand_raw, _ = self._first_card_matching(session, "A", lambda r: True)
        hidden_hand = engine.move_card(hidden_hand_raw.object_id, "hand", controller="A", log=False)

        revealed_hand_raw, _ = self._first_card_matching(session, "A", lambda r: True)
        revealed_hand = engine.move_card(revealed_hand_raw.object_id, "hand", controller="A", log=False)
        all_seats = set(state.players.keys())
        revealed_hand.known_to = set(all_seats)
        revealed_hand.revealed_to = set(all_seats)

        stack_raw, _ = self._first_card_matching(session, "A", lambda r: "Instant" in (r.type_line or "") or "Sorcery" in (r.type_line or ""))
        stack_card = replace(stack_raw, zone="stack")
        state.cards[stack_card.object_id] = stack_card
        stack_item = StackItem(
            stack_id="s:1092c",
            ref="stk:1092c",
            kind="spell",
            controller="A",
            source_object_id=stack_card.object_id,
            card_object_id=stack_card.object_id,
            label=stack_card.printed_name,
            referred_object_ids=(gy_card.object_id, revealed_hand.object_id),
        )
        state.stack = [stack_item]

        # Delayed trigger references the exiled object.
        state.delayed_triggers.append(
            DelayedTrigger(
                trigger_id="dt:1092c",
                ref="dt:1092c",
                controller="A",
                label="Exiled source trigger",
                source_object_id=ex_card.object_id,
                event_kind="upkeep",
                condition={},
                stack_template={},
                active=True,
                referred_object_ids=[],
            )
        )

        # Positive: battlefield, stack (via spell ref), referenced graveyard, referenced exile,
        # and publicly known+revealed referenced hand card are all permitted.
        refs = DamageSourceReferences.collect(state)
        self.assertTrue(refs.permits(bf_card, bf_card.ref))
        self.assertTrue(refs.permits(stack_card, stack_item.ref))
        self.assertTrue(refs.permits(gy_card, gy_card.ref))
        self.assertTrue(refs.permits(ex_card, ex_card.ref))
        self.assertTrue(refs.permits(revealed_hand, revealed_hand.ref))

        # Negative: unreferenced graveyard card and unrevealed hand card are rejected.
        self.assertFalse(refs.permits(unreferenced_gy, unreferenced_gy.ref))
        self.assertFalse(refs.permits(hidden_hand, hidden_hand.ref))

        # Negative: phased-out permanent is rejected even on the battlefield.
        bf_card.phased_out = True
        try:
            self.assertFalse(refs.permits(bf_card, bf_card.ref))
        finally:
            bf_card.phased_out = False

        # Negative: face-down object in exile is rejected even if referenced by a delayed trigger.
        ex_card.face_down = True
        try:
            self.assertFalse(refs.permits(ex_card, ex_card.ref))
        finally:
            ex_card.face_down = False

        # Negative: stale incarnation (mismatched logical_object_id) on a prevention shield is NOT permitted.
        stale_subject = DamageSubject(
            ref=unreferenced_gy.ref,
            kind="permanent",
            controller="B",
            object_id=unreferenced_gy.object_id,
            logical_object_id="stale-logical-id",
            owner="B",
        )
        state.damage_prevention_shields.append(
            DamagePreventionShield(
                shield_id="sh:stale",
                source_id=bf_card.object_id,
                controller="A",
                subject=stale_subject,
                mode=PreventionMode.ALL,
                remaining=None,
                duration=DamageModifierDuration.UNTIL_END_OF_TURN,
                created_turn_sequence=state.turn_sequence,
            )
        )
        refs_after_stale = DamageSourceReferences.collect(state)
        self.assertFalse(refs_after_stale.permits(unreferenced_gy, unreferenced_gy.ref))

        # Interaction: live engine helper _semantic_choice_damage_source_candidates returns the exact legally known universe.
        def _view(card, ref):
            return SimpleNamespace(
                ref=ref,
                object_id=card.object_id,
                logical_object_id=card.logical_object_id,
                zone=card.zone,
                known_to_actor=True,
            )

        views = (
            _view(bf_card, bf_card.ref),
            _view(stack_card, stack_item.ref),
            _view(gy_card, gy_card.ref),
            _view(ex_card, ex_card.ref),
            _view(unreferenced_gy, unreferenced_gy.ref),
            _view(hidden_hand, hidden_hand.ref),
        )
        known = engine._semantic_choice_damage_source_candidates("A", views)
        self.assertIn(bf_card.ref, known)
        self.assertIn(stack_item.ref, known)
        self.assertIn(gy_card.ref, known)
        self.assertIn(ex_card.ref, known)
        self.assertNotIn(unreferenced_gy.ref, known)
        self.assertNotIn(hidden_hand.ref, known)

    # ------------------------------------------------------------------
    # CR 208.2b: Entry / turn-face-up P/T replacement copiable values
    # and off-battlefield 0 default
    # ------------------------------------------------------------------
    def test_rc2_cr208_2b_entry_pt_copiable_values_and_off_battlefield_zero(self) -> None:
        session = self._new_session(20820201)
        engine = session.engine

        # Positive: creature with copy_overrides P/T (as chosen on entry) sets Layer 1 copiable values.
        raw_card, raw_rec = self._first_card_matching(session, "A", lambda r: "Creature" in (r.type_line or ""))
        bf_card = engine.move_card(raw_card.object_id, "battlefield", controller="A", log=False)
        bf_card.annotations["copy_overrides"] = {"power": "5", "toughness": "4"}
        base_data = {
            "name": raw_rec.name,
            "type_line": raw_rec.type_line,
            "mana_cost": raw_rec.mana_cost or "",
            "mana_value": raw_rec.mana_value or 0.0,
            "oracle_text": "",
            "power": "*",
            "toughness": "*",
            "colors": list(raw_rec.colors),
            "keywords": [],
        }
        evaluated = evaluate_card_characteristics(bf_card, base_data)
        self.assertEqual("5", str(evaluated["power"]))
        self.assertEqual("4", str(evaluated["toughness"]))

        # Positive: off the battlefield, undefined '*' P/T defaults to 0 via _base_characteristic_state
        # without mutating printed card data (CR 208.2b).
        for zone in ("hand", "graveyard", "exile", "library", "stack"):
            off_card = replace(bf_card, zone=zone, annotations={})
            star_row = dict(base_data)
            off_state = _base_characteristic_state(off_card, star_row, resolve_undefined_stats=True)
            self.assertEqual((0, 0), (off_state.power, off_state.toughness), msg=f"zone={zone}")
            self.assertEqual("*", star_row["power"], msg=f"zone={zone}")
            self.assertEqual("*", star_row["toughness"], msg=f"zone={zone}")

        # Positive: project_live_stats fills missing creature P/T with "0" / 0.
        missing_creature = {"type_line": "Creature — Elemental", "power": None, "toughness": None, "base_power": None, "base_toughness": None}
        project_live_stats("graveyard", missing_creature)
        self.assertEqual("0", missing_creature["power"])
        self.assertEqual("0", missing_creature["toughness"])
        self.assertEqual(0, missing_creature["base_power"])
        self.assertEqual(0, missing_creature["base_toughness"])

        # Negative: noncreature object with no printed P/T stays None (never becomes 0/0).
        noncreature = {"type_line": "Artifact", "power": None, "toughness": None, "base_power": None, "base_toughness": None}
        project_live_stats("battlefield", noncreature)
        self.assertIsNone(noncreature["power"])
        self.assertIsNone(noncreature["toughness"])
        self.assertIsNone(noncreature["base_power"])
        self.assertIsNone(noncreature["base_toughness"])

        # Negative: non-numeric P/T in copy_overrides is ignored cleanly rather than corrupting stats.
        bad_override_card = replace(bf_card, annotations={"copy_overrides": {"power": "not-a-number", "toughness": "4"}})
        bad_eval = evaluate_card_characteristics(bad_override_card, base_data)
        self.assertEqual("0", str(bad_eval["power"]))
        self.assertEqual("4", str(bad_eval["toughness"]))

        # Interaction: Layer 1 copiable values (5/4) remain distinct from Layer 7c (+2/+2) boost.
        boost = ContinuousEffect(
            effect_id="eff:plus2",
            source_id=bf_card.object_id,
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7c",
            timestamp=10,
            operations=(ContinuousOperation(op="modify_power_toughness", value=(2, 2)),),
        )
        boosted_eval = evaluate_card_characteristics(bf_card, base_data, runtime_effects=(boost,))
        self.assertEqual("7", str(boosted_eval["power"]))
        self.assertEqual("6", str(boosted_eval["toughness"]))
        # Copying only up to Layer.COPY yields the copiable 5/4 (CR 707.2 / CR 208.2b), not 7/6.
        copy_only = evaluate_card_characteristics(bf_card, base_data, runtime_effects=(boost,), maximum_layer=Layer.COPY)
        self.assertEqual("5", str(copy_only["power"]))
        self.assertEqual("4", str(copy_only["toughness"]))

        # Interaction: turning face up exposes the chosen copy_overrides P/T (3/7).
        turned_up_card = replace(bf_card, face_down=False, annotations={"copy_overrides": {"power": "3", "toughness": "7"}})
        turned_up_eval = evaluate_card_characteristics(turned_up_card, base_data, maximum_layer=Layer.COPY)
        self.assertEqual("3", str(turned_up_eval["power"]))
        self.assertEqual("7", str(turned_up_eval["toughness"]))


if __name__ == "__main__":
    unittest.main()
