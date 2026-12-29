from __future__ import annotations

from ...target_source import spell_targeting_source

import copy
from collections.abc import Mapping
from dataclasses import dataclass, replace
from .face_queries import (
    prospective_cast_card, cast_resolution_is_trusted, cast_offer_id, selected_cast_program,
    selected_cast_card_view, face_down_library_top_cast_permission,
)
from .aftermath import aftermath_cast_prohibition_reason
from .public_conditions import legendary_spell_cast_is_legal
from .disturb_costs import (
    current_exile_view_allowed, cast_view_zone_permission, disturb_back_cast_permission, more_than_meets_the_eye_back_face,
)
from ..prototype import compiled_prototype_spec
from .characteristic_methods import characteristic_cast_view,characteristic_program_key,characteristic_offer_fields
from ..fuse import fuse_source_cast_is_complete
from ..temporary_cast_timing import temporary_cast_timing_permissions
from typing import Any, Literal, Protocol

from ...aura import EnchantSpec, enchant_spec_to_dict
from ...cast_lifecycles import (
    fixed_zone_cast_designation,
    fixed_zone_cast_timing_is_legal,
)
from ...cast_timing import commander_target_cast_requirement, type_line_has_card_type
from ...compiled_cast_timing import compiled_cast_timing_permissions, compiled_self_cast_restriction_reason
from ...compiled_cast_lifecycles import compiled_sneak_timing_permissions
from ...compiled_morph import compiled_fixed_mana_face_down_method_spec
from ...errors import GameRuleError
from ...morph import FACE_DOWN_CAST_METHODS, MORPH_CAST_METHOD
from ...printed_mana_cost_model import (
    PRINTED_MANA_COST_VERSION_FIELD, STRICT_ANNOUNCED_CAST_X_VERSION,
)
from ...semantic_runtime.static_cast_rules import (
    static_cast_prohibition_reason,
    static_cast_timing_permissions,
)
from ..action_proposals import (
    ActionOffer,
    CastCostOption,
    CastProposal,
    freeze_json,
    thaw_json,
)
from .announcement_role import AnnouncementRole, _bound_announcement, bind_announcement
from .cast_x_declaration import (
    _CastXBinding, _strict_cast_declaration, _submitted_choices,
    _validate_spell_variables, validate_cast_commit_x,
)
from .choice_dependencies import (
    _CHOICE_DEPENDENCY_KEYS, _option_has_choice_dependencies,
    _selected_additional_cost_kinds, _string_tuple_field,
    _validate_choice_dependencies_601_4, _validate_proposal_object_dependencies_601_5,
    extract_proposal_cost_object_refs, offer_choice_dependency_feasible,
    solve_cast_choice_dependencies,
)
from .cost_selection import (
    _AnnouncedPrice, _face_down_price, _legacy_commander_free_option,
    _rules_authorized_cost_base, _selected_cost_option, _validate_declared_cost,
)
from .costs import CastCostHost
from .model import CastProposalError, CastProposalRequest, CastProposalResult
from .proposal_targets import (
    _aura_spell_target_schema, _cast_mode_selection_schema,
    _cast_targets_and_tap_costs, _commander_flash_target_schema,
    _verify_commander_flash_target,
)


class CastProposalHost(CastCostHost, Protocol):
    semantics: Any
    state: Any

    def _check_priority(self, seat: str) -> None: ...

    def _resolve_object(
        self,
        actor: str,
        ref: str,
        *,
        zones: set[str],
        owned_only: bool = False,
    ) -> Any: ...

    def _compiled_zone_cast_permission(self, seat: str, card: Any) -> bool: ...

    def _select_cast_face(
        self, record: Any, requested_face: str | None
    ) -> Mapping[str, Any] | None: ...
    def _sorcery_timing(self, seat: str) -> None: ...

    def _normalize_target_submission(self, value: Any) -> Any: ...

    def _validate_semantic_targets(
        self,
        seat: str,
        program: Any,
        submission: Any,
        *,
        modes: list[str],
        source_ref: str,
        acting_source: Any = None,
        target_schema: Mapping[str, Any] | None = None,
        announcing_targets: bool = False,
    ) -> tuple[list[str], Any]: ...

    def _target_snapshot(self, ref: str) -> Mapping[str, Any]: ...

    def _public_target_schema(
        self,
        seat: str,
        schema: Mapping[str, Any],
        *,
        source_ref: str,
        acting_source: Any = None,
        announcing_targets: bool = False,
    ) -> Mapping[str, Any] | None: ...

    def semantic_program_is_current_trusted(self, program: Any) -> bool: ...

    def _compiled_enchant_spec(
        self,
        card: Any,
        *,
        face_name: str | None = None,
    ) -> EnchantSpec | None: ...

    def _trusted_generic_spell(self, record: Any) -> bool: ...

    def _cast_cost_options(
        self,
        seat: str,
        card: Any,
        program: Any,
        *,
        response: Mapping[str, Any] | None = None,
        hint: bool,
        force_without_mana_cost: bool = False,
        alternative_base: Mapping[str, Any] | None = None,
        cast_type_line: str | None = None,
        suppress_source_costs: bool = False,
        resolving_paid_zone: str | None = None,
        resolving_library_authority: bool = False,
        ignore_timing: bool = False,
    ) -> list[dict[str, Any]]: ...


def _zone_lifecycle_cast_timing_is_legal(
    host: CastProposalHost,
    seat: str,
    card: Any,
) -> bool:
    designation = fixed_zone_cast_designation(
        host.state,
        card,
        actor=seat,
    )
    return designation is None or fixed_zone_cast_timing_is_legal(
        host.state,
        designation,
        actor=seat,
    )


