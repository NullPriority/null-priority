"""CR 107.1a-b and 107.2 through the existing result owners."""
import json
from types import SimpleNamespace as Row
import unittest
from unittest.mock import patch

from quorune.effect_runtime.fractional_life import apply_fractional_life_loss
from quorune.errors import GameRuleError
from quorune.fixed_damage_set_model import PlayerDamageRelation
from quorune.fractional_quantity_model import HalfQuantitySpec
from quorune.life_total_setting_model import DOUBLE_TARGET_LIFE_KIND, LifeTotalValueSpec, plan_life_total_setting
from quorune.per_player_life_damage_model import BoundPerPlayerLifeDamage, PerPlayerLifeDamageSpec
from quorune.rules.fixed_stat_multipliers import FixedStatMultiplier, MultipliedStat
from quorune.semantic_runtime.per_player_life_damage import resolve_per_player_life_damage
from quorune.third_quantity_model import ThirdQuantitySpec


class EvaluatedAmountTests(unittest.TestCase):
    def test_odd_life_rounds_once_for_each_damage_recipient_and_replays(self):
        item = Row(controller="A", context={}, ref="spell")
        snapshot = Row(recipients=tuple(Row(ref=seat) for seat in "BCDA"))
        for direction, expected in (("up", [("B", 3), ("C", 2), ("A", 1)]),
                                    ("down", [("B", 2), ("C", 2)])):
            players = {seat: Row(life=life, hand=["private-id"])
                       for seat, life in zip("ABCD", (1, 5, 4, -2))}
            host = Row(state=Row(players=players))
            wire = PerPlayerLifeDamageSpec(HalfQuantitySpec(direction), PlayerDamageRelation.ALL).to_dict()
            with self.subTest(direction=direction), patch(
                "quorune.semantic_runtime.per_player_life_damage.snapshot_fixed_damage_set",
                return_value=snapshot,
            ):
                result = resolve_per_player_life_damage(host, wire, item)
                bound = BoundPerPlayerLifeDamage.from_dict(result)
                self.assertEqual(expected, [(row.ref, row.amount) for row in bound.recipients])
                saved = json.dumps(result)
                self.assertNotIn("private-id", saved)
                players["B"].life = 19
                self.assertEqual(result, resolve_per_player_life_damage(host, json.loads(saved), item))
                with self.assertRaises(ValueError):
                    resolve_per_player_life_damage(host, json.loads(saved), Row(controller="B"))

    def test_fractional_life_loss_uses_the_same_direction_and_rejects_omission(self):
        from test_life_effect_runtime import _Host

        for rounding, loss in (("up", 3), ("down", 2)):
            host = _Host()
            host.state.players["B"].life = 5
            effect = {"op": "lose_life", "player": "B", "amount": HalfQuantitySpec(rounding).to_dict()}
            arguments = {"actor": "A", "operation": "lose_life", "reason": "half-life"}
            bad = json.loads(json.dumps(effect))
            del bad["amount"]["rounding"]
            with self.assertRaises(GameRuleError):
                apply_fractional_life_loss(host, bad, **arguments)
            self.assertEqual((5, [], []), (host.state.players["B"].life, host.logs, host.semantic_events))
            self.assertEqual(loss, apply_fractional_life_loss(host, effect, **arguments))
            self.assertEqual(5 - loss, host.state.players["B"].life)
            self.assertEqual(40, host.state.players["A"].life)
            self.assertEqual(40, host.state.players["C"].life)

    def test_fraction_models_keep_exact_large_values_and_distinct_wire_formats(self):
        magnitude = 2**135 + 7
        for model, divisor in ((HalfQuantitySpec, 2), (ThirdQuantitySpec, 3)):
            for direction, increment in (("down", 0), ("up", 1)):
                fraction = model(direction)
                with self.subTest(model=model, direction=direction):
                    self.assertEqual(magnitude + increment, fraction.amount(divisor * magnitude + 1))
                    self.assertEqual(magnitude, fraction.amount(divisor * magnitude))
                    self.assertEqual(0, fraction.amount(-5))
                    self.assertEqual(0, fraction.amount(0))
                    for bad in (None, True, 2.0, 2.5, "5"):
                        with self.assertRaises(ValueError):
                            fraction.amount(bad)
                    for bad in ({"rounding": None}, {"rounding": "nearest"}, {"divisor": True},
                                {"divisor": 5 - divisor}, {"schema_version": 1.0}):
                        with self.assertRaises(ValueError):
                            model.from_dict(fraction.to_dict() | bad)
        with self.assertRaises(ValueError):
            HalfQuantitySpec.from_dict(ThirdQuantitySpec("up").to_dict())
        with self.assertRaises(ValueError):
            ThirdQuantitySpec.from_dict(HalfQuantitySpec("down").to_dict())

    def test_multiplier_uses_signed_deltas_even_if_the_other_stat_is_absent(self):
        for stat, factor, expected in (
            (MultipliedStat.POWER, 2, (-4, -3)),
            (MultipliedStat.TOUGHNESS, 3, (-2, -9)),
            (MultipliedStat.BOTH, 3, (-6, -9)),
        ):
            spec = FixedStatMultiplier(factor, stat)
            with self.subTest(stat=stat, factor=factor):
                dp, dt = spec.delta(-2, -3)
                self.assertEqual(expected, (-2 + dp, -3 + dt))
                self.assertEqual((0, 0), spec.delta(None, None))
                for invalid in (False, 0.0, 2.5, "0", "*"):
                    with self.assertRaises(ValueError):
                        spec.delta(invalid, 4)
                    with self.assertRaises(ValueError):
                        spec.delta(4, invalid)
        both = FixedStatMultiplier(2, MultipliedStat.BOTH)
        self.assertEqual((0, 2), both.delta(None, 2))
        self.assertEqual((-2, 0), both.delta(-2, None))
        self.assertEqual((2**140, -(2**140)), both.delta(2**140, -(2**140)))

    def test_negative_life_controls_lowest_setting_and_doubles_without_clamp(self):
        life = {"A": -2, "B": -5, "C": 0, "D": 4}
        seats = tuple(life)
        for kind, expected in (
            ("lowest", (-5, -5, -5, -5)),
            ("highest", (4, 4, 4, 4)),
            (DOUBLE_TARGET_LIFE_KIND, (-4, -10, 0, 8)),
            ("starting_half_rounded_up", (3, 3, 3, 3)),
        ):
            with self.subTest(kind=kind):
                plan = plan_life_total_setting(LifeTotalValueSpec(kind), seats, life, starting_life=5)
                self.assertEqual(seats, tuple(change.player for change in plan))
                self.assertEqual(expected, tuple(change.requested_total for change in plan))
                self.assertEqual(expected, tuple(life[change.player] + change.delta for change in plan))
        self.assertEqual({"A": -2, "B": -5, "C": 0, "D": 4}, life)
        with self.assertRaises(ValueError):
            plan_life_total_setting(LifeTotalValueSpec("lowest"), seats, life | {"A": False}, starting_life=5)

    def test_unknown_star_subexpression_keeps_the_known_term_through_layer_input(self):
        from quorune.characteristic_evaluation import _base_characteristic_state

        card = Row(shared_type_doors=None, printed_name="Variable", controller="A")
        data = {"type_line": "Creature", "power": "*+2", "toughness": "*-1"}
        before = _base_characteristic_state(card, data, resolve_undefined_stats=False)
        self.assertEqual((None, None), (before.power, before.toughness))
        resolved = _base_characteristic_state(card, data)
        self.assertEqual((2, -1), (resolved.power, resolved.toughness))
        self.assertEqual((2, -1), FixedStatMultiplier(2, MultipliedStat.BOTH).delta(
            resolved.power, resolved.toughness,
        ))
        self.assertEqual(0, HalfQuantitySpec("up").amount(resolved.toughness))


