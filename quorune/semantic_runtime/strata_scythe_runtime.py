"""Semantic runtime for Strata Scythe (C14 Forged In Stone).

Implements:
- Imprint ETB triggered ability: search controller's library for a land card
  (may fail to find per CR 701.23b), exile it (honoring destination replacement
  effects), link it to this specific Strata Scythe object identity (CR 400.7 /
  607.2a), and always shuffle the controller's library (CR 701.24a).
- Static linked continuous ability: equipped creature gets +1/+1 for each land
  on the battlefield across all players with the same name as the exiled card
  (CR 201.2a, 301.5, 607.2a, 611.3, 613.4c; 2011-01-01 WotC ruling).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..entity_models import CardInstance
from ..replacement.immutable import FrozenMap
from .context import SemanticNodeError

STRATA_SCYTHE_NAME = "Strata Scythe"
STRATA_SCYTHE_ORACLE_ID = "a500b724-bf28-47a3-b434-6efdebbcc04c"
STRATA_SCYTHE_IMPRINT_OP = "strata_scythe_imprint_etb"
STRATA_SCYTHE_IMPRINT_HANDLER_ID = "choice.strata_scythe.imprint-etb.v1"
STRATA_SCYTHE_IMPRINT_TEMPLATE_ID = "strata-scythe-imprint-etb-v1"
STRATA_SCYTHE_PUMP_TEMPLATE_ID = "strata-scythe-imprint-pump-v1"
STRATA_SCYTHE_IMPRINT_CAPABILITY = "trigger.etb.strata_scythe_imprint_land"
STRATA_SCYTHE_PUMP_CAPABILITY = "continuous.attached.strata_scythe_imprint_land_count"
STRATA_SCYTHE_IMPRINT_ANNOTATION = "strata_scythe_imprint_v1"

STRATA_SCYTHE_IMPRINT_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "library.shuffle.fixed_controller",
)

STRATA_SCYTHE_OPS: frozenset[str] = frozenset({STRATA_SCYTHE_IMPRINT_OP})
STRATA_SCYTHE_HANDLERS: tuple[Any, ...] = ()


@dataclass(frozen=True, slots=True)
class StrataScytheImprintIntent:
    """Intent to resolve Strata Scythe's Imprint ETB search, exile, and shuffle."""

    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    source_ref: str
    target_card_ref: str | None
    expected_logical_object_id: str | None
    reason: str


STRATA_SCYTHE_INTENT_TYPES: tuple[type[Any], ...] = (StrataScytheImprintIntent,)


def _source_identity_for_item(host: Any, item: Any) -> tuple[str, str, str]:
    source_oid = getattr(item, "source_object_id", None)
    ctx = item.context if isinstance(getattr(item, "context", None), Mapping) else {}
    if type(source_oid) is not str or not source_oid:
        source_ref = ctx.get("source")
        if isinstance(source_ref, str) and source_ref:
            found = next(
                (c for c in host.state.cards.values() if c.ref == source_ref),
                None,
            )
            if found is not None:
                source_oid = found.object_id
    if type(source_oid) is not str or not source_oid:
        raise ValueError("Strata Scythe trigger requires a source object identity")
    card = host.state.cards.get(source_oid)
    logical = (
        getattr(item, "source_logical_object_id", None)
        or ctx.get("source_logical_object_id")
        or (card.logical_object_id if card is not None else None)
    )
    ref = card.ref if card is not None else (ctx.get("source") or source_oid)
    if type(logical) is not str or not logical:
        raise ValueError("Strata Scythe trigger requires a source logical identity")
    return source_oid, logical, str(ref)


def bind_strata_scythe_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind Strata Scythe's Imprint ETB op for semantic choice execution."""
    op = raw_effect.get("op")
    if op != STRATA_SCYTHE_IMPRINT_OP:
        return None
    version = raw_effect.get("strata_scythe_version")
    if type(version) is not int or version != 1:
        raise SemanticNodeError("Strata Scythe Imprint op requires strata_scythe_version=1")
    player = getattr(item, "controller", None)
    stack_ref = getattr(item, "ref", None)
    if (
        type(player) is not str
        or player not in host.state.players
        or type(stack_ref) is not str
        or not stack_ref
    ):
        raise SemanticNodeError("Strata Scythe Imprint trigger requires a valid controller and stack ref")
    source_oid, source_logical, source_ref = _source_identity_for_item(host, item)
    return {
        "op": STRATA_SCYTHE_IMPRINT_OP,
        "strata_scythe_version": 1,
        "player": player,
        "source_object_id": source_oid,
        "source_logical_object_id": source_logical,
        "source_ref": source_ref,
        "stack_ref": stack_ref,
    }


