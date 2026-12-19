from __future__ import annotations

import json
import unittest

from common import load_assets, make_session
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousEffectRelation,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.errors import GameRuleError
from quorune.model import CardInstance, GameState, StackItem
from quorune.object_predicate import ObjectQuerySpec
from quorune.rules.object_continuation import (
    STATIC_ABILITY_CONTINUATION_FIELD,
    STATIC_ABILITY_GRANTED_FIELD,
    ContinuationBinding,
    StaticAbilityContinuation,
    StaticGrantedAbility,
)
from quorune.zone_transitions import ZoneTransitionOwner


def _vanilla_creature_record(engine):
    for record in engine.card_db.iter_cards():
        if (
            "Creature" in record.type_line
            and "Instant" not in record.type_line
            and "Sorcery" not in record.type_line
            and getattr(record, "layout", "normal") == "normal"
            and not getattr(record, "faces", None)
            and not getattr(record, "oracle_text", "")
        ):
            return record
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


def _add_card(engine, record, *, owner="A", controller=None, zone="battlefield", ref=None, counter=1):
    ctrl = owner if controller is None else controller
    oid = f"b2w5-{record.oracle_id[:8]}-{len(engine.state.cards) + 1}"
    card = CardInstance(
        object_id=oid,
        ref=ref or f"B2W5-{len(engine.state.cards) + 1}",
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


def _put_stack_spell(engine, card, *, item_ref="S-B2W5"):
    card.zone = "stack"
    card.controller = card.owner
    item = StackItem(
        stack_id=item_ref,
        ref=item_ref,
        kind="spell",
        controller=card.controller,
        label=card.printed_name,
        card_object_id=card.object_id,
    )
    engine.state.stack.append(item)
    return item


def _setup_carried_static_spell(engine, enchantment_rec, creature_rec, *, prefix="1"):
    source = _add_card(engine, enchantment_rec, owner="A", zone="battlefield")
    spell = _add_card(engine, creature_rec, owner="A", zone="stack", counter=2)
    origin_id = spell.logical_object_id
    _put_stack_spell(engine, spell, item_ref=f"S-4007B-{prefix}")

    bf_effect = ContinuousEffect(
        effect_id=f"ce-4007b-bf-{prefix}",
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
        effect_id=f"ce-4007b-stack-{prefix}",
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
    engine.state.continuous_effects.extend([bf_effect, stack_only_effect])
    spell.annotations[STATIC_ABILITY_GRANTED_FIELD] = [
        StaticGrantedAbility(f"ann-bf-{prefix}", source.ref, "Ward {1}", ("battlefield",)).to_dict(),
        StaticGrantedAbility(f"ann-stack-{prefix}", source.ref, "SplitSecond", ("stack",)).to_dict(),
    ]
    return source, spell, bf_effect


def _keywords(engine, card, **kwargs):
    data = engine._effective_card_data(card, **kwargs)
    return list(data.get("keywords") or ())


class RulesB2W5Cr4007bLiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        probe = make_session(cls.db, cls.mishra, cls.zimone, seed=400702).engine
        cls.creature_rec = _vanilla_creature_record(probe)
        cls.enchantment_rec = _enchantment_record(probe)

    def setUp(self):
        self.engine = make_session(self.db, self.mishra, self.zimone, seed=400702).engine

    def test_carried_static_abilities_are_live_in_effective_card_data_without_duplicates(self):
        _, spell, bf_effect = _setup_carried_static_spell(
            self.engine, self.enchantment_rec, self.creature_rec, prefix="live"
        )
        baseline = _keywords(self.engine, spell)
        self.assertNotIn("Hexproof", baseline)
        self.assertNotIn("Ward {1}", baseline)

        owner = ZoneTransitionOwner(self.engine)
        owner.move_card(spell.object_id, "battlefield", controller="A", reason="resolve")

        kws = _keywords(self.engine, spell)
        self.assertEqual(kws.count("Hexproof"), 1)
        self.assertEqual(kws.count("Ward {1}"), 1)
        self.assertNotIn("CantBeCountered", kws)
        self.assertNotIn("SplitSecond", kws)

        # Early-layer reads (below Layer.ABILITY) skip Layer 6 carried effects cleanly.
        early = _keywords(self.engine, spell, maximum_layer=Layer.COLOR)
        self.assertNotIn("Hexproof", early)
        self.assertNotIn("Ward {1}", early)

        # Journal entry remains authoritative and updated to arrival incarnation.
        carried = next(
            eff for eff in self.engine.state.continuous_effects if eff.effect_id == bf_effect.effect_id
        )
        self.assertEqual(
            carried.related_object,
            ContinuousObjectIdentity(spell.object_id, spell.logical_object_id),
        )

    def test_source_phase_out_and_departure_after_resolution_stop_carried_abilities(self):
        source, spell, _ = _setup_carried_static_spell(
            self.engine, self.enchantment_rec, self.creature_rec, prefix="src"
        )
        owner = ZoneTransitionOwner(self.engine)
        owner.move_card(spell.object_id, "battlefield", controller="A", reason="resolve")

        self.assertIn("Hexproof", _keywords(self.engine, spell))
        self.assertIn("Ward {1}", _keywords(self.engine, spell))

        # Phased-out source stops granting while absent.
        source.phased_out = True
        kws_phased = _keywords(self.engine, spell)
        self.assertNotIn("Hexproof", kws_phased)
        self.assertNotIn("Ward {1}", kws_phased)

        source.phased_out = False
        kws_restored = _keywords(self.engine, spell)
        self.assertIn("Hexproof", kws_restored)
        self.assertIn("Ward {1}", kws_restored)

        # Source leaving the battlefield stops both journal and annotation grants.
        owner.move_card(source.object_id, "graveyard", reason="destroy source")
        kws_after_src = _keywords(self.engine, spell)
        self.assertNotIn("Hexproof", kws_after_src)
        self.assertNotIn("Ward {1}", kws_after_src)

    def test_source_present_false_is_not_resynthesized_from_continuation_annotation(self):
        source, spell, bf_effect = _setup_carried_static_spell(
            self.engine, self.enchantment_rec, self.creature_rec, prefix="flag"
        )
        owner = ZoneTransitionOwner(self.engine)
        owner.move_card(spell.object_id, "battlefield", controller="A", reason="resolve")
        self.assertIn("Hexproof", _keywords(self.engine, spell))
        self.assertEqual(source.zone, "battlefield")

        from dataclasses import replace

        self.engine.state.continuous_effects[:] = [
            replace(eff, source_present=False) if eff.effect_id == bf_effect.effect_id else eff
            for eff in self.engine.state.continuous_effects
        ]
        kws = _keywords(self.engine, spell)
        self.assertNotIn("Hexproof", kws)
        self.assertIn("Ward {1}", kws)

    def test_permanent_departure_and_reentry_expire_carried_abilities(self):
        _, spell, bf_effect = _setup_carried_static_spell(
            self.engine, self.enchantment_rec, self.creature_rec, prefix="depart"
        )
        owner = ZoneTransitionOwner(self.engine)
        owner.move_card(spell.object_id, "battlefield", controller="A", reason="resolve")
        self.assertIn("Hexproof", _keywords(self.engine, spell))
        self.assertIn("Ward {1}", _keywords(self.engine, spell))

        # Leave battlefield -> expired.
        owner.move_card(spell.object_id, "graveyard", reason="destroy")
        self.assertNotIn(STATIC_ABILITY_CONTINUATION_FIELD, spell.annotations)
        self.assertFalse(
            any(eff.effect_id == bf_effect.effect_id for eff in self.engine.state.continuous_effects)
        )
        self.assertNotIn("Hexproof", _keywords(self.engine, spell))
        self.assertNotIn("Ward {1}", _keywords(self.engine, spell))

        # Re-enter battlefield -> new CR 400.7 object has neither ability.
        owner.move_card(spell.object_id, "battlefield", controller="A", reason="reanimate")
        kws_reentered = _keywords(self.engine, spell)
        self.assertNotIn("Hexproof", kws_reentered)
        self.assertNotIn("Ward {1}", kws_reentered)

    def test_layer_6_timestamp_interaction_with_remove_all_abilities(self):
        source, spell, _ = _setup_carried_static_spell(
            self.engine, self.enchantment_rec, self.creature_rec, prefix="layer6"
        )
        owner = ZoneTransitionOwner(self.engine)
        owner.move_card(spell.object_id, "battlefield", controller="A", reason="resolve")
        self.assertIn("Hexproof", _keywords(self.engine, spell))
        self.assertIn("Ward {1}", _keywords(self.engine, spell))

        later_ts = max(100, spell.zone_timestamp + 10)
        self.engine.state.continuous_effects.append(
            ContinuousEffect(
                effect_id="ce-remove-all-later",
                source_id=source.object_id,
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=later_ts,
                operations=(ContinuousOperation("remove_all_abilities"),),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                applies=ObjectQuerySpec(zones=("battlefield",)),
                locked_objects=(ContinuousObjectIdentity(spell.object_id, spell.logical_object_id),),
            )
        )
        kws = _keywords(self.engine, spell)
        self.assertNotIn("Hexproof", kws)
        self.assertNotIn("Ward {1}", kws)

    def test_stale_binding_fails_closed_and_malformed_annotation_raises(self):
        source = _add_card(self.engine, self.enchantment_rec, owner="A", zone="battlefield")
        perm = _add_card(self.engine, self.creature_rec, owner="A", zone="battlefield", counter=5)

        stale = StaticAbilityContinuation(
            binding=ContinuationBinding(
                object_id=perm.object_id,
                origin_zone="stack",
                destination_zone="battlefield",
                origin_logical_object_id=f"{perm.object_id}@3",
                destination_logical_object_id=f"{perm.object_id}@4",
                rule_id="400.7b",
            ),
            abilities=(StaticGrantedAbility("ann-stale", source.ref, "Flying", ("battlefield",)),),
        )
        perm.annotations[STATIC_ABILITY_CONTINUATION_FIELD] = stale.to_dict()
        self.assertNotIn("Flying", _keywords(self.engine, perm))

        perm.annotations[STATIC_ABILITY_CONTINUATION_FIELD] = {"bad": True}
        with self.assertRaises(GameRuleError):
            _keywords(self.engine, perm)

    def test_json_state_roundtrip_preserves_carried_static_abilities_identically(self):
        _, spell, _ = _setup_carried_static_spell(
            self.engine, self.enchantment_rec, self.creature_rec, prefix="replay"
        )
        owner = ZoneTransitionOwner(self.engine)
        owner.move_card(spell.object_id, "battlefield", controller="A", reason="resolve")
        before = _keywords(self.engine, spell)
        self.assertIn("Hexproof", before)
        self.assertIn("Ward {1}", before)

        payload = json.loads(json.dumps(self.engine.state.to_dict()))
        restored_engine = make_session(self.db, self.mishra, self.zimone, seed=400702).engine
        restored_engine.state = GameState.from_dict(payload)
        restored_spell = restored_engine.state.cards[spell.object_id]
        after = _keywords(restored_engine, restored_spell)
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
