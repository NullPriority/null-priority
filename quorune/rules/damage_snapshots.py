from __future__ import annotations

"""Canonical public source and recipient snapshots before damage replacement."""

from typing import Any, Mapping
from ..damage_recipient_types import damageable_types
from ..damage_source import (
    DamageSourceSnapshot, DamageError, represented_toxic_value,
    normalized_damage_keywords as _normalized_keywords,
)
from ..damage_values import DamageRecipientSnapshot
from ..damage_scope_facts import current_damage_scope_facts,current_damage_combat_partners,canonical_damage_scope_facts
from ..damage_prevention_permission import UNPREVENTABLE_SOURCE_FACT
from .permanent_event_state import captured_permanent_event_state
from ..permanent_event_state_model import (
    ABOVE_BASE_POWER_CAPABILITY, COUNTERED_COMBAT_DRAW_PROLIFERATE_CAPABILITY, COUNTERED_DAMAGE_SOURCE_CAPABILITY,
    CREATURE_TOKEN_DAMAGE_CAPABILITY,
)


def _subscribes_to_creature_damage_fact(host, source, card_types, capability):
    registry = getattr(host, "semantics", None)
    if (registry is None or source.zone != "battlefield" or source.phased_out
            or "creature" not in card_types):
        return False
    return any(program.trust_level == "trusted" and capability in program.capability_dependencies
               for program in registry.programs_for_event("damage.dealt"))


def _source_counter_presence(host, source, card_types):
    """Only a retained subscriber requests its extra public source fact."""
    if not _subscribes_to_creature_damage_fact(host, source, card_types, COUNTERED_DAMAGE_SOURCE_CAPABILITY):
        return None
    amount = source.counters.get("+1/+1", 0)
    if type(amount) is not int or amount < 0:
        raise DamageError("Damage source counter amounts must be nonnegative integers")
    return amount > 0


def _source_power_above_base(host, source, card_types):
    if not _subscribes_to_creature_damage_fact(host, source, card_types, ABOVE_BASE_POWER_CAPABILITY):
        return None
    from ..object_query import exact_numeric_characteristic

    values = host._effective_card_data(source, include_base_power=True)
    effective = exact_numeric_characteristic(source, values, "power")
    base = values.get("base_power")
    return effective > base if type(base) is int and effective is not None else None


def _source_any_counter_presence(host, source, card_types):
    if not _subscribes_to_creature_damage_fact(host, source, card_types, COUNTERED_COMBAT_DRAW_PROLIFERATE_CAPABILITY):
        return None
    from ..counter_snapshot import permanent_counter_total

    return permanent_counter_total(source.counters) > 0


def _source_creature_token(host, source, card_types):
    if _subscribes_to_creature_damage_fact(host, source, card_types, CREATURE_TOKEN_DAMAGE_CAPABILITY):
        return source.is_token
    from .nontoken_subtype_death_or_damage import CAPABILITY_ID as NONTOKEN_SUBTYPE_CAPABILITY

    registry = getattr(host, "semantics", None)
    if (
        registry is not None
        and source.zone == "battlefield"
        and not source.phased_out
        and "creature" in card_types
        and any(
            program.trust_level == "trusted"
            and NONTOKEN_SUBTYPE_CAPABILITY in program.capability_dependencies
            for program in (
                *registry.programs_for_event("damage.dealt"),
                *registry.programs_for_event("creature.dies"),
            )
        )
    ):
        return source.is_token
    return None


