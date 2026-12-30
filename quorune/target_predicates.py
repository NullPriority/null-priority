from __future__ import annotations

"""Closed target-predicate evaluation outside the engine facade."""

from typing import Any, Callable, Mapping, Protocol, Set

from .damage_recipient_types import damageable_types
from .abilities import ActivatedAbility
from .attachments import attached_object_identity
from .continuous_effect_model import Layer
from .enchant_public_state_model import OTHER_AURA_ATTACHED_PREDICATE
from .model import CardInstance, StackItem
from .native_rules import native
from .public_characteristic_aggregates import reduce_public_characteristic_values
from .relative_power_target import (
    CREATURE_POWER_PREDICATE,
    GREATER_CREATURE_POWER_PREDICATE,
    GREATEST_CREATURE_POWER_PREDICATE,
    RELATIVE_POWER_TARGET_PREDICATES,
    RelativePowerTargetError,
    bound_relative_power_condition,
    current_effective_creature_power,
)
from .targets import (
    ACTIVATED_TAP_COST_TARGET_PREDICATE, CONTROLLER_ISLAND_TARGET_PREDICATE,
    ISLAND_COUNT_POWER_TARGET_PREDICATE, TargetGroup,
)
from .entry_designations import CHOSEN_COLOR_TARGET_PREDICATE, CHOSEN_CREATURE_TYPE_TARGET_PREDICATE
from .stack_spell_targeting import STACK_SPELL_TARGET_PREDICATES, StackSpellTargetPredicate


class TargetPredicateError(ValueError):
    """A target predicate or its typed condition is unsupported or malformed."""


_EXILE_ZONE = "exile"
_VOID_COUNTER = "void"


class TargetPredicateHost(Protocol):
    state: Any

    def _numeric_stat(self, object_id: str, stat: str) -> int: ...

    def _activated_abilities(self, card: CardInstance) -> tuple[ActivatedAbility, ...]: ...

    def _effective_card_data(self, card: Any, *, maximum_layer: Layer | None = None) -> Mapping[str, Any]: ...

    def _type_parts(
        self, type_line: str
    ) -> tuple[set[str], set[str], set[str]]: ...


def _relative_power_matches(
    host: TargetPredicateHost,
    group: TargetGroup,
    row: Mapping[str, Any],
) -> bool:
    from .selection.target_query import is_face_down_exile

    card = row.get("card")
    if not isinstance(card, CardInstance) or is_face_down_exile(card):
        return False
    try:
        condition = bound_relative_power_condition(group.predicate, group.resolution_condition)
        source = host.state.cards.get(condition.source.object_id)
        if (
            condition.kind == CREATURE_POWER_PREDICATE
            and source is not None
            and source.zone == "battlefield"
            and source.logical_object_id == condition.source.logical_object_id
            and source.phased_out
        ):
            raise TargetPredicateError(
                "Relative-power source phasing requires a typed LKI transition"
            )
        source_is_current = bool(
            source is not None
            and source.zone == "battlefield"
            and not source.phased_out
            and source.logical_object_id == condition.source.logical_object_id
        )
        current_source_power = (
            current_effective_creature_power(host, source)
            if source_is_current
            else None
        )
        if condition.kind not in {CREATURE_POWER_PREDICATE, GREATER_CREATURE_POWER_PREDICATE}:
            return condition.permits_mana_value(
                mana_value=row.get("mana_value"), current_source_power=current_source_power,
                use_last_known=not source_is_current,
            )
        return condition.permits(
            target_power=host._numeric_stat(card.object_id, "power"),
            current_source_power=current_source_power,
            use_last_known=not source_is_current,
        )
    except RelativePowerTargetError as exc:
        raise TargetPredicateError(str(exc)) from exc


def _other_aura_attached(
    host: TargetPredicateHost,
    target: CardInstance,
    source_ref: str,
) -> bool:
    for object_id in target.attachments:
        attachment = host.state.cards.get(object_id)
        if attachment is None or attachment.ref == source_ref:
            continue
        identity = attached_object_identity(host.state.cards, attachment)
        if identity is None or identity.object_id != target.object_id:
            continue
        data = host._effective_card_data(attachment, maximum_layer=Layer.COLOR)
        types, subtypes, _ = host._type_parts(str(data.get("type_line") or ""))
        if "enchantment" in types and "aura" in subtypes:
            return True
    return False


