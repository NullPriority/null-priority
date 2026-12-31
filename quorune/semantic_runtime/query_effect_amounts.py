from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, Mapping, Protocol

from ..dynamic_characteristics import query_characteristic_count
from ..live_battlefield_quantities import current_live_battlefield_count, current_live_attacking_shared_type_count
from ..live_battlefield_quantity_model import LiveBattlefieldQuantitySpec
from ..shared_type_doors import RoomDoorQuantity
from ..query_effect_amount_model import (
    PublicQueryAmountError,
    PublicQueryAmountSpec,
    CastXAmountSpec,
    ATTACK_SHARED_TYPE_AMOUNT_VERSION,
    SOURCE_SHARED_TYPE_AMOUNT_VERSION,
    ENTRY_SHARED_TYPE_AMOUNT_VERSION,
    MAX_SHARED_TYPE_AMOUNT_VERSION,
    SOURCE_EQUIPMENT_COUNT_QUANTITY,
)


class PublicQueryAmountHost(Protocol):
    state: Any
    semantics: Any

    def _effective_card_data(
        self,
        card: Any,
        *,
        maximum_layer: Any | None = None,
        _enforce_static_component_applicability: bool = True,
    ) -> Mapping[str, Any]: ...

    def _public_object_query_result(self, card: Any) -> Any: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...


@dataclass(frozen=True, slots=True)
class _ResolutionQuantitySource:
    controller: str
    ref: str


def _live_quantity_source(host, item, quantity):
    """Exclude the original source object, never its later incarnation."""
    source_id = getattr(item, 'source_object_id', None) or getattr(item, 'card_object_id', None)
    source = host.state.cards.get(source_id)
    context = getattr(item, 'context', None)
    identity = context.get('source_logical_object_id') if isinstance(context, Mapping) else None
    if type(identity) is not str or not identity:
        raise PublicQueryAmountError('Source-excluding quantity requires its captured logical identity')
    if source is None or source.logical_object_id != identity:
        quantity = replace(quantity, exclude_source=False)
    return quantity, source.ref if source is not None else None


def _relative_quantity(host, item, spec: PublicQueryAmountSpec):
    quantity = spec.quantity
    if spec.schema_version == 3:
        from ..event_counter_reference import resolve_event_counter_recipient

        if item.context.get("event") != "creature.attacks":
            raise PublicQueryAmountError("Attack-relative counts require a sealed attack occurrence")
        reference = resolve_event_counter_recipient(host, item)
        return (replace(quantity, exclude_source=False), None) if reference is None else (quantity, reference)
    if quantity.exclude_source:
        return _live_quantity_source(host, item, quantity)
    return quantity, None


def _upkeep_damage_player(host, item, value):
    """Bind the controlled collection to the same sealed seat as the damage."""
    if (not getattr(item, "semantic_key", None)
            or getattr(item, "kind", None) not in {"triggered_ability", "triggered_ability_copy"}
            or item.context.get("event") != "step.begin"):
        return None
    from ..replacement.immutable import thaw_value
    from ..rules.scheduled_player_shapes import upkeep_damage_program_dependencies

    program = host.semantics.get(item.semantic_key)
    if program is None:
        return None
    try:
        required = upkeep_damage_program_dependencies(program)
    except (TypeError, ValueError) as exc:
        raise PublicQueryAmountError(str(exc)) from exc
    if not required:
        return None
    seat = item.context.get("player")
    if (not set(required) <= set(program.capability_dependencies) or item.targets
            or thaw_value(value) != thaw_value(program.effects[0]["amount"])
            or item.context.get("step") != "upkeep"
            or type(seat) is not str or seat not in host.state.players or not host.state.players[seat].in_game):
        raise PublicQueryAmountError("Counted upkeep damage lost its original participant or quantity")
    return seat


