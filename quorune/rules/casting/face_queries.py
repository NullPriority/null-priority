from __future__ import annotations
from ...characteristic_read_frames import memoized_characteristic_read, read_characteristic_field

"""Read-only prospective face views shared by cast offers and cost legality."""

from dataclasses import replace
from functools import partial
from typing import Any, Mapping, TYPE_CHECKING

from ..action_proposals import CastCostOption
from ...card_program_faces import active_printed_face

if TYPE_CHECKING:
    from .costs import CastCostHost


def _require_cast_face(selected: str | None, *choices: str | None) -> None:
    from .model import CastProposalError

    if type(selected) is not str or not selected or any(
        choice is not None and (type(choice) is not str or choice.casefold() != selected.casefold())
        for choice in choices
    ):
        raise CastProposalError(
            "The selected cast face changed during announcement", reason="stale_face_permission",
        )


_CHOICE_LAYOUTS = {"transform", "modal_dfc", "split", "adventure"}
_BOUND_FACE = "prospective_dfc_name"


def _bound_face(card, record) -> str | None:
    """A transient query view binds a choice, never a permission to cast."""
    if record.layout not in _CHOICE_LAYOUTS or card.annotations.get("prospective_cast_face") is not True:
        return None
    if card.annotations.get("prospective_cast_fuse") is True:
        return None
    name = card.annotations.get(_BOUND_FACE)
    _require_cast_face(card.active_face, name)
    _require_cast_face(name, card.active_face)
    return name



def selected_copy_annotations(card, record, face):
    """A split card copy leaves its combined view only for the chosen spell."""
    annotations = card.annotations
    if not (getattr(card, "is_card_copy", False) and record.layout == "split" and face):
        return annotations
    from ...entry_copy import COPIABLE_FACE_FIELD
    values = annotations.get("copy_overrides")
    if not values or values.get("name") != record.name:
        return annotations
    from ...carddb_characteristics import base_card_characteristics
    view = replace(card, active_face=face, annotations={"prospective_cast_face": True})
    selected = base_card_characteristics(view, record)
    if selected["name"] != face:
        from .model import CastProposalError
        raise CastProposalError("Changed split copy selection", reason="stale_face_permission")
    fields = {**values, **selected, COPIABLE_FACE_FIELD: face}
    return {**annotations, "copy_overrides": fields}


def prospective_cast_card(host, card, face_name=None):
    if card.annotations.get("prospective_cast_fuse") is True:
        return card
    record = host.card_record(card)
    if record is not None and record.layout == "split":
        from ..fuse import split_face_names
        if split_face_names(record) is None:
            from .model import CastProposalError
            raise CastProposalError("Invalid split printing", reason="stale_face_permission")
    if record is None or not record.faces:
        return card
    # The physical card can generate independent offers. Once a selected view
    # exists, nested queries must preserve its choice (CR 712.8b-c).
    bound = _bound_face(card, record)
    if bound is not None:
        _require_cast_face(bound, face_name)
        host._select_cast_face(record, bound)
        return card
    from ...preparation import preparation_cast_face

    face_name = preparation_cast_face(card, record, face_name)
    face = host._select_cast_face(record, face_name)
    return replace(
        card, active_face=str(face["name"]),
        annotations={
            **selected_copy_annotations(card, record, str(face["name"])), "prospective_cast_face": True,
            **({_BOUND_FACE: str(face["name"])} if record.layout in _CHOICE_LAYOUTS else {}),
        },
    )


TYPED_MANA_SPEND_TYPE_LINE_FIELD = "typed_mana_spend_type_line"


