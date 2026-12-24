from __future__ import annotations

import unittest
from types import SimpleNamespace

from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    Layer,
)
from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects
from quorune.damage_modifier_state import (
    ChosenDamageSource,
    DamageModifierDuration,
    DamageModifierError,
    DamagePreventionShield,
    DamageSubject,
    PreventionMode,
)
from quorune.damage_prevention import _shield_replacement_effect
from quorune.damage_prevention_aftermath import (
    PreventionAftermathError,
    prepare_prevention_aftermath,
)
from quorune.damage_source import REPRESENTED_DAMAGE_SOURCE_ZONES
from quorune.object_predicate import (
    ObjectQueryError,
    ObjectQuerySpec,
    validate_chosen_damage_source_predicate,
)
from quorune.replacement import ReplaceableEvent
from quorune.replacement.applicability import condition_matches
from quorune.semantic_runtime.attached_continuous import (
    ATTACHED_FIXED_CHARACTERISTICS_HANDLER_ID,
    AttachedFixedCharacteristicsHandler,
)
from quorune.semantic_runtime.continuous_components import ContinuousEffectSourceContext
from quorune.target_numeric import (
    TargetNumericCharacteristic,
    TargetNumericCharacteristicSpec,
    TargetNumericComparison,
)


def _v3_chosen_source(predicate: ObjectQuerySpec, *, version: int = 3, zone: str = "battlefield", types: tuple[str, ...] = ("creature",)) -> ChosenDamageSource:
    logical = "obj-1@1"
    identity_keys = (f"{logical}|{zone}",)
    if version == 4:
        identity_keys = (f"{logical}|stack", "obj-1@2|battlefield")
        zone = "stack"
    return ChosenDamageSource(
        ref="card-1",
        object_id="obj-1",
        predicate=predicate,
        snapshot_version=version,
        logical_object_id=logical,
        oracle_id="oracle-1",
        printed_name="Source",
        controller="A",
        owner="A",
        zone=zone,
        types=types,
        identity_keys=identity_keys,
    )


def _damage_event(
    *,
    identity_key: str = "obj-1@1|battlefield",
    colors: tuple[str, ...] = ("R",),
    types: tuple[str, ...] = ("creature",),
    subtypes: tuple[str, ...] = ("wizard",),
    supertypes: tuple[str, ...] = ("legendary",),
    keywords: tuple[str, ...] = ("flying",),
    controller: str = "A",
    owner: str = "A",
    amount: int = 3,
    target_ref: str = "B",
    target_kind: str = "player",
    target_controller: str = "B",
) -> ReplaceableEvent:
    return ReplaceableEvent(
        event_id="dmg-1",
        kind="damage",
        affected_player=target_controller,
        payload={
            "source_identity_key": identity_key,
            "source_object_id": "obj-1",
            "source_colors": list(colors),
            "source_types": list(types),
            "source_subtypes": list(subtypes),
            "source_supertypes": list(supertypes),
            "source_keywords": list(keywords),
            "source_controller": controller,
            "source_owner": owner,
            "amount": amount,
            "target": target_ref,
            "target_kind": target_kind,
            "target_controller": target_controller,
            "combat": False,
            "unpreventable": False,
        },
    )


def _attached_descriptor(modifier: dict, *, subject_types: list[str] | None = None) -> dict:
    return {
        "handler_id": ATTACHED_FIXED_CHARACTERISTICS_HANDLER_ID,
        "schema_version": 1,
        "event": "characteristics.evaluate",
        "condition": {
            "relation": "source_attached_object",
            **({"types_all": subject_types} if subject_types is not None else {}),
        },
        "modifier": {
            "type_operations": [],
            "color_operations": [],
            "add_abilities": [],
            "remove_abilities": [],
            "remove_all_abilities": False,
            "add_rules_text": [],
            "add_ability_fragments": [],
            "power": 0,
            "toughness": 0,
            "base_power": None,
            "base_toughness": None,
            "quantity": None,
            "quantity_power": 0,
            "quantity_toughness": 0,
            **modifier,
        },
    }


def _attached_context(source_id: str = "aura-1", target_id: str = "bear-1", timestamp: int = 5) -> ContinuousEffectSourceContext:
    return ContinuousEffectSourceContext(
        source_object_id=source_id,
        source_ref=source_id,
        source_logical_object_id=f"{source_id}@1",
        source_controller="A",
        source_timestamp=timestamp,
        component_id="cmp-1",
        attached_object=ContinuousObjectIdentity(target_id, f"{target_id}@1"),
    )


