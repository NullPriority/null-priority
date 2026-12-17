"""CR 801.13, November 2026. Exercise the actual replacement batch and journal."""

from dataclasses import replace
from types import SimpleNamespace
import unittest

from quorune.damage_modifier_state import (
    DamageModifierDuration, DamagePreventionShield, DamageSubject, PreventionMode,
)
from quorune.damage_prevention import _shield_replacement_effect
from quorune.damage_prevention_scope import DamagePreventionScope
from quorune.damage_source import DamageSourceSnapshot
from quorune.damage_values import DamageProposal, DamageRecipientSnapshot
from quorune.replacement.model import (
    ReplacementClass, ReplacementEffect, ReplacementEffectError, ReplacementEventBatch,
)
from quorune.replacement.operations import RedirectDamage, ReplacementOperationError, operation_from_dict
from quorune.replacement.ordering import advance_replacement_batch, resolve_replacement_batch
from quorune.rules.first_combat_outcomes import seal_combat_source_power
from quorune.rules.influence_snapshot import InfluenceSnapshot


class InfluenceReplacementTests(unittest.TestCase):
    seats = ("A", "B", "C", "D")

    def batch(self, source="A", target="B", *, shields=(), amount=5, seats=None, combat=False):
        order = seats or self.seats
        state = SimpleNamespace(
            influence_snapshot=InfluenceSnapshot(order, (1,) * len(order)),
            damage_prevention_shields=shields,
        )
        hit = DamageProposal(
            "hit", DamageSourceSnapshot("spell", "s", "s@1", source, source),
            DamageRecipientSnapshot(target, "player", target), amount, combat, "test",
        )
        event = seal_combat_source_power(SimpleNamespace(state=state), hit.event())
        return ReplacementEventBatch("batch", (event,), order)

    def redirect(self, controller, maximum=3):
        return ReplacementEffect(
            "redirect", "redirector", "damage", ReplacementClass.OTHER,
            conditions={"target_kind": {"eq": "player"}, "target": {"eq": "B"},
                        "amount": {"gt": 0}},
            operations=(RedirectDamage(
                "creature", "permanent", controller, "c", "c@1", "B",
                target_types=("creature",), maximum_damage=maximum,
            ),),
        )

    def resolve(self, batch, *effects):
        before = batch.to_dict()
        progress = advance_replacement_batch(batch, effects)
        self.assertIsNone(progress.pending)
        result = progress.batch
        replay = resolve_replacement_batch(
            ReplacementEventBatch.from_dict(before),
            tuple(ReplacementEffect.from_dict(effect.to_dict()) for effect in effects),
            selections=result.journal,
        )
        self.assertEqual(result.to_dict(), replay.to_dict())
        self.assertEqual(before, batch.to_dict())
        return result

    def test_three_of_five_checks_origin_and_preserves_only_feasible_damage(self):
        for i in range(4):
            order = self.seats[i:] + self.seats[:i]
            batch = self.batch(seats=order)
            for controller, expected in (
                ("C", [("B", 2, 5)]),
                ("D", [("B", 2, 5), ("creature", 3, 0)]),
            ):
                with self.subTest(order=order, controller=controller):
                    result = self.resolve(batch, self.redirect(controller))
                    self.assertEqual(expected, [
                        (e.payload["target"], e.payload["amount"], e.payload["proposed_amount"])
                        for e in result.events
                    ])
                    self.assertTrue(all(e.payload["prevented"] == 0 for e in result.events))
                    self.assertEqual([("B", "redirect")], [
                        (row.chooser, row.effect_id) for row in result.journal
                    ])

    def test_full_and_below_cap_redirects_never_create_negative_damage(self):
        for maximum in (3, None):
            for controller, expected in (("C", 0), ("D", 2)):
                result = self.resolve(self.batch(amount=2), self.redirect(controller, maximum))
                event, = result.events
                self.assertEqual(expected, event.payload["amount"])
                self.assertEqual(0, event.payload["prevented"])
        for amount in (0, -1, True):
            with self.assertRaises(ReplacementOperationError):
                self.redirect("B", amount)

    def test_out_of_range_redirect_is_not_prevention_or_a_second_choice(self):
        batch = self.batch()
        effect = self.redirect("C")
        result = self.resolve(batch, effect)
        before = batch.to_dict()
        for journal in (result.journal * 2, (replace(result.journal[0], chooser="A"),)):
            with self.assertRaises(ReplacementEffectError):
                resolve_replacement_batch(batch, (effect,), selections=journal)
            self.assertEqual(before, batch.to_dict())
        with self.assertRaises(ReplacementEffectError):
            advance_replacement_batch(batch, (self.redirect("missing"),))
        self.assertEqual(before, batch.to_dict())

    def shield(self, *, source=False, target=None, amount=None):
        return DamagePreventionShield(
            "shield", "ability", "A",
            DamageSubject(target, "player", target) if target else DamageSubject("*", "any", "A"),
            PreventionMode.ALL if amount is None else PreventionMode.AMOUNT, amount,
            DamageModifierDuration.UNTIL_END_OF_TURN, 1,
            scope=DamagePreventionScope(source_ref="spell" if source else None),
        )

    def test_shield_wording_checks_only_specified_endpoints_or_both(self):
        for source, target, source_only, recipient_only, unspecified in (
            ("C", "B", 0, 5, 0),
            ("B", "C", 5, 0, 0),
            ("B", "D", 5, 5, 5),
            ("C", "C", 0, 0, 0),
        ):
            for shield, expected in (
                (self.shield(source=True), source_only),
                (self.shield(target=target), recipient_only),
                (self.shield(), unspecified),
                (self.shield(source=True, target=target), unspecified),
            ):
                with self.subTest(source=source, target=target, shield=shield):
                    result = self.resolve(
                        self.batch(source, target, shields=(shield,)),
                        _shield_replacement_effect(shield),
                    )
                    event, = result.events
                    self.assertEqual((5 - expected, expected), (
                        event.payload["amount"], event.payload["prevented"],
                    ))
                    self.assertEqual(int(expected > 0), len(result.journal))

    def test_ineligible_finite_shield_is_not_spent_on_a_distant_source(self):
        shield = self.shield(source=True, amount=2)
        effect = _shield_replacement_effect(shield)
        distant = self.batch("C", "B", shields=(shield,))
        nearby = self.batch("D", "B", shields=(shield,))
        result = self.resolve(replace(distant, events=(
            distant.events[0], replace(nearby.events[0], event_id="later"),
        )), effect)
        self.assertEqual([0, 2], [e.payload["prevented"] for e in result.events])
        self.assertEqual(["later"], [row.event_id for row in result.journal])

    def test_player_redirect_rechecks_recipient_before_consuming_shield(self):
        shield = self.shield(target="D")
        redirect = replace(self.redirect("D"), operations=(RedirectDamage("D", "player", "D"),))
        result = self.resolve(self.batch(shields=(shield,)), redirect, _shield_replacement_effect(shield))
        event, = result.events
        self.assertEqual(("D", 0, 5), (
            event.affected_player, event.payload["amount"], event.payload["prevented"],
        ))
        self.assertEqual(["B", "D"], [row.chooser for row in result.journal])
        distant = replace(redirect, operations=(RedirectDamage("C", "player", "C"),))
        blocked = self.resolve(self.batch(), distant)
        self.assertEqual(0, blocked.events[0].payload["amount"])
        self.assertEqual(0, blocked.events[0].payload["prevented"])

    def test_multi_point_wire_does_not_reinterpret_legacy_limits(self):
        old = self.redirect("D", 1).operations[0].to_dict()
        current = self.redirect("D", 3).operations[0].to_dict()
        self.assertEqual(1, old["maximum_damage"])
        self.assertEqual(3, current["maximum_damage_v2"])
        for valid in (old, current):
            self.assertEqual(valid, operation_from_dict(valid).to_dict())
        for malformed in (
            {**old, "maximum_damage": 3},
            {**current, "maximum_damage": 1},
            {**current, "maximum_damage_v2": True},
            {**current, "maximum_damage_v2": 1},
        ):
            with self.assertRaises(ReplacementOperationError):
                operation_from_dict(malformed)

    def test_missing_origin_or_shield_facts_reject_before_replacement(self):
        with self.assertRaises(ReplacementEffectError):
            self.batch(source="unknown")
        batch = self.batch()
        before = batch.to_dict()
        with self.assertRaises(ReplacementEffectError):
            advance_replacement_batch(batch, (_shield_replacement_effect(self.shield()),))
        self.assertEqual(before, batch.to_dict())

    def test_directed_reach_is_pinned_for_both_sides_of_a_split(self):
        state = SimpleNamespace(
            influence_snapshot=InfluenceSnapshot(self.seats, (1, 2, 2, 0)),
            damage_prevention_shields=(),
        )
        proposal = DamageProposal(
            "hit", DamageSourceSnapshot("spell", "s", "s@1", "A", "C"),
            DamageRecipientSnapshot("B", "player", "B"), 5, False, "test",
        )
        event = seal_combat_source_power(SimpleNamespace(state=state), proposal.event())
        state.influence_snapshot = InfluenceSnapshot(self.seats, (2, 2, 2, 2))
        batch = ReplacementEventBatch("batch", (event,), self.seats)
        # The source owner C and the affected player B can both reach C.
        # A cannot. Conversely, D need not be able to reach A.
        self.assertEqual([2], [e.payload["amount"] for e in self.resolve(batch, self.redirect("C")).events])
        self.assertEqual([2, 3], [
            e.payload["amount"] for e in self.resolve(batch, self.redirect("D")).events
        ])

    def test_corrupt_replay_radius_is_rejected(self):
        wire = self.batch().to_dict()
        wire["events"][0]["payload"]["damage_influence_v1"]["radii"][0] = True
        batch = ReplacementEventBatch.from_dict(wire)
        with self.assertRaises(ReplacementEffectError):
            advance_replacement_batch(batch, (self.redirect("D"),))
        self.assertEqual(wire, batch.to_dict())

    def test_unlimited_game_keeps_legacy_event_shape(self):
        hit = DamageProposal(
            "hit", DamageSourceSnapshot("spell", "s", "s@1", "A", "A"),
            DamageRecipientSnapshot("B", "player", "B"), 5, False, "test",
        ).event()
        self.assertIs(hit, seal_combat_source_power(SimpleNamespace(state=SimpleNamespace()), hit))
        result = self.resolve(ReplacementEventBatch("batch", (hit,), self.seats), self.redirect("C"))
        self.assertEqual([2, 3], [event.payload["amount"] for event in result.events])