def _resolve_cast_source(host: CastProposalHost, request: CastProposalRequest) -> Any:
    if request.authorized_from_zone == "outside":
        if (not request.during_resolution or not request.ignore_priority or not request.ignore_timing
                or request.force_without_mana_cost or request.authorized_cost_option is not None
                or request.zones != ("outside",)):
            raise CastProposalError("An outside copy requires its ordinary resolving cast", reason="zone_permission")
        from ..named_card_copy import require_outside_cast_copy

        return require_outside_cast_copy(host, request.actor, request.card_ref)
    card = host._resolve_object(
        request.actor,
        request.card_ref,
        zones=set(request.zones),
        owned_only=False,
    )
    if not current_exile_view_allowed(host, request.actor, card):
        raise CastProposalError("Unavailable cast source", reason="zone_permission")
    if request.authorized_hand_incarnation is not None and (
        card.zone != "hand" or card.logical_object_id != request.authorized_hand_incarnation
    ):
        raise CastProposalError("The selected hand card changed incarnation", reason="stale_source")
    resolving_hand_authority = (
        card.zone == "hand" and request.authorized_from_zone == "hand"
        and request.during_resolution
        and (request.authorized_cost_option is not None or request.authorized_hand_incarnation is not None)
    )
    if card.zone in {"hand", "command"} and card.owner != request.actor and not resolving_hand_authority:
        raise CastProposalError(
            "A player may cast only their own cards from this zone",
            reason="wrong_owner",
        )
    if card.zone == "command" and not card.is_commander:
        raise CastProposalError(
            "Only this seat's commander cards may be cast from the command zone",
            reason="not_commander",
        )
    internally_authorized = (
        request.authorized_from_zone is not None
        and card.zone == request.authorized_from_zone
    )
    if (
        card.zone not in {"hand", "command"}
        and not internally_authorized
        and not face_down_library_top_cast_permission(host, request.actor, card, request.cast_method)
        and not cast_view_zone_permission(host,request.actor,selected_cast_card_view(host,card,request.required_face or request.face,request.cast_method))
    ):
        raise CastProposalError(
            f"Casting {card.printed_name} from {card.zone} is not authorized by a compiled zone permission.",
            reason="zone_permission",
        )
    return card


def _intrinsic_back_face_cast_allowed(host, request, card, face_name):
    if disturb_back_cast_permission(host, request.actor, card, face_name):
        return True
    return (
        request.cast_method is None
        and not request.force_without_mana_cost
        and request.authorized_cost_option is None
        and more_than_meets_the_eye_back_face(host, card, face_name) is not None
    )


def _cast_face(
    host: CastProposalHost,
    request: CastProposalRequest,
    record: Any,
    card: Any,
) -> Mapping[str, Any] | None:
    if request.cast_method=='fuse':
        if request.face is not None or request.required_face is not None:
            raise CastProposalError('Fuse selects both halves and cannot select a single face',reason='fuse_single_face')
        return None
    requested_face = request.required_face or request.face
    from ...preparation import preparation_cast_face
    requested_face=preparation_cast_face(card,record,requested_face)
    face = host._select_cast_face(record, requested_face)
    if (
        request.required_face is None
        and record.layout == "transform"
        and face is not None
        and record.faces
        and str(face.get("name") or "").casefold()
        != str(record.faces[0].get("name") or "").casefold()
        and not _intrinsic_back_face_cast_allowed(host, request, card, str(face.get('name') or ''))
    ):
        raise CastProposalError(
            "A transforming double-faced card's back face cannot be cast without a rules effect that specifically allows it",
            reason="transform_back_face",
        )
    if request.required_face is not None and (
        face is None
        or str(face.get("name") or "").casefold()
        != request.required_face.casefold()
    ):
        raise CastProposalError(
            "The rules effect no longer identifies that cast face",
            reason="stale_face_permission",
        )
    return face


def _validate_offer_fingerprint(
    host: CastProposalHost,
    request: CastProposalRequest,
    card: Any,
) -> None:
    response = request.response()
    supplied = response.get("proposal_fingerprint")
    if not supplied:
        return
    advertised = build_cast_offer(
        host,
        request.actor,
        card,
        cast_method=request.cast_method,
        face_name=request.required_face or request.face,
    )
    expiry_revision = int(
        response.get(
            "expiry_revision",
            advertised.offer.expiry_revision if advertised.offer else -1,
        )
    )
    if (
        advertised.offer is None
        or host.state.revision not in {expiry_revision, expiry_revision + 1}
        or str(supplied)
        != replace(advertised.offer, expiry_revision=expiry_revision).fingerprint
    ):
        raise CastProposalError(
            "The advertised casting proposal is stale",
            reason="stale_proposal",
        )


def _spell_semantic_key(
    record: Any,
    face: Mapping[str, Any] | None,
) -> str:
    face_key = str(face.get("name") or "") if face else "front"
    return f"{record.oracle_id}:spell:{face_key}"


def _required_face_down_method_spec(
    host: CastProposalHost,
    card: Any,
    cast_method: str | None,
) -> Any | None:
    if cast_method is None or cast_method in {'prototype','fuse'}:
        return None
    method_spec = compiled_fixed_mana_face_down_method_spec(
        host,
        card,
        method=cast_method,
    )
    if method_spec is None:
        raise CastProposalError(
            "This card has no current trusted fixed-mana face-down contract",
            reason=(
                "morph_contract_unavailable"
                if cast_method == MORPH_CAST_METHOD
                else "face_down_method_contract_unavailable"
            ),
        )
    return method_spec


def _bestow_rule_face(host, card, face):
    from ...compiled_bestow import compiled_fixed_mana_bestow_spec

    spec = compiled_fixed_mana_bestow_spec(host, card)
    if spec is None:
        return None
    # The static and temporary permission owners each apply continuous
    # effects. Give them the alternative base, never an already layered type.
    return {**(face or {}), "type_line": spec.cast_cost_option()["cast_type_line"]}


def _ordinary_branch(record, method_spec, prohibition, requirement):
    """Return ordinary timing and whether a separate Aura check is possible."""
    alternative = method_spec is None and any(
        str(keyword).casefold() == "bestow" for keyword in getattr(record, "keywords", ())
    )
    return (None if prohibition is not None else requirement), alternative


def _branch_prices(host, seat, card, face, options, ordinary, *, masked, ignore, x=None, hint=False):
    """Filter payable alternatives by their own qualities in offer and proposal."""
    from .turn_cast_grants import _bestow_type

    result = []
    for option in options:
        data = option.to_dict()
        if "bestow_fingerprint" not in data:
            if ordinary is not None:
                result.append(option)
            continue
        branch = None if masked else _bestow_rule_face(host, card, face)
        if branch is None:
            continue
        line = _bestow_type(host, seat, card, branch["type_line"])
        if line != data.get("cast_type_line") or type_line_has_card_type(line, "land"):
            continue
        blocked, permissions = _static_cast_rule_state(
            host, seat, card, face=branch, face_name=None, face_down=False,
            x_value=x, x_unannounced=hint, selected_price=data,
        )
        # Bestow's Aura target cannot satisfy a commander-spell target condition.
        if blocked is None and commander_target_cast_requirement(
                host.state, seat, line, permissions, ignore_timing=ignore) is False:
            result.append(option)
    return tuple(result)