def typed_mana_spend_details(host, cast_view, type_line, *, actor, use_selected_type):
    """Carry the funding query's effective spell type to typed payment commit."""
    if use_selected_type:
        return {}
    from ..cross_zone_characteristics import prospective_cross_zone_spell_type_line

    if prospective_cross_zone_spell_type_line(host, cast_view, actor, type_line) is not None:
        return {}
    effective = str(host._effective_card_data(cast_view).get("type_line") or "")
    if not effective or effective == type_line:
        return {}
    from ...mana_spend_rules import MANA_SPEND_RULE_CAPABILITY

    if any(MANA_SPEND_RULE_CAPABILITY in program.capability_dependencies
           for program in host.semantics.programs_for_event("activate")):
        return {TYPED_MANA_SPEND_TYPE_LINE_FIELD: effective}
    return {}


def prospective_cast_record(record,face):
    return replace(record,type_line=str(face.get('type_line') or ''),mana_cost=str(face.get('mana_cost') or '')) if face else record


def current_printed_cast_mana_cost(host,card,record):
    from ..fuse import fuse_characteristic_values
    fused=fuse_characteristic_values(card)
    if fused:return fused['mana_cost']
    from ..prototype import prototype_characteristic_values
    values=prototype_characteristic_values(card)
    if values:return values['mana_cost']
    face = host._select_cast_face(record, _bound_face(card, record) or active_printed_face(record, card))
    return str(face.get('mana_cost') or '') if face is not None else record.mana_cost


def graveyard_printed_cast_price(host, seat, card):
    physical = host.state.cards.get(card.object_id)
    if (physical is None or physical.zone != "graveyard" or card.zone != "graveyard"
            or physical.owner != seat or physical.object_kind != "card"
            or physical.logical_object_id != card.logical_object_id):
        return None
    if card.face_down or card.annotations.get("prospective_cast_prototype") or card.annotations.get("prospective_cast_fuse"):
        return None
    record = host.card_record(physical)
    if record is None:
        return None
    face = active_printed_face(record, card)
    if record.faces:
        front = str(record.faces[0]["name"])
        face = face or front
        if face != front and record.layout not in {"split", "adventure", "modal_dfc"}:
            return None
    for view in (physical, card):
        types, _, _ = host._type_parts(str(read_characteristic_field(host, view, "type_line") or ""))
        if "land" in types:
            return None
    mana_cost = current_printed_cast_mana_cost(host, card, record).strip()
    return (face, mana_cost) if mana_cost else None


def printed_phyrexian_cast_options(mana_cost: str, *, x_value: int, commander_tax: int) -> list[dict[str, Any]]:
    """Price printed symbols while retaining the chosen mana and life components."""
    from ...activation_mana_cost import fixed_complex_activation_mana_options
    from ...printed_mana_cost_model import PRINTED_PHYREXIAN_LIFE_FIELD, PrintedSymbol
    from ...util import mana_cost_to_vector

    if type(x_value) is not int or x_value < 0 or type(commander_tax) is not int or commander_tax < 0:
        raise ValueError("Printed Phyrexian cast price requires nonnegative integer X and tax")
    PrintedSymbol.parse_cost(mana_cost)
    base, symbols = mana_cost_to_vector(mana_cost)
    if not any(symbol.endswith("/P") for symbol in symbols):
        return []
    base["GENERIC"] += x_value * symbols.count("X") + commander_tax
    variants = fixed_complex_activation_mana_options(base, tuple(symbol for symbol in symbols if symbol != "X"))
    return [
        {"id": f"printed-phyrexian-{index}", "kind": "hybrid", "requirements": dict(variant.requirements),
         **({"snow": variant.snow_payment} if variant.snow_payment else {}),
         **({PRINTED_PHYREXIAN_LIFE_FIELD: variant.life_payment} if variant.life_payment else {})}
        for index, variant in enumerate(variants, start=1)
    ]


def cast_resolution_is_trusted(host,record,face,program):
    return host.semantic_program_is_current_trusted(program) if program is not None else host._trusted_generic_spell(prospective_cast_record(record,face))


