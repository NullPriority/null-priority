from __future__ import annotations

from ...target_source import spell_targeting_source

import copy
from collections.abc import Mapping
from dataclasses import replace
from .face_queries import (
    prospective_cast_card, cast_resolution_is_trusted, cast_offer_id, selected_cast_program,
    selected_cast_card_view, face_down_library_top_cast_permission,
)
from .aftermath import aftermath_cast_prohibition_reason
from .public_conditions import legendary_spell_cast_is_legal
from .disturb_costs import (
    cast_view_zone_permission, disturb_back_cast_permission, more_than_meets_the_eye_back_face,
)
from ..prototype import compiled_prototype_spec
from .characteristic_methods import characteristic_cast_view,characteristic_program_key,characteristic_offer_fields
from ..fuse import fuse_source_cast_is_complete
from ..temporary_cast_timing import temporary_cast_timing_permissions
from typing import Any, Literal, Protocol

from ...aura import EnchantSpec, enchant_spec_to_dict, is_aura_type_line
from ...cast_lifecycles import (
    fixed_zone_cast_designation,
    fixed_zone_cast_timing_is_legal,
)
from ...cast_timing import commander_target_cast_requirement, type_line_has_card_type
from ...compiled_cast_timing import compiled_cast_timing_permissions, compiled_self_cast_restriction_reason
from ...compiled_cast_lifecycles import compiled_sneak_timing_permissions
from ...compiled_morph import compiled_fixed_mana_face_down_method_spec
from ...convoke import ConvokeError
from ...errors import GameRuleError
from ...morph import FACE_DOWN_CAST_METHODS, MORPH_CAST_METHOD
from ...printed_mana_cost_model import (
    PHYREXIAN_MANA_COST_VERSION, PRINTED_MANA_COST_VERSION_FIELD, STRICT_ANNOUNCED_CAST_X_VERSION, cast_snow_mana_required,
)
from ...semantic_runtime.static_cast_rules import (
    static_cast_prohibition_reason,
    static_cast_timing_permissions,
)
from ...targets import available_modes
from ..action_proposals import (
    ActionOffer,
    CastCostOption,
    CastProposal,
    freeze_json,
    thaw_json,
)
from ..casting_additional_costs import AdditionalCostError, announced_cost_x
from ..modal_selection import (
    COMMANDER_CAST_MODE_LIMIT_FIELD, canonical_modes, commander_cast_mode_limit_matches,
    controls_wizard, wizard_cast_mode_limit_matches,
)
from .costs import CastCostHost, revalidate_convoke_payment
from .model import CastProposalError, CastProposalRequest, CastProposalResult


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


def _validate_declared_cost(
    host: CastProposalHost,
    request: CastProposalRequest,
    card: Any,
    commander_tax: int,
    *,
    selected: Mapping[str, Any] | None = None,
) -> None:
    response = request.response()
    declared = response.get("declared_cost")
    if not declared or not host.state.config.strict_mana:
        return
    if selected is None:
        options, _ = host._compiled_printed_cost_options(
            request.actor, card, x_value=request.x_value, hint=False,
        )
    else:
        if cast_snow_mana_required(selected):
            raise CastProposalError("Snow costs require a server-offered cost option.", reason="declared_cost_mismatch")
        options = [selected]
    supplied = {
        "GENERIC": int(declared.get("GENERIC", 0)) + commander_tax,
        **{color: int(declared.get(color, 0)) for color in "WUBRGC"},
    }
    authoritative = [
        host._mana_vector(option["requirements"]) for option in options
    ]
    if supplied not in authoritative:
        expected = authoritative if selected is None else authoritative[0]
        raise CastProposalError(
            f"Pilot-declared casting cost {supplied} does not match authoritative cost {expected}.",
            reason="declared_cost_mismatch",
        )


def _legacy_commander_free_option(options):
    """Resolve the previous option ID through an exact currently payable typed price."""
    from ...public_alternative_costs import FixedPublicAlternativeCostSpec

    matches = []
    for option in options:
        value = option.to_dict().get("fixed_public_alternative_cost")
        if option.kind != "alternate" or not isinstance(value, Mapping):
            continue
        spec = FixedPublicAlternativeCostSpec.from_dict(value)
        if spec.condition.kind.value == "controlled_commander" and spec.cost_text == "{0}":
            matches.append(option)
    return matches[0] if len(matches) == 1 else None