def _eligible_prices(host, seat, card, face, line, options, ordinary, *, masked, ignore, x=None, hint=False):
    """Count and quote only choices that survive the same projection as the offer."""
    timed = _timed_prices(host, seat, card, face, line, options, skip=ignore or masked)
    return _branch_prices(host, seat, card, face, timed, ordinary,
                          masked=masked, ignore=ignore, x=x, hint=hint)


def _timed_prices(host, seat, card, face, type_line, options, *, skip):
    """Two conditional permissions cannot authorize each other's unpaid branch."""
    if skip or not options:
        return options
    from ...compiled_cast_timing import compiled_mana_surcharge_flash_spec
    from ...cast_timing import cast_timing_is_legal
    from .offering_costs import compiled_offering_spec
    from ..tap_creatures_flash_cost import compiled_tap_permanents_flash_spec

    surcharge = compiled_mana_surcharge_flash_spec(host, card) is not None
    offering = compiled_offering_spec(host, card) is not None
    tap_flash = compiled_tap_permanents_flash_spec(host, card) is not None
    # Match the provisional permission in _combined_cast_timing_permissions.
    # Zone authority is independent of the price supplying this timing.
    sneak = bool(compiled_sneak_timing_permissions(host, card, actor=seat))
    if not (surcharge or offering or sneak or tap_flash):
        return options
    independent = _combined_cast_timing_permissions(
        host, seat, card, face=face, face_down=False,
        face_name=str(face.get("name") or "") if face else None,
        include_surcharge=False, include_offering=False, include_sneak=False,
        include_tap_flash=False,
    )
    if cast_timing_is_legal(host.state, seat, type_line, independent):
        return options
    def eligible(option):
        data = option.to_dict()
        # The Aura has different characteristics. _branch_prices checks it
        # against its own permissions, including the selected payment.
        if "bestow_fingerprint" in data:
            return True
        paid = _paid_timing_sources(data)
        return ((surcharge and paid["include_surcharge"])
                or (offering and paid["include_offering"])
                or (sneak and paid["include_sneak"])
                or (tap_flash and paid["include_tap_flash"]))

    return tuple(option for option in options if eligible(option))


def _temporary_spell_permissions(host, actor, card, face, face_down):
    from ..cross_zone_characteristics import prospective_cross_zone_spell_type_line

    selected = face.get("type_line") if face is not None else None
    projected = prospective_cross_zone_spell_type_line(
        host, card, actor, selected, include_self_characteristics=not face_down,
    )
    if projected is not None:
        face = {**(face or {}), "type_line": projected}
    return temporary_cast_timing_permissions(host, actor, card, face=face)


def _static_rule_face(
    face: Mapping[str, Any] | None,
    *,
    face_down: bool,
    host: CastProposalHost,
    card: Any,
    actor: str,
    face_down_method: str | None,
) -> Mapping[str, Any] | None:
    if not face_down:
        return face
    from ...compiled_cast_timing import prospective_mask_face
    return prospective_mask_face(host, card, actor, face_down_method)


def _combined_cast_timing_permissions(
    host: CastProposalHost,
    actor: str,
    card: Any,
    *,
    face: Mapping[str, Any] | None,
    face_name: str | None,
    face_down: bool,
    face_down_method: str | None = None,
    include_classic: bool=True,
    include_surcharge: bool=True,
    include_offering: bool=True,
    include_sneak: bool=True,
    include_tap_flash: bool=True,
) -> tuple[Any, ...]:
    from ...cast_timing import CLASSIC_FLASH_HANDLER,SURCHARGE_FLASH_HANDLER
    from ...compiled_cast_timing import owned_off_battlefield_flash_permissions
    from .offering_costs import offering_timing_permissions
    from ..tap_creatures_flash_cost import TAP_FLASH_HANDLER, tap_permanents_flash_permission
    printed = (
        ()
        if face_down
        else compiled_cast_timing_permissions(
            host,
            card,
            face_name=face_name,
            actor=actor,
            exclude_handler_ids=(() if include_classic else (CLASSIC_FLASH_HANDLER,))
                +(() if include_surcharge else (SURCHARGE_FLASH_HANDLER,))
                +(TAP_FLASH_HANDLER,),
        )
    )
    from ...cast_timing import canonical_cast_timing_permissions

    return canonical_cast_timing_permissions((
        *printed,
        *owned_off_battlefield_flash_permissions(host, card, actor, face_down_method=face_down_method),
        *(
            ()
            if face_down or not include_sneak
            else compiled_sneak_timing_permissions(host, card, actor=actor)
        ),
        *(() if face_down or not include_offering else offering_timing_permissions(host, actor, card)),
        *(() if face_down or not include_tap_flash else tap_permanents_flash_permission(host, actor, card, face_name=face_name)),
        *static_cast_timing_permissions(host, actor, card, face=face),
        *_temporary_spell_permissions(host, actor, card, face, face_down),
    ))


def _paid_timing_sources(option):
    from ...cast_timing import SURCHARGE_FLASH_OPTION_FIELD
    from .offering_costs import OFFERING_FIELD
    from ..tap_creatures_flash_cost import has_tap_permanents_flash_option

    from ...compiled_cast_lifecycles import selected_sneak_cost

    return dict(include_sneak=selected_sneak_cost(option),
                include_surcharge=SURCHARGE_FLASH_OPTION_FIELD in option,
                include_offering=OFFERING_FIELD in option,
                include_tap_flash=has_tap_permanents_flash_option(option))


def _static_cast_rule_state(
    host: CastProposalHost,
    actor: str,
    card: Any,
    *,
    face: Mapping[str, Any] | None,
    face_name: str | None,
    face_down: bool,
    face_down_method: str | None = None,
    x_value: int | None = None,
    x_unannounced: bool = False,
    selected_price=None,
) -> tuple[str | None, tuple[Any, ...]]:
    rule_face = _static_rule_face(
        face, face_down=face_down, host=host, card=card, actor=actor, face_down_method=face_down_method,
    )
    return (
        aftermath_cast_prohibition_reason(host,card)
        or (None if face_down else compiled_self_cast_restriction_reason(
            host, actor, card, face_name=face_name))
        or static_cast_prohibition_reason(host, actor, card, face=rule_face, x_value=x_value,
                                          x_unannounced=x_unannounced, face_down=face_down),
        _combined_cast_timing_permissions(
            host,
            actor,
            card,
            face=rule_face,
            face_name=face_name,
            face_down=face_down,
            face_down_method=face_down_method,
            **(_paid_timing_sources(selected_price) if selected_price is not None else {}),
        ),
    )