def selected_cast_program(host,request,record,face,method_spec,card):
    from .proposal import _spell_semantic_key
    from .model import CastProposalError
    if record.layout in _CHOICE_LAYOUTS and face is not None:
        # Check the frozen submission as well as its typed projection before pricing.
        _require_cast_face(
            str(face["name"]), request.required_face, request.face, card.active_face,
            _bound_face(card, record), request.response().get("face"),
        )
    key=f'builtin:{request.cast_method}-face-down' if method_spec is not None else _spell_semantic_key(record,face)
    from .characteristic_methods import characteristic_program_key
    key=characteristic_program_key(record,card,request.cast_method,key)
    program=None if method_spec is not None else host.semantics.get(key)
    from ..fuse import fuse_source_cast_is_complete
    if not fuse_source_cast_is_complete(host,card,program):
        raise CastProposalError('This Fuse source has incomplete executable composition',status='unresolved',reason='fuse_source_incomplete')
    if method_spec is None and host.state.config.semantic_policy=='trusted_only' and not cast_resolution_is_trusted(host,record,face,program):
        raise CastProposalError('This selected face lacks a trusted resolution contract',status='unresolved',reason='semantic_policy_requires_trusted')
    return key,program


def offered_cast_methods(host, card):
    from ...engine import _STOCK_CARD_RECORD, _uses_stock_live_observer_host
    from ...model import CardInstance

    # Plain physical copies use the same printed methods. Permission and price
    # are still evaluated per object and for the actual player.
    if (type(card) is CardInstance and card.object_kind == "card" and not card.annotations
            and _uses_stock_live_observer_host(host)
            and getattr(host.card_record, "__func__", None) is _STOCK_CARD_RECORD):
        key = ("printed-cast-methods", card.oracle_id, card.printing, card.active_face, card.zone)
        return memoized_characteristic_read(
            host, key, lambda: _discover_cast_methods(host, card), immutable=True,
        )
    return memoized_characteristic_read(
        host, ("cast-methods", id(card)), lambda: _discover_cast_methods(host, card),
        identity=card, immutable=True,
    )


def _discover_cast_methods(host, card):
    from ...compiled_morph import printed_face_down_cast_methods
    record=host.card_record(card)
    from ..fuse import split_face_names
    split = split_face_names(record)
    if record is not None and record.layout == "split" and split is None:
        return ()
    from ...preparation_model import PREPARE_COPY_FIELD
    if PREPARE_COPY_FIELD in card.annotations:
        from ...preparation import preparation_cast_face
        return ((None,preparation_cast_face(card,record)),)
    if record is None:
        return ((None, None),)
    from ...cast_face_offers import complete_cast_face_offers
    bound = _bound_face(card, record)
    if bound is not None and record.layout in {"modal_dfc", "split", "adventure"}:
        # A nested permission lookup cannot reopen the other face. The
        # proposal owner still checks intrinsic or effect-granted authority.
        host._select_cast_face(record, bound)
        return ((None, bound),)
    face_layouts={'modal_dfc'}|({'adventure'} if complete_cast_face_offers(host.state) else set())
    faces = split or (tuple(str(f["name"]) for f in record.faces)
                      if record.layout in face_layouts else (None,))
    from .disturb_costs import compiled_disturb_spec, compiled_more_than_meets_the_eye_spec
    back_face_cast = compiled_more_than_meets_the_eye_spec(host, card, record=record)
    if back_face_cast is None and card.zone == 'graveyard':
        back_face_cast = compiled_disturb_spec(host, card, record=record)
    if back_face_cast is not None:
        faces = (*faces, back_face_cast.back_face)
    from ..prototype import compiled_prototype_spec
    prototype=(('prototype',None),) if compiled_prototype_spec(host, card, record=record) is not None else ()
    from ..fuse import compiled_fuse_spec
    fuse=(('fuse',None),) if card.zone=='hand' and compiled_fuse_spec(host, card, record=record) is not None else ()
    face_down = tuple(
        (method, None) for method in printed_face_down_cast_methods(record)
    ) if card.annotations.get("copy_overrides") is None else ()
    return tuple((None, name) for name in faces) + prototype + fuse + face_down


