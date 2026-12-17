from __future__ import annotations

"""Cast-option composition for fixed public casting lifecycles."""

import copy
from collections.abc import Mapping, Sequence
from typing import Any, Protocol

from ...cast_lifecycles import FixedCastLifecycleKind
from ...compiled_cast_lifecycles import (
    compiled_fixed_cast_lifecycle_spec,
    compiled_fixed_cast_lifecycle_specs,
    compiled_staged_prices,
    sneak_window_is_current,
    compiled_mayhem_permission,
)
from .alternative_costs import (
    alternative_cost_condition_met,
    with_fixed_public_alternative_costs,
)
from .escape_grants import granted_escape_base_options


class FixedCastLifecycleCostHost(Protocol):
    state: Any
    semantics: Any

    def card_record(self, card: Any) -> Any: ...

    def _select_cast_face(self, record: Any, face_name: str | None) -> Mapping[str, Any] | None: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...


def foretold_stack_context(card: Any) -> dict[str, bool]:
    """Capture the exile incarnation before movement, independently of price."""
    from ...cast_lifecycles import current_foretell

    if current_foretell(card) is not None:
        return {"was_foretold": True}
    return {}


def with_fixed_cast_lifecycle_costs(
    host: FixedCastLifecycleCostHost,
    card: Any,
    schema: Mapping[str, Any],
    *,
    suppress_source_costs: bool,
    actor: str | None = None,
) -> dict[str, Any] | None:
    """Add fixed hand-zone lifecycle costs to the existing option schema."""

    result = copy.deepcopy(dict(schema))
    specs = (
        compiled_fixed_cast_lifecycle_specs(host, card)
        if not suppress_source_costs
        else ()
    )
    optional_costs = [
        dict(value) for value in result.get("optional_costs", ())
    ]
    alternate_costs = [
        dict(value) for value in result.get("alternate_costs", ())
    ]
    existing_ids = {
        str(value.get("id") or "")
        for value in (*optional_costs, *alternate_costs)
    }
    for spec in specs:
        if (spec.kind is FixedCastLifecycleKind.SNEAK
                and not sneak_window_is_current(host.state, actor if actor is not None else card.owner)):
            continue
        if spec.kind in {
            FixedCastLifecycleKind.AFTERMATH,
            FixedCastLifecycleKind.MADNESS,
            FixedCastLifecycleKind.MAYHEM,
            FixedCastLifecycleKind.ESCAPE,
            FixedCastLifecycleKind.FORETELL,
            FixedCastLifecycleKind.JUMP_START,
            FixedCastLifecycleKind.PLOT,
            FixedCastLifecycleKind.REBOUND,
            FixedCastLifecycleKind.RETRACE,
            FixedCastLifecycleKind.SUSPEND,
        }:
            continue
        for option in spec.fixed_cost_options():
            if option["id"] in existing_ids:
                return None
            existing_ids.add(option["id"])
            if spec.kind is FixedCastLifecycleKind.BUYBACK:
                optional_costs.append(option)
            else:
                alternate_costs.append(option)
    result["optional_costs"] = optional_costs
    result["alternate_costs"] = alternate_costs
    return result


def retrace_base_options(
    host: FixedCastLifecycleCostHost,
    card: Any,
    printed: Sequence[Mapping[str, Any]],
    *,
    cast_without_mana: bool,
    force_without_mana_cost: bool,
    suppress_source_costs: bool,
) -> list[dict[str, Any]]:
    """Decorate only the printed normal cost with Retrace's land payment."""

    if (
        suppress_source_costs
        or cast_without_mana
        or force_without_mana_cost
        or card.zone != "graveyard"
    ):
        return []
    retrace = compiled_fixed_cast_lifecycle_spec(
        host,
        card,
        FixedCastLifecycleKind.RETRACE,
    )
    if retrace is None:
        return []
    return [
        retrace.retrace_cost_option(option)
        for option in printed
        if str(option.get("id") or "") == "normal"
    ]


def jump_start_result_allowed(
    host: FixedCastLifecycleCostHost, seat: str, card: Any,
) -> bool:
    """Check the prospective spell, never both halves of the physical card."""
    from ...characteristic_evaluation import type_parts
    from ..cross_zone_characteristics import prospective_cross_zone_spell_type_line
    from ..fuse import fuse_characteristic_values

    if card.owner != seat or card.zone != "graveyard":
        return False
    record = host.card_record(card)
    if record is None:
        return False
    face = fuse_characteristic_values(card)
    if not face:
        face = host._select_cast_face(record, card.active_face)
    selected = record.type_line if face is None else face.get("type_line")
    if not isinstance(selected, str) or not selected.strip():
        return False
    projected = prospective_cross_zone_spell_type_line(host, card, seat, selected)
    types, _, _ = type_parts(selected if projected is None else projected)
    return bool(types.intersection({"instant", "sorcery"}))


def zone_lifecycle_base_options(
    host: FixedCastLifecycleCostHost,
    seat: str,
    card: Any,
    printed: Sequence[Mapping[str, Any]],
    *,
    cast_without_mana: bool,
    force_without_mana_cost: bool,
    suppress_source_costs: bool,
) -> list[dict[str, Any]]:
    """Return current staged or graveyard lifecycle casting branches."""

    if suppress_source_costs or force_without_mana_cost or cast_without_mana:
        return []
    if card.zone == "exile":
        from ..airbend import airbend_cast_option

        options = [
            dict(price.fixed_cost_option(), id=key)
            for key, price in compiled_staged_prices(host, seat, card).items()
        ]
        if airbend := airbend_cast_option(card, seat):
            options.append(airbend)
        return options
    if card.zone != "graveyard":
        return []
    aftermath=compiled_fixed_cast_lifecycle_spec(host,card,FixedCastLifecycleKind.AFTERMATH)
    result: list[dict[str, Any]] = [aftermath.printed_zone_cost_option(option) for option in printed] if aftermath is not None else []
    if compiled_mayhem_permission(host, seat, card):
        mayhem = compiled_fixed_cast_lifecycle_spec(host, card, FixedCastLifecycleKind.MAYHEM)
        if mayhem is not None:
            if mayhem.mana_cost is not None:
                result.append(mayhem.fixed_cost_option())
            else:
                result.extend(mayhem.printed_zone_cost_option(option) for option in printed
                              if str(option.get('id') or '') == 'normal')
    escape = compiled_fixed_cast_lifecycle_spec(
        host,
        card,
        FixedCastLifecycleKind.ESCAPE,
    )
    if escape is not None:
        result.append(escape.fixed_cost_option())
    result.extend(granted_escape_base_options(host, seat, card, printed))
    jump_start = compiled_fixed_cast_lifecycle_spec(
        host,
        card,
        FixedCastLifecycleKind.JUMP_START,
    )
    if jump_start is not None and jump_start_result_allowed(host, seat, card):
        result.extend(
            jump_start.printed_zone_cost_option(option)
            for option in printed
            if str(option.get("id") or "") == "normal"
        )
    return result


__all__ = [
    "FixedCastLifecycleCostHost",
    "retrace_base_options",
    "with_fixed_cast_lifecycle_costs",
    "zone_lifecycle_base_options",
]