def _resolve_frame_source(
    host: Any,
    *,
    card_object_id: str | None,
    source_object_id: str | None,
    expected_logical: str | None,
    context: Mapping[str, Any] | None,
) -> tuple[Any | None, bool, DamageSourceSnapshot | None]:
    """Resolve one stack/pending/delayed frame to a live source or LKI snapshot.

    Enforces CR 400.7 incarnation checks on both ``card_object_id`` and
    ``source_object_id`` so a departed/re-entered object never leaks its new
    incarnation's characteristics into a prior frame.
    """
    source = None
    via_ability_source = False
    if card_object_id:
        candidate = host.state.cards.get(card_object_id)
        if candidate is not None and (
            expected_logical is None
            or candidate.logical_object_id == expected_logical
        ):
            source = candidate
    elif source_object_id:
        candidate = host.state.cards.get(source_object_id)
        if candidate is not None and (
            expected_logical is None
            or candidate.logical_object_id == expected_logical
        ):
            source = candidate
            via_ability_source = True
    if source is None and isinstance(context, Mapping):
        from ..replacement.immutable import thaw_value
        from .stack_damage_sources import SOURCE_DAMAGE_CONTEXT

        captured = context.get(SOURCE_DAMAGE_CONTEXT)
        if captured is not None:
            return None, via_ability_source, DamageSourceSnapshot.from_dict(thaw_value(captured))
    return source, via_ability_source, None


def _lookup_off_stack_source(
    host: Any,
    source_ref: str | None,
) -> tuple[Any | None, bool, DamageSourceSnapshot | None]:
    if not source_ref:
        return None, False, None
    stack_item = next(
        (
            item
            for item in getattr(host.state, "stack", ())
            if item.ref == source_ref
        ),
        None,
    )
    if stack_item is not None:
        context = getattr(stack_item, "context", None) or {}
        return _resolve_frame_source(
            host,
            card_object_id=stack_item.card_object_id,
            source_object_id=stack_item.source_object_id,
            expected_logical=context.get("source_logical_object_id"),
            context=context,
        )
    for batch in getattr(host.state, "pending_trigger_batches", ()):
        for group in getattr(batch, "groups", ()):
            for occurrence in getattr(group, "items", ()):
                if occurrence.ref != source_ref:
                    continue
                payload = getattr(occurrence, "payload", None) or {}
                context = payload.get("context") or {}
                expected_logical = (
                    getattr(occurrence, "source_logical_object_id", None)
                    or context.get("source_logical_object_id")
                )
                return _resolve_frame_source(
                    host,
                    card_object_id=payload.get("card_object_id"),
                    source_object_id=(
                        payload.get("source_object_id")
                        or getattr(occurrence, "source_object_id", None)
                    ),
                    expected_logical=expected_logical,
                    context=context,
                )
    for trigger in getattr(host.state, "delayed_triggers", ()):
        if not getattr(trigger, "active", False) or trigger.ref != source_ref:
            continue
        template = getattr(trigger, "stack_template", None) or {}
        context = template.get("context") or {}
        expected_logical = (
            getattr(trigger, "source_logical_object_id", None)
            or context.get("source_logical_object_id")
        )
        return _resolve_frame_source(
            host,
            card_object_id=template.get("card_object_id"),
            source_object_id=(
                getattr(trigger, "source_object_id", None)
                or template.get("source_object_id")
            ),
            expected_logical=expected_logical,
            context=context,
        )
    return None, False, None


