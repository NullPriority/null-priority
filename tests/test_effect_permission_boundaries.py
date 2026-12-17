"""CR 609.4. Separate permission-dependent results from game facts."""
from types import SimpleNamespace
from unittest import TestCase

from damage_replacement_support import DamageReplacementPipelineBase
from quorune.block_as_though_model import BlockAsThoughPermission
from quorune.damage import resolve_damage_batch
from quorune.damage_modifier_state import DamageModifierDuration, PreventionMode
from quorune.damage_prevention_creation import (
    PreventionShieldCreationRequest,
    PreventionSubjectAllocation,
    commit_prevention_shield_creation,
    plan_prevention_shield_creation,
)
from quorune.damage_source import REPRESENTED_DAMAGE_SOURCE_ZONES
from quorune.model import CardInstance
from quorune.object_query import ObjectQuerySpec
from quorune.rules.block_as_though import current_block_as_though_assumptions
from quorune.block_as_though_model import BlockAsThoughAssumptions
from quorune.combat_evasion import CombatantEvasionCharacteristics, combat_evasion_verdict
from quorune.mana_spending_model import ManaSpendingMode, ManaSpendingPolicy


class EffectPermissionTests(TestCase):
    def test_shadow_and_flight_require_both_block_permissions_on_each_evaluation(self):
        attacker = frozenset({"flying", "shadow"})
        blocker = frozenset({"vigilance"})

        def facts(keywords):
            return CombatantEvasionCharacteristics(keywords, frozenset(), frozenset({"creature"}), 2)

        for ignore_shadow, reach, allowed in (
            (False, False, False), (True, False, False), (False, True, False),
            (True, True, True), (False, False, False),
        ):
            with self.subTest(ignore_shadow=ignore_shadow, reach=reach):
                permissions = BlockAsThoughAssumptions(
                    attacker_without_shadow=ignore_shadow, reach_against_dragons=reach,
                )
                attack, block = permissions.keywords(attacker, blocker)
                self.assertEqual({"flying"} if ignore_shadow else {"flying", "shadow"}, attack)
                self.assertEqual({"vigilance", "reach"} if reach else {"vigilance"}, block)
                verdict = combat_evasion_verdict(facts(attack), facts(block), frozenset())
                self.assertIs(allowed, verdict.allowed)
                self.assertFalse(combat_evasion_verdict(facts(attacker), facts(blocker), frozenset()).allowed)

    def test_conditional_shadow_permission_reads_the_effective_attacker_only(self):
        assume = BlockAsThoughAssumptions(blocker_with_shadow=True)
        composed = BlockAsThoughAssumptions(blocker_with_shadow=True, attacker_without_shadow=True)
        plain = frozenset()
        shadow = frozenset({"shadow"})
        self.assertEqual((shadow, shadow), assume.keywords(shadow, plain))
        self.assertEqual((plain, plain), composed.keywords(shadow, plain))
        self.assertEqual((plain, shadow), composed.keywords(shadow, shadow))
        self.assertEqual((plain, plain), assume.keywords(plain, plain))
        self.assertEqual((shadow, shadow), assume.keywords(shadow, plain))

    def test_payment_modes_preserve_declared_cost_and_spent_units_across_retries(self):
        # Leave a spare unit of an unrelated type only for explicit payments.
        for mode, actual, required, reverse in (
            (ManaSpendingMode.WHITE_AS_RED, "W", "R", False),
            (ManaSpendingMode.ANY_COLOR, "C", "G", False),
            (ManaSpendingMode.ANY_TYPE, "G", "C", True),
        ):
            with self.subTest(permission=mode):
                ordinary = ManaSpendingPolicy(frozenset())
                permission = ManaSpendingPolicy(frozenset({mode}))
                price = {required: 2}
                offered = {actual: 2}
                pool = {actual: 2, "U": 1}
                for policy in (ordinary, permission, ordinary):
                    if policy is ordinary:
                        with self.assertRaises(ValueError):
                            policy.pay(pool, price, offered)
                        self.assertIsNone(policy.allocate(offered, price))
                    else:
                        remaining, spent = policy.pay(pool, price, offered)
                        self.assertEqual({"U": 1}, {k: v for k, v in remaining.items() if v})
                        self.assertEqual(offered, {k: v for k, v in spent.items() if v})
                        self.assertEqual(spent, policy.pay(offered, price, None)[1])
                        self.assertEqual(spent, policy.allocate(pool, price, reserve={"U": 1}))
                        self.assertIs(reverse, policy.permits(required, actual))
                        with self.assertRaises(ValueError):
                            policy.pay(pool, price, {actual: 1})
                    self.assertEqual({required: 2}, price)
                    self.assertEqual({actual: 2}, offered)
                    self.assertEqual({actual: 2, "U": 1}, pool)