def _classic_flash_proposal_details(host,request,card,face):
    from ..classic_flash import classic_flash_proposal_details
    return classic_flash_proposal_details(host,request,card,face,permission_query=_combined_cast_timing_permissions)


def _offered_face_down_method_spec(
    host: CastProposalHost,
    card: Any,
    cast_method: str | None,
) -> tuple[Any | None, str | None]:
    if cast_method not in FACE_DOWN_CAST_METHODS:
        return None, None
    specification = compiled_fixed_mana_face_down_method_spec(
        host,
        card,
        method=cast_method,
    )
    if specification is not None:
        return specification, None
    return (
        None,
        "morph_contract_unavailable"
        if cast_method == MORPH_CAST_METHOD
        else "face_down_method_contract_unavailable",
    )


def _require_cast_window(host, request, card, type_line):
    if not legendary_spell_cast_is_legal(host, request.actor, type_line):
        raise CastProposalError(
            "Casting a legendary instant or sorcery requires a legendary creature or planeswalker you control",
            reason="legendary_spell_cast_restriction",
        )
    if (
        not request.ignore_timing
        and not _zone_lifecycle_cast_timing_is_legal(
            host, request.actor, card
        )
    ):
        raise CastProposalError(
            "This staged card cannot be cast in the current timing window",
            reason="zone_lifecycle_timing",
        )


def _cast_program_and_cost(
    host: CastProposalHost,
    request: CastProposalRequest,
    card: Any,
    record: Any,
    face: Mapping[str, Any] | None,
    binding: _CastXBinding | None,
) -> tuple[str, str, int, str, Any, CastCostOption, bool]:
    card=prospective_cast_card(host,card,str(face.get('name')) if face else None)
    from ..cross_zone_characteristics import prospective_cross_zone_spell_type_line

    response = request.response()
    method_spec = _required_face_down_method_spec(
        host,
        card,
        request.cast_method,
    )
    type_line = (
        "Creature"
        if method_spec is not None
        else str(face.get("type_line") or "") if face else record.type_line
    )
    type_line = prospective_cross_zone_spell_type_line(
        host, card, request.actor, type_line, include_self_characteristics=method_spec is None,
    ) or type_line
    if method_spec is not None:
        mana_cost = "{3}"
    else:
        from .face_queries import current_printed_cast_mana_cost
        mana_cost = current_printed_cast_mana_cost(host, card, record)
    face_name = str(face.get("name") or "") if face else None
    static_prohibition, timing_permissions = _static_cast_rule_state(
        host,
        request.actor,
        card,
        face=face,
        face_name=face_name,
        face_down=method_spec is not None,
        face_down_method=request.cast_method if method_spec is not None else None,
        x_value=response.get("x"),
    )
    if response.get("protector") is not None:
        raise CastProposalError(
            "A Battle protector is chosen as the Battle enters, not while its spell is cast",
            reason="battle_protector_timing",
        )
    if type_line_has_card_type(type_line, "land"):
        raise CastProposalError(
            "A land card cannot be cast as a spell",
            reason="land_not_spell",
        )
    _require_cast_window(host, request, card, type_line)
    needs_commander = commander_target_cast_requirement(
        host.state, request.actor, type_line, timing_permissions, ignore_timing=request.ignore_timing,
    )
    needs_commander, alternative = _ordinary_branch(record, method_spec, static_prohibition, needs_commander)
    if needs_commander is None and not alternative:
        if static_prohibition is not None:
            raise CastProposalError("A current static rule prohibits casting this spell", reason=static_prohibition)
        host._sorcery_timing(request.actor)
        raise CastProposalError("Illegal cast timing", reason="timing")
    from ...commander_cast_counts import command_zone_tax
    commander_tax = command_zone_tax(host.state, request.actor, card)
    if method_spec is None:
        _validate_declared_cost(host, request, card, commander_tax)
    elif response.get("declared_cost") is not None:
        raise CastProposalError(
            "Face-down casting uses only its server-authored alternative cost",
            reason=(
                "morph_declared_cost"
                if request.cast_method == MORPH_CAST_METHOD
                else "face_down_method_declared_cost"
            ),
        )
    semantic_key,program=selected_cast_program(host,request,record,face,method_spec,card)
    raw_x = response.get("x")
    if raw_x is not None and type(raw_x) is not int and program is not None:
        from ...query_effect_amount_model import cast_x_runtime_dependencies
        from ...resolution_characteristic_model import DERIVED_CHARACTERISTIC_CAPABILITY

        if (DERIVED_CHARACTERISTIC_CAPABILITY in program.capability_dependencies
                and cast_x_runtime_dependencies(program.effects)):
            raise CastProposalError("Cast X must be a nonnegative integer", reason="invalid_cast_x")
    alternative_base, suppress_source_costs = _rules_authorized_cost_base(
        request,
        method_spec,
    )
    cost_query = dict(response=response, force_without_mana_cost=request.force_without_mana_cost,
        alternative_base=alternative_base, cast_type_line=type_line if method_spec is not None else None,
        suppress_source_costs=suppress_source_costs)
    if request.ignore_timing:cost_query['ignore_timing']=True
    resolving_library=(request.during_resolution and request.authorized_from_zone=='library'
        and request.force_without_mana_cost and request.ignore_timing)
    if resolving_library:cost_query['resolving_library_authority']=True
    if (request.during_resolution and request.authorized_from_zone in {"exile", "graveyard", "outside"}
            and request.authorized_cost_option is None and not request.force_without_mana_cost):
        cost_query["resolving_paid_zone"] = request.authorized_from_zone
    if request.cost_option_id is None:
        advertised = tuple(
            CastCostOption.from_dict(value)
            for value in host._cast_cost_options(request.actor, card, program, hint=True, **cost_query)
        )
        advertised = _eligible_prices(
            host, request.actor, card, face, type_line, advertised, needs_commander,
            masked=method_spec is not None, ignore=request.ignore_timing, x=response.get("x"),
        )
        if sum(
            option.kind == "additional_alternative"
            for option in advertised
        ) > 1:
            raise CastProposalError(
                "Select one of the advertised additional-cost branches",
                reason="cost_option_required",
            )
    options = tuple(
        CastCostOption.from_dict(value)
        for value in host._cast_cost_options(request.actor, card, program, hint=False, **cost_query)
    )
    options = _eligible_prices(host, request.actor, card, face, type_line, options, needs_commander,
        masked=method_spec is not None, ignore=request.ignore_timing, x=response.get("x"))
    if not options and static_prohibition is not None:
        raise CastProposalError("A current static rule prohibits casting this spell", reason=static_prohibition)
    if not options and needs_commander is None:
        raise CastProposalError("Illegal cast timing", reason="timing")
    selected = _selected_cost_option(
        request,
        options,
        card_name=card.printed_name,
        mana_cost=mana_cost,
        strict_mana=host.state.config.strict_mana,
        enforce_absent_cost=getattr(host.state, PRINTED_MANA_COST_VERSION_FIELD, None) is not None,
    )
    selected_cost = selected.to_dict()
    if "bestow_fingerprint" in selected_cost:
        needs_commander = False  # _branch_prices required independent timing.
    if binding is not None:
        binding.validate(selected_cost)
    _validate_declared_cost(host, request, card, commander_tax, selected=selected_cost)
    from .fixed_text_variant_costs import select_text_variant_proposal_program
    program = select_text_variant_proposal_program(host, card, program, selected_cost)
    semantic_key = program.key if program is not None else semantic_key
    return type_line, mana_cost, commander_tax, semantic_key, program, selected, needs_commander