def _current_shared_type_count(host, item, spec, controller):
    from ..continuous_effect_model import ContinuousObjectIdentity
    from ..object_query import query_objects
    from ..rules.entry_creature_type_mana import current_or_last_entrant_creature_types
    from ..rules.shared_type_library import materialize_shared_type_source
    from ..shared_creature_type_model import (
        SharedCreatureTypeObject, canonical_creature_types, shared_creature_type_count,
    )

    if controller != item.controller:
        raise PublicQueryAmountError("A shared type count requires the ability controller")
    is_entrant = spec.schema_version == ENTRY_SHARED_TYPE_AMOUNT_VERSION
    subject = (current_or_last_entrant_creature_types(host, item) if is_entrant
               else materialize_shared_type_source(host, item))
    query = replace(spec.quantity.query, controller=controller)
    peers = tuple(
        SharedCreatureTypeObject(
            ContinuousObjectIdentity(row.object_id, row.logical_object_id),
            canonical_creature_types(row.subtypes),
        )
        for row in query_objects(host.affected_permanent_object_rows(controller), query)
    )
    return shared_creature_type_count(
        peers, recipient=subject.identity, creature_types=subject.creature_types, exclude_recipient=not is_entrant,
    )


def _current_public_amount_count(host, item, spec, controller, stack_ref):
    from ..rules.opponents_attacked import (
        OpponentsAttacked, OpponentsBeingAttacked, opponents_attacked, opponents_being_attacked,
    )
    if isinstance(spec.quantity, OpponentsAttacked):
        if controller != item.controller or item.context.get("event") != "creature.attacks":
            raise PublicQueryAmountError("Attack history requires an attack trigger and its controller")
        return opponents_attacked(host.state, controller)
    if isinstance(spec.quantity, OpponentsBeingAttacked):
        if controller != item.controller or item.context.get("event") != "creature.attacks":
            raise PublicQueryAmountError("Attacking opponents count requires an attack trigger and its controller")
        return opponents_being_attacked(host, controller)
    if spec.schema_version == MAX_SHARED_TYPE_AMOUNT_VERSION:
        from ..native_rules import native
        from ..object_query import query_objects
        from ..shared_creature_type_model import canonical_creature_types

        if controller != item.controller:
            raise PublicQueryAmountError("A type maximum requires the ability controller")
        query = replace(spec.quantity.query, controller=controller)
        rows = query_objects(host.affected_permanent_object_rows(controller), query)
        return native.native_shared_creature_maximum([canonical_creature_types(row.subtypes) for row in rows])
    if spec.quantity == SOURCE_EQUIPMENT_COUNT_QUANTITY:
        from ..rules.source_equipment_quantity import resolve_source_equipment_count

        return resolve_source_equipment_count(host, item, controller)
    if isinstance(spec.quantity, RoomDoorQuantity):
        from ..card_program_faces import controlled_unlocked_room_door_count

        return controlled_unlocked_room_door_count(host.state, controller, host._public_object_query_result)
    if spec.schema_version in {SOURCE_SHARED_TYPE_AMOUNT_VERSION, ENTRY_SHARED_TYPE_AMOUNT_VERSION}:
        return _current_shared_type_count(host, item, spec, controller)
    if spec.schema_version == ATTACK_SHARED_TYPE_AMOUNT_VERSION:
        from ..event_counter_reference import resolve_event_counter_recipient

        if item.context.get("event") != "creature.attacks":
            raise PublicQueryAmountError("Shared-type attack counts require a sealed attack occurrence")
        source_ref = resolve_event_counter_recipient(host, item)
        if source_ref is None:
            return 0
        return current_live_attacking_shared_type_count(host, controller, spec.quantity, source_ref=source_ref)
    quantity, source_ref = _relative_quantity(host, item, spec)
    if isinstance(quantity, LiveBattlefieldQuantitySpec):
        return current_live_battlefield_count(host, controller, quantity, source_ref=source_ref)
    return query_characteristic_count(
        host, _ResolutionQuantitySource(controller=controller, ref=source_ref or stack_ref), quantity,
    )


