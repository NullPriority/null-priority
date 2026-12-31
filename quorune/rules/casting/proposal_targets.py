from __future__ import annotations

import copy
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from ...aura import EnchantSpec, is_aura_type_line
from ...convoke import ConvokeError
from ...target_source import spell_targeting_source
from ...targets import available_modes
from ..action_proposals import CastCostOption
from ..corrupted_opponent_check import (
    SCHEMA_FIELD as CORRUPTED_SCHEMA_FIELD,
    bind_corrupted_opponent_target_schema,
)
from ..opponent_graveyard_trigger_return import ARRIVAL_SCHEMA, bind_opponent_arrival_targets
from ..modal_selection import (
    COMMANDER_CAST_MODE_LIMIT_FIELD,
    canonical_modes,
    commander_cast_mode_limit_matches,
    controls_wizard,
    wizard_cast_mode_limit_matches,
)
from .choice_dependencies import (
    _validate_choice_dependencies_601_4,
    _validate_proposal_object_dependencies_601_5,
)
from .costs import revalidate_convoke_payment
from .model import CastProposalError, CastProposalRequest

if TYPE_CHECKING:
    from .proposal import CastProposalHost


def _cast_mode_selection_schema(host, seat, card, schema):
    """Use the same live 601.2b bounds for offers and accepted commands."""
    if isinstance(schema, Mapping) and ARRIVAL_SCHEMA in schema:
        return bind_opponent_arrival_targets(host, seat, schema)
    if isinstance(schema, Mapping) and CORRUPTED_SCHEMA_FIELD in schema:
        bound, _snapshot = bind_corrupted_opponent_target_schema(host, seat, schema)
        return bound
    if not isinstance(schema, Mapping) or COMMANDER_CAST_MODE_LIMIT_FIELD not in schema:
        return schema
    if wizard_cast_mode_limit_matches(schema):
        return {**schema, "max_modes": 2 if controls_wizard(host, seat) else 1}
    if not commander_cast_mode_limit_matches(schema):
        raise ValueError("Malformed cast mode condition")

    from ...public_alternative_costs import (
        FixedPublicAlternativeCondition, FixedPublicAlternativeConditionKind,
        fixed_public_alternative_condition_met,
    )

    condition = FixedPublicAlternativeCondition(FixedPublicAlternativeConditionKind.CONTROLLED_COMMANDER, schema_version=2)
    maximum = 2 if fixed_public_alternative_condition_met(host, seat, card, condition.to_dict()) else 1
    return {**schema, "max_modes": maximum}