def source_snapshot(
    host: Any,
    source_ref: str | None,
    *,
    controller: str,
    source_card: Any | None = None,
    characteristics: Mapping[str, Any] | None = None,
    combat: bool = False,
) -> DamageSourceSnapshot:
    """Capture CR 120.1/120.2 source facts before event transformation."""

    source = source_card or next(
        (
            card
            for card in host.state.cards.values()
            if card.ref == source_ref
        ),
        None,
    )
    via_stack_ability_source = False
    if source is None:
        source, via_stack_ability_source, lki_snapshot = _lookup_off_stack_source(
            host, source_ref
        )
        if lki_snapshot is not None:
            return lki_snapshot
    if source is None:
        # Compatibility fallback for direct low-level effect calls and legacy
        # checkpoints that carry neither a live card handle nor a stack item
        # with physical/LKI source provenance. Deterministic identity is
        # preserved while withholding all source characteristics
        # (characteristics_known == False); authoritative callers such as
        # damage_prevention_creation reject "unrepresented:" sources.
        ref = str(source_ref or f"legacy-effect:{controller}")
        return DamageSourceSnapshot(
            ref=ref,
            object_id=f"unrepresented:{ref}",
            logical_object_id=f"unrepresented:{ref}",
            controller=controller,
            owner=controller,
            zone="unknown",
        )
    data = dict(characteristics) if characteristics is not None else host._effective_card_data(source)
    card_types, subtypes, supertypes = host._type_parts(
        str(data.get("type_line") or "")
    )
    keywords = _normalized_keywords(data.get("keywords", ()))
    toxic_value = represented_toxic_value(
        data,
        temporary_keywords=getattr(source, "temporary_keywords", ()),
    )
    if toxic_value != 0 and "toxic" not in keywords:
        keywords = tuple(sorted({*keywords, "toxic"}))
    from ..ability_source_information import public_source_name
    from ..semantic_runtime.damage_permissions import source_has_unpreventable_damage
    from ..commander import physical_commander_damage_identities
    scope_facts = current_damage_scope_facts(host,source,data)
    if source_has_unpreventable_damage(host,data):
        scope_facts = canonical_damage_scope_facts((*scope_facts,UNPREVENTABLE_SOURCE_FACT))
    return DamageSourceSnapshot(
        name=public_source_name(host.state, source, source.zone, data),
        had_plus_one_counter=_source_counter_presence(host, source, card_types) if combat else None,
        had_any_counter=_source_any_counter_presence(host, source, card_types) if combat else None,
        power_above_base=_source_power_above_base(host, source, card_types) if combat else None,
        is_creature_token=_source_creature_token(host, source, card_types) if combat else None,
        permanent_state=captured_permanent_event_state(host,source,data),
        physical_commander_identities=physical_commander_damage_identities(source),
        ref=source.ref,
        object_id=source.object_id,
        logical_object_id=source.logical_object_id,
        controller=(
            source.controller
            if source.controller in host.state.players
            else controller
        ),
        owner=source.owner,
        zone=source.zone,
        oracle_id=None if (via_stack_ability_source and getattr(source, "face_down", False)) else source.oracle_id,
        commander_designation_id=source.commander_designation_id,
        types=tuple(sorted(card_types)),
        subtypes=tuple(sorted(subtypes)),
        supertypes=tuple(sorted(supertypes)),
        colors=tuple(
            sorted(str(value).upper() for value in data.get("colors", ()))
        ),
        keywords=keywords,
        mana_value=data.get("mana_value"),
        is_commander=bool(source.is_commander),
        toxic_value=toxic_value,
        scope_facts=scope_facts,
        combat_partners=current_damage_combat_partners(host,source),
    )


def recipient_snapshot(
    host: Any,
    target: str,
    *,
    actor: str,
) -> DamageRecipientSnapshot:
    if target in host.state.players:
        if target not in host.active_seats:
            raise DamageError("Damage cannot be dealt to a player who left")
        return DamageRecipientSnapshot(
            ref=target,
            kind="player",
            controller=target,
        )
    card = host._resolve_object(actor, target, zones={"battlefield"})
    data = host._effective_card_data(card)
    card_types, subtypes, supertypes = host._type_parts(
        str(data.get("type_line") or "")
    )
    if not damageable_types(card_types):
        raise DamageError(
            f"Damage cannot be dealt to {card.ref}; it is not a Battle, "
            "creature, or planeswalker"
        )
    return DamageRecipientSnapshot(
        ref=card.ref,
        kind="permanent",
        controller=card.controller,
        object_id=card.object_id,
        logical_object_id=card.logical_object_id,
        owner=card.owner,
        types=tuple(sorted(card_types)),
        subtypes=tuple(sorted(subtypes)),
        scope_facts=current_damage_scope_facts(host,card,data),
        combat_partners=current_damage_combat_partners(host,card),
        colors=tuple(sorted(str(c).upper() for c in data.get('colors',()))),
        supertypes=tuple(sorted(supertypes)),
    )
