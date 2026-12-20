from __future__ import annotations

import json
import unittest

from common import load_assets, make_session
from quorune.attachment_source_return import (
    apply_attachment_source_return,
    attachment_source_return_context,
    bind_attachment_source_return,
)
from quorune.attachment_source_return_model import (
    OPERATION as ATTACHMENT_RETURN_OP,
    AttachmentSourceReturnSpec,
)
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousEffectRelation,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.damage import (
    commit_prepared_damage_batch,
    damage_proposal,
    prepare_damage_batch,
)
from quorune.damage_modifier_state import (
    DamageModifierDuration,
    DamagePreventionShield,
    DamageSubject,
    PreventionMode,
)
from quorune.damage_prevention_creation import pin_chosen_damage_source
from quorune.declared_cast_cost_model import DECLARED_CAST_COSTS_FIELD
from quorune.errors import GameRuleError
from quorune.model import CardInstance, StackItem
from quorune.morph import VariableXFaceDownMethodSpec
from quorune.object_predicate import ObjectQuerySpec
from quorune.rules.object_continuation import (
    CAST_COST_PROVENANCE_FIELD,
    STATIC_ABILITY_CONTINUATION_FIELD,
    STATIC_ABILITY_GRANTED_FIELD,
    CastCostProvenance,
    ObjectContinuationError,
    StaticAbilityContinuation,
    StaticGrantedAbility,
    match_aura_departure_continuation,
)
from quorune.spell_mana_counts import SpellManaSpentCounts, TREASURE_MANA_SPENT_FIELD
from quorune.zone_object_state import (
    ZoneObjectStateError,
    mark_card_face_down_for_morph,
    mark_resolving_cast_facts,
    reset_card_after_zone_change,
)
from quorune.zone_transitions import ZoneTransitionOwner
from types import SimpleNamespace


def _creature_record(engine):
    for record in engine.card_db.iter_cards():
        if (
            "Creature" in record.type_line
            and "Instant" not in record.type_line
            and "Sorcery" not in record.type_line
            and getattr(record, "layout", "normal") == "normal"
            and not getattr(record, "faces", None)
        ):
            return record
    raise AssertionError("No normal creature card found in test DB")


def _enchantment_record(engine):
    for record in engine.card_db.iter_cards():
        if (
            "Enchantment" in record.type_line
            and "Aura" not in record.type_line
            and "Creature" not in record.type_line
            and getattr(record, "layout", "normal") == "normal"
        ):
            return record
    raise AssertionError("No normal non-Aura enchantment found in test DB")


def _instant_record(engine):
    for record in engine.card_db.iter_cards():
        if record.type_line.startswith("Instant") and getattr(record, "layout", "normal") == "normal":
            return record
    raise AssertionError("No normal instant found in test DB")


def _add_card(engine, record, *, owner="A", controller=None, zone="battlefield", ref=None, counter=1):
    ctrl = owner if controller is None else controller
    oid = f"b5w8-{record.oracle_id[:8]}-{len(engine.state.cards) + 1}"
    card = CardInstance(
        object_id=oid,
        ref=ref or f"B5W8-{len(engine.state.cards) + 1}",
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=owner,
        controller=ctrl,
        zone=zone,
        zone_change_counter=counter,
    )
    engine.state.cards[oid] = card
    if zone in engine.state.players[owner].zones and zone != "battlefield":
        engine.state.players[owner].zones[zone].append(oid)
    elif zone == "battlefield":
        engine.state.players[ctrl].zones["battlefield"].append(oid)
    return card


def _put_stack_spell(engine, card, *, item_ref="S-1", kind="spell", mana_spent=None, context=None):
    card.zone = "stack"
    card.controller = card.owner
    item = StackItem(
        stack_id=item_ref,
        ref=item_ref,
        kind=kind,
        controller=card.controller,
        label=card.printed_name,
        card_object_id=card.object_id,
        mana_spent_counts=mana_spent,
        context=dict(context or {}),
    )
    engine.state.stack.append(item)
    return item