class RulesB1W3CR615And613Tests(unittest.TestCase):
    def test_b1w3_chosen_source_predicate_rejects_unowned_fields_v3_and_v4(self) -> None:
        base = {"zones": REPRESENTED_DAMAGE_SOURCE_ZONES, "known_to_actor": True}
        valid = ObjectQuerySpec(**base)
        self.assertEqual(valid, validate_chosen_damage_source_predicate(valid))

        unowned_cases = (
            ObjectQuerySpec(**base, types_any=("creature", "artifact")),
            ObjectQuerySpec(**base, excluded_controllers=("C",)),
            ObjectQuerySpec(**base, minimum_color_count=2),
            ObjectQuerySpec(**base, commander=True),
            ObjectQuerySpec(
                zones=("battlefield",),
                types_all=("creature",),
                known_to_actor=True,
                numeric_characteristic=TargetNumericCharacteristicSpec(
                    characteristic=TargetNumericCharacteristic.POWER,
                    comparison=TargetNumericComparison.AT_MOST,
                    value=2,
                ),
            ),
            ObjectQuerySpec(
                zones=("graveyard",),
                token=False,
                known_to_actor=True,
                mana_value_max=2,
            ),
            ObjectQuerySpec(
                zones=("battlefield",),
                types_all=("creature",),
                permanent_mana_value_max=2,
            ),
            ObjectQuerySpec(
                zones=("battlefield",),
                controlled_by_nonowner=True,
            ),
        )
        for bad in unowned_cases:
            with self.subTest(bad=bad):
                with self.assertRaises(ObjectQueryError):
                    validate_chosen_damage_source_predicate(bad)
                with self.assertRaises(DamageModifierError):
                    _v3_chosen_source(bad, version=3)
                with self.assertRaises(DamageModifierError):
                    _v3_chosen_source(bad, version=4)

        # v4 (CR 400.7c permanent-spell successor) must also reject known_to_actor=False
        # and other invalid predicates identically to v3.
        hidden = ObjectQuerySpec(zones=("battlefield",), known_to_actor=False)
        with self.assertRaises(DamageModifierError):
            _v3_chosen_source(hidden, version=4)

        # Valid v4 permanent-spell successor still works and matches both stack and battlefield successor.
        valid_v4 = _v3_chosen_source(
            ObjectQuerySpec(zones=("stack", "battlefield"), types_all=("creature",), known_to_actor=True),
            version=4,
        )
        self.assertIn("obj-1@1|stack", valid_v4.event_conditions()["source_identity_key"]["in"])
        self.assertIn("obj-1@2|battlefield", valid_v4.event_conditions()["source_identity_key"]["in"])

    def test_b1w3_chosen_source_rechecks_subtype_supertype_and_keyword(self) -> None:
        predicate = ObjectQuerySpec(
            zones=REPRESENTED_DAMAGE_SOURCE_ZONES,
            types_all=("creature",),
            subtypes_all=("wizard",),
            supertypes_all=("legendary",),
            keywords_all=("flying",),
            colors_any=("R", "U"),
            known_to_actor=True,
        )
        chosen = _v3_chosen_source(predicate, version=3)
        shield = DamagePreventionShield(
            shield_id="sh-1",
            source_id="src-1",
            controller="B",
            subject=DamageSubject(ref="B", kind="player", controller="B"),
            mode=PreventionMode.NEXT_INSTANCE,
            remaining=None,
            duration=DamageModifierDuration.UNTIL_END_OF_TURN,
            created_turn_sequence=1,
            chosen_source=chosen,
        )
        conditions = _shield_replacement_effect(shield).conditions
        self.assertTrue(condition_matches(conditions, _damage_event()))
        # Losing any required property prevents the shield from matching/consuming.
        self.assertFalse(condition_matches(conditions, _damage_event(subtypes=("goblin",))))
        self.assertFalse(condition_matches(conditions, _damage_event(supertypes=())))
        self.assertFalse(condition_matches(conditions, _damage_event(keywords=("haste",))))
        self.assertFalse(condition_matches(conditions, _damage_event(colors=("G",))))
        # Wrong identity key does not match even with identical properties.
        self.assertFalse(condition_matches(conditions, _damage_event(identity_key="obj-2@1|battlefield")))

    def test_b1w3_prevention_shield_applies_continuously_not_locked_in(self) -> None:
        chosen = _v3_chosen_source(
            ObjectQuerySpec(zones=("battlefield",), colors_all=("R",), known_to_actor=True),
            version=3,
        )
        shield = DamagePreventionShield(
            shield_id="sh-cont",
            source_id="src-cont",
            controller="B",
            subject=DamageSubject(ref="B", kind="player", controller="B"),
            mode=PreventionMode.AMOUNT,
            remaining=3,
            duration=DamageModifierDuration.UNTIL_END_OF_TURN,
            created_turn_sequence=1,
            chosen_source=chosen,
        )
        eff = _shield_replacement_effect(shield)
        # Before gaining red: does not apply.
        self.assertFalse(condition_matches(eff.conditions, _damage_event(colors=("G",))))
        # After becoming red at event time: applies continuously.
        self.assertTrue(condition_matches(eff.conditions, _damage_event(colors=("G", "R"))))

    def test_b1w3_attached_layer4_handles_supertype_type_and_subtype(self) -> None:
        handler = AttachedFixedCharacteristicsHandler()
        desc = _attached_descriptor(
            {
                "type_operations": [
                    {"op": "add_types", "field": "supertypes", "values": ["Legendary"]},
                    {"op": "add_types", "field": "card_types", "values": ["Artifact"]},
                    {"op": "add_types", "field": "subtypes", "values": ["Golem"]},
                ],
                "color_operations": [{"op": "set_colors", "values": ["U"]}],
            },
            subject_types=["creature"],
        )
        emitted = handler.lower(desc, _attached_context())
        self.assertEqual([e.layer for e in emitted], [Layer.TYPE, Layer.COLOR])
        # Layer 3 rename runs before Layer 4 type change, which runs before Layer 5 color change.
        rename = ContinuousEffect(
            effect_id="rename:3",
            source_id="other",
            layer=Layer.TEXT,
            sublayer="3",
            timestamp=100,
            origin=ContinuousEffectOrigin.STATIC_ABILITY,
            duration=ContinuousEffectDuration.WHILE_SOURCE_PRESENT,
            operations=(emitted[0].operations[0].__class__("set_name", "Sculpted"),),
        )
        base = CharacteristicState("Bear", controller="A", card_types={"Creature"}, subtypes={"Bear"})
        result = evaluate_continuous_effects(
            base,
            (*emitted, rename),
            context=ContinuousObjectIdentity("bear-1", "bear-1@1").to_dict(),
        )
        self.assertEqual(result.applied_effects, ("rename:3", "aura-1:cmp-1:4", "aura-1:cmp-1:5"))
        self.assertEqual(result.characteristics["name"], "Sculpted")
        self.assertIn("Legendary", result.characteristics["supertypes"])
        self.assertIn("Artifact", result.characteristics["card_types"])
        self.assertIn("Golem", result.characteristics["subtypes"])
        self.assertEqual(result.characteristics["colors"], ["U"])

    def test_b1w3_attached_and_layer6_add_keyword_counter_remove_and_prohibit(self) -> None:
        handler = AttachedFixedCharacteristicsHandler()
        desc = _attached_descriptor(
            {
                "add_abilities": ["Flying"],
                "remove_abilities": ["Trample"],
            },
            subject_types=["creature"],
        )
        attached_eff = handler.lower(desc, _attached_context())
        self.assertEqual(len(attached_eff), 1)
        self.assertEqual(attached_eff[0].layer, Layer.ABILITY)
        self.assertEqual(attached_eff[0].sublayer, "6")

        from quorune.continuous_effect_model import ContinuousOperation

        prohibit = ContinuousEffect(
            effect_id="prohibit:6",
            source_id="other",
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=10,
            origin=ContinuousEffectOrigin.STATIC_ABILITY,
            duration=ContinuousEffectDuration.WHILE_SOURCE_PRESENT,
            operations=(ContinuousOperation("prohibit_ability", "Flying"),),
        )
        kw_counter = ContinuousEffect(
            effect_id="counter:6",
            source_id="bear-1",
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=2,
            origin=ContinuousEffectOrigin.STATIC_ABILITY,
            duration=ContinuousEffectDuration.WHILE_SOURCE_PRESENT,
            operations=(ContinuousOperation("add_ability", "Vigilance"),),
        )
        base = CharacteristicState("Beast", controller="A", card_types={"Creature"}, abilities=["Trample"])
        result = evaluate_continuous_effects(
            base,
            (prohibit, attached_eff[0], kw_counter),
            context=ContinuousObjectIdentity("bear-1", "bear-1@1").to_dict(),
        )
        self.assertEqual(result.applied_effects, ("counter:6", "aura-1:cmp-1:6", "prohibit:6"))
        abilities = {a.casefold() for a in result.characteristics["abilities"]}
        self.assertIn("vigilance", abilities)
        self.assertNotIn("trample", abilities)
        self.assertNotIn("flying", abilities)

    def test_b1w3_attached_layer7_orders_7a_7b_7c_7d(self) -> None:
        handler = AttachedFixedCharacteristicsHandler()
        desc = _attached_descriptor(
            {
                "base_power": 2,
                "base_toughness": 4,
                "power": 1,
                "toughness": 2,
            },
            subject_types=["creature"],
        )
        attached_eff = handler.lower(desc, _attached_context(timestamp=5))
        self.assertEqual([(e.layer, e.sublayer) for e in attached_eff], [(Layer.POWER_TOUGHNESS, "7b"), (Layer.POWER_TOUGHNESS, "7c")])

        from quorune.continuous_effect_model import ContinuousOperation

        cda = ContinuousEffect(
            effect_id="cda:7a",
            source_id="bear-1",
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7a",
            timestamp=99,
            characteristic_defining=True,
            origin=ContinuousEffectOrigin.STATIC_ABILITY,
            duration=ContinuousEffectDuration.WHILE_SOURCE_PRESENT,
            operations=(ContinuousOperation("set_power_toughness", [7, 7]),),
        )
        switch = ContinuousEffect(
            effect_id="sw:7d",
            source_id="other",
            layer=Layer.POWER_TOUGHNESS,
            sublayer="7d",
            timestamp=1,
            origin=ContinuousEffectOrigin.STATIC_ABILITY,
            duration=ContinuousEffectDuration.WHILE_SOURCE_PRESENT,
            operations=(ContinuousOperation("switch_power_toughness", None),),
        )
        base = CharacteristicState("Bear", controller="A", card_types={"Creature"}, power=1, toughness=1)
        result = evaluate_continuous_effects(
            base,
            (switch, *attached_eff, cda),
            context=ContinuousObjectIdentity("bear-1", "bear-1@1").to_dict(),
        )
        self.assertEqual(result.applied_effects, ("cda:7a", "aura-1:cmp-1:7b", "aura-1:cmp-1:7c", "sw:7d"))
        # 7a sets 7/7, 7b sets 2/4, 7c adds +1/+2 -> 3/6, 7d switches -> 6/3.
        self.assertEqual((result.base_power, result.base_toughness), (2, 4))
        self.assertEqual((result.characteristics["power"], result.characteristics["toughness"]), (6, 3))

    def test_b1w3_prevention_aftermath_empty_on_zero_prevented_and_mixed_fails_closed(self) -> None:
        host = SimpleNamespace(
            state=SimpleNamespace(damage_prevention_shields=[], revision=0, event_sequence=0, event_seq=0, cards={}),
            apnap_order=lambda: ["A", "B"],
            _semantic_event_sources=lambda zones=None: [],
        )
        ev = _damage_event(amount=3)
        # Zero prevented damage produces no aftermath applications or instructions.
        prepared = prepare_prevention_aftermath(host, (ev,), damage_port=SimpleNamespace(), sources=())
        self.assertEqual(prepared.applications, ())
        self.assertEqual(prepared.instructions, ())
        self.assertEqual(prepared.consumed_selections, 0)
        # Mixed damage and non-damage aftermath must fail closed before mutation.
        from unittest.mock import patch
        from quorune.damage_prevention_aftermath import PreventionAftermathRequests
        mixed = PreventionAftermathRequests(
            applications=(),
            instructions=(),
            life=("life-req",),
            counters=(),
            damage=("dmg-req",),
        )
        with patch("quorune.damage_prevention_aftermath.prevention_aftermath_requests", return_value=mixed):
            with self.assertRaises(PreventionAftermathError):
                prepare_prevention_aftermath(host, (ev,), damage_port=SimpleNamespace())


if __name__ == "__main__":
    unittest.main()