def face_down_library_top_cast_permission(host, seat, card, method):
    from ...compiled_morph import compiled_fixed_mana_face_down_method_spec
    from ...morph import FACE_DOWN_CAST_METHODS
    from ...semantic_runtime.action_permissions import controller_has_face_down_library_top_spell_permission

    return (
        card.zone == 'library' and method in FACE_DOWN_CAST_METHODS
        and compiled_fixed_mana_face_down_method_spec(host, card, method=method) is not None
        and controller_has_face_down_library_top_spell_permission(host, seat, card)
    )


def candidate_zone_cast_permission(host, seat, card):
    from .disturb_costs import cast_view_zone_permission, current_exile_view_allowed

    if not current_exile_view_allowed(host, seat, card):
        return False

    if cast_view_zone_permission(host, seat, card):
        return True
    return any(
        cast_view_zone_permission(host, seat, selected_cast_card_view(host, card, name, method))
        if method == 'prototype' or method is None and name is not None
        else face_down_library_top_cast_permission(host, seat, card, method)
        for method, name in offered_cast_methods(host, card)
    )


def selected_cast_card_view(host,card,face_name=None,cast_method=None):
    from .characteristic_methods import characteristic_cast_view
    view=prospective_cast_card(host,card,face_name)
    return characteristic_cast_view(host,view,host.card_record(view),cast_method)[0]


def _static_library_top_minimum_x(host, seat, card, *, face_down):
    if card.zone != 'library':
        return 0
    permission = host._temporary_play_permission(seat, card)
    if permission is not None and permission.get('allow_spell', True):
        return 0
    from ...semantic_runtime.action_permissions import controller_library_top_spell_minimum_x

    return controller_library_top_spell_minimum_x(host, seat, card, face_down=face_down)


def _limit_cast_cost_option_x(options, maximum):
    if maximum is None:
        return options
    remaining = []
    for option in options:
        value = option.to_dict()
        bounds = value.get("choice_schema", {}).get("x")
        if bounds is None:
            remaining.append(option)
        elif bounds["minimum"] <= maximum:
            bounds["maximum"] = min(bounds["maximum"], maximum)
            remaining.append(CastCostOption.from_dict(value))
    return tuple(remaining)


def _restrict_cast_cost_option_x_parity(options, permissions):
    if permissions is None or all(permissions):
        return options
    if not any(permissions):
        return ()
    parity = 0 if permissions[0] else 1
    result = []
    for option in options:
        value = option.to_dict()
        bounds = value.get("choice_schema", {}).get("x")
        if bounds is None:
            if permissions[0]:
                result.append(option)
            continue
        minimum = bounds["minimum"] + (parity - bounds["minimum"]) % 2
        maximum = bounds["maximum"] - (bounds["maximum"] - parity) % 2
        if minimum > maximum:
            continue
        bounds.update(minimum=minimum, maximum=maximum, default=minimum, step=2)
        result.append(CastCostOption.from_dict(value))
    return tuple(result)


def conflicting_cast_bases(*, free: bool, fixed: bool, face_down: bool = False) -> bool:
    """Only one replacement base can underlie the announced total cost."""
    return sum((bool(free), bool(fixed), bool(face_down))) > 1