class RulesB5W8Cr4007WiringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        probe = make_session(cls.db, cls.mishra, cls.zimone, seed=400708).engine
        cls.creature_rec = _creature_record(probe)
        cls.enchantment_rec = _enchantment_record(probe)
        cls.instant_rec = _instant_record(probe)

    def setUp(self):
        self.engine = make_session(self.db, self.mishra, self.zimone, seed=400708).engine

    def test_400_7b_static_granted_ability_carries_across_resolution_and_expires(self):
        source = _add_card(self.engine, self.enchantment_rec, owner="A", zone="battlefield")
        spell = _add_card(self.engine, self.creature_rec, owner="A", zone="stack", counter=2)
        origin_id = spell.logical_object_id
        _put_stack_spell(self.engine, spell, item_ref="S-4007B-1")

        bf_effect = ContinuousEffect(
            effect_id="ce-4007b-bf",
            source_id=source.object_id,
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=10,
            operations=(ContinuousOperation("add_ability", "Hexproof"),),
            origin=ContinuousEffectOrigin.STATIC_ABILITY,
            duration=ContinuousEffectDuration.WHILE_SOURCE_PRESENT,
            applies=ObjectQuerySpec(zones=("battlefield",)),
            relation=ContinuousEffectRelation.SOURCE_OBJECT,
            related_object=ContinuousObjectIdentity(spell.object_id, origin_id),
        )
        stack_only_effect = ContinuousEffect(
            effect_id="ce-4007b-stack-only",
            source_id=source.object_id,
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=11,
            operations=(ContinuousOperation("add_ability", "CantBeCountered"),),
            origin=ContinuousEffectOrigin.STATIC_ABILITY,
            duration=ContinuousEffectDuration.WHILE_SOURCE_PRESENT,
            applies=ObjectQuerySpec(zones=("stack",)),
            relation=ContinuousEffectRelation.SOURCE_OBJECT,
            related_object=ContinuousObjectIdentity(spell.object_id, origin_id),
        )
        self.engine.state.continuous_effects.extend([bf_effect, stack_only_effect])
        spell.annotations[STATIC_ABILITY_GRANTED_FIELD] = [
            StaticGrantedAbility("ann-bf", source.ref, "Ward {1}", ("battlefield",)).to_dict(),
            StaticGrantedAbility("ann-stack", source.ref, "SplitSecond", ("stack",)).to_dict(),
        ]

        owner = ZoneTransitionOwner(self.engine)
        owner.move_card(spell.object_id, "battlefield", controller="A", reason="resolve")

        arrival_id = spell.logical_object_id
        self.assertEqual(spell.zone, "battlefield")
        self.assertEqual(arrival_id, f"{spell.object_id}@3")
        self.assertNotIn(STATIC_ABILITY_GRANTED_FIELD, spell.annotations)

        raw = spell.annotations.get(STATIC_ABILITY_CONTINUATION_FIELD)
        self.assertIsNotNone(raw)
        roundtrip = StaticAbilityContinuation.from_dict(json.loads(json.dumps(raw)))
        self.assertEqual(roundtrip.binding.rule_id, "400.7b")
        self.assertTrue(
            roundtrip.binding.matches_current(
                object_id=spell.object_id, zone="battlefield", logical_object_id=arrival_id
            )
        )
        self.assertEqual(
            [ability.ability_key for ability in roundtrip.abilities],
            ["Hexproof", "Ward {1}"],
        )

        # Live ContinuousEffect advanced related_object to arrival while preserving source & timestamp.
        carried_ce = next(
            eff for eff in self.engine.state.continuous_effects if eff.effect_id == "ce-4007b-bf"
        )
        self.assertEqual(carried_ce.source_id, source.object_id)
        self.assertEqual(carried_ce.timestamp, 10)
        self.assertEqual(
            carried_ce.related_object, ContinuousObjectIdentity(spell.object_id, arrival_id)
        )

        # Departing the battlefield expires the carried effect and drops the continuation binding.
        owner.move_card(spell.object_id, "graveyard", reason="destroy")
        self.assertNotIn(STATIC_ABILITY_CONTINUATION_FIELD, spell.annotations)
        self.assertFalse(
            any(eff.effect_id == "ce-4007b-bf" for eff in self.engine.state.continuous_effects)
        )
        self.assertFalse(
            roundtrip.binding.matches_current(
                object_id=spell.object_id, zone="battlefield", logical_object_id=spell.logical_object_id
            )
        )

    def test_400_7b_rejects_departed_source_countered_spell_and_nonpermanent(self):
        # 1. Source left battlefield before resolution -> static ability does not carry.
        source = _add_card(self.engine, self.enchantment_rec, owner="A", zone="battlefield")
        spell = _add_card(self.engine, self.creature_rec, owner="A", zone="stack", counter=1)
        _put_stack_spell(self.engine, spell, item_ref="S-4007B-SRC")
        origin_id = spell.logical_object_id
        self.engine.state.continuous_effects.append(
            ContinuousEffect(
                effect_id="ce-4007b-gone-src",
                source_id=source.object_id,
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=20,
                operations=(ContinuousOperation("add_ability", "Vigilance"),),
                origin=ContinuousEffectOrigin.STATIC_ABILITY,
                duration=ContinuousEffectDuration.WHILE_SOURCE_PRESENT,
                applies=ObjectQuerySpec(zones=("battlefield",)),
                relation=ContinuousEffectRelation.SOURCE_OBJECT,
                related_object=ContinuousObjectIdentity(spell.object_id, origin_id),
            )
        )
        owner = ZoneTransitionOwner(self.engine)
        owner.move_card(source.object_id, "graveyard", reason="remove source")
        owner.move_card(spell.object_id, "battlefield", controller="A", reason="resolve")
        self.assertNotIn(STATIC_ABILITY_CONTINUATION_FIELD, spell.annotations)

        # 2. Countered spell (stack -> graveyard) expires the static ability continuation.
        live_source = _add_card(self.engine, self.enchantment_rec, owner="A", zone="battlefield")
        countered = _add_card(self.engine, self.creature_rec, owner="A", zone="stack", counter=1)
        _put_stack_spell(self.engine, countered, item_ref="S-4007B-CTR")
        self.engine.state.continuous_effects.append(
            ContinuousEffect(
                effect_id="ce-4007b-countered",
                source_id=live_source.object_id,
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=21,
                operations=(ContinuousOperation("add_ability", "Flying"),),
                origin=ContinuousEffectOrigin.STATIC_ABILITY,
                duration=ContinuousEffectDuration.WHILE_SOURCE_PRESENT,
                applies=ObjectQuerySpec(zones=("battlefield",)),
                relation=ContinuousEffectRelation.SOURCE_OBJECT,
                related_object=ContinuousObjectIdentity(countered.object_id, countered.logical_object_id),
            )
        )
        owner.move_card(countered.object_id, "graveyard", reason="countered")
        self.assertNotIn(STATIC_ABILITY_CONTINUATION_FIELD, countered.annotations)
        self.assertFalse(
            any(eff.effect_id == "ce-4007b-countered" for eff in self.engine.state.continuous_effects)
        )

        # 3. Non-permanent spell calling _advance_resolving_permanent directly does not carry.
        instant = _add_card(self.engine, self.instant_rec, owner="A", zone="stack", counter=1)
        instant.annotations[STATIC_ABILITY_GRANTED_FIELD] = [
            StaticGrantedAbility("ann-inst", live_source.ref, "Flying", ("battlefield",)).to_dict()
        ]
        owner._advance_resolving_permanent(instant)
        self.assertNotIn(STATIC_ABILITY_CONTINUATION_FIELD, instant.annotations)

    def test_400_7d_cast_cost_provenance_retains_on_entry_drops_on_departure_and_copy_excludes_mana(self):
        # Positive: real spell with mana spent, Treasure mana, cast_origin, and declared cost.
        card = _add_card(self.engine, self.creature_rec, owner="A", zone="stack", counter=2)
        payment = SpellManaSpentCounts.from_payment(card, {"G": 2, "R": 1})
        declared = {
            "schema_version": 1,
            "choices": [{"kind": "bargain", "instance_id": "b1", "chosen": True}],
        }
        item = _put_stack_spell(
            self.engine,
            card,
            item_ref="S-4007D-1",
            kind="spell",
            mana_spent=payment,
            context={
                "cast_origin": "hand",
                TREASURE_MANA_SPENT_FIELD: 1,
                DECLARED_CAST_COSTS_FIELD: declared,
            },
        )

        mark_resolving_cast_facts(card, item)
        self.assertIn(CAST_COST_PROVENANCE_FIELD, card.annotations)

        owner = ZoneTransitionOwner(self.engine)
        owner.move_card(card.object_id, "battlefield", controller="A", reason="resolve")

        arrival_id = card.logical_object_id
        self.assertEqual(arrival_id, f"{card.object_id}@3")
        raw = card.annotations.get(CAST_COST_PROVENANCE_FIELD)
        self.assertIsNotNone(raw)
        prov = CastCostProvenance.from_dict(json.loads(json.dumps(raw)))
        self.assertEqual(prov.binding.rule_id, "400.7d")
        self.assertEqual(prov.total_mana_spent, 3)
        self.assertEqual(
            prov.mana_spent_of_type("G", object_id=card.object_id, zone="battlefield", logical_object_id=arrival_id),
            2,
        )
        self.assertTrue(
            prov.was_color_spent("R", object_id=card.object_id, zone="battlefield", logical_object_id=arrival_id)
        )
        self.assertFalse(
            prov.was_color_spent("U", object_id=card.object_id, zone="battlefield", logical_object_id=arrival_id)
        )
        self.assertTrue(
            prov.paid_with_treasure(object_id=card.object_id, zone="battlefield", logical_object_id=arrival_id)
        )
        self.assertEqual(prov.cast_origin, "hand")
        self.assertFalse(prov.is_spell_copy)

        # Departure/bounce drops CastCostProvenance and old binding fails closed.
        owner.move_card(card.object_id, "hand", reason="bounce")
        self.assertNotIn(CAST_COST_PROVENANCE_FIELD, card.annotations)
        with self.assertRaises(ObjectContinuationError):
            prov.mana_spent_of_type("G", object_id=card.object_id, zone="hand", logical_object_id=card.logical_object_id)

        # Spell copy: keeps declared cost choice only, excludes paid mana and Treasure mana.
        copy_card = _add_card(self.engine, self.creature_rec, owner="A", zone="stack", counter=0)
        copy_card.object_kind = "spell_copy"
        copy_item = _put_stack_spell(
            self.engine,
            copy_card,
            item_ref="S-4007D-COPY",
            kind="spell_copy",
            mana_spent=None,
            context={
                "cast_origin": "stack",
                TREASURE_MANA_SPENT_FIELD: 2,
                DECLARED_CAST_COSTS_FIELD: declared,
            },
        )
        mark_resolving_cast_facts(copy_card, copy_item)
        reset_card_after_zone_change(copy_card, destination="battlefield", stack_to_battlefield=True)
        copy_prov = CastCostProvenance.from_dict(copy_card.annotations[CAST_COST_PROVENANCE_FIELD])
        self.assertTrue(copy_prov.is_spell_copy)
        self.assertEqual(copy_prov.total_mana_spent, 0)
        self.assertEqual(copy_prov.treasure_mana_spent, 0)
        self.assertEqual(dict(copy_prov.declared_costs)[DECLARED_CAST_COSTS_FIELD], declared)

        # Atomic rejection: invalid treasure_mana_spent leaves card.annotations untouched.
        bad_card = _add_card(self.engine, self.creature_rec, owner="A", zone="stack", counter=1)
        bad_item = _put_stack_spell(
            self.engine,
            bad_card,
            item_ref="S-4007D-BAD",
            kind="spell",
            context={TREASURE_MANA_SPENT_FIELD: -1, DECLARED_CAST_COSTS_FIELD: declared},
        )
        with self.assertRaises(ZoneObjectStateError):
            mark_resolving_cast_facts(bad_card, bad_item)
        self.assertFalse(bad_card.annotations)

        # Countered spell drops CastCostProvenance.
        ctr_card = _add_card(self.engine, self.creature_rec, owner="A", zone="stack", counter=1)
        ctr_pay = SpellManaSpentCounts.from_payment(ctr_card, {"U": 1})
        ctr_item = _put_stack_spell(
            self.engine,
            ctr_card,
            item_ref="S-4007D-CTR",
            kind="spell",
            mana_spent=ctr_pay,
            context={"cast_origin": "hand"},
        )
        mark_resolving_cast_facts(ctr_card, ctr_item)
        self.assertIn(CAST_COST_PROVENANCE_FIELD, ctr_card.annotations)
        owner.move_card(ctr_card.object_id, "graveyard", reason="countered")
        self.assertNotIn(CAST_COST_PROVENANCE_FIELD, ctr_card.annotations)

    def test_400_7c_live_damage_prevention_follows_permanent_spell_successor_only(self):
        spell = _add_card(self.engine, self.creature_rec, owner="A", zone="stack", counter=2)
        item = _put_stack_spell(self.engine, spell, item_ref="S-4007C-1", kind="spell")
        origin_id = spell.logical_object_id

        chosen = pin_chosen_damage_source(
            self.engine,
            source_ref=item.ref,
            controller="B",
            predicate=ObjectQuerySpec(zones=("stack",), types_all=("creature",), known_to_actor=True),
        )
        self.assertIsNotNone(chosen)
        assert chosen is not None
        self.assertEqual(chosen.snapshot_version, 4)
        expected_arrival = f"{spell.object_id}@3"
        self.assertEqual(
            set(chosen.identity_keys),
            {f"{origin_id}|stack", f"{expected_arrival}|battlefield"},
        )

        shield = DamagePreventionShield(
            shield_id="shield-4007c",
            source_id="src-fog",
            controller="B",
            subject=DamageSubject(ref="B", kind="player", controller="B"),
            mode=PreventionMode.AMOUNT,
            remaining=3,
            duration=DamageModifierDuration.UNTIL_END_OF_TURN,
            created_turn_sequence=self.engine.state.turn_sequence,
            chosen_source=chosen,
        )
        self.engine.state.damage_prevention_shields.append(shield)

        # Resolve the spell onto the battlefield (incarnation n+1).
        owner = ZoneTransitionOwner(self.engine)
        owner.move_card(spell.object_id, "battlefield", controller="A", reason="resolve")
        self.assertEqual(spell.logical_object_id, expected_arrival)

        life_before = self.engine.state.players["B"].life
        prop1 = damage_proposal(
            self.engine,
            proposal_id="p-4007c-1",
            actor="A",
            source_ref=spell.ref,
            target="B",
            amount=2,
            combat=False,
            reason="post-resolution damage",
        )
        batch1 = prepare_damage_batch(self.engine, (prop1,))
        res1 = commit_prepared_damage_batch(self.engine, batch1)
        self.assertEqual(res1.events[0].prevented_amount, 2)
        self.assertEqual(res1.events[0].dealt_amount, 0)
        self.assertEqual(self.engine.state.players["B"].life, life_before)

        # Bounce/graveyard and re-enter (incarnation n+3): shield must NOT match the new object.
        owner.move_card(spell.object_id, "graveyard", reason="die")
        owner.move_card(spell.object_id, "battlefield", controller="A", reason="reanimate")
        self.assertNotEqual(spell.logical_object_id, expected_arrival)

        prop2 = damage_proposal(
            self.engine,
            proposal_id="p-4007c-2",
            actor="A",
            source_ref=spell.ref,
            target="B",
            amount=1,
            combat=False,
            reason="re-entered damage",
        )
        batch2 = prepare_damage_batch(self.engine, (prop2,))
        res2 = commit_prepared_damage_batch(self.engine, batch2)
        self.assertEqual(res2.events[0].prevented_amount, 0)
        self.assertEqual(res2.events[0].dealt_amount, 1)
        self.assertEqual(self.engine.state.players["B"].life, life_before - 1)

    def test_400_7f_read_only_aura_departure_continuation_verification(self):
        # Verify single-hop public-zone continuation helper + compiled attachment_source_return path.
        aura = _add_card(self.engine, self.enchantment_rec, owner="A", zone="battlefield", counter=4)
        spec = AttachmentSourceReturnSpec("controller", "immediate", False)
        captured = attachment_source_return_context(aura, SimpleNamespace(effects=[spec.effect()]))
        trigger_item = SimpleNamespace(
            source_object_id=aura.object_id,
            context={**captured, "source_logical_object_id": aura.logical_object_id},
        )
        effect = bind_attachment_source_return(spec.effect(), trigger_item)

        bf_id = aura.logical_object_id
        owner = ZoneTransitionOwner(self.engine)
        owner.move_card(aura.object_id, "graveyard", reason="sba unattached")
        gy_id = aura.logical_object_id

        link = match_aura_departure_continuation(
            aura_object_id=aura.object_id,
            battlefield_logical_id=bf_id,
            destination_zone="graveyard",
            destination_logical_id=gy_id,
        )
        self.assertIsNotNone(link)
        assert link is not None
        self.assertEqual(link.rule_id, "400.7f")

        returned_ref = apply_attachment_source_return(
            self.engine, effect, actor="A", operation=ATTACHMENT_RETURN_OP, reason="Return Aura"
        )
        self.assertEqual(returned_ref, aura.ref)
        self.assertEqual(aura.zone, "battlefield")

        # Second graveyard arrival (counter + 3) must NOT match original departure continuation.
        owner.move_card(aura.object_id, "graveyard", reason="second departure")
        self.assertIsNone(
            apply_attachment_source_return(
                self.engine, effect, actor="A", operation=ATTACHMENT_RETURN_OP, reason="Stale return"
            )
        )

    def test_variable_x_face_down_method_spec_accepted_on_stack(self):
        card = _add_card(self.engine, self.creature_rec, owner="A", zone="stack", counter=1)
        spec = VariableXFaceDownMethodSpec.from_cost("{X}{G}", method="disguise")
        mark_card_face_down_for_morph(card, controller="A", spec=spec)
        self.assertTrue(card.face_down)
        self.assertEqual(card.annotations["face_down_method"]["kind"], "disguise")
        self.assertEqual(card.annotations["face_down_method"]["spec_fingerprint"], spec.fingerprint)


if __name__ == "__main__":
    unittest.main()