def _cast_targets_and_tap_costs(
    host: CastProposalHost,
    request: CastProposalRequest,
    card: Any,
    program: Any,
    selected: CastCostOption,
    aura_target_schema: Mapping[str, Any] | None,
    *,
    peer_options: tuple[Mapping[str, Any], ...] = (),
) -> tuple[
    dict[str, Any],
    list[str],
    Any,
    dict[str, Any],
    list[str],
    Mapping[str, Any] | None,
    list[str],
]:
    selected_dict = selected.to_dict()
    from .additional_tap_costs import reject_unbound_teamwork
    try:
        reject_unbound_teamwork(selected_dict)
        reject_unbound_teamwork(request.response())
    except ValueError as exc:
        raise CastProposalError(str(exc), reason="unbound_teamwork") from exc
    try:
        revalidate_convoke_payment(host, request.actor, selected_dict)
    except ConvokeError as exc:
        raise CastProposalError(
            str(exc),
            status="unpayable",
            reason="stale_convoke_payment",
        ) from exc
    target_schema = (
        copy.deepcopy(dict(selected_dict["target_schema"]))
        if isinstance(selected_dict.get("target_schema"), Mapping)
        else copy.deepcopy(dict(aura_target_schema))
        if aura_target_schema is not None
        else None
    )
    from ...pawprint_modes import PAWPRINT_RESULT_MODES, REPEATABLE_MODE_RESULT
    requested_modes = selected_dict.get(REPEATABLE_MODE_RESULT, selected_dict.get(PAWPRINT_RESULT_MODES, request.modes))
    announced_schema = _cast_mode_selection_schema(
        host, request.actor, card, target_schema if target_schema is not None else getattr(program, "target_schema", None),
    )
    submitted = request.response().get("targets")
    if isinstance(getattr(program, "target_schema", None), Mapping) and CORRUPTED_SCHEMA_FIELD in program.target_schema:
        if target_schema is not None:
            raise CastProposalError(
                "Corrupted opponent graveyard roles cannot be overridden",
                reason="invalid_target_roles",
            )
        # The generic normalizer drops empty arrays. Reject invented roles even when unoccupied.
        if isinstance(submitted, Mapping) and set(submitted) - {group["id"] for group in announced_schema["groups"]}:
            raise CastProposalError(
                "Unknown corrupted opponent graveyard target group",
                reason="invalid_target_roles",
            )
        target_schema = announced_schema
    if isinstance(getattr(program, "target_schema", None), Mapping) and ARRIVAL_SCHEMA in program.target_schema:
        if target_schema is not None:
            raise CastProposalError("Opponent graveyard roles cannot be overridden", reason="invalid_target_roles")
        # The generic normalizer drops empty arrays. Reject invented roles even when unoccupied.
        if isinstance(submitted, Mapping) and set(submitted) - {group["id"] for group in announced_schema["groups"]}:
            raise CastProposalError("Unknown opponent graveyard target group", reason="invalid_target_roles")
        target_schema = announced_schema
    targets, target_groups = host._validate_semantic_targets(
        request.actor,
        program,
        host._normalize_target_submission(submitted),
        modes=list(requested_modes),
        acting_source=spell_targeting_source(host, card, reserve_graveyard_departure=True), source_ref=card.ref,
        target_schema=announced_schema,
        announcing_targets=True,
    )
    selected_modes = (
        list(
            canonical_modes(
                announced_schema,
                requested_modes,
                require_modes=bool(available_modes(announced_schema)),
            )
        )
        if announced_schema is not None
        else []
    )
    if "splice_modes" in selected_dict:
        selected_modes = selected_dict["splice_modes"]
    _validate_choice_dependencies_601_4(
        selected_dict,
        selected_modes,
        peer_options=peer_options,
        target_schema=announced_schema,
    )
    _validate_proposal_object_dependencies_601_5(
        host,
        request.actor,
        selected_dict,
        targets,
        announced_schema,
        request.response(),
    )
    snapshots = {ref: host._target_snapshot(ref) for ref in targets}
    from .additional_tap_costs import validate_fixed_tap_payment
    try:validate_fixed_tap_payment(host,request.actor,card,selected_dict)
    except ValueError as exc:raise CastProposalError(str(exc),status='unpayable',reason='stale_fixed_tap_cost') from exc
    from ..tap_creatures_flash_cost import validate_tap_permanents_flash_payment
    try:
        validate_tap_permanents_flash_payment(host, request.actor, card, selected_dict)
    except ValueError as exc:
        raise CastProposalError(str(exc), status='unpayable', reason='stale_tap_flash_cost') from exc
    tap_refs: list[str] = []
    for tap_ref in selected_dict.get("selected_tap_cost_cards", []):
        tap_card = host._resolve_object(
            request.actor,
            str(tap_ref),
            zones={"battlefield"},
            owned_only=False,
        )
        if tap_card.controller != request.actor or tap_card.tapped or tap_card.ref in tap_refs:
            raise CastProposalError(
                f"{tap_card.ref} is no longer available for a tap cost",
                status="unpayable",
                reason="tap_cost_unpayable",
            )
        tap_refs.append(tap_card.ref)
    return (
        selected_dict,
        targets,
        target_groups,
        snapshots,
        tap_refs,
        target_schema,
        selected_modes,
    )


def _aura_spell_target_schema(
    *,
    type_line: str,
    enchant_spec: EnchantSpec | None,
) -> Mapping[str, Any] | None:
    if not is_aura_type_line(type_line):
        return None
    if enchant_spec is None:
        raise CastProposalError(
            "This Aura lacks one trusted compiled Enchant descriptor",
            status="unresolved",
            reason="unresolved_aura_enchant_descriptor",
        )
    return enchant_spec.target_schema()


def _commander_flash_target_schema(schema, selected):
    from ...enchant_spec import SimpleEnchantSpec

    if schema != SimpleEnchantSpec("creature").target_schema() or isinstance(
        selected.to_dict().get("target_schema"), Mapping,
    ):
        raise CastProposalError("Commander-target timing requires one ordinary creature Aura target",
                                reason="commander_target_timing")
    return {**schema, "commander": True}


def _verify_commander_flash_target(host, seat, source, selected, schema, targets):
    scoped = _commander_flash_target_schema(schema, selected)
    offered = host._public_target_schema(
        seat, scoped, acting_source=spell_targeting_source(host, source, reserve_graveyard_departure=True),
        source_ref=source.ref, announcing_targets=True,
    )
    if len(targets) != 1 or offered is None or targets[0] not in offered.get("legal_refs", ()):
        raise CastProposalError("Casting at this time requires a legal commander target",
                                reason="commander_target_timing")


__all__ = [
    "_aura_spell_target_schema",
    "_cast_mode_selection_schema",
    "_cast_targets_and_tap_costs",
    "_commander_flash_target_schema",
    "_verify_commander_flash_target",
]