def spell_target_subject_matches(
    host: TargetPredicateHost,
    predicate: StackSpellTargetPredicate,
    subject: str | CardInstance,
    *,
    controller: str | None,
    source_incarnation: str | None,
) -> bool:
    return native.native_stack_subject_matches(
        predicate.value, host, subject, current_effective_creature_power, controller, source_incarnation,
    )


def _spell_targets_matching_subject(
    host: TargetPredicateHost,
    predicate: StackSpellTargetPredicate,
    row: Mapping[str, Any],
    *,
    types: Set[str],
    controller: str | None,
    source_incarnation: str | None,
) -> bool:
    from .selection.target_query import TargetSlotQuery

    item = row.get("stack_item")
    if row.get("zone") != "stack" or not isinstance(item, StackItem):
        return False
    if not predicate.accepts_item(item, row.get("category"), stack=host.state.stack):
        return False
    if predicate is StackSpellTargetPredicate.INSTANT_OR_AURA_CONTROLLED_PERMANENT and (
        "instant" not in types and not ("enchantment" in types and "aura" in row.get("subtypes", ()))
    ):
        return False
    return any(
        spell_target_subject_matches(
            host, predicate, subject, controller=controller, source_incarnation=source_incarnation,
        )
        for subject in TargetSlotQuery.for_item(item).players_and_permanents(host)
    )


def materialize_greatest_power_target_rows(host: TargetPredicateHost, controller: str, group: TargetGroup, rows):
    if group.predicate != GREATEST_CREATURE_POWER_PREDICATE:
        return rows
    if (group.zones != ("battlefield",) or group.categories != ("permanent",)
            or group.types_any != ("creature",) or group.controller_relation not in {"any", "you"}
            or group.min_targets != 1 or group.max_targets != 1):
        raise TargetPredicateError("Greatest-power targeting requires one public creature domain")
    ranked = []
    try:
        for row in rows:
            card = row.get("card")
            if (not isinstance(card, CardInstance) or card.phased_out
                    or "creature" not in row.get("types", ())
                    or group.controller_relation == "you" and card.controller != controller):
                continue
            power = current_effective_creature_power(host, card)
            if power is not None:
                ranked.append((row, power))
    except RelativePowerTargetError as exc:
        raise TargetPredicateError(str(exc)) from exc
    if not ranked:
        return []
    maximum = reduce_public_characteristic_values(tuple(power for _, power in ranked), "maximum")
    # Protection and other target legality checks follow this public ranking.
    # A higher untargetable creature must still exclude a lower creature.
    return [{**row, GREATEST_CREATURE_POWER_PREDICATE: True}
            for row, power in ranked if power == maximum]


def _designation_target_matches(predicate, row, types, colors, chosen_type, chosen_color):
    if predicate == CHOSEN_COLOR_TARGET_PREDICATE:
        return row.get("category") == "permanent" and chosen_color in colors
    return chosen_type is not None and "creature" in types and chosen_type in row.get("subtypes", ())