def resolve_public_query_amount(
    host: PublicQueryAmountHost,
    value: Mapping[str, Any],
    item: Any,
    *,
    query_player: str | None = None,
) -> int:
    """Resolve for an explicit or scheduled query player, otherwise the locked controller."""

    spec = PublicQueryAmountSpec.from_dict(value)
    if query_player is None:
        query_player = _upkeep_damage_player(host, item, value)
    controller = getattr(item, "controller", None) if query_player is None else query_player
    stack_ref = getattr(item, "ref", None)
    if type(controller) is not str or not controller:
        raise PublicQueryAmountError(
            "Public query effect amount requires a stack controller"
        )
    if type(stack_ref) is not str or not stack_ref:
        raise PublicQueryAmountError(
            "Public query effect amount requires stack identity"
        )
    if spec.binding_id is not None:
        cache = item.context.get("declared_public_amounts", {})
        if not isinstance(cache, dict):
            raise PublicQueryAmountError("Declared amount continuation is malformed")
        if spec.binding_id in cache:
            previous = cache[spec.binding_id]
            if (
                not isinstance(previous, Mapping)
                or set(previous) != {"controller", "quantity", "value"}
                or previous["controller"] != controller
                or previous["quantity"] != spec.quantity.to_dict()
                or type(previous["value"]) is not int
                or previous["value"] < 0
            ):
                raise PublicQueryAmountError("Declared amount continuation changed its identity or value")
            # Mapping equality alone aliases bool and integer fields. Replay the
            # original typed decoder before trusting a persisted signature.
            PublicQueryAmountSpec.from_dict({**spec.to_dict(), "quantity": previous["quantity"]})
            return spec.coefficient * previous["value"]
    try:
        count = _current_public_amount_count(host, item, spec, controller, stack_ref)
    except ValueError as exc:
        raise PublicQueryAmountError(str(exc)) from exc
    if type(count) is not int or count < 0:
        raise PublicQueryAmountError("Public quantity is unavailable or malformed")
    if spec.binding_id is not None:
        # Publish only after the observation succeeds. A failed read must
        # leave the stack context byte-for-byte unchanged for retry.
        record = {"controller": controller, "quantity": spec.quantity.to_dict(), "value": count}
        item.context.setdefault("declared_public_amounts", {})[spec.binding_id] = record
    return spec.coefficient * count


def resolve_cast_x_amount(value: Mapping[str, Any], item: Any) -> int:
    """Consume, never choose or price, the cost owner's persisted stack X."""
    from ..query_effect_amount_model import CAST_X_HALF_LIFE_DRAW_VERSION
    from ..rules.cast_x_half_life_draw import resolve_cast_x_half_life_draw_amount

    spec = CastXAmountSpec.from_dict(value)
    if spec.schema_version == CAST_X_HALF_LIFE_DRAW_VERSION:
        return resolve_cast_x_half_life_draw_amount(item)
    amount = getattr(item, "x_value", None)
    if amount is None:
        if spec.schema_version == 3:
            raise PublicQueryAmountError("Cast-X bonus requires an actual announced X")
        amount = 0
    if type(amount) is not int or amount < 0:
        raise PublicQueryAmountError("Announced cast X is malformed")
    return spec.coefficient * amount + spec.bonus


def resolve_x_value(effect: Mapping[str, Any], item: Any) -> int:
    """Resolve a non-negative integer X value from ``effect`` then ``item.context``."""
    for key in ("x_value", "chosen_x", "x", "value_x"):
        raw = effect.get(key)
        if isinstance(raw, int) and not isinstance(raw, bool):
            return max(0, raw)
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("x_value", "chosen_x", "x", "value_x"):
            raw = context.get(key)
            if isinstance(raw, int) and not isinstance(raw, bool):
                return max(0, raw)
    return 0


__all__ = [
    "PublicQueryAmountHost",
    "resolve_public_query_amount",
    "resolve_cast_x_amount",
    "resolve_x_value",
]
