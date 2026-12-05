from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.loop_rule_closure import (
    Certainty, ClosedNumberRange, ImmutableSourceFacts, LoopOccurrenceDomain,
    compile_snapshot_observers, evaluate_condition, observer_may_run, possible_observer_events,
)

from quorune.copiable_program_source import COPIABLE_ORACLE_FIELD
from quorune.damage import PreparedDamageBatch
from quorune.life_gain_permission import LIFE_GAIN_PROHIBITION_EVENT, life_total_prohibition_descriptor
from quorune.linked_card_type import ANNOTATION as LINKED_CARD_TYPE_ANNOTATION
from quorune.loop_damage_event_closure import require_unmodified_noncombat_player_damage
from quorune.loop_damage_result_closure import certify_unit_life_loss_range, potential_life_result_effects
from quorune.replacement_effects import CapResultLifeLoss, ReplaceableEvent, ReplacementClass, ReplacementEffect


class LoopRuleClosureTests(unittest.TestCase):
    def setUp(self):
        self.source = ImmutableSourceFacts("A07", "A", "A", "oracle-object")
        self.domain = LoopOccurrenceDomain("creature.dies", {
            "card": "D17", "controller": "D", "combat": False,
            "source_subtypes": ("construct",),
        }, {"life_before": ClosedNumberRange(2, 25)})

    @staticmethod
    def program(event, condition):
        return SimpleNamespace(event=event, active_zone="battlefield", event_condition=condition)

    def test_proves_irrelevant_controller_or_self_event(self):
        condition = {"field": "controller", "op": "eq", "value": "$source.controller"}
        self.assertIs(Certainty.NO, evaluate_condition(condition, self.domain, self.source))
        self.assertFalse(observer_may_run(self.program("creature.dies", condition), self.source, "battlefield", self.domain))
        self.assertFalse(observer_may_run(self.program("creature.dies.self", None), self.source, "battlefield", self.domain))
        self.assertTrue(observer_may_run(self.program("creature.dies", None), self.source, "battlefield", self.domain))

    def test_retains_change_sensitive_observer(self):
        condition = {"field": "life_before", "op": "lte", "value": 12}
        self.assertIs(Certainty.UNKNOWN, evaluate_condition(condition, self.domain, self.source))
        self.assertTrue(observer_may_run(self.program("creature.dies", condition), self.source, "battlefield", self.domain))
        self.assertIs(Certainty.NO, evaluate_condition({**condition, "value": 1}, self.domain, self.source))

    def test_does_not_use_a_late_false_to_bypass_an_unknown_read(self):
        opaque = {"field": "unrepresented_field", "op": "truthy", "value": True}
        false = {"field": "combat", "op": "truthy", "value": True}
        self.assertIs(Certainty.UNKNOWN, evaluate_condition({"all": [opaque, false]}, self.domain, self.source))
        self.assertIs(Certainty.NO, evaluate_condition({"all": [false, opaque]}, self.domain, self.source))

    def test_prepared_loop_subscriptions_match_legacy_domain_admission(self):
        from quorune.rules.event_subscriptions import (
            FixedEventSubscription, FixedEventSubscriptionSet, fixed_event_subscription_condition,
        )

        program = self.program("creature.dies", fixed_event_subscription_condition((
            FixedEventSubscription("creature.dies", {"field": "controller", "op": "eq", "value": "$source.controller"}),
            FixedEventSubscription("permanent.enter.self", None),
        )))
        domains = (
            self.domain,
            LoopOccurrenceDomain("permanent.enter", {"card": "A07"}, {}),
            LoopOccurrenceDomain("permanent.enter", {"card": "D17"}, {}),
            LoopOccurrenceDomain("home.other", {}, {}),
        )
        expected = tuple(domain.event for domain in domains
                         if observer_may_run(program, self.source, "battlefield", domain))
        with patch.object(FixedEventSubscriptionSet, "from_condition",
                          wraps=FixedEventSubscriptionSet.from_condition) as decode:
            self.assertEqual(expected, possible_observer_events(program, self.source, "battlefield", domains))
            decode.assert_called_once()
        self.assertEqual(("permanent.enter",), expected)

    def test_snapshot_catalog_reuses_printed_zone_but_retains_actual_grant_event(self):
        source = SimpleNamespace(zone="battlefield", object_id="loop-object")
        host = SimpleNamespace(_effective_card_data=lambda card: {"ability_fragments": []})
        registered = self.program("permanent.enter", None)
        granted = self.program("permanent.graveyard.self", None)

        def native(_host, _source, event, **_kwargs):
            programs = [(registered, None)]
            if event == "permanent.graveyard":
                programs += [(granted, object())]
            return ("battlefield", {}, programs)

        with (
            patch("quorune.loop_rule_closure.granted_triggered_specs",
                  return_value=(SimpleNamespace(event="permanent.graveyard.self"),)),
            patch("quorune.loop_rule_closure._event_programs_for_source", side_effect=native) as collect,
        ):
            options = compile_snapshot_observers(host, source, (
                "permanent.enter", "creature.dies", "permanent.graveyard", "damage.dealt",
            ))
        self.assertEqual(2, collect.call_count)
        self.assertEqual({registered.event, granted.event}, {program.event for _, program in options})


