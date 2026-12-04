"""Apply a fixed Layer 6 mana grant to current public named lands."""

from dataclasses import dataclass

from ..ability_fragments import GrantedActivatedAbilitySpec, ability_fragment_to_dict
from ..continuous_effect_model import (
    ContinuousEffect, ContinuousEffectOrigin, ContinuousEffectRelation,
    ContinuousObjectIdentity, ContinuousOperation, Layer,
)
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from ..rules.resolved_land_name import CAPABILITY as NAME_CHOICE_CAPABILITY, GRANT_CAPABILITY
from ..util import normalize_card_name
from .context import SemanticNodeError


HANDLER = "continuous.ability.chosen-name-land-colorless-mana.v1"
DESCRIPTOR = FrozenMap({"handler_id": HANDLER, "event": "characteristics.evaluate", "schema_version": 1})
LANDS = ObjectQuerySpec(zones=("battlefield",), types_all=("land",))
GRANT = ability_fragment_to_dict(GrantedActivatedAbilitySpec(
    ability_id="granted:chosen-name-land:colorless",
    semantic_key="builtin:chosen-name-land:colorless",
    cost_text="{T}", effect_text="Add {C}.", tap_source=True, mana_ability=True,
    fixed_mana_outputs=((("C", 1),),),
))


@dataclass(frozen=True, slots=True)
class ChosenNameLandManaHandler:
    handler_id: str = HANDLER
    schema_version: int = 1
    family: str = GRANT_CAPABILITY
    event: str = "characteristics.evaluate"
    source_component_layer: Layer = Layer.ABILITY
    rule_references: tuple[str, ...] = ("106.1b", "201.3", "605.1a", "607.2d", "611.3a", "613.1f")
    capability_dependencies: tuple[str, ...] = (
        GRANT_CAPABILITY, NAME_CHOICE_CAPABILITY, "continuous.ability.fixed_query_grant", "mana.activated.fixed_output",
    )

    def validate(self, descriptor):
        if FrozenMap(descriptor) != DESCRIPTOR or type(descriptor.get("schema_version")) is not int:
            raise SemanticNodeError("Chosen-name land mana requires its closed static ability")
        return DESCRIPTOR

    def lower(self, descriptor, context):
        from _quorune_rules_native import chosen_name_lands

        self.validate(descriptor)
        names = context.source_designations.get("resolved_land_names", ())
        if not names:
            return ()
        if context.public_type_objects is None:
            raise SemanticNodeError("Chosen-name land mana needs current public land facts")
        facts = [
            (row.object_id, row.logical_object_id,
             row.zone == "battlefield" and not row.phased_out and "land" in row.types,
             [normalize_card_name(name) for name in row.public_rules_names])
            for row in context.public_type_objects
        ]
        recipients = set()
        for chosen in names:
            selected = chosen_name_lands(normalize_card_name(chosen), facts)
            if selected is None:
                raise SemanticNodeError("Chosen-name land mana received malformed public identities")
            recipients.update(selected)
        return tuple(
            ContinuousEffect(
                effect_id=f"{context.source_object_id}:{context.component_id}:{object_id}",
                source_id=context.source_object_id, layer=Layer.ABILITY, sublayer="6",
                timestamp=context.source_timestamp,
                operations=(ContinuousOperation("add_ability_fragment", GRANT),),
                origin=ContinuousEffectOrigin.STATIC_ABILITY, applies=LANDS,
                relation=ContinuousEffectRelation.SOURCE_NAMED_LAND_RECIPIENT,
                related_object=ContinuousObjectIdentity(object_id, logical_id),
            )
            for object_id, logical_id in sorted(recipients)
        )