def _cast_actor(card, seat):
    from ...object_query import ObjectQueryError, contextual_you

    try:
        return contextual_you(card, attempting_player=seat)
    except ObjectQueryError as exc:
        raise CastProposalError("Invalid would-be caster", reason="invalid_actor") from exc


def _cast_identity(card):
    return card.object_id, card.logical_object_id, card.zone


def _recheck_cast_source(host, request, identity):
    # Re-resolve the physical source, including conditional grants. A projected
    # face is never itself authorization to move that object to the stack.
    if _cast_identity(_resolve_cast_source(host, request)) != identity:
        raise CastProposalError("The cast source changed", reason="stale_source")


def _recheck_final_cast_legality(
    host: CastProposalHost,
    request: CastProposalRequest,
    *,
    caster: str,
    identity: tuple[Any, Any, Any],
    card: Any,
    cast_view: Any,
    face: Mapping[str, Any] | None,
    type_line: str,
    selected: CastCostOption,
    selected_dict: Mapping[str, Any],
    aura_target_schema: Mapping[str, Any] | None,
    targets: list[str],
    needs_commander: bool,
    role: AnnouncementRole | None,
    response: Mapping[str, Any],
) -> None:
    _recheck_cast_source(host, request, identity)
    _require_cast_window(host, request, card, type_line)
    if role is not None:
        # A delegated answer cannot survive the chosen opponent leaving
        # during target validation. The scheduler must restart the decision.
        try:
            role._check(role.checkpoint, role._active_snapshot(host.active_seats))
        except ValueError as exc:
            raise CastProposalError(str(exc), reason="invalid_announcement") from exc
    masked = request.cast_method in FACE_DOWN_CAST_METHODS
    rule_face = face
    if "bestow_fingerprint" in selected_dict:
        rule_face = _bestow_rule_face(host, cast_view, face)
        if rule_face is None:
            raise CastProposalError("Bestow authority expired", reason="stale_source")
    prohibition, permissions = _static_cast_rule_state(
        host, caster, cast_view, face=rule_face,
        face_name=str(face.get("name") or "") if face else None,
        face_down=masked, face_down_method=request.cast_method if masked else None,
        x_value=response.get("x"), selected_price=selected_dict,
    )
    if prohibition is not None:
        raise CastProposalError("A current static rule prohibits casting this spell", reason=prohibition)
    final_requirement = commander_target_cast_requirement(
        host.state, caster, type_line, permissions, ignore_timing=request.ignore_timing,
    )
    if final_requirement is None or type_line_has_card_type(type_line, "land"):
        raise CastProposalError("Illegal final cast timing", reason="timing")
    if needs_commander or final_requirement:
        _verify_commander_flash_target(host, caster, cast_view, selected, aura_target_schema, targets)


def _assemble_cast_proposal(
    host: CastProposalHost,
    request: CastProposalRequest,
    *,
    caster: str,
    identity: tuple[Any, Any, Any],
    card: Any,
    cast_view: Any,
    face: Mapping[str, Any] | None,
    type_line: str,
    semantic_key: str,
    selected: CastCostOption,
    selected_dict: Mapping[str, Any],
    requirements: Any,
    targets: list[str],
    target_groups: Any,
    snapshots: Mapping[str, Any],
    tap_refs: list[str],
    target_schema: Mapping[str, Any] | None,
    selected_modes: list[str],
    aura_target_schema: Mapping[str, Any] | None,
    enchant_spec: EnchantSpec | None,
    commander_tax: int,
    mana_cost: str,
    allocation: Mapping[str, Any],
    binding: _CastXBinding | None,
    submitted: str | None,
) -> CastProposal:
    from ..fixed_payment_groups import FIXED_DISCARD_SACRIFICE_ORDER
    from ...adventure import adventure_cast_permission
    from .face_queries import typed_mana_spend_details

    adventure_recast = card.zone == "exile" and adventure_cast_permission(host, caster, cast_view)
    proposal = CastProposal(
        seat=caster,
        card_ref=card.ref,
        object_id=card.object_id,
        origin=card.zone,
        face=str(face.get("name")) if face else None,
        type_line=type_line,
        semantic_key=semantic_key,
        cost_option_id=selected.option_id,
        requirements=freeze_json(requirements),
        targets=tuple(targets),
        target_groups=freeze_json(target_groups),
        target_snapshots=freeze_json(snapshots),
        tap_cost_refs=tuple(tap_refs),
        details=freeze_json(
            {
                **({"submitted_cast_choices": submitted} if submitted else {}),
                **_classic_flash_proposal_details(host,request,card,face),
                **typed_mana_spend_details(host, cast_view, type_line, actor=caster,
                    use_selected_type=bool(selected_dict.get("cast_type_line")) or request.cast_method in FACE_DOWN_CAST_METHODS),
                **allocation,
                **({"cast_declaration": {
                    "version": getattr(host.state, PRINTED_MANA_COST_VERSION_FIELD),
                    "x": binding.value,
                    "cost_option": request.cost_option_id,
                }} if binding is not None else {}),
                **({"adventure_recast": True} if adventure_recast else {}),
                "cast_authority": {
                    "actor": caster,
                    "incarnation": identity[1],
                    "payment_order": selected_dict.get(FIXED_DISCARD_SACRIFICE_ORDER),
                },
                "selected_cost_option": selected_dict,
                "selected_modes": selected_modes,
                "target_schema_override": target_schema,
                "aura_spell": aura_target_schema is not None,
                "aura_enchant_spec": (
                    enchant_spec_to_dict(enchant_spec)
                    if enchant_spec is not None
                    else None
                ),
                "commander_tax": commander_tax,
                "mana_cost": mana_cost,
                "during_resolution": request.during_resolution,
                **({'resolving_library_authority':True} if request.during_resolution
                    and request.authorized_from_zone=='library' and request.force_without_mana_cost
                    and request.ignore_timing else {}),
                "cast_method": request.cast_method,
                **({'prototype':compiled_prototype_spec(host,card).to_dict()} if request.cast_method=='prototype' else {}),
                **({'fuse':card.annotations['fused_spell_characteristics']} if request.cast_method=='fuse' else {}),
                **(
                    {
                        (
                            "morph"
                            if request.cast_method == MORPH_CAST_METHOD
                            else "face_down_method"
                        ): compiled_fixed_mana_face_down_method_spec(
                            host,
                            card,
                            method=request.cast_method,
                        ).to_dict()
                    }
                    if request.cast_method in FACE_DOWN_CAST_METHODS
                    else {}
                ),
            }
        ),
    )
    # Seal the same canonical proposal consumed by commit, including the
    # announced vector, modes, grouped targets, division and payment order.
    details = thaw_json(proposal.details)
    details["announcement_fingerprint"] = proposal.fingerprint
    return replace(proposal, details=freeze_json(details))