def _ability_source_target_matches(predicate: str, row: Mapping[str, Any], source_incarnation: str | None) -> bool:
    item=row.get('stack_item');source_types=row.get('ability_source_types')
    if (row.get('zone')!='stack' or row.get('category')!='ability'
            or not isinstance(item,StackItem) or source_types is None):
        return False
    from .ability_source_information import (
        ACTIVATED_PUBLIC_PERMANENT_SOURCE_FILTER, ACTIVATED_PUBLIC_PERMANENT_SOURCE_TYPES,
        ARTIFACT_OR_ENCHANTMENT_ABILITY_SOURCE_FILTER,
        DIFFERENT_LEGENDARY_NONCOMMANDER_SOURCE_FILTER, ENCHANTMENT_ABILITY_SOURCE_FILTER,
    )

    if predicate == DIFFERENT_LEGENDARY_NONCOMMANDER_SOURCE_FILTER:
        from .target_source import TargetingSource

        other = row.get("ability_source_identity")
        return bool(item.kind in {"activated_ability", "triggered_ability"} and isinstance(other, TargetingSource)
                    and other.is_commander is False and other.supertypes is not None and "legendary" in other.supertypes
                    and other.logical_object_id is not None and source_incarnation is not None
                    and other.logical_object_id != source_incarnation)
    if predicate == ACTIVATED_PUBLIC_PERMANENT_SOURCE_FILTER:
        return item.kind == "activated_ability" and bool(ACTIVATED_PUBLIC_PERMANENT_SOURCE_TYPES.intersection(source_types))
    if predicate == ARTIFACT_OR_ENCHANTMENT_ABILITY_SOURCE_FILTER:
        return item.kind in {"activated_ability", "triggered_ability"} and bool({"artifact", "enchantment"}.intersection(source_types))
    if predicate=='activated_artifact_source':
        return item.kind=='activated_ability' and 'artifact' in source_types
    if predicate == 'artifact_ability_source':
        return item.kind in {'activated_ability','triggered_ability'} and 'artifact' in source_types
    if predicate == ENCHANTMENT_ABILITY_SOURCE_FILTER:
        return item.kind in {"activated_ability", "triggered_ability"} and "enchantment" in source_types
    if predicate == 'colorless_ability_source':
        source_colors = row.get('ability_source_colors')
        return item.kind in {'activated_ability','triggered_ability'} and source_colors is not None and not source_colors
    return item.kind in {'activated_ability','triggered_ability'} and 'creature' not in source_types


def _controlled_island_count(host: TargetPredicateHost, controller: str) -> int:
    player = host.state.players.get(controller)
    if player is None:
        return 0
    count = 0
    for object_id in player.zones["battlefield"]:
        land = host.state.cards.get(object_id)
        if land is None or land.zone != "battlefield" or land.phased_out or land.controller != controller:
            continue
        current = host._effective_card_data(land)
        types, subtypes, _ = host._type_parts(str(current.get("type_line") or ""))
        if "land" in types and "island" in subtypes:
            count += 1
    return count


def _island_qualified_target_matches(host, predicate, row, types, controller):
    card = row.get("card")
    if not isinstance(card, CardInstance) or row.get("category") != "permanent" or row.get("zone") != "battlefield" or "creature" not in types:
        return False
    if predicate == CONTROLLER_ISLAND_TARGET_PREDICATE:
        return _controlled_island_count(host, card.controller) > 0
    if controller not in host.state.players:
        return False
    from .object_query import exact_numeric_characteristic

    power = exact_numeric_characteristic(card, host._effective_card_data(card), "power")
    return power is not None and power <= _controlled_island_count(host, controller)


def _spell_or_ability_target_matches(predicate, row, *, types, supertypes, colors):
    from .stack_spell_copy_model import COPYABLE_STACK_ITEM_PREDICATE

    return native.native_mixed_stack_counter_matches(
        predicate, row, types, supertypes, colors, StackItem, COPYABLE_STACK_ITEM_PREDICATE,
    )


