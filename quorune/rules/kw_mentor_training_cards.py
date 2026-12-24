"""Runtime helpers for Aegis of the Legion (CR 702.134c) & Savior of Ollenbock (CR 702.149c).

Aegis of the Legion (99eb05eb-11ef-456f-9132-166a0691dd04):
  - Equipped creature gets +1/+1 and has mentor.
  - Whenever equipped creature mentors a creature, put a shield counter on that creature.
  - Equip {3}
  Ruling (2024-02-02): Attachment is checked when the mentor ability RESOLVES.
  If Aegis became unattached before resolution, it does NOT trigger.
  If Aegis became attached before resolution, it DOES trigger.

Savior of Ollenbock (1857dc32-8ff1-4519-b1ca-480a5c2d3b3c):
  - Training
  - Whenever this creature trains, exile up to one other target creature from the
    battlefield or creature card from a graveyard.
  - When this creature leaves the battlefield, put the exiled cards onto the
    battlefield under their owners' control.
  CR 607.2a / 610.3: Two separate linked triggers! If Savior leaves the battlefield
  (or flickers to a new incarnation) BEFORE the exile trigger resolves, the LTB trigger
  already resolved with no card linked, so the exiled card stays in exile permanently.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..characteristic_evaluation import type_parts
from ..counter_placement import CounterPlacementRequest, place_counters
from ..mentor import MentorResolvedOccurrence

AEGIS_OF_THE_LEGION_NAME = "Aegis of the Legion"
AEGIS_ORACLE_ID = "99eb05eb-11ef-456f-9132-166a0691dd04"
AEGIS_MENTOR_SHIELD_CAPABILITY_ID = "trigger.mentor.aegis_shield_counter"
AEGIS_MENTOR_SHIELD_TEMPLATE_ID = "aegis-mentor-shield-counter-v1"

SAVIOR_OF_OLLENBOCK_NAME = "Savior of Ollenbock"
SAVIOR_ORACLE_ID = "1857dc32-8ff1-4519-b1ca-480a5c2d3b3c"
SAVIOR_TRAINING_LINKED_EXILE_CAPABILITY_ID = "trigger.training.savior_linked_exile"
SAVIOR_EXILE_TEMPLATE_ID = "savior-training-linked-exile-v1"
SAVIOR_RETURN_TEMPLATE_ID = "savior-ltb-linked-return-v1"
SAVIOR_LINKED_EXILE_ANNOTATION = "savior_linked_exile"


def _card_types(host: Any, card: Any) -> set[str]:
    getter = getattr(host, "_effective_card_data", None)
    if callable(getter):
        data = getter(card)
        if isinstance(data, Mapping):
            return type_parts(str(data.get("type_line") or ""))[0]
    return type_parts(str(getattr(card, "type_line", "") or ""))[0]


# ---------------------------------------------------------------------------
# Aegis of the Legion (CR 702.134c)
# ---------------------------------------------------------------------------


def aegis_should_trigger_on_mentor(
    host: Any,
    aegis_card: Any,
    resolved: MentorResolvedOccurrence,
) -> bool:
    """Return True iff Aegis is live on the battlefield and currently attached to the mentor."""
    if not isinstance(resolved, MentorResolvedOccurrence):
        return False
    if (
        aegis_card is None
        or getattr(aegis_card, "zone", None) != "battlefield"
        or getattr(aegis_card, "phased_out", False)
    ):
        return False
    attached_id = getattr(aegis_card, "attached_to", None)
    if not attached_id:
        return False
    equipped = host.state.cards.get(attached_id)
    if (
        equipped is None
        or getattr(equipped, "zone", None) != "battlefield"
        or getattr(equipped, "phased_out", False)
    ):
        return False
    return (
        equipped.ref == resolved.source_ref
        and equipped.logical_object_id == resolved.source_logical_object_id
    )


def resolve_aegis_mentor_shield_trigger(
    host: Any,
    aegis_card: Any,
    *,
    target_object_id: str,
    target_logical_object_id: str,
) -> int:
    """Place a shield counter on the mentored creature via canonical counter placement.

    Revalidates the target's battlefield presence and exact logical identity.
    Returns the number of shield counters actually placed (respecting Solemnity / Doubling Season).
    """
    target = host.state.cards.get(target_object_id)
    if (
        target is None
        or target.zone != "battlefield"
        or target.phased_out
        or target.logical_object_id != target_logical_object_id
    ):
        return 0
    results = place_counters(
        host,
        (
            CounterPlacementRequest(
                subject_kind="permanent",
                subject_id=target.object_id,
                counter_name="shield",
                amount=1,
                placing_player=aegis_card.controller,
                source_ref=aegis_card.ref,
            ),
        ),
        reason=AEGIS_OF_THE_LEGION_NAME,
    )
    return sum(
        result.placed
        for result in results
        if getattr(result, "counter_name", None) == "shield"
        and getattr(result, "subject_id", None) == target.object_id
    )


# ---------------------------------------------------------------------------
# Savior of Ollenbock (CR 702.149c + CR 607.2a / 610.3)
# ---------------------------------------------------------------------------


def is_valid_savior_exile_target(host: Any, savior_card: Any, target_card: Any) -> bool:
    """True iff ``target_card`` is another battlefield creature or a graveyard creature card."""
    if savior_card is None or target_card is None:
        return False
    if target_card.object_id == savior_card.object_id:
        return False
    zone = getattr(target_card, "zone", None)
    if zone == "battlefield":
        if getattr(target_card, "phased_out", False):
            return False
        return "creature" in _card_types(host, target_card)
    if zone == "graveyard":
        return "creature" in _card_types(host, target_card)
    return False


def _linked_store(savior_card: Any) -> dict[str, list[dict[str, str]]]:
    raw = savior_card.annotations.get(SAVIOR_LINKED_EXILE_ANNOTATION)
    if isinstance(raw, dict):
        return raw
    store: dict[str, list[dict[str, str]]] = {}
    savior_card.annotations[SAVIOR_LINKED_EXILE_ANNOTATION] = store
    return store


def resolve_savior_training_exile(
    host: Any,
    savior_card: Any,
    *,
    savior_logical_object_id: str,
    target_card: Any | None,
) -> dict[str, Any]:
    """Resolve Savior of Ollenbock's 'Whenever this creature trains' exile trigger.

    Handles:
    - 'up to one' (``target_card is None`` is a legal no-op).
    - Battlefield creature OR graveyard creature card, excluding Savior itself.
    - CR 607.2a / 610.3: if Savior already left the battlefield or changed incarnation
      before resolution, the target is still exiled, but is NOT linked for LTB return.
    """
    if target_card is None:
        return {"exiled": False, "linked": False, "object_id": None}
    if not is_valid_savior_exile_target(host, savior_card, target_card):
        return {"exiled": False, "linked": False, "object_id": None}
    moved = host.move_card(
        target_card.object_id,
        "exile",
        reason=SAVIOR_OF_OLLENBOCK_NAME,
    )
    if moved.zone != "exile":
        return {"exiled": False, "linked": False, "object_id": None}
    same_live_incarnation = (
        savior_card.zone == "battlefield"
        and not savior_card.phased_out
        and savior_card.logical_object_id == savior_logical_object_id
    )
    if same_live_incarnation:
        store = _linked_store(savior_card)
        bucket = store.setdefault(savior_logical_object_id, [])
        bucket.append(
            {
                "object_id": moved.object_id,
                "logical_object_id": moved.logical_object_id,
            }
        )
    return {
        "exiled": True,
        "linked": same_live_incarnation,
        "object_id": moved.object_id,
        "exiled_logical_object_id": moved.logical_object_id,
    }


def resolve_savior_ltb_return(
    host: Any,
    savior_card: Any,
    *,
    departed_logical_object_id: str,
) -> tuple[str, ...]:
    """Resolve Savior of Ollenbock's LTB trigger for one specific departed incarnation.

    Returns each linked card still in exile (matching its exiled incarnation identity)
    to the battlefield under its **owner's** control.
    """
    raw = savior_card.annotations.get(SAVIOR_LINKED_EXILE_ANNOTATION)
    if not isinstance(raw, dict):
        return ()
    entries = raw.pop(departed_logical_object_id, None)
    if not raw:
        savior_card.annotations.pop(SAVIOR_LINKED_EXILE_ANNOTATION, None)
    if not entries:
        return ()
    returned: list[str] = []
    for entry in entries:
        oid = entry.get("object_id")
        expected_incarnation = entry.get("logical_object_id")
        card = host.state.cards.get(oid or "")
        if (
            card is None
            or card.zone != "exile"
            or card.logical_object_id != expected_incarnation
            or getattr(card, "is_token", False)
        ):
            continue
        moved = host.move_card(
            card.object_id,
            "battlefield",
            controller=card.owner,
            putting_player=card.owner,
            reason=SAVIOR_OF_OLLENBOCK_NAME,
        )
        if moved.zone == "battlefield":
            returned.append(moved.object_id)
    return tuple(returned)


__all__ = [
    "AEGIS_MENTOR_SHIELD_CAPABILITY_ID",
    "AEGIS_MENTOR_SHIELD_TEMPLATE_ID",
    "AEGIS_OF_THE_LEGION_NAME",
    "AEGIS_ORACLE_ID",
    "SAVIOR_EXILE_TEMPLATE_ID",
    "SAVIOR_LINKED_EXILE_ANNOTATION",
    "SAVIOR_OF_OLLENBOCK_NAME",
    "SAVIOR_ORACLE_ID",
    "SAVIOR_RETURN_TEMPLATE_ID",
    "SAVIOR_TRAINING_LINKED_EXILE_CAPABILITY_ID",
    "aegis_should_trigger_on_mentor",
    "is_valid_savior_exile_target",
    "resolve_aegis_mentor_shield_trigger",
    "resolve_savior_ltb_return",
    "resolve_savior_training_exile",
]
