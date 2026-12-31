from __future__ import annotations

from collections.abc import Mapping


HANDLER_ID = "continuous.characteristics.linked-exile-creature.v1"
CAPABILITY = "continuous.characteristics.linked_exile_creature"
TYPE_OPERATION = "set_linked_exile_creature_subtypes"
STATS_OPERATION = "set_linked_exile_creature_stats"
OPERATIONS = frozenset({TYPE_OPERATION, STATS_OPERATION})


def linked_exile_characteristic_candidates(value):
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError("A linked setting requires at least one typed exile incarnation")
    expected = {"object_id", "ref", "logical_object_id"}
    if any(not isinstance(row, Mapping) or set(row) != expected
           or any(type(member) is not str or not member for member in row.values()) for row in value):
        raise ValueError("Linked exile candidates require complete object identities")
    if len({row["object_id"] for row in value}) != len(value):
        raise ValueError("A linked setting cannot repeat an exile incarnation")
    return tuple(value)


MODIFIER_HANDLER = "continuous.characteristics.linked-exile-modifier.v1"
MODIFIER_CAPABILITY = "continuous.characteristics.linked_exile_modifier"
MODIFIER_OPERATION = "modify_by_linked_exile_stats"
SELF_STATS = "self_creature_stats"
EQUIPPED_POWER = "equipped_power"
MODIFIER_SCOPES = (SELF_STATS, EQUIPPED_POWER)
ENTRY_TEMPLATE = "linked-characteristic-additive-exile-v1"
STATIC_TEMPLATE = "linked-exile-additive-characteristics-v1"
EQUIP_LINE = "Equip {2} ({2}: Attach to target creature you control. Equip only as a sorcery.)"


def _require_scope(scope):
    if type(scope) is not str or scope not in MODIFIER_SCOPES:
        raise ValueError("Unknown linked exile modifier scope")


def modifier_candidates(value):
    from .continuous_effect_values import ContinuousObjectIdentity

    if not isinstance(value, Mapping) or set(value) != {"objects", "source", "binding_id", "scope"}:
        raise ValueError("A linked adjustment requires its scope, source and public links")
    _require_scope(value["scope"])
    if type(value["binding_id"]) is not str or not value["binding_id"].strip():
        raise ValueError("A linked adjustment needs an ability pair")
    source = ContinuousObjectIdentity.from_dict(value["source"])
    return source, linked_exile_characteristic_candidates(value["objects"])


def validate_modifier_effect(effect):
    from .continuous_effect_values import ContinuousEffectOrigin, ContinuousEffectRelation
    from .object_predicate import ObjectQuerySpec

    operation, = effect.operations
    source, _ = modifier_candidates(operation.value)
    attached = operation.value["scope"] == EQUIPPED_POWER
    relation = (ContinuousEffectRelation.SOURCE_ATTACHED_TO_OBJECT if attached
                else ContinuousEffectRelation.SOURCE_OBJECT)
    if (effect.sublayer != "7c" or effect.origin is not ContinuousEffectOrigin.STATIC_ABILITY
            or effect.source_id != source.object_id or effect.relation is not relation
            or effect.applies != ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
            or effect.related_object is None or effect.recipient_scope_anchor is not None
            or not attached and effect.related_object != source
            or attached and effect.related_object.object_id == source.object_id):
        raise ValueError("A linked adjustment requires its exact live layer 7c recipient")