def build_cast_proposal(
    host: CastProposalHost,
    request: CastProposalRequest,
) -> CastProposal:
    """Build a complete immutable executable cast plan without mutation."""

    from ...object_query import ObjectQueryError, require_attempting_player

    try:
        require_attempting_player(request.actor, host.state)
    except ObjectQueryError as exc:
        raise CastProposalError("Invalid attempting player", reason="invalid_actor") from exc
    if not request.ignore_priority:
        host._check_priority(request.actor)
    response = request.response()
    _validate_spell_variables(response)
    submitted = _submitted_choices(response)
    binding = _CastXBinding.from_request(request) if _strict_cast_declaration(host.state) else None
    if response.get("semantic_key") is not None:
        raise CastProposalError(
            "Pilots cannot select semantic program identifiers",
            reason="pilot_semantic_key",
        )
    if "prepare_splice" in response and response["prepare_splice"] is not False:
        raise CastProposalError("Splice requires its offered announcement choice", reason="splice_announcement_required")
    card = _resolve_cast_source(host, request)
    identity = _cast_identity(card)
    caster = _cast_actor(card, request.actor)
    request, role = _bound_announcement(host, request, card, CastProposalError)
    _validate_spell_variables(request.response())
    if request.actor != caster:
        raise CastProposalError("Announcement changed player", reason="invalid_actor")
    response = request.response()
    record = host.card_record(card)
    if not record:
        raise CastProposalError("Cannot cast a custom token", reason="custom_token")
    card, record = characteristic_cast_view(host, card, record, request.cast_method)
    face = None if request.cast_method in FACE_DOWN_CAST_METHODS else _cast_face(host, request, record, card)
    _validate_offer_fingerprint(host, request, card)
    type_line, mana_cost, commander_tax, semantic_key, program, selected, needs_commander = (
        _cast_program_and_cost(host, request, card, record, face, binding)
    )
    enchant_spec = host._compiled_enchant_spec(card, face_name=(str(face.get("name") or "") if face else None))
    aura_target_schema = _aura_spell_target_schema(type_line=type_line, enchant_spec=enchant_spec)
    cast_view = prospective_cast_card(host, card, str(face.get("name")) if face else None)
    selected_dict, targets, target_groups, snapshots, tap_refs, target_schema, selected_modes = (
        _cast_targets_and_tap_costs(host, request, cast_view, program, selected, aura_target_schema)
    )
    from ...announced_damage import cast_allocation_details
    allocation = cast_allocation_details(
        target_schema if target_schema is not None else getattr(program, "target_schema", None), targets, response,
    )
    requirements = host._mana_vector(selected_dict["requirements"])
    if selected_dict.get("cast_type_line"):
        type_line = str(selected_dict["cast_type_line"])
    # CR 601.6 ends the legality window after division and before payment.
    # Reuse the selected face and X. Never reopen timing during payment.
    _recheck_final_cast_legality(
        host, request, caster=caster, identity=identity, card=card, cast_view=cast_view,
        face=face, type_line=type_line, selected=selected, selected_dict=selected_dict,
        aura_target_schema=aura_target_schema, targets=targets, needs_commander=needs_commander,
        role=role, response=response,
    )
    return _assemble_cast_proposal(
        host, request, caster=caster, identity=identity, card=card, cast_view=cast_view,
        face=face, type_line=type_line, semantic_key=semantic_key, selected=selected,
        selected_dict=selected_dict, requirements=requirements, targets=targets,
        target_groups=target_groups, snapshots=snapshots, tap_refs=tap_refs,
        target_schema=target_schema, selected_modes=selected_modes,
        aura_target_schema=aura_target_schema, enchant_spec=enchant_spec,
        commander_tax=commander_tax, mana_cost=mana_cost, allocation=allocation,
        binding=binding, submitted=submitted,
    )


