from __future__ import annotations

"""Shared zone-authorized base alternatives before additional costs and modifiers."""

import copy
from collections.abc import Mapping, Sequence
from typing import Any, TYPE_CHECKING
from ...compiled_flashback import compiled_fixed_mana_flashback_spec, compiled_ordinary_zone_cast_permission
from .lifecycle_costs import retrace_base_options, zone_lifecycle_base_options
from .alternative_costs import alternative_cost_condition_met
from ..self_graveyard_discard import self_graveyard_discard_base_options
from ..graveyard_cast_costs import paid_graveyard_base_options


if TYPE_CHECKING:
    from .costs import CastCostHost


def initial_cast_base_authority(host, seat, card, alternative_base, *, force_without_mana_cost,
                                suppress_source_costs, resolving_exile_authority):
    from ...opponent_library_exile import opponent_library_exile_cast_mode
    from ...impulse_access import linked_emblem_play_source_for_view
    from ..private_opponent_top_exile import controller_private_top_exile_play_permission
    from .disturb_costs import disturb_back_cast_permission, with_more_than_meets_the_eye_base
    from .library_top_life import mana_value_life_price_field

    temporary_permission = host._temporary_play_permission(seat, card)
    intrinsic_disturb = (disturb_back_cast_permission(host, seat, card)
                         and not (force_without_mana_cost or suppress_source_costs or alternative_base is not None))
    alternative_base = with_more_than_meets_the_eye_base(
        host, card, alternative_base,
        suppressed=force_without_mana_cost or suppress_source_costs or intrinsic_disturb,
    )
    library_life_base = alternative_base is not None and mana_value_life_price_field(alternative_base) is not None
    ordinary_private_authority = bool(
        temporary_permission and temporary_permission.get("without_mana_cost")
        and (controller_private_top_exile_play_permission(host, seat, card) is not None
             or temporary_permission.get("conditional_impulse_incarnation") == card.logical_object_id
             and temporary_permission.get("allows_other_spell_costs") is True
             or linked_emblem_play_source_for_view(host.state, seat, card) is not None)
    )
    cast_without_mana, separately_payable = opponent_library_exile_cast_mode(
        host.state, seat, card, temporary_permission,
        force_without_mana_cost=force_without_mana_cost, alternative_base=alternative_base,
        intrinsic_disturb=intrinsic_disturb, resolving_exile_authority=resolving_exile_authority,
        library_life_base=library_life_base, ordinary_private_authority=ordinary_private_authority,
    )
    return temporary_permission, intrinsic_disturb, alternative_base, cast_without_mana, separately_payable


def _ordinary_zone_price_allowed(host, seat, card):
    """Can the caster choose a price independently of the zone permission?"""
    if card.zone not in {"graveyard", "exile"}:
        return True
    if compiled_ordinary_zone_cast_permission(host, seat, card):
        return True
    if card.zone == "graveyard" and card.owner == seat:
        from ...semantic_runtime.p2_static_control_07_runtime import eighth_doctor_spell_cast_permission
        if eighth_doctor_spell_cast_permission(host, seat, card):
            return True
    if card.zone != "exile":
        return False
    from ...preparation import preparation_cast_permission
    from ...adventure import adventure_cast_permission
    from ...semantic_runtime.linked_exile_play import controller_linked_exile_play_permissions
    from ..invasion_of_gobakhan import gobakhan_exile_play_permission
    from ..owner_cast_exile import soul_partition_play_permission
    from ..summon_brynhildr import brynhildr_lore_play_permission

    return (
        preparation_cast_permission(host, seat, card)
        or adventure_cast_permission(host, seat, card)
        or bool(controller_linked_exile_play_permissions(host, seat, card))
        or soul_partition_play_permission(card, seat) is not None
        or brynhildr_lore_play_permission(host, seat, card) is not None
        or gobakhan_exile_play_permission(card, seat) is not None
    )


def _flashback_base_options(
    host: CastCostHost,
    seat: str,
    card: Any,
    printed: Sequence[Mapping[str, Any]],
    *,
    cast_without_mana: bool,
    force_without_mana_cost: bool,
    suppress_source_costs: bool,
    resolving_graveyard_authority: bool,
) -> list[dict[str, Any]]:
    """Add only the currently authorized Flashback casting-cost branch."""

    result = [copy.deepcopy(dict(value)) for value in printed]
    flashback = (
        compiled_fixed_mana_flashback_spec(host, card)
        if not suppress_source_costs and card.zone == "graveyard"
        else None
    )
    if (
        card.zone == "graveyard"
        and not cast_without_mana and not resolving_graveyard_authority
        and not _ordinary_zone_price_allowed(host, seat, card)
    ):
        result.clear()
    if flashback is not None and not force_without_mana_cost:
        result.append(flashback.cast_cost_option())
    if card.zone == "graveyard" and not (suppress_source_costs or cast_without_mana or force_without_mana_cost):
        from .flashback_grants import granted_flashback_base_options

        result.extend(granted_flashback_base_options(host, seat, card, printed))
    return result