class FixedDamageResultRangeTests(unittest.TestCase):
    @staticmethod
    def unit_result():
        damage = ReplaceableEvent(
            "ping", "damage", affected_player="B",
            payload={"target_kind": "player", "amount": 1, "combat": False, "prevented": 0},
        )
        loss = ReplaceableEvent(
            "loss", "life.change", affected_player="B",
            payload={"amount": 1, "requested_amount": 1, "direction": "loss", "cause": "damage"},
        )
        root = ReplaceableEvent(
            "result", "damage.results", affected_player="B", children=(loss,),
            payload={
                "subject_kind": "player", "life_before": 25, "life_after_without_replacement": 24,
                "life_gain_amount": 0, "life_loss_amount": 1, "controls_creature": False,
            },
        )
        return PreparedDamageBatch((damage,), (), (), result_events=(root,))

    @staticmethod
    def floor(controller, life):
        return ReplacementEffect(
            "floor", "floor-source", "damage.results", ReplacementClass.OTHER,
            conditions={
                "affected_player": {"eq": controller},
                "life_after_without_replacement": {"lt": life},
            },
            operations=(CapResultLifeLoss(minimum=life),),
        )

    def test_same_native_effect_can_be_irrelevant_to_each_ping(self):
        proof = replace(self.unit_result(), result_effects=(self.floor("C", 20),))
        certify_unit_life_loss_range(proof, target="B", life_before=25, repetitions=24)

    def test_life_floor_first_seen_inside_the_approved_range_rejects(self):
        proof = replace(self.unit_result(), result_effects=(self.floor("B", 20),))
        certify_unit_life_loss_range(proof, target="B", life_before=25, repetitions=5)
        with self.assertRaisesRegex(ValueError, "within the approved life range"):
            certify_unit_life_loss_range(proof, target="B", life_before=25, repetitions=6)

    def test_intermediate_only_observer_rejects_even_when_endpoints_hold(self):
        effect = replace(self.floor("B", 20), conditions={"life_before": {"eq": 20}})
        proof = replace(self.unit_result(), result_effects=(effect,))
        with self.assertRaisesRegex(ValueError, "within the approved life range"):
            certify_unit_life_loss_range(proof, target="B", life_before=25, repetitions=24)

    def test_unexpected_result_kind_and_lethal_boundary_reject(self):
        native = self.unit_result()
        root = native.result_events[0]
        poison = replace(root.children[0], kind="counter.place")
        with self.assertRaisesRegex(ValueError, "different result leaf"):
            certify_unit_life_loss_range(
                replace(native, result_events=(replace(root, children=(poison,)),)),
                target="B", life_before=25, repetitions=24,
            )
        with self.assertRaisesRegex(ValueError, "nonlethal"):
            certify_unit_life_loss_range(native, target="B", life_before=25, repetitions=25)

    @staticmethod
    def possible_source(*, event, descriptor, copied=False):
        oracle = "copy-oracle" if copied else "printed-oracle"
        card = SimpleNamespace(
            zone="battlefield", controller="B", ref="B01", oracle_id="printed-oracle", phased_out=True,
            annotations={"copy_overrides": {COPIABLE_ORACLE_FIELD: oracle}} if copied else {},
        )
        program = SimpleNamespace(key="life-result-program", handlers=(descriptor,))
        registry = SimpleNamespace(runtime_handler_programs_for_oracle=lambda identity, **scope: (
            (program,) if identity == oracle and scope["event"] == event else ()
        ))
        return SimpleNamespace(
            active_seats=("A", "B", "C"), semantics=registry, state=SimpleNamespace(cards={"source": card}),
        )

    def test_retains_masked_copied_floor_and_checks_both_creature_values(self):
        host = self.possible_source(event="damage.results", copied=True, descriptor={
            "handler_id": "replacement.damage.result.life_floor.v1", "schema_version": 1,
            "event": "damage.results",
            "condition": {"affected_player_relation": "source_controller", "requires_controlled_creature": True},
            "modification": {"minimum_life": 20},
        })
        effects = potential_life_result_effects(host, "B")
        self.assertEqual(1, len(effects))
        # The first native root may have no effect because the source is
        # inactive or B currently controls no creature. Either can change.
        with self.assertRaisesRegex(ValueError, "within the approved life range"):
            certify_unit_life_loss_range(
                self.unit_result(), target="B", life_before=25, repetitions=6, additional_effects=effects,
            )

    def test_rejects_potential_life_total_prohibition_for_target(self):
        host = self.possible_source(
            event=LIFE_GAIN_PROHIBITION_EVENT, descriptor=life_total_prohibition_descriptor(),
        )
        self.assertEqual((), potential_life_result_effects(host, "C"))
        with self.assertRaisesRegex(ValueError, "could prohibit"):
            potential_life_result_effects(host, "B")

    def test_rejects_unsealed_field_instead_of_assuming_it_never_applies(self):
        effect = replace(self.floor("B", 20), conditions={"unknown": {"eq": True}})
        with self.assertRaisesRegex(ValueError, "unsealed field"):
            certify_unit_life_loss_range(
                self.unit_result(), target="B", life_before=25, repetitions=6, additional_effects=(effect,),
            )