def _effective_name_and_types(sink_or_state: Any, card: CardInstance) -> tuple[str, set[str]]:
    """Return ``(effective_name, lowercased_card_types)`` for ``card``."""
    eff_fn = getattr(sink_or_state, "_effective_card_data", None)
    type_parts_fn = getattr(sink_or_state, "_type_parts", None)
    effective: Mapping[str, Any] | None = None
    if callable(eff_fn):
        try:
            data = eff_fn(card)
            if isinstance(data, Mapping):
                effective = data
        except Exception:
            effective = None
    if effective is not None:
        raw_name = effective.get("name") or card.printed_name or ""
        type_line = str(effective.get("type_line") or "")
    else:
        raw_name = card.printed_name or ""
        type_line = str(getattr(card, "type_line", "") or "")
    name = str(raw_name).strip()
    if callable(type_parts_fn) and type_line:
        types, _subtypes, _supertypes = type_parts_fn(type_line)
        type_set = {str(t).casefold() for t in types}
    elif type_line:
        front = type_line.split("—", 1)[0].split("-", 1)[0]
        type_set = {tok.casefold() for tok in front.split() if tok}
    else:
        raw_types = getattr(card, "types", ()) or ()
        type_set = {str(t).casefold() for t in raw_types}
    return name, type_set


def _normalize_card_name(name: str) -> str:
    return " ".join(name.split()).casefold()


def _resolve_state_cards(sink_or_state: Any) -> Mapping[str, CardInstance]:
    state = getattr(sink_or_state, "state", sink_or_state)
    cards = getattr(state, "cards", None)
    return cards if isinstance(cards, Mapping) else {}


def execute_strata_scythe_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    """Execute ``StrataScytheImprintIntent``: optional exile from library, always shuffle."""
    if not isinstance(intent, StrataScytheImprintIntent):
        raise SemanticNodeError(f"Unsupported Strata Scythe intent: {type(intent).__name__}")
    if intent.actor not in sink.state.players:
        raise SemanticNodeError(f"Unknown Strata Scythe actor: {intent.actor!r}")

    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    owner = ZoneTransitionOwner(sink)
    exiled_ref: str | None = None
    exiled_name: str | None = None

    if intent.target_card_ref is not None:
        target = sink._resolve_object(intent.actor, intent.target_card_ref, zones={"library"})
        if (
            target is not None
            and target.zone == "library"
            and target.owner == intent.actor
            and not target.is_token
            and target.logical_object_id == intent.expected_logical_object_id
        ):
            target_name, target_types = _effective_name_and_types(sink, target)
            if "land" in target_types:
                owner.move_cards_simultaneously(
                    [(target.object_id, "exile")],
                    reason=intent.reason,
                    transition_kinds={target.object_id: ZoneTransitionKind.ORDINARY},
                    exiling_controllers={target.object_id: intent.actor},
                )
                exiled = sink.state.cards.get(target.object_id)
                if exiled is not None and exiled.zone == "exile" and not exiled.is_token:
                    exiled_ref = exiled.ref
                    exiled_name, _ = _effective_name_and_types(sink, exiled)
                    if not exiled_name:
                        exiled_name = target_name or None
                    source_card = sink.state.cards.get(intent.source_object_id)
                    if (
                        source_card is not None
                        and source_card.zone == "battlefield"
                        and source_card.logical_object_id == intent.source_logical_object_id
                    ):
                        source_card.annotations[STRATA_SCYTHE_IMPRINT_ANNOTATION] = FrozenMap({
                            "source_object_id": source_card.object_id,
                            "source_logical_object_id": source_card.logical_object_id,
                            "exiled_object_id": exiled.object_id,
                            "exiled_logical_object_id": exiled.logical_object_id,
                            "exiled_ref": exiled.ref,
                            "exiled_name": exiled_name or "",
                            "stack_ref": intent.stack_ref,
                        })

    # CR 701.24a: Always shuffle the controller's library after searching,
    # even if they failed to find or if no land card was exiled.
    owner.shuffle_library(intent.actor, reason=f"{STRATA_SCYTHE_NAME} — Imprint shuffle")

    return intent.actor, {
        "exiled_ref": exiled_ref,
        "exiled_name": exiled_name,
        "shuffled": True,
    }


