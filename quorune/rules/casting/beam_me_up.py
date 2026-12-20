from __future__ import annotations

"""Narrow casting-proposal and commit integration for CR 702.196a/b Beam me up."""

from collections.abc import Mapping
from typing import Any

from ...beam_me_up import (
    BEAM_ME_UP_GRANT_SOURCE_FIELD,
    BEAM_ME_UP_OPTION_ID,
    BEAM_ME_UP_PAYMENT_FIELD,
    BEAM_ME_UP_SPEC_FIELD,
    BEAM_ME_UP_STACK_ANNOTATION,
    BEAM_ME_UP_STACK_CONTEXT_FIELD,
    BeamMeUpError,
    BeamMeUpSpec,
    beam_me_up_cast_allowed,
    build_beam_me_up_option,
    commit_beam_me_up_return,
    compile_beam_me_up,
    eligible_beam_me_up_creatures,
    is_admitted_beam_me_up_option,
    scotty_granted_beam_me_up_spec,
    validate_beam_me_up_commit,
)
from ...model import CardInstance


def compiled_beam_me_up_spec(
    host: Any,
    seat: str,
    card: Any,
    *,
    resulting_type_line: str | None = None,
) -> tuple[BeamMeUpSpec, str | None] | None:
    """Return (BeamMeUpSpec, grant_source) from printed text or Scotty graveyard grant."""
    if getattr(card, "zone", None) != "graveyard" or getattr(card, "owner", None) != seat:
        return None
    record_getter = getattr(host, "card_record", None)
    record = record_getter(card) if callable(record_getter) else None
    oracle_text = getattr(record, "oracle_text", "") if record is not None else ""
    if isinstance(oracle_text, str) and oracle_text:
        for raw_line in oracle_text.splitlines():
            spec = compile_beam_me_up(raw_line)
            if spec is not None:
                return spec, None
    granted = scotty_granted_beam_me_up_spec(
        host,
        seat,
        card,
        resulting_type_line=resulting_type_line,
    )
    if granted is not None:
        return granted
    return None


def _effective_type_line(host: Any, card: Any) -> str:
    getter = getattr(host, "_effective_card_data", None)
    if callable(getter):
        try:
            data = getter(card)
            if isinstance(data, Mapping) and data.get("type_line"):
                return str(data["type_line"])
        except Exception:
            pass
    record_getter = getattr(host, "card_record", None)
    record = record_getter(card) if callable(record_getter) else None
    return str(getattr(record, "type_line", "") or "")


def beam_me_up_base_options(
    host: Any,
    seat: str,
    card: Any,
    *,
    cast_without_mana: bool = False,
    force_without_mana_cost: bool = False,
    suppress_source_costs: bool = False,
    return_creature_id: str | None = None,
) -> list[dict[str, Any]]:
    """Return admitted Beam me up alternative-cost options for a graveyard instant/sorcery."""
    if suppress_source_costs or force_without_mana_cost or cast_without_mana:
        return []
    if getattr(card, "zone", None) != "graveyard" or getattr(card, "owner", None) != seat:
        return []
    type_line = _effective_type_line(host, card)
    if not beam_me_up_cast_allowed(type_line, origin="graveyard"):
        return []
    resolved = compiled_beam_me_up_spec(host, seat, card, resulting_type_line=type_line)
    if resolved is None:
        return []
    spec, grant_source = resolved
    eligible = eligible_beam_me_up_creatures(host, seat, grant_source=grant_source)
    if not eligible:
        return []
    if return_creature_id is not None:
        chosen_id = return_creature_id
    else:
        chosen_id = eligible[0].object_id
    try:
        option = build_beam_me_up_option(
            host,
            seat,
            card,
            spec,
            return_creature_id=chosen_id,
            resulting_type_line=type_line,
            grant_source=grant_source,
        )
    except BeamMeUpError:
        return []
    return [option]


def is_beam_me_up_option(option: Any) -> bool:
    return isinstance(option, Mapping) and option.get("id") == BEAM_ME_UP_OPTION_ID


def validate_beam_me_up_proposal(
    host: Any,
    seat: str,
    card: Any,
    selected_option: Mapping[str, Any],
    *,
    resulting_type_line: str | None = None,
) -> tuple[BeamMeUpSpec, Any, str | None] | None:
    """Revalidate an admitted Beam me up option against current live board & card state."""
    if not is_beam_me_up_option(selected_option):
        return None
    if not is_admitted_beam_me_up_option(selected_option):
        raise BeamMeUpError("Beam me up requires an admitted alternative price")
    type_line = (
        resulting_type_line
        if resulting_type_line is not None
        else _effective_type_line(host, card)
    )
    resolved = compiled_beam_me_up_spec(host, seat, card, resulting_type_line=type_line)
    if resolved is None:
        raise BeamMeUpError("Beam me up ability is no longer active for this card")
    spec, grant_source = resolved
    proposed_grant = selected_option.get(BEAM_ME_UP_GRANT_SOURCE_FIELD)
    if proposed_grant != grant_source:
        raise BeamMeUpError("Beam me up grant source changed before commit")
    creature = validate_beam_me_up_commit(
        host,
        seat,
        card,
        spec,
        selected_option,
        resulting_type_line=type_line,
        grant_source=grant_source,
    )
    return spec, creature, grant_source


def commit_beam_me_up_cast_payment(
    host: Any,
    seat: str,
    card: Any,
    selected_option: Mapping[str, Any],
    *,
    resulting_type_line: str | None = None,
) -> tuple[BeamMeUpSpec, Any, str | None] | None:
    """Revalidate and pay the return-a-creature cost for a Beam me up cast."""
    validated = validate_beam_me_up_proposal(
        host,
        seat,
        card,
        selected_option,
        resulting_type_line=resulting_type_line,
    )
    if validated is None:
        return None
    spec, creature, grant_source = validated
    commit_beam_me_up_return(host, seat, creature, grant_source=grant_source)
    return spec, creature, grant_source


def beam_me_up_stack_context(selected_option: Mapping[str, Any]) -> dict[str, Any]:
    """Return immutable stack context marking a spell cast via Beam me up (CR 702.196a)."""
    if not is_beam_me_up_option(selected_option) or not is_admitted_beam_me_up_option(
        selected_option
    ):
        return {}
    spec = BeamMeUpSpec.from_dict(selected_option[BEAM_ME_UP_SPEC_FIELD])
    payload: dict[str, Any] = {
        "schema_version": 1,
        "spec_fingerprint": spec.fingerprint,
        "cost_text": spec.cost_text,
    }
    grant_source = selected_option.get(BEAM_ME_UP_GRANT_SOURCE_FIELD)
    if grant_source is not None:
        payload["grant_source"] = str(grant_source)
    return {BEAM_ME_UP_STACK_CONTEXT_FIELD: payload}


def mark_card_beamed_up(card: CardInstance, selected_option: Mapping[str, Any]) -> None:
    """Annotate a stack card incarnation so replacement effects exile it on departure."""
    ctx = beam_me_up_stack_context(selected_option)
    if ctx:
        card.annotations[BEAM_ME_UP_STACK_ANNOTATION] = dict(
            ctx[BEAM_ME_UP_STACK_CONTEXT_FIELD]
        )


__all__ = [
    "beam_me_up_base_options",
    "beam_me_up_stack_context",
    "compiled_beam_me_up_spec",
    "commit_beam_me_up_cast_payment",
    "is_admitted_beam_me_up_option",
    "is_beam_me_up_option",
    "mark_card_beamed_up",
    "validate_beam_me_up_proposal",
]