class NoncombatDamageEventClosureTests(unittest.TestCase):
    @staticmethod
    def host(*, programs=(), overrides=None, shields=(), stats=None):
        source = SimpleNamespace(
            controller="B", zone="battlefield", oracle_id="printed-oracle",
            annotations=overrides or {}, phased_out=True,
        )
        return SimpleNamespace(
            active_seats=("A", "B"),
            semantics=SimpleNamespace(runtime_handler_programs_for_oracle=lambda oracle, **scope: (
                programs if oracle == "copy-oracle" and scope["event"] == "damage" else ()
            )),
            state=SimpleNamespace(
                cards={"source": source}, players={"B": SimpleNamespace(stats=stats or {})},
                damage_prevention_shields=shields, damage_redirections=(),
            ),
        )

    def test_plain_noncombat_player_damage_has_no_direct_replacements(self):
        require_unmodified_noncombat_player_damage(self.host(), "B")

    def test_potential_copied_damage_handler_rejects_even_when_masked(self):
        host = self.host(
            programs=(object(),), overrides={"copy_overrides": {COPIABLE_ORACLE_FIELD: "copy-oracle"}},
        )
        with self.assertRaisesRegex(ValueError, "battlefield source"):
            require_unmodified_noncombat_player_damage(host, "B")

    def test_effects_persisted_outside_characteristics_reject(self):
        with self.assertRaisesRegex(ValueError, "damage modifier"):
            require_unmodified_noncombat_player_damage(self.host(shields=(object(),)), "B")
        with self.assertRaisesRegex(ValueError, "target has protection"):
            require_unmodified_noncombat_player_damage(
                self.host(stats={"protection_from_everything_until_next_turn": True}), "B",
            )
        with self.assertRaisesRegex(ValueError, "linked source"):
            require_unmodified_noncombat_player_damage(
                self.host(overrides={LINKED_CARD_TYPE_ANNOTATION: object()}), "B",
            )