def _selected_cost_option(
    request: CastProposalRequest,
    options: tuple[Any, ...],
    *,
    card_name: str,
    mana_cost: str,
    strict_mana: bool,
) -> Any:
    if not options:
        if strict_mana:
            raise CastProposalError(
                f"{card_name} has no currently payable compiled casting cost ({mana_cost}).",
                status="unpayable",
                reason="mandatory_cost_unpayable",
            )
        raise CastProposalError(
            f"Supply declared_cost for {card_name} in non-strict mode.",
            status="unresolved",
            reason="unresolved_cost_semantics",
        )
    from .spree_costs import default_cast_cost_option_id
    option_id = request.cost_option_id or default_cast_cost_option_id(options)
    selected = next(
        (option for option in options if option.option_id == option_id), None
    )
    if selected is None and option_id == "commander_free":
        selected = _legacy_commander_free_option(options)
    if selected is None:
        raise CastProposalError(
            "The selected casting-cost option is not currently legal and payable",
            status="unpayable",
            reason="cost_option_unpayable",
        )
    return selected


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


def _rules_authorized_cost_base(
    request: CastProposalRequest,
    method_spec: Any | None,
) -> tuple[dict[str, Any] | None, bool]:
    if method_spec is not None and request.authorized_cost_option is not None:
        raise CastProposalError(
            "A scoped cast cannot combine face-down and rules-authored costs",
            reason="conflicting_authorized_cost",
        )
    if request.authorized_cost_option is not None:
        # A resolving alternative replaces the mana base, while the spell's
        # additional costs and payment abilities remain applicable.
        return dict(thaw_json(request.authorized_cost_option)), False
    if method_spec is None:
        return None, False
    return (
        {
            "id": str(request.cast_method),
            "kind": "alternate",
            "label": f"Cast face down using {str(request.cast_method).title()}",
            "requirements": {
                "GENERIC": 3,
                **{color: 0 for color in "WUBRGC"},
            },
        },
        True,
    )


def _static_rule_face(
    face: Mapping[str, Any] | None,
    *,
    face_down: bool,
) -> Mapping[str, Any] | None:
    if not face_down:
        return face
    return {
        "name": "",
        "type_line": "Creature",
        "colors": (),
        "keywords": (),
        "mana_value": 0,
    }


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
) -> tuple[Any, ...]:
    from ...cast_timing import CLASSIC_FLASH_HANDLER,SURCHARGE_FLASH_HANDLER
    from ...compiled_cast_timing import owned_off_battlefield_flash_permissions
    from .offering_costs import offering_timing_permissions
    printed = (
        ()
        if face_down
        else compiled_cast_timing_permissions(
            host,
            card,
            face_name=face_name,
            actor=actor,
            exclude_handler_ids=(() if include_classic else (CLASSIC_FLASH_HANDLER,))
                +(() if include_surcharge else (SURCHARGE_FLASH_HANDLER,)),
        )
    )
    return (
        *printed,
        *owned_off_battlefield_flash_permissions(host, card, actor, face_down_method=face_down_method),
        *(
            ()
            if face_down
            else compiled_sneak_timing_permissions(host, card)
        ),
        *(() if face_down or not include_offering else offering_timing_permissions(host, actor, card)),
        *static_cast_timing_permissions(host, actor, card, face=face),
        *temporary_cast_timing_permissions(host, actor, card, face=face),
    )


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
) -> tuple[str | None, tuple[Any, ...]]:
    rule_face = _static_rule_face(face, face_down=face_down)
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