class SignedPowerReplayTests(unittest.TestCase):
    def test_two_real_doublings_keep_negative_power_across_reload(self):
        from test_power_toughness_switch import PowerToughnessSwitchRuntimeTests as Fixture

        Fixture.setUpClass()
        self.addCleanup(Fixture.tearDownClass)
        game = Fixture()
        session = game.session(1071002)
        creature = game.add(session.engine, "Char-Rumbler", seat="B", ref="cr107-target")
        spells = [
            game.add(session.engine, "Unleash Fury", zone="hand", ref=f"cr107-double-{n}")
            for n in range(2)
        ]
        private = game.add(session.engine, "Generic Bound Growth", seat="D", zone="hand", ref="cr107-private")
        game.fund(session, {"C": 2, "R": 2})
        self.assertEqual((-1, 3), game.stats(session, creature))
        for spell, expected in zip(spells, (-2, -4)):
            game.cast(session, "A", spell, [creature.ref])
            session = game.replay(session, load=True)
            self.assertIsNone(game.resolve(session))
            self.assertEqual((expected, 3), game.stats(session, creature))
            self.assertNotIn(private.ref, json.dumps(session.packet("pilot:A", full=True)))
        restored = game.replay(session, load=True)
        self.assertEqual((-4, 3), game.stats(restored, creature))