def _qualified_zone_target_matches(
    host, predicate, row, card, *, types, supertypes, controller, source_ref, source_incarnation,
):
    from .crew import CREWED_SOURCE_TARGET_PREDICATE, has_crewed_source_this_turn
    from .rules.mixed_owner_library_choice import PREDICATE as MIXED_OWNER_LIBRARY_TARGET, native_owner_library_mixed_target
    from .rules.pirate_damage_control import PREDICATE as PIRATE_DAMAGE_CONTROLLER, target_matches as pirate_damage_target_matches
    from .rules.player_graveyard_selected_shuffle import PREDICATE as PLAYER_GRAVEYARD_CARDS
    from .rules.milled_land_return import PREDICATE as MILLED_LAND, target_matches as milled_land_matches

    if predicate == MILLED_LAND:
        return milled_land_matches(host, card, types)
    if predicate == PIRATE_DAMAGE_CONTROLLER:
        return pirate_damage_target_matches(host, row)
    if predicate == PLAYER_GRAVEYARD_CARDS:
        return row.get("zone") == "graveyard" and row.get("category") == "card"
    from .rules.opponent_spell_or_permanent_return import SPELL_OR_CREATURE
    if predicate == SPELL_OR_CREATURE:
        return ((row.get("zone"), row.get("category")) == ("stack", "spell")
                or (row.get("zone"), row.get("category")) == ("battlefield", "permanent") and "creature" in types)
    if predicate == MIXED_OWNER_LIBRARY_TARGET:
        return native_owner_library_mixed_target(str(row.get("zone") or ""), str(row.get("category") or ""), "land" in types)
    if predicate == CREWED_SOURCE_TARGET_PREDICATE:
        return (
            isinstance(card, CardInstance) and card.zone == "battlefield" and "creature" in types
            and "legendary" not in supertypes and has_crewed_source_this_turn(
                host.state, crew_member=card.logical_object_id, source_incarnation=source_incarnation,
            )
        )
    if predicate in {CONTROLLER_ISLAND_TARGET_PREDICATE, ISLAND_COUNT_POWER_TARGET_PREDICATE}:
        return _island_qualified_target_matches(host, predicate, row, types, controller)
    if predicate == ACTIVATED_TAP_COST_TARGET_PREDICATE:
        return (
            isinstance(card, CardInstance) and card.zone == "battlefield" and not card.phased_out
            and row.get("category") == "permanent" and "creature" in types
            and any(ability.tap_source for ability in host._activated_abilities(card))
        )
    if predicate == OTHER_AURA_ATTACHED_PREDICATE:
        return bool(
            source_ref and isinstance(card, CardInstance)
            and row.get("category") == "permanent" and "creature" in types
            and _other_aura_attached(host, card, source_ref)
        )
    from .rules.adjust_time_counter_choice import (
        TARGET_PREDICATES as ADJUST_TIME_COUNTER_TARGET_PREDICATES,
        matches_adjust_time_counter_target,
    )
    if predicate in ADJUST_TIME_COUNTER_TARGET_PREDICATES:
        return matches_adjust_time_counter_target(host, predicate, row, controller=controller)
    from .rules.adjust_time_counters import (
        PREDICATE_WITH_TIME as TIME_COUNTER_WITH_TIME_PREDICATE,
        matches_time_counter_target_predicate,
    )
    if predicate == TIME_COUNTER_WITH_TIME_PREDICATE:
        return matches_time_counter_target_predicate(host, predicate, row, controller=controller)
    from .rules.return_nonland_or_suspended import (
        PREDICATE as RETURN_NONLAND_OR_SUSPENDED_PREDICATE,
        matches_nonland_or_suspended_target,
    )
    if predicate == RETURN_NONLAND_OR_SUSPENDED_PREDICATE:
        return matches_nonland_or_suspended_target(host, predicate, row, controller=controller)
    return None


def _scoped_artifact_target_matches(predicate, card, types, supertypes, derived):
    from .rules.yojimbo_target import PREDICATE as MIXED_TAPPED_EXILE, matches as mixed_tapped_exile_matches
    if predicate == MIXED_TAPPED_EXILE:
        return bool(isinstance(card,CardInstance) and card.zone == 'battlefield' and not card.phased_out
                    and mixed_tapped_exile_matches(types,card.tapped))
    if predicate == "artifact_or_enchantment_or_nonbasic_land":
        return bool(
            derived["artifact"]
            or derived["enchantment"]
            or (derived["land"] and "basic" not in supertypes)
        )
    return None


def _announced_target_match(host, predicate, row):
    from .stack_target_change_model import (
        ANNOUNCED_STACK_TARGET, SINGLE_ANNOUNCED_STACK_TARGET,
        matches_announced_stack_target, matches_single_announced_stack_target,
    )

    from .rules.chefs_kiss import PREDICATE as SINGLE_SUBJECT_SPELL, eligible_spell

    if predicate == SINGLE_SUBJECT_SPELL:
        return row.get("zone") == "stack" and eligible_spell(host, row.get("stack_item"))
    if predicate in {ANNOUNCED_STACK_TARGET, SINGLE_ANNOUNCED_STACK_TARGET}:
        from .object_query import is_rules_object, stack_domain

        item = row.get("stack_item")
        domain = stack_domain(item)
        if (row.get("zone") != "stack" or domain is None or domain.value != row.get("category")
                or not is_rules_object(item, stack=host.state.stack)):
            return False
        if predicate == ANNOUNCED_STACK_TARGET:
            return matches_announced_stack_target(item)
        return matches_single_announced_stack_target(item)


