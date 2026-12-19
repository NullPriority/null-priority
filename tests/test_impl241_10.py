"""Entry, source continuity and linked-exile boundaries for the November pin."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from damage_replacement_support import DamageReplacementPipelineBase
from quorune.ability_fragments import ability_fragment_to_dict
from quorune.aura import AuraEntryChoiceRequired, parse_simple_enchant_line
from quorune.aura.model import AuraEntryOutcome
from quorune.aura.runtime import prepare_aura_entry
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.damage import resolve_damage_batch
from quorune.damage_modifier_state import DamageModifierDuration, PreventionMode
from quorune.damage_prevention_creation import (
    PreventionShieldCreationRequest, PreventionSubjectAllocation,
    commit_prevention_shield_creation, plan_prevention_shield_creation,
)
from quorune.damage_source import REPRESENTED_DAMAGE_SOURCE_ZONES
from quorune.errors import GameRuleError
from quorune.linked_ability_exile_model import LINKED_ABILITY_EXILE_ANNOTATION
from quorune.linked_ability_exile_state import (
    card_has_current_exile_link, current_linked_ability_exile,
    exile_for_linked_ability, public_linked_exile_refs, return_linked_ability_exile,
)
from quorune.model import CardInstance, GameState, StackItem
from quorune.object_query import ObjectQuerySpec


class EntryChoiceTests(unittest.TestCase):
    def plan(self, zone, candidates, target=None, spell=False):
        aura = CardInstance("aura", "A1", "fixture", "Aura", "A", "A", zone)
        host = SimpleNamespace(state=SimpleNamespace(
            players={},
            cards={ref: CardInstance(ref, ref, "fixture", "Creature", "A", "A", "battlefield")
                   for ref in candidates},
        ))
        spec = parse_simple_enchant_line("Enchant creature")
        with patch("quorune.aura.runtime.legal_aura_target_refs", return_value=candidates) as legal:
            try:
                return prepare_aura_entry(host, aura, spec=spec, controller="D",
                                          target_ref=target, resolving_as_spell=spell)
            finally:
                legal.assert_called_once_with(
                    host, aura, spec, controller="D", as_target=spell,
                    prospective_type_line=None, prospective_characteristics=None,
                )

    def test_stack_origin_controls_failed_entry_even_for_nonspell_moves(self):
        for zone, outcome in (
            ("stack", AuraEntryOutcome.MOVE_TO_GRAVEYARD),
            ("exile", AuraEntryOutcome.REMAIN_IN_ZONE),
            ("graveyard", AuraEntryOutcome.REMAIN_IN_ZONE),
        ):
            with self.subTest(zone=zone):
                self.assertIs(self.plan(zone, ()).outcome, outcome)
                self.assertIs(self.plan(zone, ("legal",), "undefined").outcome, outcome)
                valid = self.plan(zone, ("legal",), "legal")
                self.assertEqual((valid.outcome, valid.target_ref),
                                 (AuraEntryOutcome.ENTER_ATTACHED, "legal"))

    def test_only_unspecified_nonspell_entry_offers_a_choice(self):
        with self.assertRaises(AuraEntryChoiceRequired) as pending:
            self.plan("stack", ("first", "second"))
        plan = pending.exception.plan
        self.assertEqual(("D", ("first", "second")), (plan.controller, plan.legal_target_refs))
        self.assertIs(self.plan("stack", ("first",), spell=True).outcome,
                      AuraEntryOutcome.MOVE_TO_GRAVEYARD)
        self.assertIs(self.plan("stack", ("first",), "first", spell=True).outcome,
                      AuraEntryOutcome.ENTER_ATTACHED)


class TransitionTests(DamageReplacementPipelineBase):
    def stage(self, engine, name, ref):
        source = self.add_permanent(engine, seat="A", name=name, ref=ref)
        engine._remove_from_zone(source)
        engine._reset_zone_change(source, "stack")
        source.zone = "stack"
        engine.state.stack.append(StackItem(
            stack_id=f"stack:{ref}", ref=ref, kind="spell", controller=source.controller,
            label=name, card_object_id=source.object_id, source_object_id=source.object_id,
        ))
        return source

    def test_shield_balance_and_controller_through_entry_and_blink(self):
        engine = self.session(400703, players=4).engine
        source = self.stage(engine, "Mishra, Eminent One", "spell-4007")
        source.controller = "C"
        request = PreventionShieldCreationRequest(
            source_id="fixture:balance", controller="B", mode=PreventionMode.AMOUNT,
            duration=DamageModifierDuration.UNTIL_END_OF_TURN,
            subjects=(PreventionSubjectAllocation("B", 3),),
            chosen_source_ref=source.ref,
            source_predicate=ObjectQuerySpec(
                zones=REPRESENTED_DAMAGE_SOURCE_ZONES, types_all=("creature",), known_to_actor=True,
            ),
        )
        commit_prevention_shield_creation(engine, plan_prevention_shield_creation(engine, request))
        engine.move_card(source.object_id, "battlefield", controller=source.controller, log=False)
        self.assertEqual("C", source.controller)
        entered = source.logical_object_id

        def deal(label, amount):
            proposal = self.proposal(engine, source=source, target="B", amount=amount, event_id=label)
            return resolve_damage_batch(engine, (proposal,)).dealt_amount

        self.assertEqual(0, deal("damage:first", 2))
        self.assertEqual(1, engine.state.damage_prevention_shields[0].remaining)
        restored = GameState.from_dict(engine.state.to_dict())
        self.assertEqual(restored.damage_prevention_shields, engine.state.damage_prevention_shields)
        engine.move_card(source.object_id, "exile", log=False)
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)
        self.assertNotEqual(entered, source.logical_object_id)
        self.assertEqual(1, deal("damage:blink", 1))
        self.assertEqual(1, engine.state.damage_prevention_shields[0].remaining)

    def test_protection_excludes_black_aura_but_allows_blue_aura(self):
        engine = self.session(303404, players=4).engine
        knight = self.add_permanent(engine, seat="B", name="White Knight", ref="protected-303")

        def create(color):
            return engine.create_token(
                "D", name="Aura of the Watch",
                characteristics={
                    "type_line": "Token Enchantment — Aura", "oracle_text": "Enchant creature",
                    "colors": [color], "ability_fragments": [
                        ability_fragment_to_dict(parse_simple_enchant_line("Enchant creature")),
                    ],
                },
                aura_target_ref=knight.ref,
            )

        self.assertEqual([], create("B"))
        self.assertFalse(knight.attachments)
        (ref,) = create("U")
        aura = engine._resolve_object("D", ref, zones={"battlefield"})
        self.assertEqual(("D", knight.object_id), (aura.controller, aura.attached_to))

    def test_pending_attachment_is_consumed_only_by_eligible_sources(self):
        engine = self.session(303408, players=4).engine
        host = self.add_permanent(engine, seat="D", name="White Knight", ref="host-303")
        for name, ref, expected in (
            ("Sol Ring", "ring-303", None),
            ("Lightning Greaves", "equipment-303", host.object_id),
        ):
            with self.subTest(name=name):
                source = self.stage(engine, name, ref)
                source.annotations.update(pending_aura_target=host.ref, pending_aura_zone="battlefield")
                engine.move_card(source.object_id, "battlefield", controller="A", log=False)
                self.assertEqual("battlefield", source.zone)
                self.assertEqual(expected, source.attached_to)
                self.assertNotIn("pending_aura_target", source.annotations)

    def test_linked_groups_do_not_consume_another_pair_or_reexiled_card(self):
        engine = self.session(406506, players=4).engine
        owner = self.add_permanent(engine, seat="A", name="Sol Ring", ref="link-source")
        source = ContinuousObjectIdentity(owner.object_id, owner.logical_object_id)
        first = self.add_permanent(engine, seat="B", name="White Knight", ref="link-first")
        second = self.add_permanent(engine, seat="D", name="White Knight", ref="link-second")
        for card, pair in ((first, "one"), (second, "two")):
            exile_for_linked_ability(engine, card=card, source=source, ability_pair=pair, reason="link")
        self.assertFalse(card_has_current_exile_link(
            second, source_incarnation=owner.logical_object_id, ability_pair="one"))
        self.assertEqual([first.ref], list(public_linked_exile_refs(
            owner, engine.state.cards, lambda card: card.ref == first.ref)))
        self.assertEqual([first.ref], return_linked_ability_exile(
            engine, source=source, ability_pair="one", actor="A", reason="return first"))
        self.assertEqual(("battlefield", "exile"), (first.zone, second.zone))
        self.assertTrue(card_has_current_exile_link(
            second, source_incarnation=owner.logical_object_id, ability_pair="two"))
        engine.move_card(second.object_id, "exile", log=False)
        self.assertEqual((), current_linked_ability_exile(engine, source=source, ability_pair="two"))

    def test_duplicate_link_rejection_is_read_only(self):
        engine = self.session(406507, players=4).engine
        card = self.add_permanent(engine, seat="B", name="White Knight", ref="duplicate")
        source = ContinuousObjectIdentity("absent-source", "absent-source:0")
        exile_for_linked_ability(engine, card=card, source=source, ability_pair="one", reason="link")
        records = card.annotations[LINKED_ABILITY_EXILE_ANNOTATION]
        records.append(deepcopy(records[0]))
        before = deepcopy(engine.state.to_dict())
        with self.assertRaisesRegex(GameRuleError, "Duplicate linked exile"):
            current_linked_ability_exile(engine, source=source, ability_pair="one")
        self.assertEqual(before, engine.state.to_dict())