def _cast_program_and_cost(
    host: CastProposalHost,
    request: CastProposalRequest,
    card: Any,
    record: Any,
    face: Mapping[str, Any] | None,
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
    mana_cost = (
        "{3}"
        if method_spec is not None
        else str(face.get("mana_cost") or "") if face else record.mana_cost
    )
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
    if not legendary_spell_cast_is_legal(host, request.actor, type_line):
        raise CastProposalError(
            "Casting a legendary instant or sorcery requires a legendary creature or planeswalker you control",
            reason="legendary_spell_cast_restriction",
        )
    if static_prohibition is not None:
        raise CastProposalError(
            "A current static rule prohibits casting this spell",
            reason=static_prohibition,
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
    needs_commander = commander_target_cast_requirement(
        host.state, request.actor, type_line, timing_permissions, ignore_timing=request.ignore_timing,
    )
    if needs_commander is None:
        host._sorcery_timing(request.actor)
        raise CastProposalError("Illegal cast timing", reason="timing")
    commander_tax = (
        2
        * host.state.players[request.actor].commander_casts.get(card.oracle_id, 0)
        if card.zone == "command" and card.is_commander
        else 0
    )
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
    selected = _selected_cost_option(
        request,
        options,
        card_name=card.printed_name,
        mana_cost=mana_cost,
        strict_mana=host.state.config.strict_mana,
    )
    selected_cost = selected.to_dict()
    _validate_declared_cost(host, request, card, commander_tax, selected=selected_cost)
    from .fixed_text_variant_costs import select_text_variant_proposal_program
    program = select_text_variant_proposal_program(host, card, program, selected_cost)
    semantic_key = program.key if program is not None else semantic_key
    return type_line, mana_cost, commander_tax, semantic_key, program, selected, needs_commander


def _cast_mode_selection_schema(host, seat, card, schema):
    """Use the same live 601.2b bounds for offers and accepted commands."""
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
    targets, target_groups = host._validate_semantic_targets(
        request.actor,
        program,
        host._normalize_target_submission(request.response().get("targets")),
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
    snapshots = {ref: host._target_snapshot(ref) for ref in targets}
    from .additional_tap_costs import validate_fixed_tap_payment
    try:validate_fixed_tap_payment(host,request.actor,card,selected_dict)
    except ValueError as exc:raise CastProposalError(str(exc),status='unpayable',reason='stale_fixed_tap_cost') from exc
    tap_refs: list[str] = []
    for tap_ref in selected_dict.get("selected_tap_cost_cards", []):
        tap_card = host._resolve_object(
            request.actor,
            str(tap_ref),
            zones={"battlefield"},
            owned_only=False,
        )
        if tap_card.controller != request.actor or tap_card.tapped:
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


def build_cast_proposal(
    host: CastProposalHost,
    request: CastProposalRequest,
) -> CastProposal:
    """Build a complete immutable executable cast plan without mutation."""

    if not request.ignore_priority:
        host._check_priority(request.actor)
    response = request.response()
    if getattr(host.state, PRINTED_MANA_COST_VERSION_FIELD, None) in (
        STRICT_ANNOUNCED_CAST_X_VERSION, PHYREXIAN_MANA_COST_VERSION,
    ):
        try:
            announced_cost_x(response.get("x"))
        except AdditionalCostError as exc:
            raise CastProposalError("Cast X must be a nonnegative integer", reason="invalid_cast_x") from exc
    if response.get("semantic_key") is not None:
        raise CastProposalError(
            "Pilots cannot select semantic program identifiers",
            reason="pilot_semantic_key",
        )
    if "prepare_splice" in response and response["prepare_splice"] is not False:
        raise CastProposalError("Splice requires its offered announcement choice", reason="splice_announcement_required")
    card = _resolve_cast_source(host, request)
    record = host.card_record(card)
    if not record:
        raise CastProposalError("Cannot cast a custom token", reason="custom_token")
    card,record=characteristic_cast_view(host,card,record,request.cast_method)
    face = (
        None
        if request.cast_method in FACE_DOWN_CAST_METHODS
        else _cast_face(host, request, record, card)
    )
    _validate_offer_fingerprint(host, request, card)
    (
        type_line,
        mana_cost,
        commander_tax,
        semantic_key,
        program,
        selected,
        needs_commander,
    ) = _cast_program_and_cost(host, request, card, record, face)
    enchant_spec = host._compiled_enchant_spec(
        card,
        face_name=(str(face.get("name") or "") if face else None),
    )
    aura_target_schema = _aura_spell_target_schema(type_line=type_line, enchant_spec=enchant_spec)
    cast_view = prospective_cast_card(host, card, str(face.get("name")) if face else None)
    (
        selected_dict,
        targets,
        target_groups,
        snapshots,
        tap_refs,
        target_schema,
        selected_modes,
    ) = _cast_targets_and_tap_costs(
        host,
        request,
        cast_view,
        program,
        selected,
        aura_target_schema,
    )
    if needs_commander:
        _verify_commander_flash_target(host, request.actor, cast_view, selected, aura_target_schema, targets)
    from ...announced_damage import cast_allocation_details
    from .face_queries import typed_mana_spend_details
    allocation = cast_allocation_details(
        target_schema if target_schema is not None else getattr(program, "target_schema", None), targets, response,
    )
    requirements = host._mana_vector(selected_dict["requirements"])
    if selected_dict.get("cast_type_line"):
        type_line = str(selected_dict["cast_type_line"])
    proposal = CastProposal(
        seat=request.actor,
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
                **_classic_flash_proposal_details(host,request,card,face),
                **typed_mana_spend_details(host, cast_view, type_line, actor=request.actor,
                    use_selected_type=bool(selected_dict.get("cast_type_line")) or request.cast_method in FACE_DOWN_CAST_METHODS),
                **allocation,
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
    return proposal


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
    for option in options:
        raw = option.to_dict()
        target_spec = (
            dict(raw["target_schema"])
            if isinstance(raw.get("target_schema"), Mapping)
            else dict(aura_target_schema)
            if aura_target_schema is not None
            else program.target_schema if program is not None else None
        )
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
    alternative = None
    if face_down:
        alternative = {
            "id": str(cast_method),
            "kind": "alternate",
            "label": f"Cast face down using {str(cast_method).title()}",
            "requirements": {"GENERIC": 3, **{color: 0 for color in "WUBRGC"}},
        }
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

    rejection = _cast_offer_window_rejection(host, seat, card, resolving_payment, resolving_origin)
    if rejection is not None:
        return rejection
    record = host.card_record(card)
    if not record:
        return CastProposalResult("unavailable", "custom_token")
    try:card,record=characteristic_cast_view(host,card,record,cast_method)
    except CastProposalError as exc:return CastProposalResult(exc.status,exc.reason)
    method_spec, method_error = _offered_face_down_method_spec(
        host,
        card,
        cast_method,
    )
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
    type_line = (
        "Creature"
        if method_spec is not None
        else str(front.get("type_line") or "") if front else record.type_line
    )
    type_line = prospective_cross_zone_spell_type_line(
        host, card, seat, type_line, include_self_characteristics=method_spec is None,
    ) or type_line
    if type_line_has_card_type(type_line, "land"):
        return CastProposalResult("unavailable", "land_not_spell")
    if resolving_payment is None and not _zone_lifecycle_cast_timing_is_legal(host, seat, card):
        return CastProposalResult("unavailable", "zone_lifecycle_timing")
    face_name = str(front.get("name") or "") if front else None
    static_prohibition, timing_permissions = _static_cast_rule_state(
        host,
        seat,
        card,
        face=front,
        face_name=face_name,
        face_down=method_spec is not None,
        face_down_method=cast_method if method_spec is not None else None,
        x_unannounced=True,
    )
    if not legendary_spell_cast_is_legal(host, seat, type_line):
        return CastProposalResult("unavailable", "legendary_spell_cast_restriction")
    if static_prohibition is not None:
        return CastProposalResult("unavailable", static_prohibition)
    needs_commander = commander_target_cast_requirement(
        host.state, seat, type_line, timing_permissions, ignore_timing=resolving_payment is not None,
    )
    if needs_commander is None:
        return CastProposalResult("unavailable", "timing")
    semantic_key = (
        f"builtin:{cast_method}-face-down"
        if method_spec is not None
        else _spell_semantic_key(record, front)
    )
    semantic_key=characteristic_program_key(record,card,cast_method,semantic_key)
    program = None if method_spec is not None else host.semantics.get(semantic_key)
    if not fuse_source_cast_is_complete(host,card,program):return CastProposalResult('unresolved','fuse_source_incomplete')
    enchant_spec = host._compiled_enchant_spec(
        card,
        face_name=(
            None
            if method_spec is not None
            else str(front.get("name") or "") if front else None
        ),
    )
    try:
        aura_target_schema = _aura_spell_target_schema(type_line=type_line, enchant_spec=enchant_spec)
    except CastProposalError as exc:
        return CastProposalResult(exc.status, exc.reason)
    if method_spec is None and host.state.config.semantic_policy == "trusted_only" and not cast_resolution_is_trusted(host,record,front,program):
        return CastProposalResult("unresolved", "semantic_policy_requires_trusted")
    options = _cast_offer_costs(host, seat, card, program, cast_method=cast_method, face_down=method_spec is not None,
        type_line=type_line, declaration=splice_declaration, resolving_payment=resolving_payment,resolving_origin=resolving_origin)
    if not options:
        return CastProposalResult("unpayable", "mandatory_cost_unpayable")
    if needs_commander:
        options = tuple(option for option in options if not isinstance(option.to_dict().get("target_schema"), Mapping))
        if not options:
            return CastProposalResult("unavailable", "commander_target_timing")
        try:
            aura_target_schema = _commander_flash_target_schema(aura_target_schema, options[0])
        except CastProposalError as exc:
            return CastProposalResult(exc.status, exc.reason)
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


__all__ = [
    "CastProposalHost",
    "build_cast_offer",
    "build_cast_proposal",
]