def target_predicate_matches(
    host: TargetPredicateHost,
    group: TargetGroup,
    row: Mapping[str, Any],
    *,
    types: Set[str],
    supertypes: Set[str],
    colors: Set[str],
    derived: Mapping[str, bool],
    source_ref: str | None = None,
    controller: str | None = None,
    source_incarnation: str | None = None,
    source_chosen_creature_type: str | None = None,
    source_chosen_color: str | None = None,
    reserved_graveyard_source_id: str | None = None,
) -> bool:
    """Evaluate the closed predicate vocabulary for one normalized target row."""

    predicate = group.predicate
    if not predicate:
        return True
    from .rules.death_toughness_return import PREDICATE as DEATH_TOUGHNESS_TARGET, death_toughness_target_matches

    if predicate == DEATH_TOUGHNESS_TARGET:
        return death_toughness_target_matches(host, row, group.resolution_condition)
    from .rules.lesser_mana_value_death_return import PREDICATE as LESSER_DEATH_MANA_VALUE, target_matches as lesser_death_mana_matches

    if predicate == LESSER_DEATH_MANA_VALUE:
        return lesser_death_mana_matches(host, row, group.resolution_condition)
    from .rules.life_gained_target_reanimation import (
        PREDICATE as LIFE_GAINED_REANIMATION_TARGET, life_gained_reanimation_target_matches,
    )

    if predicate == LIFE_GAINED_REANIMATION_TARGET:
        return life_gained_reanimation_target_matches(host, row, actor=controller, mandatory=group.min_targets == 1)

    from .rules.controller_graveyard_mana_targets import (
        CONTROLLER_GRAVEYARD_MANA_PREDICATE, controller_graveyard_mana_target_matches,
    )

    if predicate == CONTROLLER_GRAVEYARD_MANA_PREDICATE:
        return controller_graveyard_mana_target_matches(host, row, reserved_source_id=reserved_graveyard_source_id)
    from .linked_ability_exile_model import LINKED_EXILE_COPY_TARGET_PREDICATE

    if predicate == LINKED_EXILE_COPY_TARGET_PREDICATE:
        from .rules.linked_exile_copy import linked_exile_copy_target_matches

        return linked_exile_copy_target_matches(
            row.get("card"), source_incarnation=source_incarnation,
            ability_pair=group.resolution_condition["ability_pair"],
        )
    if predicate == GREATEST_CREATURE_POWER_PREDICATE:
        return row.get(GREATEST_CREATURE_POWER_PREDICATE) is True
    if predicate in (CHOSEN_COLOR_TARGET_PREDICATE, CHOSEN_CREATURE_TYPE_TARGET_PREDICATE):
        return _designation_target_matches(predicate, row, types, colors, source_chosen_creature_type, source_chosen_color)
    if predicate in STACK_SPELL_TARGET_PREDICATES:
        return _spell_targets_matching_subject(
            host, StackSpellTargetPredicate(predicate), row, types=types,
            controller=controller, source_incarnation=source_incarnation,
        )
    announced = _announced_target_match(host, predicate, row)
    if announced is not None:
        return announced
    card = row.get("card")
    from .stack_counter import PRINTED_X_SPELL_TARGET

    if predicate == PRINTED_X_SPELL_TARGET:
        item = row.get("stack_item")
        if row.get("zone") != "stack" or not isinstance(item, StackItem) or not isinstance(card, CardInstance):
            return False
        mana_cost = host._effective_card_data(card).get("mana_cost")
        return native.native_printed_x_spell_target(item.kind, str(mana_cost or ""))
    qualified = _qualified_zone_target_matches(
        host, predicate, row, card, types=types, supertypes=supertypes, controller=controller,
        source_ref=source_ref, source_incarnation=source_incarnation,
    )
    if qualified is not None:
        return qualified
    from .ability_source_information import ABILITY_SOURCE_FILTERS
    if predicate in ABILITY_SOURCE_FILTERS:
        return _ability_source_target_matches(predicate, row, source_incarnation)
    stack_match = _spell_or_ability_target_matches(predicate, row, types=types, supertypes=supertypes, colors=colors)
    if stack_match is not None:
        return stack_match
    artifact_match = _scoped_artifact_target_matches(predicate, card, types, supertypes, derived)
    if artifact_match is not None:
        return artifact_match
    if predicate == "permanent_card":
        return bool(
            types.intersection(
                {
                    "artifact",
                    "battle",
                    "creature",
                    "enchantment",
                    "land",
                    "planeswalker",
                }
            )
        )
    if predicate in {"damageable", "damageable_other_than_source"}:
        if predicate == "damageable_other_than_source" and (
            source_incarnation is None
            or isinstance(card, CardInstance) and card.logical_object_id == source_incarnation
        ):
            return False
        return bool(
            row["category"] == "player"
            or damageable_types(types)
        )
    if predicate in {"player_or_planeswalker", "player_or_creature_or_planeswalker"}:
        return (row["category"] == "player" or "planeswalker" in types
                or predicate == "player_or_creature_or_planeswalker" and "creature" in types)
    if predicate == "void_counter":
        return bool(
            isinstance(card, CardInstance)
            and row.get("zone") == _EXILE_ZONE
            and int(card.counters.get(_VOID_COUNTER, 0)) > 0
        )
    if predicate == "artifact_source":
        return bool(
            row.get("zone") == "stack"
            and "artifact" in set(row.get("stack_source_types") or ())
        )
    if predicate == "triggered_ability":
        stack_item = row.get("stack_item")
        return bool(
            isinstance(stack_item, StackItem)
            and stack_item.kind == "triggered_ability"
        )
    if predicate == "activated_ability":
        stack_item = row.get("stack_item")
        return bool(
            isinstance(stack_item, StackItem)
            and stack_item.kind == "activated_ability"
        )
    if predicate == "nonblue_spell":
        return row.get("category") == "spell" and "U" not in colors
    if predicate == "creature_spell_power_or_toughness_le_2":
        if row.get("zone") != "stack" or row.get("category") != "spell" or "creature" not in types:
            return False
        if not isinstance(card, CardInstance):
            return False
        effective = host._effective_card_data(card)
        for stat in ("power", "toughness"):
            raw = effective.get(stat)
            if isinstance(raw, bool):
                continue
            if type(raw) is int and raw <= 2:
                return True
            if isinstance(raw, str):
                text = raw.strip()
                if text and (text.isdigit() or (text.startswith("-") and text[1:].isdigit())) and int(text) <= 2:
                    return True
        return False
    return _matches_attachment_target_predicate(host, card, group, predicate, row, source_ref)


