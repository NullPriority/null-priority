"""Neutral helpers for combat-damage hand exile with linked normal play permission (CR 406.3a / 608.2)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

GRANT_LINKED_NORMAL_PLAY_OP = "grant_linked_normal_play_after_exile"
GRANT_LINKED_ACTOR_KEY = "grant_linked_normal_play_actor"


def prepare_apnap_linked_play(
    effect: Mapping[str, Any],
    continuation: dict[str, Any],
    *,
    controller: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Strip the runtime flag from an APNAP choice effect and record the granting actor."""
    if effect.get("grant_linked_normal_play") is not True:
        return dict(effect), continuation
    issued = {k: v for k, v in effect.items() if k != "grant_linked_normal_play"}
    updated = {**continuation, GRANT_LINKED_ACTOR_KEY: controller}
    return issued, updated


def prepend_linked_play_after_exile(state: dict[str, Any]) -> dict[str, Any]:
    """Schedule linked normal play permission after simultaneous exile moves complete."""
    resume = state.get("resume") or {}
    grant_actor = resume.get(GRANT_LINKED_ACTOR_KEY)
    if not grant_actor:
        return state
    selected_refs = [
        ref
        for seat in (state.get("player_order") or state.get("selected", {}).keys())
        for ref in state.get("selected", {}).get(seat, ())
    ]
    updated_resume = dict(resume)
    updated_resume.pop(GRANT_LINKED_ACTOR_KEY, None)
    if selected_refs:
        updated_resume["effects"] = [
            {
                "op": GRANT_LINKED_NORMAL_PLAY_OP,
                "actor": grant_actor,
                "object_refs": selected_refs,
            },
            *(dict(entry) for entry in updated_resume.get("effects", ())),
        ]
    return {**state, "resume": updated_resume}


def apply_linked_play_after_exile(host: Any, effect: Mapping[str, Any]) -> None:
    """Grant normal play permission for each still-exiled public incarnation chosen by APNAP."""
    from ..impulse_access import grant_linked_normal_play

    grant_actor = str(effect.get("actor") or "")
    if grant_actor not in host.active_seats:
        return
    for ref in effect.get("object_refs") or ():
        card = next(
            (candidate for candidate in host.state.cards.values() if candidate.ref == ref),
            None,
        )
        if (
            card is not None
            and card.zone == "exile"
            and not card.face_down
            and card.is_card_object
        ):
            grant_linked_normal_play(host, card=card, actor=grant_actor)