def strata_scythe_imprinted_name(
    sink_or_state: Any,
    source_card: CardInstance | None,
) -> str | None:
    """Return the effective name of the land card currently imprinted on ``source_card``."""
    if source_card is None or source_card.zone != "battlefield" or source_card.phased_out:
        return None
    record = source_card.annotations.get(STRATA_SCYTHE_IMPRINT_ANNOTATION)
    if not isinstance(record, Mapping):
        return None
    if (
        record.get("source_object_id") != source_card.object_id
        or record.get("source_logical_object_id") != source_card.logical_object_id
    ):
        return None
    exiled_oid = record.get("exiled_object_id")
    exiled_logical = record.get("exiled_logical_object_id")
    if type(exiled_oid) is not str or type(exiled_logical) is not str:
        return None
    cards = _resolve_state_cards(sink_or_state)
    exiled = cards.get(exiled_oid)
    if (
        exiled is None
        or exiled.zone != "exile"
        or exiled.is_token
        or exiled.logical_object_id != exiled_logical
    ):
        return None
    live_name, _ = _effective_name_and_types(sink_or_state, exiled)
    if not live_name:
        return None
    return live_name


def strata_scythe_matching_land_count(
    sink_or_state: Any,
    source_card: CardInstance | None,
) -> int:
    """Count all lands on the battlefield (all players) sharing the imprinted card's name."""
    exiled_name = strata_scythe_imprinted_name(sink_or_state, source_card)
    if not exiled_name:
        return 0
    wanted = _normalize_card_name(exiled_name)
    if not wanted:
        return 0
    cards = _resolve_state_cards(sink_or_state)
    count = 0
    for card in cards.values():
        if card.zone != "battlefield" or card.phased_out:
            continue
        card_name, card_types = _effective_name_and_types(sink_or_state, card)
        if "land" not in card_types:
            continue
        if card_name and _normalize_card_name(card_name) == wanted:
            count += 1
    return count


def strata_scythe_equipped_bonus(
    sink_or_state: Any,
    source_card: CardInstance | None,
) -> tuple[int, int]:
    """Return the live ``(+N, +N)`` bonus granted to the creature equipped with ``source_card``."""
    if source_card is None or source_card.zone != "battlefield" or source_card.phased_out:
        return (0, 0)
    attached_id = getattr(source_card, "attached_to", None)
    if type(attached_id) is not str or not attached_id:
        return (0, 0)
    cards = _resolve_state_cards(sink_or_state)
    host_card = cards.get(attached_id)
    if host_card is None or host_card.zone != "battlefield" or host_card.phased_out:
        return (0, 0)
    _host_name, host_types = _effective_name_and_types(sink_or_state, host_card)
    if "creature" not in host_types:
        return (0, 0)
    count = strata_scythe_matching_land_count(sink_or_state, source_card)
    return (count, count)


__all__ = [
    "STRATA_SCYTHE_HANDLERS",
    "STRATA_SCYTHE_IMPRINT_ANNOTATION",
    "STRATA_SCYTHE_IMPRINT_CAPABILITY",
    "STRATA_SCYTHE_IMPRINT_HANDLER_ID",
    "STRATA_SCYTHE_IMPRINT_OP",
    "STRATA_SCYTHE_IMPRINT_RUNTIME_DEPS",
    "STRATA_SCYTHE_IMPRINT_TEMPLATE_ID",
    "STRATA_SCYTHE_INTENT_TYPES",
    "STRATA_SCYTHE_NAME",
    "STRATA_SCYTHE_OPS",
    "STRATA_SCYTHE_ORACLE_ID",
    "STRATA_SCYTHE_PUMP_CAPABILITY",
    "STRATA_SCYTHE_PUMP_TEMPLATE_ID",
    "StrataScytheImprintIntent",
    "bind_strata_scythe_effect",
    "execute_strata_scythe_intent",
    "strata_scythe_equipped_bonus",
    "strata_scythe_imprinted_name",
    "strata_scythe_matching_land_count",
]