def _matches_attachment_target_predicate(host, card, group, predicate, row, source_ref):
    if predicate == "not_source_attachment":
        source = next(
            (
                candidate
                for candidate in host.state.cards.values()
                if candidate.ref == source_ref
                and candidate.zone == "battlefield"
                and not candidate.phased_out
            ),
            None,
        )
        return bool(
            source is not None
            and isinstance(card, CardInstance)
            and source.attached_to != card.object_id
        )
    if predicate in RELATIVE_POWER_TARGET_PREDICATES:
        return _relative_power_matches(host, group, row)
    raise TargetPredicateError(f"Unsupported target predicate {predicate!r}")


def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def battlefield_creature_refs_from_zone(
    host_or_query: Any,
    *,
    is_creature_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return sorted unique refs of creatures across all players' battlefield zones."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for player in getattr(state, "players", {}).values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is not None and is_creature_fn(host_or_query, card):
                refs.append(str(card.ref))
    return tuple(sorted(set(refs)))


def battlefield_creature_refs_from_cards(
    host_or_query: Any,
    *,
    is_bf_creature_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return sorted unique refs of creatures across state.cards.values()."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None) and is_bf_creature_fn(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def controlled_creature_refs_unsorted(
    host_or_query: Any,
    controller: str,
    *,
    on_battlefield_fn: Callable[[Any], bool],
    controller_fn: Callable[[Any], str],
    is_creature_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return battlefield creature refs controlled by ``controller`` in card-map order."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not on_battlefield_fn(card):
            continue
        if controller_fn(card) != controller:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if is_creature_fn(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def legal_battlefield_creature_refs_unsorted(
    host_or_query: Any,
    *,
    on_battlefield_fn: Callable[[Any], bool],
    is_creature_fn: Callable[[Any, Any], bool],
    exclude_ref: str = "",
) -> tuple[str, ...]:
    """Return refs of all creatures on the battlefield, optionally excluding ``exclude_ref``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not on_battlefield_fn(card):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref == exclude_ref:
            continue
        if is_creature_fn(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


def legal_own_creature_refs(
    host_or_query: Any,
    controller: str,
    *,
    is_legal_bf_creature_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return sorted unique refs of battlefield creatures controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) == controller
        and getattr(card, "ref", None)
        and is_legal_bf_creature_fn(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_controlled_battlefield_creatures(
    host_or_query: Any,
    controller: str,
    *,
    is_bf_creature_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return sorted unique refs of battlefield creatures controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "ref", None)
        and is_bf_creature_fn(host_or_query, card)
        and str(getattr(card, "controller", "") or "") == controller
    ]
    return tuple(sorted(set(refs)))


def legal_battlefield_creature_refs(
    host_or_query: Any,
    *,
    iter_state_cards_fn: Callable[[Any], Any],
    is_creature_on_bf_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return sorted unique refs of creatures on the battlefield."""
    refs: list[str] = []
    seen: set[str] = set()
    for card in iter_state_cards_fn(host_or_query):
        ref = str(getattr(card, "ref", "") or "")
        if not ref or ref in seen:
            continue
        if is_creature_on_bf_fn(host_or_query, card):
            seen.add(ref)
            refs.append(ref)
    refs.sort()
    return tuple(refs)


def legal_opponent_seats(
    host_or_query: Any,
    controller: str,
    *,
    player_in_game_fn: Callable[[Any, str], bool],
    player_is_targetable_by_fn: Callable[[Any, str, str], bool],
) -> tuple[str, ...]:
    """Return in-game, targetable opponent seats in turn order."""
    state = _resolve_state(host_or_query)
    if state is None:
        return ()
    raw_order = tuple(str(s) for s in (getattr(state, "turn_order", None) or ()) if str(s))
    if not raw_order:
        players = getattr(state, "players", None) or {}
        raw_order = tuple(str(s) for s in players.keys() if str(s))
    if controller and controller in raw_order:
        idx = raw_order.index(controller)
        ordered = raw_order[idx:] + raw_order[:idx]
    else:
        ordered = raw_order
    out: list[str] = []
    for seat in ordered:
        if seat == controller:
            continue
        if not player_in_game_fn(host_or_query, seat):
            continue
        if not player_is_targetable_by_fn(host_or_query, controller, seat):
            continue
        out.append(seat)
    return tuple(out)


def legal_opponent_creatures(
    host_or_query: Any,
    controller: str,
    *,
    is_legal_bf_creature_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return sorted unique refs of legal battlefield creatures not controlled by ``controller``."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs = [
        str(card.ref)
        for card in cards.values()
        if getattr(card, "controller", None) != controller
        and getattr(card, "ref", None)
        and is_legal_bf_creature_fn(host_or_query, card)
    ]
    return tuple(sorted(set(refs)))


def legal_graveyard_creatures_for_owner(
    host_or_query: Any,
    owner_seat: str,
    *,
    in_graveyard_fn: Callable[[Any], bool],
    card_owner_fn: Callable[[Any], str],
    is_creature_card_fn: Callable[[Any, Any], bool],
) -> tuple[str, ...]:
    """Return refs of all creature cards in ``owner_seat``'s graveyard."""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if not in_graveyard_fn(card):
            continue
        if card_owner_fn(card) != owner_seat:
            continue
        ref = str(getattr(card, "ref", "") or "")
        if not ref:
            continue
        if is_creature_card_fn(host_or_query, card):
            refs.append(ref)
    return tuple(refs)


__all__ = [
    "TargetPredicateError",
    "TargetPredicateHost",
    "battlefield_creature_refs_from_cards",
    "battlefield_creature_refs_from_zone",
    "controlled_creature_refs_unsorted",
    "legal_battlefield_creature_refs",
    "legal_battlefield_creature_refs_unsorted",
    "legal_controlled_battlefield_creatures",
    "legal_graveyard_creatures_for_owner",
    "legal_opponent_creatures",
    "legal_opponent_seats",
    "legal_own_creature_refs",
    "spell_target_subject_matches",
    "target_predicate_matches",
]