def _has_before_attackers_cast_restriction(host: Any, card: Any) -> bool:
    """Return True iff the card carries Master Warcraft's before-attackers cast restriction."""
    card_record = getattr(host, "card_record", None)
    if not callable(card_record):
        return False
    record = card_record(card)
    oracle_text = getattr(record, "oracle_text", None) if record is not None else None
    if not oracle_text:
        return False
    from ..master_warcraft import cast_restriction_template

    return any(cast_restriction_template(line) is not None for line in str(oracle_text).splitlines())


def _zone_cast_base_options(
    host: CastCostHost,
    seat: str,
    card: Any,
    printed: Sequence[Mapping[str, Any]],
    *,
    cast_without_mana: bool,
    force_without_mana_cost: bool,
    alternative_base: Mapping[str, Any] | None,
    suppress_source_costs: bool,
    resolving_paid_zone: str | None = None,
) -> list[dict[str, Any]]:
    if _has_before_attackers_cast_restriction(host, card):
        from ..master_warcraft import can_cast_before_attackers_declared

        if not can_cast_before_attackers_declared(host.state):
            return []
    base = _flashback_base_options(
        host,
        seat,
        card,
        printed,
        cast_without_mana=cast_without_mana,
        force_without_mana_cost=force_without_mana_cost,
        suppress_source_costs=suppress_source_costs,
        resolving_graveyard_authority=resolving_paid_zone == "graveyard",
    )
    if (
        card.zone == "exile"
        and not _ordinary_zone_price_allowed(host, seat, card)
        and not force_without_mana_cost
        and alternative_base is None
        and resolving_paid_zone != "exile"
    ):
        base.clear()
    elif (
        card.zone == "exile"
        and not force_without_mana_cost
        and alternative_base is None
        and resolving_paid_zone != "exile"
        and not compiled_ordinary_zone_cast_permission(host, seat, card)
    ):
        from ...preparation import preparation_cast_permission
        from ...adventure import adventure_cast_permission
        from ...semantic_runtime.linked_exile_play import controller_linked_exile_play_permissions
        from ..invasion_of_gobakhan import gobakhan_exile_cast_tax
        from ..owner_cast_exile import soul_partition_opponent_tax

        tax = soul_partition_opponent_tax(card, seat) + gobakhan_exile_cast_tax(card, seat)
        if tax and not (
            preparation_cast_permission(host, seat, card)
            or adventure_cast_permission(host, seat, card)
            or controller_linked_exile_play_permissions(host, seat, card)
        ):
            for option in base:
                requirements = host._mana_vector(option.get("requirements"))
                requirements["GENERIC"] += tax
                option["requirements"] = requirements
    common = {
        "cast_without_mana": cast_without_mana,
        "force_without_mana_cost": force_without_mana_cost,
        "suppress_source_costs": suppress_source_costs,
    }
    base.extend(retrace_base_options(host, card, printed, **common))
    base.extend(self_graveyard_discard_base_options(host,seat,card,printed,**common))
    base.extend(paid_graveyard_base_options(host,seat,card,printed,**common))
    base.extend(
        zone_lifecycle_base_options(host, seat, card, printed, **common)
    )
    from .beam_me_up import beam_me_up_base_options

    base.extend(beam_me_up_base_options(host, seat, card, **common))
    return base


def declared_alternative_base_options(host, seat, card, schema, *, commander_tax):
    """Quote each applicable declared alternative with the caster's commander tax."""
    result = []
    for raw in schema.get("alternate_costs", []):
        alternative = dict(raw)
        # A price-bound permission like Flashback cannot fund Sneak.
        from ...compiled_cast_lifecycles import selected_sneak_cost

        if selected_sneak_cost(alternative) and not _ordinary_zone_price_allowed(host, seat, card):
            continue
        if (
            alternative.get("source_zone") is not None
            and str(alternative["source_zone"]) != card.zone
        ):
            continue
        if not alternative_cost_condition_met(host, seat, card, dict(alternative.get("condition") or {})):
            continue
        requirements = host._mana_vector(alternative.get("requirements"))
        requirements["GENERIC"] += commander_tax
        result.append(
            {
                **alternative,
                "id": str(alternative["id"]),
                "kind": str(alternative.get("kind") or "alternate"),
                "requirements": requirements,
            }
        )
    return result