def _cast_offer_payload(
    host: CastProposalHost,
    seat: str,
    card: Any,
    record: Any,
    face: Mapping[str, Any] | None,
    options: tuple[Any, ...],
    program: Any,
    aura_target_schema: Mapping[str, Any] | None,
) -> tuple[dict[str, Any], tuple[Any, ...]]:
    public_options = []
    legal_options = []
    all_raw_options = tuple(option.to_dict() for option in options)
    for option, raw in zip(options, all_raw_options, strict=True):
        target_spec = (
            dict(raw["target_schema"])
            if isinstance(raw.get("target_schema"), Mapping)
            else dict(aura_target_schema)
            if aura_target_schema is not None
            else program.target_schema if program is not None else None
        )
        mode_ids = frozenset(
            entry["id"]
            for entry in (target_spec.get("modes") or () if isinstance(target_spec, Mapping) else ())
            if isinstance(entry, Mapping) and type(entry.get("id")) is str
        )
        if not offer_choice_dependency_feasible(raw, all_raw_options, mode_ids):
            continue
        public_schema = None
        if target_spec is not None:
            from ...announced_damage import preview_cast_allocation_schema
            announcement_spec = _cast_mode_selection_schema(host, seat, card, target_spec)
            target_spec = preview_cast_allocation_schema(announcement_spec, raw)
            public_schema = host._public_target_schema(
                seat, target_spec, acting_source=spell_targeting_source(host, card, reserve_graveyard_departure=True), source_ref=card.ref,
                announcing_targets=True,
            )
            if public_schema is None:
                continue
        projected = {
            key: copy.deepcopy(value)
            for key, value in raw.items()
            if key in {"id", "kind", "requirements", "snow", "choice_schema", "label", "permission_source"}
        }
        from ..optional_life_cost_model import optional_life_cost_amount
        from ...printed_mana_cost_model import printed_phyrexian_life_payment
        from .optional_life_costs import alternate_cast_life_amount
        life_payment = optional_life_cost_amount(raw) + printed_phyrexian_life_payment(raw) + alternate_cast_life_amount(raw)
        if life_payment:
            projected['additional_life']=life_payment
        if public_schema is not None:
            from .targeted_costs import public_payable_target_schema
            public_schema=public_payable_target_schema(public_schema,raw)
            from .announced_mana_value_targets import with_announced_target_ranges
            from .target_cardinality import public_target_count_schema
            public_schema = public_target_count_schema(public_schema, raw)
            public_schema = with_announced_target_ranges(host, public_schema, raw)
            projected["target_schema"] = public_schema
            from .targeted_costs import public_target_costs
            prices=public_target_costs(host,seat,raw,card=card,spell_program=program)
            if prices is not None:projected['target_costs']=prices
        public_options.append(projected)
        legal_options.append(option)
    cast_name = str(face.get("name") or "") if face else record.name
    cast_cost = str(face.get("mana_cost") or "") if face else record.mana_cost
    payload: dict[str, Any] = {
        "kind": "cast",
        "card": card.ref,
        "from": card.zone,
        "cost": cast_cost,
        "auto_pay": True,
        "cost_options": public_options,
    }
    from ..classic_flash import classic_flash_offer_fields
    payload.update(classic_flash_offer_fields(host,seat,card,face,permission_query=_combined_cast_timing_permissions))
    if face is not None:
        payload["face"] = cast_name
    if len(public_options) == 1 and public_options[0].get("target_schema"):
        payload["target_schema"] = copy.deepcopy(
            public_options[0]["target_schema"]
        )
    return payload, tuple(legal_options)


def _cast_offer_costs(host, seat, card, program, *, cast_method, face_down, type_line, declaration,
                      resolving_payment, resolving_origin):
    if resolving_payment == "free" and not face_down and more_than_meets_the_eye_back_face(host, card) is not None:
        return ()
    alternative = _face_down_price(cast_method) if face_down else None
    authority = {"force_without_mana_cost": True} if resolving_payment == "free" else (
        {"resolving_paid_zone": resolving_origin} if resolving_payment == "paid" else {})
    if resolving_payment is not None:authority['ignore_timing']=True
    if resolving_payment=='free' and resolving_origin=='library':authority['resolving_library_authority']=True
    return tuple(
        CastCostOption.from_dict(value)
        for value in host._cast_cost_options(
            seat, card, program, response=declaration, hint=True, alternative_base=alternative,
            cast_type_line=type_line if face_down else None, suppress_source_costs=face_down, **authority,
        )
    )


def _cast_offer_window_rejection(host, seat, card, resolving_payment, resolving_origin) -> CastProposalResult | None:
    """Check the resolving window and outside-copy authority before catalog lookup."""
    if not current_exile_view_allowed(host, seat, card):
        return CastProposalResult("unavailable", "zone_permission")
    if resolving_payment is not None and (
        card.zone != resolving_origin
        or resolving_payment not in ("free", "paid")
        or resolving_origin not in {"exile", "graveyard", "hand", "library", "outside", "command"}
        or resolving_origin == "command" and (card.owner != seat or not card.is_commander)
        or resolving_payment == "paid" and resolving_origin not in {"exile", "graveyard", "outside"}
    ):
        return CastProposalResult("unavailable", "zone_permission")
    if card.zone == "outside":
        if resolving_payment != "paid":
            return CastProposalResult("unavailable", "zone_permission")
        from ..named_card_copy import require_outside_cast_copy

        try:
            require_outside_cast_copy(host, seat, card.ref)
        except GameRuleError:
            return CastProposalResult("unavailable", "zone_permission")
    return None


def _filter_commander_offer_options(
    options: tuple[Any, ...],
    aura_target_schema: Mapping[str, Any] | None,
) -> tuple[tuple[Any, ...], Mapping[str, Any] | None, CastProposalResult | None]:
    options = tuple(
        option for option in options
        if "bestow_fingerprint" in option.to_dict()
        or not isinstance(option.to_dict().get("target_schema"), Mapping)
    )
    if not options:
        return (), aura_target_schema, CastProposalResult("unavailable", "commander_target_timing")
    try:
        ordinary = next((option for option in options if "bestow_fingerprint" not in option.to_dict()), None)
        if ordinary is not None:
            aura_target_schema = _commander_flash_target_schema(aura_target_schema, ordinary)
    except CastProposalError as exc:
        options = tuple(option for option in options if "bestow_fingerprint" in option.to_dict())
        if not options:
            return (), aura_target_schema, CastProposalResult(exc.status, exc.reason)
    return options, aura_target_schema, None


def _finalize_cast_offer(
    host: CastProposalHost,
    seat: str,
    card: Any,
    record: Any,
    front: Mapping[str, Any] | None,
    options: tuple[Any, ...],
    program: Any,
    aura_target_schema: Mapping[str, Any] | None,
    *,
    type_line: str,
    method_spec: Any | None,
    cast_method: str | None,
    splice_declaration: Mapping[str, Any] | None,
) -> CastProposalResult:
    payload, legal = _cast_offer_payload(
        host,
        seat,
        card,
        record,
        None if method_spec is not None else front,
        options,
        program,
        aura_target_schema,
    )
    if not legal:
        return CastProposalResult("unavailable", "mandatory_target_unavailable")
    if method_spec is not None:
        payload["cost"] = "{3}"
        payload["cast_method"] = cast_method
    from .splice_costs import splice_offer_fields
    payload.update(splice_offer_fields(host, seat, card, program, type_line=type_line,
        enabled=splice_declaration is None and method_spec is None))
    payload.update(characteristic_offer_fields(record,cast_method))
    cast_name = str(front.get("name") or "") if front else record.name
    cast_cost = str(front.get("mana_cost") or "") if front else record.mana_cost
    offer = ActionOffer(
        action_id=cast_offer_id(card,record,front,cast_method),
        action="cast",
        seat=seat,
        label=(
            f"Cast {cast_name} face down — {{3}}"
            if method_spec is not None
            else f"Cast {cast_name} — {cast_cost}"
            if cast_cost
            else f"Cast {cast_name}"
        ),
        expiry_revision=host.state.revision,
        payload=freeze_json(payload),
    )
    return CastProposalResult(
        status="payable",
        reason="payable",
        offer=offer,
        cost_options=legal,
    )