class SealedFractionTests(unittest.TestCase):
    def test_entry_and_cast_versions_use_only_their_own_sealed_x(self):
        from quorune.entry_x_amount_model import EntryXAmountSpec
        from quorune.query_effect_amount_model import CAST_X_HALF_LIFE_DRAW_VERSION, CastXAmountSpec
        from quorune.ravenous_model import ENTRY_X_FIELD, EntryXInformation
        from quorune.semantic_runtime.values import resolve_semantic_value

        cast = CastXAmountSpec(schema_version=CAST_X_HALF_LIFE_DRAW_VERSION).to_dict()
        food = EntryXAmountSpec(schema_version=2).to_dict()
        draw = EntryXAmountSpec(schema_version=3).to_dict()
        unrounded = EntryXAmountSpec(coefficient=-1).to_dict()
        for amount, up, down in ((0, 0, 0), (5, 3, 2), (2**110 + 1, 2**109 + 1, 2**109)):
            facts = EntryXInformation("object", "object@1", amount)
            entry = Row(source_object_id="object", x_value=101, context={
                "event": "permanent.enter", "source_logical_object_id": "object@1", ENTRY_X_FIELD: facts.to_dict(),
            })
            trigger = Row(source_object_id="object", kind="triggered_ability", x_value=amount, context={
                "event": "spell.cast", "has_x_cost": True, "object_id": "object",
            })
            with self.subTest(amount=amount):
                self.assertEqual(up, resolve_semantic_value(None, food, entry))
                self.assertEqual(down, resolve_semantic_value(None, draw, entry))
                self.assertEqual(-amount, resolve_semantic_value(None, unrounded, entry))
                self.assertEqual(down, resolve_semantic_value(None, cast, trigger))
                trigger.context = json.loads(json.dumps(trigger.context))
                self.assertEqual(down, resolve_semantic_value(None, cast, trigger))
                entry.context["source_logical_object_id"] = "object@2"
                with self.assertRaises(ValueError):
                    resolve_semantic_value(None, food, entry)
                trigger.context["object_id"] = "other"
                with self.assertRaises(ValueError):
                    resolve_semantic_value(None, cast, trigger)

    def test_half_instructions_cannot_round_a_malformed_declaration_into_an_integer(self):
        from quorune.entry_x_amount_model import EntryXAmountSpec, resolve_entry_x_amount
        from quorune.ravenous_model import ENTRY_X_FIELD, EntryXInformation
        from quorune.rules.cast_x_half_life_draw import resolve_cast_x_half_life_draw_amount

        facts = EntryXInformation("object", "object@1", 5).to_dict()
        food = EntryXAmountSpec(schema_version=2).to_dict()
        for invalid in (True, 2.0, 2.5, -1, None, "5"):
            entry = Row(source_object_id="object", context={
                "event": "permanent.enter", "source_logical_object_id": "object@1",
                ENTRY_X_FIELD: facts | {"amount": invalid},
            })
            trigger = Row(source_object_id="object", kind="triggered_ability", x_value=invalid, context={
                "event": "spell.cast", "has_x_cost": True, "object_id": "object",
            })
            with self.subTest(value=invalid):
                with self.assertRaises(ValueError):
                    resolve_entry_x_amount(food, entry)
                with self.assertRaises(ValueError):
                    resolve_cast_x_half_life_draw_amount(trigger)
        entry.context[ENTRY_X_FIELD] = facts
        with self.assertRaises(ValueError):
            resolve_entry_x_amount(food | {"rounding": "down"}, entry)

    def test_prevention_draw_rejects_coercion_and_seals_the_original_pair(self):
        from quorune.rules.combat_prevention_draw import DRAW_FIELD, record_prevention_draw

        event = Row(event_id="damage:1")
        base = {"combat": True, "source_controller": "A", "target_kind": "player",
                "target": "B", "unpreventable": True}
        for raw, available in ((2.5, 2), (2.0, 2), (True, 1), ("5", 5), (-2, -2), (5, 4), (5, 5.0), (None, 0)):
            payload = base | {"amount": raw}
            with self.subTest(raw=raw, available=available), self.assertRaises(ValueError):
                record_prevention_draw(event, payload, available, "shield")
            self.assertEqual(base | {"amount": raw}, payload)
        payload = base | {"amount": 1}
        record_prevention_draw(event, payload, 1, "shield")
        self.assertNotIn(DRAW_FIELD, payload)
        payload["amount"] = 5
        record_prevention_draw(event, payload, 5, "shield")
        payload["amount"] = 0
        self.assertEqual([{"event": "damage:1", "effect": "shield", "players": ["A", "B"], "cards": 2}],
                         json.loads(json.dumps(payload))[DRAW_FIELD])

    def test_prevention_adapter_checks_raw_input_before_writing_draw_or_damage(self):
        from quorune.replacement import PreventAmount, ReplacementEffectError
        from quorune.replacement.application import _apply_operation
        from quorune.rules.combat_prevention_draw import DRAW_FIELD

        event = Row(event_id="damage:1", kind="damage")
        base = {"combat": True, "source_controller": "C", "target_kind": "player", "target": "D"}
        operation = PreventAmount(schema_version=4, draw_for_combat_players=True)
        for raw in (True, False, -0.5, 5.5, 5.0, "5"):
            payload = base | {"amount": raw}
            before = json.dumps(payload)
            with self.subTest(raw=raw), self.assertRaises(ReplacementEffectError):
                _apply_operation(event, payload, [], None, operation, effect_id="combat")
            self.assertEqual(before, json.dumps(payload))
        for forbidden in (False, True):
            payload = base | {"amount": 5, "unpreventable": forbidden}
            _apply_operation(event, payload, [], None, operation, effect_id="combat")
            self.assertEqual((5, 0) if forbidden else (0, 5), (payload["amount"], payload["prevented"]))
            instruction, = payload[DRAW_FIELD]
            self.assertEqual((["C", "D"], 2), (instruction["players"], instruction["cards"]))

    def test_apnap_rounding_is_per_seat_and_sealed_counts_survive_reload(self):
        from quorune.selection.fractional_counts import apnap_required_count, seal_fractional_counts

        domains = {seat: [f"{seat}{n}" for n in range(count)] for seat, count in zip("BCDA", (5, 0, 1, 6))}
        host = Row(_choice_options=lambda seat, effect: list(domains[seat]))
        for fraction, expected in ((HalfQuantitySpec("up"), [3, 0, 1, 3]),
                                   (HalfQuantitySpec("down"), [2, 0, 0, 3]),
                                   (ThirdQuantitySpec("up"), [2, 0, 1, 2])):
            state = {"player_order": list(domains), "effect": {
                "then": "discard", "zone": "hand", "hidden": True, "players": "all",
                "count": fraction.to_dict(),
            }}
            seal_fractional_counts(host, state)
            resumed = json.loads(json.dumps(state))
            self.assertEqual(expected, [
                apnap_required_count(resumed, seat, domains[seat]) for seat in resumed["player_order"]
            ])
            with self.assertRaises(GameRuleError):
                apnap_required_count(resumed, "B", list(reversed(domains["B"])))
            resumed["fractional_counts"]["B"] = float(expected[0])
            with self.assertRaises(GameRuleError):
                apnap_required_count(resumed, "B", domains["B"])
            self.assertIs(type(state["fractional_counts"]["B"]), int)