class CurrentStaticPermissionTests(TestCase):
    def test_moving_aura_transfers_only_its_own_permission_and_never_uses_departure_facts(self):
        aura = CardInstance("aura", "AU", "web-model", "Web", "C", "C", "battlefield")
        first = CardInstance("first", "F1", "first-model", "First", "A", "A", "battlefield")
        second = CardInstance("second", "F2", "second-model", "Second", "B", "B", "battlefield")
        attacker = CardInstance("attacker", "AT", "dragon-model", "Dragon", "C", "C", "battlefield")
        cards = {card.object_id: card for card in (aura, first, second, attacker)}
        web = BlockAsThoughPermission("attached_blocker", "attacker_without_shadow")
        hunter = BlockAsThoughPermission("self", "reach_against_dragons")
        fragments = {"aura": (web,), "first": (hunter,)}
        dragon = {"type_line": "Creature — Dragon"}
        host = SimpleNamespace(
            state=SimpleNamespace(cards=cards),
            _effective_ability_fragments=lambda card: fragments.get(card.object_id, ()),
            _effective_card_data=lambda card: dragon,
        )

        def check(left, right, reaches=True):
            for card, ignores, has_reach in ((first, left, reaches), (second, right, False)):
                observed = current_block_as_though_assumptions(host, card, attacker)
                self.assertEqual(BlockAsThoughAssumptions(
                    attacker_without_shadow=ignores, reach_against_dragons=has_reach,
                ), observed)

        aura.attached_to = first.object_id
        check(False, False)
        first.attachments.append(aura.object_id)
        check(True, False)
        dragon["type_line"] = "Creature — Drake"
        check(True, False, reaches=False)
        dragon["type_line"] = "Creature — Dragon"
        aura.attached_to = second.object_id
        check(False, False)
        first.attachments.clear()
        second.attachments.append(aura.object_id)
        check(False, True)
        fragments.pop("aura")
        check(False, False)
        fragments["aura"] = (web,)
        check(False, True)
        aura.phased_out = True
        check(False, False)
        aura.phased_out = False
        check(False, True)
        # Keep the old reciprocal relationship and ability data as hostile inputs.
        aura.zone = "graveyard"
        check(False, False)
        del cards["aura"]
        check(False, False)


class CurrentShieldTests(DamageReplacementPipelineBase):
    def test_chosen_shield_requires_identity_and_current_property_on_the_same_event(self):
        engine = self.session(609070, players=3).engine
        chosen = self.add_permanent(engine, seat="A", name="Mishra, Eminent One", ref="pinned")
        other = self.add_permanent(engine, seat="C", name="Mishra, Eminent One", ref="unrelated")
        request = PreventionShieldCreationRequest(
            source_id="fixture:shield", controller="B", mode=PreventionMode.NEXT_INSTANCE,
            duration=DamageModifierDuration.UNTIL_END_OF_TURN,
            subjects=(PreventionSubjectAllocation("B", None),),
            chosen_source_ref=chosen.ref,
            source_predicate=ObjectQuerySpec(
                zones=REPRESENTED_DAMAGE_SOURCE_ZONES, colors_any=("R",), known_to_actor=True,
            ),
        )
        commit_prevention_shield_creation(engine, plan_prevention_shield_creation(engine, request))
        shield, = engine.state.damage_prevention_shields

        def deal(source, event, expected, still_live, **options):
            proposal = self.proposal(engine, source=source, target="B", amount=2, event_id=event, **options)
            before = engine.state.players["B"].life
            resolved = resolve_damage_batch(engine, (proposal,))
            self.assertEqual(expected, resolved.dealt_amount)
            self.assertEqual(before - expected, engine.state.players["B"].life)
            self.assertEqual([shield] if still_live else [], engine.state.damage_prevention_shields)

        chosen.annotations["copy_overrides"] = {
            "colors": ["G"], "type_line": "Legendary Artifact Creature — Artificer",
        }
        deal(chosen, "damage:wrong-property", 2, True)
        deal(other, "damage:wrong-source", 2, True)
        chosen.annotations.pop("copy_overrides")
        deal(chosen, "damage:unpreventable", 2, True, unpreventable=True)
        deal(chosen, "damage:restored", 0, False, combat=True)
        deal(chosen, "damage:spent", 2, False)