def build_cast_cost_options(
    host: CastCostHost,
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
) -> tuple[CastCostOption, ...]:
    """Offer the selected face's payable choices under its current zone permission."""
    from .costs import _cast_cost_options_for_submission
    from .source_placement import casting_affordability_host
    from ...semantic_runtime.static_cast_rules import opponent_cast_x_permissions, static_cast_maximum_x
    from ..player_capped_land_reveal import source_limited_cast_x

    from .disturb_costs import current_exile_view_allowed
    # A resolving free price and a fixed alternative are competing bases.
    # Do not expand either into additional choices under conflicting authority.
    if conflicting_cast_bases(free=force_without_mana_cost, fixed=alternative_base is not None):
        return ()
    if not current_exile_view_allowed(host, seat, card):
        return ()
    submission = dict(response or {})
    face = {"type_line": cast_type_line} if cast_type_line is not None else None
    maximum = source_limited_cast_x(host, program, static_cast_maximum_x(host, seat, card, face=face))
    if maximum is not None and int(submission.get("x") or 0) > maximum:
        return ()
    permissions = opponent_cast_x_permissions(
        host, seat, card, face=face, face_down=cast_type_line is not None and suppress_source_costs,
    )
    if permissions is not None and (not any(permissions) or
            submission.get("x") is not None and not permissions[int(submission["x"]) % 2]):
        return ()
    host = casting_affordability_host(host, card)
    price = partial(_cast_cost_options_for_submission, host, seat, card, program,
        hint=hint, force_without_mana_cost=force_without_mana_cost, alternative_base=alternative_base,
        cast_type_line=cast_type_line, suppress_source_costs=suppress_source_costs,
        resolving_paid_zone=resolving_paid_zone,ignore_timing=ignore_timing)

    def build(announcement, **options):
        announced_x = announcement.get("x")
        if maximum is not None and announced_x is not None and int(announced_x) > maximum:
            return ()
        return _restrict_cast_cost_option_x_parity(
            _limit_cast_cost_option_x(price(announcement, **options), maximum), permissions,
        )

    if resolving_library_authority and (card.zone!='library' or not force_without_mana_cost or not ignore_timing):
        raise ValueError('Resolving library authority requires its explicit free resolution cast')
    life_price_options = ()
    if card.zone == "library" and alternative_base is None and not force_without_mana_cost:
        life_price_options = _library_top_life_variants(
            host, seat, card, submission, build, face_down=suppress_source_costs,
        )
    if card.zone == "exile" and alternative_base is None and not force_without_mana_cost and not ignore_timing:
        from ...semantic_runtime.linked_graveyard_exile_play import controller_linked_graveyard_exile_permissions
        from .linked_exile_life import has_separate_exile_cast_authority, linked_exile_life_variants

        if controller_linked_graveyard_exile_permissions(host, seat, card):
            linked = linked_exile_life_variants(host, seat, card, submission, build, face_down=suppress_source_costs)
            ordinary = build(submission, minimum_library_x=0) if has_separate_exile_cast_authority(host, seat, card) else ()
            return (*ordinary, *linked)
    minimum = 0 if resolving_library_authority else _static_library_top_minimum_x(host, seat, card, face_down=suppress_source_costs)
    if not (hint and minimum and submission.get('x') is None):
        ordinary = build(submission, minimum_library_x=minimum)
        if (card.zone == "library" and ordinary and not resolving_library_authority
                and not suppress_source_costs and not minimum):
            from ..p2_b46 import LIBRARY_POWER_HASTE, library_power_grant
            from ..turn_cast_grant_model import TURN_CAST_GRANT_FIELD

            grant = library_power_grant(host, seat, card)
            if grant is not None:
                ordinary = tuple(
                    option if TURN_CAST_GRANT_FIELD in option.to_dict() else
                    CastCostOption.from_dict({**option.to_dict(), LIBRARY_POWER_HASTE: grant})
                    for option in ordinary
                )
        return (*ordinary, *life_price_options)
    preview_x = minimum + int(permissions is not None and not permissions[minimum % 2])
    static = build({**submission, 'x': preview_x}, minimum_library_x=minimum, source_grant_only=False)
    from .turn_cast_grants import current_turn_cast_grants

    if not current_turn_cast_grants(host, seat, card, cast_type_line=cast_type_line):
        return (*static, *life_price_options)
    grants = build(submission, minimum_library_x=minimum, source_grant_only=True)
    return (*static, *grants, *life_price_options)