def build_cast_offer(
    host: CastProposalHost,
    seat: str,
    card: Any,
    *,
    cast_method: str | None = None,
    face_name: str | None = None,
    splice_declaration: Mapping[str, Any] | None = None,
    resolving_payment: Literal["free", "paid"] | None = None,
    resolving_origin: Literal["exile", "graveyard", "hand", "library", "outside"] = "exile",
) -> CastProposalResult:
    """Use the casting proposal queries to advertise one executable action."""

    from ...object_query import ObjectQueryError, require_attempting_player

    try:
        require_attempting_player(seat, host.state)
    except ObjectQueryError:
        return CastProposalResult("unavailable", "invalid_actor")
    try:
        seat = _cast_actor(card, seat)
    except CastProposalError as exc:
        return CastProposalResult(exc.status, exc.reason)
    rejection = _cast_offer_window_rejection(host, seat, card, resolving_payment, resolving_origin)
    if rejection is not None:
        return rejection
    record = host.card_record(card)
    if not record:
        return CastProposalResult("unavailable", "custom_token")
    try:card,record=characteristic_cast_view(host,card,record,cast_method)
    except CastProposalError as exc:return CastProposalResult(exc.status,exc.reason)
    method_spec, method_error = _offered_face_down_method_spec(host, card, cast_method)
    if method_error is not None:
        return CastProposalResult("unavailable", method_error)
    from ...preparation import preparation_cast_face
    try:face_name=preparation_cast_face(card,record,face_name)
    except (ValueError,GameRuleError) as exc:return CastProposalResult('unavailable',str(exc))
    if cast_method=='fuse' and face_name is not None:return CastProposalResult('unavailable','fuse_single_face')
    front = host._select_cast_face(record,face_name) if record.faces and cast_method!='fuse' else None
    card=prospective_cast_card(host,card,face_name)
    from ..cross_zone_characteristics import prospective_cross_zone_spell_type_line

    if (resolving_payment is None and card.zone not in {'hand', 'command'}
            and not face_down_library_top_cast_permission(host, seat, card, cast_method)
            and not cast_view_zone_permission(host, seat, card)):
        return CastProposalResult('unavailable','zone_permission')
    type_line = "Creature" if method_spec is not None else str(front.get("type_line") or "") if front else record.type_line
    type_line = prospective_cross_zone_spell_type_line(
        host, card, seat, type_line, include_self_characteristics=method_spec is None,
    ) or type_line
    if type_line_has_card_type(type_line, "land"):
        return CastProposalResult("unavailable", "land_not_spell")
    if resolving_payment is None and not _zone_lifecycle_cast_timing_is_legal(host, seat, card):
        return CastProposalResult("unavailable", "zone_lifecycle_timing")
    face_name = str(front.get("name") or "") if front else None
    static_prohibition, timing_permissions = _static_cast_rule_state(
        host, seat, card, face=front, face_name=face_name, face_down=method_spec is not None,
        face_down_method=cast_method if method_spec is not None else None, x_unannounced=True,
    )
    if not legendary_spell_cast_is_legal(host, seat, type_line):
        return CastProposalResult("unavailable", "legendary_spell_cast_restriction")
    needs_commander = commander_target_cast_requirement(
        host.state, seat, type_line, timing_permissions, ignore_timing=resolving_payment is not None,
    )
    needs_commander, alternative = _ordinary_branch(record, method_spec, static_prohibition, needs_commander)
    if needs_commander is None and not alternative:
        return CastProposalResult("unavailable", static_prohibition or "timing")
    semantic_key = f"builtin:{cast_method}-face-down" if method_spec is not None else _spell_semantic_key(record, front)
    semantic_key=characteristic_program_key(record,card,cast_method,semantic_key)
    program = None if method_spec is not None else host.semantics.get(semantic_key)
    if not fuse_source_cast_is_complete(host,card,program):return CastProposalResult('unresolved','fuse_source_incomplete')
    enchant_spec = host._compiled_enchant_spec(
        card, face_name=(None if method_spec is not None else str(front.get("name") or "") if front else None),
    )
    try:
        aura_target_schema = _aura_spell_target_schema(type_line=type_line, enchant_spec=enchant_spec)
    except CastProposalError as exc:
        return CastProposalResult(exc.status, exc.reason)
    if method_spec is None and host.state.config.semantic_policy == "trusted_only" and not cast_resolution_is_trusted(host,record,front,program):
        return CastProposalResult("unresolved", "semantic_policy_requires_trusted")
    options = _cast_offer_costs(host, seat, card, program, cast_method=cast_method, face_down=method_spec is not None,
        type_line=type_line, declaration=splice_declaration, resolving_payment=resolving_payment,resolving_origin=resolving_origin)
    options = _eligible_prices(host, seat, card, front, type_line, options, needs_commander,
        masked=method_spec is not None, ignore=resolving_payment is not None, hint=True)
    if not options and needs_commander is None:
        return CastProposalResult("unavailable", static_prohibition or "timing")
    if not options:
        return CastProposalResult("unpayable", "mandatory_cost_unpayable")
    if needs_commander:
        options, aura_target_schema, rejection = _filter_commander_offer_options(options, aura_target_schema)
        if rejection is not None:
            return rejection
    return _finalize_cast_offer(
        host, seat, card, record, front, options, program, aura_target_schema,
        type_line=type_line, method_spec=method_spec, cast_method=cast_method,
        splice_declaration=splice_declaration,
    )



# Top-level assignments preserve static AST exports for capability resolution.
from .cost_selection import _legacy_commander_free_option as _cap_export_legacy_commander_free_option
from .proposal_targets import (
    _aura_spell_target_schema as _cap_export_aura_spell_target_schema,
    _cast_mode_selection_schema as _cap_export_cast_mode_selection_schema,
    _commander_flash_target_schema as _cap_export_commander_flash_target_schema,
    _verify_commander_flash_target as _cap_export_verify_commander_flash_target,
)
_aura_spell_target_schema = _cap_export_aura_spell_target_schema
_cast_mode_selection_schema = _cap_export_cast_mode_selection_schema
_commander_flash_target_schema = _cap_export_commander_flash_target_schema
_legacy_commander_free_option = _cap_export_legacy_commander_free_option
_verify_commander_flash_target = _cap_export_verify_commander_flash_target

__all__ = [
    "CastProposalHost",
    "build_cast_offer",
    "build_cast_proposal",
]
