from __future__ import annotations

"""Quote and revalidate a temporary printed-price Flashback alternative."""

from collections.abc import Mapping
from copy import deepcopy
from hashlib import sha256

from ...compiled_flashback import compiled_fixed_mana_flashback_spec
from ...flashback import (
    FLASHBACK_CAST_OPTION_ID,
    FlashbackError,
    granted_flashback_cast_option,
    live_card_flashback_variable_spec,
    validate_granted_flashback_quote,
)
from ...temporary_graveyard_escape import current_temporary_graveyard_grants
from ...util import stable_json
from ..target_graveyard_flashback import GRAVEYARD_FLASHBACK_STATS_FIELD
from .face_queries import graveyard_printed_cast_price, prospective_cast_card


GRANTED_FLASHBACK_OPTION_FIELD = "granted_flashback_use"
GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD = "granted_flashback_variable_quote"
_PRINTED_BASE_KINDS = frozenset({"mana", "hybrid"})


def _flashback_price(host, seat, card):
    price = graveyard_printed_cast_price(host, seat, card)
    if price is None:
        return None
    types, _, _ = host._type_parts(str(host._effective_card_data(card).get("type_line") or ""))
    return price if {"instant", "sorcery"}.intersection(types) else None


def _current_grants(state, seat, card, *, host=None):
    grants = current_temporary_graveyard_grants(state, seat, card, field=GRAVEYARD_FLASHBACK_STATS_FIELD)
    from ...semantic_runtime.p2_mana_casting_06_runtime import return_the_past_flashback_grants

    extra = return_the_past_flashback_grants(state, seat, card, host=host)
    return (*grants, *extra) if extra else grants


def granted_flashback_permission(host, seat, card):
    return bool(_flashback_price(host, seat, card) is not None and _current_grants(host.state, seat, card, host=host))


def granted_flashback_variable_spec_for_card(host, seat, card, *, grant=None, face=None):
    """Build a live CR 702.1b Flashback variable spec for an active graveyard grant."""
    grants = _current_grants(host.state, seat, card, host=host)
    if not grants:
        raise FlashbackError("No active Flashback grant for this graveyard card")
    if grant is not None:
        if grant not in grants:
            raise FlashbackError("The original Flashback grant is no longer active")
        active_grant = grant
    else:
        active_grant = grants[0]
    face_getter = (
        (lambda _state, selected=face: selected)
        if face is not None
        else None
    )
    return live_card_flashback_variable_spec(
        host,
        seat,
        card,
        grant_id=active_grant.option_key,
        face_getter=face_getter,
    )


def validate_granted_flashback_live_quote(host, seat, card, option, *, face=None):
    """Revalidate a granted Flashback option's live variable quote against ``host.state``."""
    if not isinstance(option, Mapping) or GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD not in option:
        raise FlashbackError("Missing live granted Flashback variable quote")
    selected_face = face
    use = option.get(GRANTED_FLASHBACK_OPTION_FIELD)
    if selected_face is None and isinstance(use, Mapping):
        selected_face = use.get("face")
    spec = granted_flashback_variable_spec_for_card(host, seat, card, face=selected_face)
    return validate_granted_flashback_quote(
        spec,
        host.state,
        option[GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD],
    )


def _quote_use(grant, *, seat, face, mana_cost, printed_id):
    return {
        "schema_version": 1, "controller": seat, "graveyard_logical_object_id": grant.target.logical_object_id,
        "source_stack_ref": grant.source.stack_ref, "source_program": grant.program_key,
        "turn_sequence": grant.turn_sequence, "face": face, "printed_mana_cost": mana_cost, "printed_cost_id": printed_id,
    }


def granted_flashback_base_options(host, seat, card, printed):
    grants = _current_grants(host.state, seat, card, host=host)
    price = _flashback_price(host, seat, card) if grants else None
    if price is None:
        return []
    face, mana_cost = price
    spec = granted_flashback_variable_spec_for_card(
        host,
        seat,
        card,
        grant=grants[0],
        face=face,
    )
    variable_quote = granted_flashback_cast_option(spec, host.state)
    options = []
    for base in printed:
        if base.get("kind") not in _PRINTED_BASE_KINDS:
            continue
        use = _quote_use(grants[0], seat=seat, face=face, mana_cost=mana_cost, printed_id=base["id"])
        digest = sha256(stable_json(use).encode()).hexdigest()
        option = deepcopy(dict(base))
        option.update({
            "id": f"granted-flashback:{digest}", "kind": "alternate", "label": f"Flashback {mana_cost} (granted)",
            "source_zone": "graveyard", GRANTED_FLASHBACK_OPTION_FIELD: use,
            GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD: deepcopy(variable_quote),
        })
        options.append(option)
    return options


def _fixed_flashback(option):
    # Optional costs can replace the option id or append a suffix.
    base = str(option.get("id") or "").partition("+")[0]
    return base == FLASHBACK_CAST_OPTION_ID or "flashback_fingerprint" in option


def is_flashback_cast_option(option):
    return _fixed_flashback(option) or GRANTED_FLASHBACK_OPTION_FIELD in option


def legal_flashback_result(option, type_line):
    if not is_flashback_cast_option(option):
        return True
    from ...characteristic_evaluation import type_parts

    types, _, _ = type_parts(type_line or "")
    return bool({"instant", "sorcery"} & types)


def validate_flashback_commit(host, seat, card, option, *, origin, face, x_value):
    if _fixed_flashback(option):
        if GRANTED_FLASHBACK_OPTION_FIELD in option:
            raise ValueError("Flashback cannot use two alternative prices")
        current = compiled_fixed_mana_flashback_spec(host, card)
        if (origin != "graveyard" or current is None or option.get("flashback_fingerprint") != current.fingerprint
                or option.get("source_zone") != "graveyard"):
            raise ValueError("The fixed-mana Flashback contract changed before commit")
    if GRANTED_FLASHBACK_OPTION_FIELD not in option:
        return
    if origin != "graveyard" or option.get("source_zone") != "graveyard":
        raise ValueError("Granted Flashback must cast its original graveyard card")
    view = prospective_cast_card(host, card, face)
    printed, _ = host._compiled_printed_cost_options(seat, view, x_value=x_value, hint=False)
    active_options = granted_flashback_base_options(host, seat, view, printed)
    use = option[GRANTED_FLASHBACK_OPTION_FIELD]
    matched = (
        next(
            (quote for quote in active_options if quote[GRANTED_FLASHBACK_OPTION_FIELD] == use),
            None,
        )
        if isinstance(use, Mapping) and type(use.get("schema_version")) is int
        else None
    )
    if matched is None:
        raise ValueError("The original Flashback grant or chosen printed price changed")
    spec = granted_flashback_variable_spec_for_card(host, seat, view, face=use["face"])
    quoted = (
        option[GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD]
        if GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD in option
        else matched[GRANTED_FLASHBACK_VARIABLE_QUOTE_FIELD]
    )
    current = validate_granted_flashback_quote(spec, host.state, quoted)
    if current["cost_text"] != use["printed_mana_cost"].upper():
        raise FlashbackError("Granted Flashback cost changed before commit")
