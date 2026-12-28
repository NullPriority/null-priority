from __future__ import annotations

from typing import Any, Mapping, Protocol

from .ability_fragments import canonical_ability_fragments
from .characteristic_fragments import (
    CHOSEN_COLOR_DEFINITION_QUANTITY_VERSION,
    CharacteristicCountKind,
    ConditionalKeywordSpec,
    DynamicPowerToughnessSpec,
    PowerToughnessCalculation,
    CharacteristicQuantityScope, SOURCE_LINKED_EXILE_QUANTITY_VERSION,
    CharacteristicQuantitySpec,
    CharacteristicQuantityReduction,
)
from .continuous_effects import Layer
from .characteristic_read_frames import memoized_characteristic_read, read_object_query_characteristics
from .object_query import ObjectDescription, object_matches_query, object_query_result, contextual_you
from .public_quantity_reductions import reduce_public_quantity
from .counter_snapshot import permanent_counter_total
from .util import unique_preserving_order


class DynamicCharacteristicHost(Protocol):
    state: Any

    def card_record(self, card: Any) -> Any: ...

    def _copyable_characteristics(self, card: Any) -> Mapping[str, Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...

    def _defending_player_for_attacker(self, attacker_id: str, target: str) -> str | None: ...

    def _effective_card_data(
        self,
        card: Any,
        *,
        maximum_layer: Layer | None = None,
        _enforce_static_component_applicability: bool = True,
    ) -> Mapping[str, Any]: ...


def _combat_land_count_seat(
    host: DynamicCharacteristicHost, source: Any, scope: CharacteristicQuantityScope,
) -> str | None:
    """Resolve the live attack's defending role or the source's ordinary player."""
    source_id = getattr(source, "object_id", None)
    current = host.state.cards.get(source_id)
    combat = host.state.combat
    current_source = (
        current is not None
        and current.logical_object_id == getattr(source, "logical_object_id", None)
        and current.zone == "battlefield"
        and not current.phased_out
    )
    target = combat.attackers.get(source_id) if combat is not None and current_source else None
    if target is not None:
        return host._defending_player_for_attacker(source_id, target)
    if scope is CharacteristicQuantityScope.ATTACKING_DEFENDER_ZONE:
        return None
    return contextual_you(source)


def _controlled_creature_attachment_ids(
    host: DynamicCharacteristicHost, controller: str, *, enforce_applicability: bool,
) -> tuple[str, ...]:
    from .attachments import attached_object_identity

    state = host.state
    player = state.players.get(controller)
    if player is None or not player.in_game:
        return ()
    attachments = []
    for object_id in player.zones["battlefield"]:
        creature = state.cards[object_id]
        if (creature.zone != "battlefield" or creature.phased_out
                or creature.controller != controller or not creature.attachments):
            continue
        effective = host._effective_card_data(
            creature, maximum_layer=Layer.COLOR,
            _enforce_static_component_applicability=enforce_applicability,
        )
        types, _, _ = host._type_parts(str(effective.get("type_line") or ""))
        if "creature" not in types:
            continue
        for attachment_id in creature.attachments:
            attachment = state.cards.get(attachment_id)
            if attachment is None:
                continue
            identity = attached_object_identity(state.cards, attachment)
            if identity is not None and identity.object_id == object_id:
                attachments.append(attachment_id)
    return tuple(dict.fromkeys(attachments))


def _attachment_quantity_object_ids(host, source, scope, *, enforce_applicability):
    if scope is CharacteristicQuantityScope.ATTACHED_TO_SOURCE:
        return tuple(source.attachments)
    if scope is CharacteristicQuantityScope.EQUIPMENT_ON_CONTROLLED_CREATURES:
        return _controlled_creature_attachment_ids(
            host, contextual_you(source), enforce_applicability=enforce_applicability,
        )
    from .attachments import attached_object_identity

    identity = attached_object_identity(host.state.cards, source)
    if identity is None:
        return None
    recipient = host.state.cards[identity.object_id]
    return tuple(object_id for object_id in dict.fromkeys(recipient.attachments)
                 if object_id in host.state.cards
                 and host.state.cards[object_id].attached_to == recipient.object_id)


def greatest_owned_commander_mana_value(host, owner: str) -> int:
    """Commander designation persists through zone and control changes (CR 903.3)."""
    from .public_quantity_reductions import public_mana_value

    return max((
        public_mana_value(host._effective_card_data(card, maximum_layer=Layer.COPY))
        for card in host.state.cards.values()
        if card.is_commander and card.owner == owner
    ), default=0)


def query_characteristic_count(
    host: DynamicCharacteristicHost,
    source: Any,
    quantity: CharacteristicQuantitySpec,
    *,
    _enforce_static_component_applicability: bool = True,
    _maximum_layer: Layer | None = Layer.COLOR,
) -> int:
    """Resolve a public quantity, using layer 5 unless a full view is requested."""
    if quantity.scope is CharacteristicQuantityScope.LINKED_GRAVEYARD_CHARACTERISTIC_COUNT:
        from .native_rules import native
        from .rules.linked_graveyard_mana import LINKED_GRAVEYARD_COUNT_PAIR

        return native.linked_graveyard_characteristic_count(host, source, LINKED_GRAVEYARD_COUNT_PAIR)
    linked_seat = None
    if quantity.scope in {CharacteristicQuantityScope.LINKED_OPPONENT_HAND, CharacteristicQuantityScope.LINKED_OPPONENT_DEFINITION}:
        from .rules.linked_entry_opponent import current_linked_entry_opponent

        linked_seat = current_linked_entry_opponent(host, source)
        if linked_seat is None:
            return quantity.offset
        if quantity.query is None or quantity.query.zones == ("hand",):
            return len(host.state.players[linked_seat].zones["hand"]) + quantity.offset
    if quantity.scope is CharacteristicQuantityScope.OWNED_COMMANDERS:
        return greatest_owned_commander_mana_value(host, contextual_you(source))
    if quantity.schema_version == 8:
        from .commander_cast_counts import controller_commander_cast_count
        return controller_commander_cast_count(host.state, contextual_you(source))
    if quantity.scope is CharacteristicQuantityScope.DEFINING_EXPERIENCE_COUNT:
        from .rules.live_modifier_quantities import defining_experience_quantity

        return defining_experience_quantity(host, source)
    if quantity.schema_version==5:
        from .public_zone_quantities import current_public_zone_quantity
        return current_public_zone_quantity(host,source,quantity,enforce_applicability=_enforce_static_component_applicability)

    if quantity.schema_version in {4, 11, 12, SOURCE_LINKED_EXILE_QUANTITY_VERSION,
                                   CHOSEN_COLOR_DEFINITION_QUANTITY_VERSION}:
        from .rules.live_modifier_quantities import current_modifier_quantity
        return current_modifier_quantity(host,source,quantity,enforce_applicability=_enforce_static_component_applicability)
    if quantity.schema_version == 3:
        return sum(query_characteristic_count(host, source, term,
                   _enforce_static_component_applicability=_enforce_static_component_applicability,_maximum_layer=_maximum_layer)
                   for term in quantity.terms) * quantity.multiplier + quantity.offset
    if quantity.scope is CharacteristicQuantityScope.CONTROLLER_OPPONENT_COUNT:
        return current_opponent_count(host.state,contextual_you(source)) * quantity.multiplier + quantity.offset
    if quantity.reduction is CharacteristicQuantityReduction.DEVOTION:
        from .devotion import current_devotion
        return current_devotion(host,contextual_you(source),quantity.mana_colors,
            include_modifiers=_enforce_static_component_applicability,
            _enforce_static_component_applicability=_enforce_static_component_applicability) * quantity.multiplier + quantity.offset
    if quantity.scope is CharacteristicQuantityScope.SOURCE_COUNTER:
        if quantity.reduction is CharacteristicQuantityReduction.TOTAL_COUNTERS:
            return permanent_counter_total(source.counters) * quantity.multiplier + quantity.offset
        assert quantity.counter_name is not None
        raw = source.counters.get(quantity.counter_name, 0)
        if type(raw) is not int or raw < 0:
            raise ValueError(
                "Characteristic source counters must be nonnegative integers"
            )
        return raw * quantity.multiplier + quantity.offset

    assert quantity.query is not None
    zone = quantity.query.zones[0]
    controller = contextual_you(source)
    if linked_seat is not None:
        object_ids = tuple(host.state.players[linked_seat].zones[zone])
        _maximum_layer = Layer.COLOR
    elif quantity.scope in {
        CharacteristicQuantityScope.ATTACHED_TO_SOURCE,
        CharacteristicQuantityScope.ATTACHED_TO_RECIPIENT,
        CharacteristicQuantityScope.EQUIPMENT_ON_CONTROLLED_CREATURES,
    }:
        object_ids = _attachment_quantity_object_ids(
            host, source, quantity.scope, enforce_applicability=_enforce_static_component_applicability,
        )
        if object_ids is None:
            return 0
    elif quantity.scope in {
        CharacteristicQuantityScope.ATTACKING_DEFENDER_ZONE,
        CharacteristicQuantityScope.COMBAT_STATE_BASIC_LAND_ZONE,
    }:
        counted_player = _combat_land_count_seat(host, source, quantity.scope)
        player = host.state.players.get(counted_player)
        if player is None or not player.in_game:
            return 0
        object_ids = tuple(player.zones[zone])
        _maximum_layer = Layer.COLOR
    elif quantity.scope is CharacteristicQuantityScope.CONTROLLER_ZONE:
        object_ids = tuple(host.state.players[controller].zones[zone])
    elif quantity.scope is CharacteristicQuantityScope.OPPONENT_ZONES:
        object_ids = tuple(
            object_id
            for seat, player in host.state.players.items()
            if seat != controller and player.in_game
            for object_id in player.zones[zone]
        )
    else:
        object_ids = tuple(
            object_id
            for player in host.state.players.values()
            if quantity.schema_version != 7 or player.in_game
            for object_id in player.zones[zone]
        )

    if zone == "hand":
        # The closed hand grammar carries no identity predicates. Counting the
        # zone directly keeps hidden card characteristics outside this owner.
        return len(object_ids) * quantity.multiplier + quantity.offset

    def reduce():
        return _reduce_characteristic_collection(
            host, source, quantity, zone, object_ids,
            enforce_applicability=_enforce_static_component_applicability,
            maximum_layer=_maximum_layer,
        )

    if (
        zone == "battlefield" and _maximum_layer is Layer.COLOR
        and quantity.scope is CharacteristicQuantityScope.CONTROLLER_ZONE
        and quantity.reduction is CharacteristicQuantityReduction.OBJECT_COUNT
        and quantity.schema_version == 1
        and not quantity.exclude_source and not quantity.exclude_attached_object
    ):
        # The source only selects the collection. A stable read can share this
        # count across sources without including mutable objects in the key.
        amount = memoized_characteristic_read(
            host, ("controlled-battlefield-count", quantity.query, object_ids, _enforce_static_component_applicability),
            reduce, immutable=True,
        )
    else:
        amount = reduce()
    return amount * quantity.multiplier + quantity.offset


def _reduce_characteristic_collection(host, source, quantity, zone, object_ids, *, enforce_applicability, maximum_layer):
    """Filter public collection members and apply the selected reduction."""
    if quantity.query.controlled_by_nonowner:
        from .object_predicate import ObjectQuerySpec
        from .object_query import ObjectQueryResult, count_objects

        if (quantity.scope is CharacteristicQuantityScope.CONTROLLER_ZONE
                and quantity.reduction is CharacteristicQuantityReduction.OBJECT_COUNT
                and quantity.query == ObjectQuerySpec(zones=("battlefield",), controlled_by_nonowner=True)
                and not quantity.exclude_source and not quantity.exclude_attached_object
                and quantity.literal_name is None):
            # Control changes commit battlefield membership and controller together.
            # This relation needs no layer-four characteristics of its own source.
            rows = tuple(
                ObjectQueryResult(
                    object_id=card.object_id, ref=card.ref, printed_name=card.printed_name,
                    owner=card.owner, controller=card.controller, zone=card.zone,
                    phased_out=card.phased_out, token=card.is_token, physical_card=not card.is_token,
                )
                for object_id in object_ids
                if (card := host.state.cards.get(object_id)) is not None
            )
            return count_objects(rows, quantity.query)
    description = ObjectDescription.for_effect(quantity.query)
    matched = []
    for object_id in object_ids:
        if object_id not in host.state.cards:
            if quantity.schema_version in {2, 7}:
                raise ValueError("A public collection member is unavailable")
            continue
        candidate = host.state.cards[object_id]
        if candidate.zone != zone or zone not in description.query.zones:
            continue
        if (quantity.schema_version in {2, 6, 7} or quantity.query.state_predicate is not None) and candidate.phased_out:
            continue
        if quantity.schema_version in {2, 7} and zone == "graveyard" and quantity.query.token is False and candidate.object_kind != "card":
            continue
        if quantity.literal_name is not None and candidate.face_down:
            continue
        if quantity.exclude_source and candidate.ref == source.ref:
            if getattr(source, "zone", None) != "departed":
                continue
            # A departed intervening-if source retains its original incarnation.
            # A returned permanent can share its physical ref, but is another
            # permanent for an unqualified count of other permanents (CR 400.7).
            from .object_predicate import ObjectQuerySpec

            other_permanents = CharacteristicQuantitySpec(
                CharacteristicQuantityScope.CONTROLLER_ZONE,
                query=ObjectQuerySpec(zones=("battlefield",)), exclude_source=True,
            )
            if quantity != other_permanents or candidate.logical_object_id == source.logical_object_id:
                continue
        if (
            quantity.exclude_attached_object
            and candidate.object_id == getattr(source, "attached_to", None)
        ):
            continue
        effective = read_object_query_characteristics(
            host, candidate,
            maximum_layer=(Layer.TEXT if quantity.reduction is CharacteristicQuantityReduction.DEVOTION
                else Layer.ABILITY if quantity.schema_version == 6
                else Layer.COLOR if quantity.schema_version == 7 else maximum_layer),
            _enforce_static_component_applicability=(
                enforce_applicability
            ),
        )
        attached = (
            host.state.cards.get(candidate.attached_to)
            if candidate.attached_to is not None
            else None
        )
        row = object_query_result(
            candidate,
            effective if quantity.schema_version == 1 else {**effective, "mana_value": 0},
            type_parts=host._type_parts(
                str(effective.get("type_line") or "")
            ),
            known_to_actor=True,
            attached_to_ref=attached.ref if attached is not None else None,
            **_quantity_attachment_state(host, candidate, quantity,
                enforce_applicability=enforce_applicability),
        )
        if not object_matches_query(row, description):
            continue
        if quantity.literal_name is not None or quantity.reduction is CharacteristicQuantityReduction.DISTINCT_PUBLIC_NAMES:
            effective = _name_quantity_values(host, candidate, effective, quantity.literal_name, zone)
            if effective is None:
                continue
        matched.append((row, effective, candidate.object_kind if quantity.schema_version == 2 else ""))
    amount = reduce_public_quantity(
        matched, quantity.reduction, mana_colors=quantity.mana_colors,
        counter_name=quantity.counter_name,
    )
    return amount


def _name_quantity_values(host, candidate, effective, literal_name, zone):
    from .carddb_characteristics import public_object_rules_names, same_rules_name

    record = host.card_record(candidate) if zone == "graveyard" else None
    names = public_object_rules_names(candidate, effective, record)
    if literal_name is None:
        return {**effective, "current_rules_names": names}
    return effective if same_rules_name(names, (literal_name,)) else None


def _quantity_attachment_state(host, candidate, quantity, *, enforce_applicability):
    predicate = quantity.query.state_predicate
    if predicate is None or all(getattr(predicate, field) is None for field in ('enchanted', 'equipped', 'modified')):
        return {}
    enchanted, equipped, modified = host._attachment_public_state(candidate,
        _enforce_static_component_applicability=enforce_applicability)
    return {'enchanted': enchanted, 'equipped': equipped, 'modified': modified}


def current_opponent_count(state,controller: str) -> int:
    """Count active opponents using the same team relations as opponent effects."""
    from .team import TeamLedger

    if controller not in state.players or any(type(player.in_game) is not bool for player in state.players.values()):
        raise ValueError('A public opponent quantity requires a known controller and current roster')
    teams = TeamLedger.read(state)
    return sum(player.in_game and teams.are_opponents(controller, seat) for seat, player in state.players.items())


def _has_card_type(
    host: DynamicCharacteristicHost,
    card: Any,
    card_type: str,
) -> bool:
    copyable = host._copyable_characteristics(card)
    return card_type in host._type_parts(
        str(copyable.get("type_line") or "")
    )[0]


def _matching_count(
    host: DynamicCharacteristicHost,
    card: Any,
    kind: CharacteristicCountKind,
) -> int:
    if kind is CharacteristicCountKind.CONTROLLER_BATTLEFIELD_ARTIFACTS:
        object_ids = host.state.players[card.controller].zones["battlefield"]
        return sum(
            1
            for object_id in object_ids
            if not host.state.cards[object_id].phased_out
            and _has_card_type(
                host,
                host.state.cards[object_id],
                "artifact",
            )
        )
    object_ids = host.state.players[card.owner].zones["graveyard"]
    card_type = (
        "creature"
        if kind
        is CharacteristicCountKind.OWNER_GRAVEYARD_CREATURE_CARDS
        else "land"
    )
    return sum(
        1
        for object_id in object_ids
        if _has_card_type(host, host.state.cards[object_id], card_type)
    )


def _modify_power_toughness(
    result: dict[str, Any],
    *,
    power: int,
    toughness: int,
    multiplier: int,
) -> None:
    for field, amount in (("power", power), ("toughness", toughness)):
        try:
            result[field] = str(
                int(str(result.get(field))) + amount * multiplier
            )
        except (TypeError, ValueError):
            continue


def apply_dynamic_characteristic_fragments(
    host: DynamicCharacteristicHost,
    card: Any,
    characteristics: Mapping[str, Any],
) -> dict[str, Any]:
    """Apply compiled live-state fragments without interpreting rules prose."""

    result = dict(characteristics)
    if card.zone != "battlefield" or card.phased_out:
        return result
    fragments = canonical_ability_fragments(
        result.get("ability_fragments", ())
    )
    for fragment in fragments:
        if isinstance(fragment, ConditionalKeywordSpec):
            if any(
                seat != card.controller
                and player.in_game
                and player.life <= fragment.opponent_life_at_most
                for seat, player in host.state.players.items()
            ):
                result["keywords"] = unique_preserving_order(
                    [*result.get("keywords", ()), fragment.keyword]
                )
            continue
        if not isinstance(fragment, DynamicPowerToughnessSpec):
            continue
        count = _matching_count(host, card, fragment.count_kind)
        multiplier = (
            count
            if fragment.calculation
            is PowerToughnessCalculation.PER_MATCHING_OBJECT
            else int(count >= fragment.minimum_count)
        )
        _modify_power_toughness(
            result,
            power=fragment.power,
            toughness=fragment.toughness,
            multiplier=multiplier,
        )
    return result


__all__ = [
    "DynamicCharacteristicHost",
    "apply_dynamic_characteristic_fragments",
    "query_characteristic_count",
]