def _library_top_life_variants(host, seat, card, submission, build, *, face_down):
    from ..turn_cast_grant_model import TURN_CAST_GRANT_FIELD
    from .library_top_life import library_top_life_cost_options

    bases = library_top_life_cost_options(host, seat, card, submission, face_down=face_down)
    return tuple(
        option
        for base in bases
        for option in build(submission, minimum_library_x=0, alternative_base=base)
        if TURN_CAST_GRANT_FIELD not in option.to_dict()
    )


def bind_library_top_cost_option(option, submission, *, has_x, minimum, source_grant_only):
    if minimum == 0:
        return option
    from ..turn_cast_grant_model import TURN_CAST_GRANT_FIELD

    source_grant = TURN_CAST_GRANT_FIELD in option
    if source_grant_only is not None and source_grant != source_grant_only:
        return None
    if source_grant:
        return option
    from ...public_alternative_costs import ANNOUNCED_X_PITCH_POLICY
    from .additional_zone_costs import ANNOUNCED_PITCH_X

    if option.get("x_value_policy") == ANNOUNCED_X_PITCH_POLICY:
        announced = option.get(ANNOUNCED_PITCH_X)
        if minimum is None or not has_x or type(announced) is not int or announced < minimum:
            return None
        return {**option, "library_top_minimum_x": minimum, "library_top_announced_x": announced}
    announced = submission.get('x')
    if (minimum is None or not has_x or option.get('x_value_policy') is not None
            or type(announced) is not int or announced < minimum):
        return None
    return {**option, 'library_top_minimum_x': minimum, 'library_top_announced_x': announced}


def validate_library_top_cast_commit(host, seat, card, option, response, *, face_down=False):
    from ..turn_cast_grant_model import TURN_CAST_GRANT_FIELD
    from .library_top_life import LIBRARY_TOP_LIFE_PRICE_FIELD, validate_library_top_life_price

    from ..p2_b46 import LIBRARY_POWER_HASTE, library_power_grant

    if LIBRARY_POWER_HASTE in option:
        if (face_down or card.zone != "library" or LIBRARY_TOP_LIFE_PRICE_FIELD in option
                or TURN_CAST_GRANT_FIELD in option
                or not option[LIBRARY_POWER_HASTE]
                or option[LIBRARY_POWER_HASTE] != library_power_grant(host, seat, card)):
            raise ValueError("The original library power permission is unavailable")
    if LIBRARY_TOP_LIFE_PRICE_FIELD in option:
        if TURN_CAST_GRANT_FIELD in option:
            raise ValueError("A library-top life price may only use its own source")
        validate_library_top_life_price(host, seat, card, option, response, face_down=face_down)
        return
    from .linked_exile_life import LINKED_EXILE_LIFE_PRICE_FIELD, validate_linked_exile_life_price
    if LINKED_EXILE_LIFE_PRICE_FIELD in option:
        if TURN_CAST_GRANT_FIELD in option:
            raise ValueError("A linked-exile life price may only use its own source")
        validate_linked_exile_life_price(host, seat, card, option, response, face_down=face_down)
        return
    if card.zone != 'library' or TURN_CAST_GRANT_FIELD in option:
        return
    minimum = _static_library_top_minimum_x(host, seat, card, face_down=face_down)
    if minimum is None:
        raise ValueError('The current library-top permission is unavailable')
    recorded = option.get('library_top_minimum_x', 0)
    if type(recorded) is not int or recorded != minimum:
        raise ValueError('The library-top mana-value requirement changed')
    if minimum:
        announced = response.get('x')
        if type(announced) is not int or announced < minimum or announced != option.get('library_top_announced_x'):
            raise ValueError('The announced X cannot satisfy the library-top permission')


def cast_offer_id(card,record,face,cast_method=None):
    if cast_method:return f'cast-{cast_method}:{card.ref}'
    if face is None or not record.faces or str(face.get('name'))==str(record.faces[0].get('name')):return f'cast:{card.ref}'
    return f"cast:{card.ref}:face:{face['name']}"
