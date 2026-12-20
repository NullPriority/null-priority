"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-158`` (``p2-b4-38``).

Cards covered:
1. Fortunate Few (``d732d9b8-dea0-41c4-8cff-67b2b3d36ecb``)
   - ``Choose a nonland permanent you don't control, then each other player
     chooses a nonland permanent they don't control that hasn't been chosen this
     way. Destroy all other nonland permanents.``
   - CR 101.4 (APNAP choice order), CR 608.2c (non-targeting choice during
     resolution), CR 701.7 (destroy, respecting indestructible).

2. Kindred Charge (``eb0b5b5f-54d3-49c6-9ad8-d44a5551acdb``)
   - ``Choose a creature type. For each creature you control of the chosen
     type, create a token that's a copy of that creature. Those tokens gain
     haste. Exile them at the beginning of the next end step.``
   - CR 205.3m (creature types / changeling), CR 603.7 (one-shot delayed
     trigger at next end step), CR 702.10 (haste), CR 707.2 (token copy).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..model import StackItem
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

FORTUNATE_FEW_ORACLE_ID = "d732d9b8-dea0-41c4-8cff-67b2b3d36ecb"
FORTUNATE_FEW_NAME = "Fortunate Few"
FORTUNATE_FEW_OP = "p2_b4_38_fortunate_few"
FORTUNATE_FEW_HANDLER_ID = "choice.p2_b4_38.fortunate_few.v1"
FORTUNATE_FEW_CAPABILITY = "spell.fortunate_few.choose_and_destroy_other_nonlands"
FORTUNATE_FEW_EVENT = "p2.b4_38.fortunate_few.resolved"

KINDRED_CHARGE_ORACLE_ID = "eb0b5b5f-54d3-49c6-9ad8-d44a5551acdb"
KINDRED_CHARGE_NAME = "Kindred Charge"
KINDRED_CHARGE_OP = "p2_b4_38_kindred_charge"
KINDRED_CHARGE_HANDLER_ID = "choice.p2_b4_38.kindred_charge.v1"
KINDRED_CHARGE_CAPABILITY = (
    "spell.kindred_charge.copy_chosen_type_with_haste_exile_end_step"
)
KINDRED_CHARGE_EVENT = "p2.b4_38.kindred_charge.resolved"

KINDRED_CHARGE_EXILE_OP = "p2_b4_38_kindred_charge_exile"
KINDRED_CHARGE_EXILE_HANDLER_ID = "choice.p2_b4_38.kindred_charge_exile.v1"
KINDRED_CHARGE_EXILE_EVENT = "p2.b4_38.kindred_charge.delayed_exile_resolved"
KINDRED_CHARGE_RIDERS_STAT = "p2_b4_38_kindred_charge_exile_riders"

P2_B4_38_ORACLE_IDS: dict[str, str] = {
    FORTUNATE_FEW_NAME: FORTUNATE_FEW_ORACLE_ID,
    KINDRED_CHARGE_NAME: KINDRED_CHARGE_ORACLE_ID,
}

P2_B4_38_OPS: frozenset[str] = frozenset(
    {
        FORTUNATE_FEW_OP,
        KINDRED_CHARGE_OP,
        KINDRED_CHARGE_EXILE_OP,
    }
)

_PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------

def _card_by_ref(host: Any, ref: str) -> Any | None:
    if not isinstance(ref, str) or not ref:
        return None
    return next(
        (card for card in host.state.cards.values() if card.ref == ref),
        None,
    )


def _card_type_line(card: Any, host: Any | None = None) -> str:
    if host is not None:
        chars = getattr(host, "characteristics_of", None)
        if callable(chars):
            try:
                view = chars(card)
                tl = getattr(view, "type_line", None)
                if isinstance(tl, str) and tl.strip():
                    return tl
            except Exception:
                pass
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    db = getattr(host, "db", None) if host is not None else None
    oracle_id = getattr(card, "oracle_id", None)
    if db is not None and isinstance(oracle_id, str) and oracle_id:
        getter = getattr(db, "get", None)
        if callable(getter):
            try:
                rec = getter(oracle_id)
                if rec is not None:
                    rec_tl = getattr(rec, "type_line", None)
                    if isinstance(rec_tl, str) and rec_tl.strip():
                        return rec_tl
            except Exception:
                pass
    return ""


def _card_type_parts(card: Any, host: Any | None = None) -> tuple[frozenset[str], frozenset[str]]:
    tl = _card_type_line(card, host)
    if not tl:
        return frozenset(), frozenset()
    parsed = type_parts(tl)
    if isinstance(parsed, tuple) and len(parsed) == 2:
        card_types, subtypes = parsed
        return (
            frozenset(str(t).casefold() for t in card_types),
            frozenset(str(s).casefold() for s in subtypes),
        )
    if isinstance(parsed, tuple) and len(parsed) >= 3:
        # quorune.characteristic_evaluation.type_parts -> (types, subtypes, supertypes)
        card_types, subtypes = parsed[0], parsed[1]
        return (
            frozenset(str(t).casefold() for t in card_types),
            frozenset(str(s).casefold() for s in subtypes),
        )
    return frozenset(), frozenset()


def _card_name(card: Any, host: Any | None = None) -> str:
    name = getattr(card, "printed_name", None)
    if isinstance(name, str) and name.strip():
        return name
    name = getattr(card, "name", None)
    if isinstance(name, str) and name.strip():
        return name
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_name = ann.get("name")
        if isinstance(ann_name, str) and ann_name.strip():
            return ann_name
    return str(getattr(card, "ref", "Token"))


def _is_nonland_permanent(card: Any, host: Any | None = None) -> bool:
    if getattr(card, "zone", None) != "battlefield":
        return False
    types, _subtypes = _card_type_parts(card, host)
    if not types:
        return False
    if "land" in types:
        return False
    return bool(types & _PERMANENT_TYPES)


def _is_indestructible(card: Any, host: Any | None = None) -> bool:
    if host is not None:
        chars = getattr(host, "characteristics_of", None)
        if callable(chars):
            try:
                view = chars(card)
                kws = getattr(view, "keywords", ()) or ()
                if any(str(kw).casefold() == "indestructible" for kw in kws):
                    return True
            except Exception:
                pass
    for attr in ("keywords", "temporary_keywords"):
        kws = getattr(card, attr, None) or ()
        if any(str(kw).casefold() == "indestructible" for kw in kws):
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("indestructible"):
            return True
        for key in ("keywords", "granted_keywords", "temporary_keywords"):
            vals = ann.get(key)
            if isinstance(vals, (list, tuple, set, frozenset)):
                if any(str(v).casefold() == "indestructible" for v in vals):
                    return True
    return False


def _has_changeling(card: Any, host: Any | None = None) -> bool:
    if host is not None:
        chars = getattr(host, "characteristics_of", None)
        if callable(chars):
            try:
                view = chars(card)
                kws = getattr(view, "keywords", ()) or ()
                if any(str(kw).casefold() == "changeling" for kw in kws):
                    return True
            except Exception:
                pass
    for attr in ("keywords", "temporary_keywords"):
        kws = getattr(card, attr, None) or ()
        if any(str(kw).casefold() == "changeling" for kw in kws):
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("changeling") or ann.get("all_creature_types"):
            return True
        for key in ("keywords", "granted_keywords", "temporary_keywords"):
            vals = ann.get(key)
            if isinstance(vals, (list, tuple, set, frozenset)):
                if any(str(v).casefold() == "changeling" for v in vals):
                    return True
    return False


def _emit_event(
    sink: Any,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    changed_players: Sequence[str] = (),
    actor: str | None = None,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            code,
            summary,
            dict(details),
            changed_players=list(changed_players),
            importance=2,
        )


def _next_stack_id(state: Any) -> str:
    existing = {str(getattr(item, "stack_id", "")) for item in state.stack}
    seq = len(state.stack) + 1
    while str(seq) in existing:
        seq += 1
    return str(seq)


# ---------------------------------------------------------------------------
# Fortunate Few helpers
# ---------------------------------------------------------------------------

def fortunate_few_player_order(state: Any, controller: str) -> tuple[str, ...]:
    """Return in-game seats starting with ``controller``, then each other
    in-game player in APNAP turn order (CR 101.4)."""
    ordered = apnap_order(tuple(state.turn_order), controller)
    result: list[str] = []
    for seat in ordered:
        player = state.players.get(seat)
        if player is not None and getattr(player, "in_game", True):
            result.append(seat)
    return tuple(result)


def fortunate_few_legal_refs(
    host: Any,
    chooser: str,
    already_chosen: Sequence[str] = (),
) -> tuple[str, ...]:
    """Return sorted refs of nonland permanents ``chooser`` doesn't control
    that haven't been chosen yet."""
    excluded = set(already_chosen)
    refs: list[str] = []
    for card in host.state.cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) == chooser:
            continue
        if card.ref in excluded:
            continue
        if _is_nonland_permanent(card, host):
            refs.append(card.ref)
    return tuple(sorted(refs))


# ---------------------------------------------------------------------------
# Kindred Charge helpers
# ---------------------------------------------------------------------------

def card_has_creature_type(card: Any, creature_type: str, host: Any | None = None) -> bool:
    """Return True if ``card`` is a creature on the battlefield with
    ``creature_type`` (case-insensitive, respecting changeling)."""
    if getattr(card, "zone", None) != "battlefield":
        return False
    types, subtypes = _card_type_parts(card, host)
    if "creature" not in types:
        return False
    target = creature_type.strip().casefold()
    if not target:
        return False
    if target in subtypes:
        return True
    return _has_changeling(card, host)


def controlled_creatures_of_type(
    host: Any,
    controller: str,
    creature_type: str,
) -> tuple[Any, ...]:
    """Return creatures controlled by ``controller`` on the battlefield of
    ``creature_type``, ordered deterministically by ``object_id``."""
    matches = [
        card
        for card in host.state.cards.values()
        if getattr(card, "zone", None) == "battlefield"
        and getattr(card, "controller", None) == controller
        and card_has_creature_type(card, creature_type, host)
    ]
    return tuple(sorted(matches, key=lambda c: str(c.object_id)))


def available_creature_types_for_controller(
    host: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted unique creature subtypes among creatures controlled by
    ``controller`` on the battlefield."""
    found: set[str] = set()
    for card in host.state.cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        types, subtypes = _card_type_parts(card, host)
        if "creature" not in types:
            continue
        for st in subtypes:
            if st:
                found.add(st.title())
    return tuple(sorted(found))


def queue_kindred_charge_end_step_triggers(host: Any) -> list[str]:
    """Queue delayed exile triggers for any active Kindred Charge riders on
    ``PlayerState.stats`` at the beginning of the next end step (CR 603.7b).

    Returns the list of newly queued ``stack_id`` values.
    """
    state = host.state
    queued: list[str] = []
    for seat in tuple(state.turn_order):
        player = state.players.get(seat)
        if player is None or not getattr(player, "in_game", True):
            continue
        riders = player.stats.get(KINDRED_CHARGE_RIDERS_STAT)
        if not isinstance(riders, list) or not riders:
            continue
        for rider in riders:
            if not isinstance(rider, dict) or not rider.get("active"):
                continue
            token_ids = tuple(str(oid) for oid in rider.get("token_object_ids", ()) if oid)
            rider["active"] = False
            alive_ids = tuple(
                oid
                for oid in token_ids
                if oid in state.cards and state.cards[oid].zone == "battlefield"
            )
            if not alive_ids:
                continue
            stack_id = _next_stack_id(state)
            effect = {
                "op": KINDRED_CHARGE_EXILE_OP,
                "p2_b4_38_version": 1,
                "_actor": seat,
                "player": seat,
                "_source_ref": str(rider.get("source_ref", "")),
                "_source_object_id": rider.get("source_object_id"),
                "token_object_ids": list(alive_ids),
                "rider_id": str(rider.get("rider_id", "")),
            }
            item = StackItem(
                stack_id=stack_id,
                ref=f"stack:{stack_id}",
                kind="trigger",
                controller=seat,
                card_object_id=None,
                source_object_id=rider.get("source_object_id"),
                label=f"{KINDRED_CHARGE_NAME} delayed exile trigger",
                context={"effects": [effect]},
            )
            state.stack.append(item)
            queued.append(stack_id)
    return queued


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FortunateFewIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    chosen_refs: tuple[str, ...]
    player_choices: tuple[tuple[str, str | None], ...]
    reason: str = ""


@dataclass(frozen=True, slots=True)
class KindredChargeIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    chosen_creature_type: str
    reason: str = ""


@dataclass(frozen=True, slots=True)
class KindredChargeDelayedExileIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    token_object_ids: tuple[str, ...]
    rider_id: str
    reason: str = ""


P2_B4_38_INTENT_TYPES: tuple[type, ...] = (
    FortunateFewIntent,
    KindredChargeIntent,
    KindredChargeDelayedExileIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_fortunate_few(sink: Any, intent: FortunateFewIntent) -> dict[str, Any]:
    state = sink.state
    reason = intent.reason or FORTUNATE_FEW_NAME
    chosen_set = set(intent.chosen_refs)

    to_destroy: list[Any] = []
    indestructible_skipped: list[str] = []
    for card in sorted(state.cards.values(), key=lambda c: str(c.object_id)):
        if not _is_nonland_permanent(card, sink):
            continue
        if card.ref in chosen_set:
            continue
        if _is_indestructible(card, sink):
            indestructible_skipped.append(card.ref)
            continue
        to_destroy.append(card)

    destroyed_refs: list[str] = []
    changed_players: set[str] = set()
    if to_destroy:
        from ..zone_transitions import ZoneTransitionOwner

        changes = [(card.object_id, "graveyard") for card in to_destroy]
        destroyed_refs = [card.ref for card in to_destroy]
        for card in to_destroy:
            changed_players.add(card.owner)
            changed_players.add(card.controller)
        ZoneTransitionOwner(sink).move_cards_simultaneously(
            changes,
            reason=reason,
        )

    payload = {
        "controller": intent.actor,
        "source_ref": intent.source_ref,
        "chosen_refs": list(intent.chosen_refs),
        "player_choices": [
            {"seat": seat, "ref": ref} for seat, ref in intent.player_choices
        ],
        "destroyed_refs": destroyed_refs,
        "indestructible_refs": indestructible_skipped,
    }
    _emit_event(
        sink,
        FORTUNATE_FEW_EVENT,
        (
            f"{FORTUNATE_FEW_NAME}: kept {len(intent.chosen_refs)} chosen "
            f"nonland permanent(s), destroyed {len(destroyed_refs)} other "
            f"nonland permanent(s) ({len(indestructible_skipped)} indestructible)."
        ),
        payload,
        changed_players=sorted(changed_players),
        actor=intent.actor,
    )
    return payload


def _execute_kindred_charge(sink: Any, intent: KindredChargeIntent) -> dict[str, Any]:
    state = sink.state
    reason = intent.reason or KINDRED_CHARGE_NAME
    chosen_type = intent.chosen_creature_type.strip()
    sources = controlled_creatures_of_type(sink, intent.actor, chosen_type)

    created_ids: list[str] = []
    created_refs: list[str] = []
    source_refs: list[str] = []

    player = state.players.get(intent.actor)
    rider_list: list[dict[str, Any]] = []
    if player is not None:
        existing_riders = player.stats.get(KINDRED_CHARGE_RIDERS_STAT)
        if isinstance(existing_riders, list):
            rider_list = existing_riders
        else:
            player.stats[KINDRED_CHARGE_RIDERS_STAT] = rider_list
    rider_id = f"kc:{intent.source_ref}:{len(rider_list) + 1}"

    for card in sources:
        source_refs.append(card.ref)
        token_name = _card_name(card, sink)
        new_ids = list(
            sink.create_token(
                intent.actor,
                name=token_name,
                quantity=1,
                copy_of=card.object_id,
                copy_source_zone="battlefield",
                temporary_keywords=("haste",),
                reason=reason,
            )
        )
        for tok_handle in new_ids:
            tok = state.cards.get(tok_handle) or _card_by_ref(sink, tok_handle)
            if tok is not None:
                created_ids.append(tok.object_id)
                created_refs.append(tok.ref)
                if isinstance(tok.annotations, dict):
                    tok.annotations["kindred_charge_token"] = True
                    tok.annotations["kindred_charge_rider_id"] = rider_id
                    tok.annotations["kindred_charge_chosen_type"] = chosen_type
                    granted = tok.annotations.get("granted_keywords")
                    if isinstance(granted, list):
                        if "haste" not in (str(k).casefold() for k in granted):
                            granted.append("haste")
                    else:
                        tok.annotations["granted_keywords"] = ["haste"]
            else:
                created_ids.append(tok_handle)

    if created_ids and player is not None:
        rider_list.append(
            {
                "rider_id": rider_id,
                "controller": intent.actor,
                "source_ref": intent.source_ref,
                "source_object_id": intent.source_object_id,
                "chosen_creature_type": chosen_type,
                "token_object_ids": list(created_ids),
                "token_refs": list(created_refs),
                "created_turn": getattr(state, "turn_number", None),
                "active": True,
            }
        )

    payload = {
        "controller": intent.actor,
        "source_ref": intent.source_ref,
        "chosen_creature_type": chosen_type,
        "source_refs": source_refs,
        "tokens_created": created_ids,
        "token_refs": created_refs,
        "rider_id": rider_id if created_ids else None,
        "haste_granted": bool(created_ids),
    }
    _emit_event(
        sink,
        KINDRED_CHARGE_EVENT,
        (
            f"{KINDRED_CHARGE_NAME}: chose {chosen_type}; created "
            f"{len(created_ids)} token copy/copies with haste (exile at next end step)."
        ),
        payload,
        changed_players=[intent.actor] if created_ids else [],
        actor=intent.actor,
    )
    return payload


def _execute_kindred_charge_delayed_exile(
    sink: Any,
    intent: KindredChargeDelayedExileIntent,
) -> dict[str, Any]:
    state = sink.state
    reason = intent.reason or f"{KINDRED_CHARGE_NAME} delayed exile"
    alive = [
        state.cards[oid]
        for oid in intent.token_object_ids
        if oid in state.cards and state.cards[oid].zone == "battlefield"
    ]
    exiled_ids: list[str] = []
    exiled_refs: list[str] = []
    if alive:
        from ..zone_transitions import ZoneTransitionOwner

        exiled_ids = [card.object_id for card in alive]
        exiled_refs = [card.ref for card in alive]
        transition = ZoneTransitionOwner(sink)
        for card in alive:
            transition.move_card(
                card.object_id,
                "exile",
                reason=reason,
                exiling_controller=intent.actor,
            )

    payload = {
        "controller": intent.actor,
        "source_ref": intent.source_ref,
        "rider_id": intent.rider_id,
        "exiled_object_ids": exiled_ids,
        "exiled_refs": exiled_refs,
    }
    _emit_event(
        sink,
        KINDRED_CHARGE_EXILE_EVENT,
        (
            f"{KINDRED_CHARGE_NAME}: delayed end-step trigger exiled "
            f"{len(exiled_ids)} token(s)."
        ),
        payload,
        changed_players=[intent.actor] if exiled_ids else [],
        actor=intent.actor,
    )
    return payload


def execute_p2_b4_38_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, FortunateFewIntent):
        return intent.actor, _execute_fortunate_few(sink, intent)
    if isinstance(intent, KindredChargeIntent):
        return intent.actor, _execute_kindred_charge(sink, intent)
    if isinstance(intent, KindredChargeDelayedExileIntent):
        return intent.actor, _execute_kindred_charge_delayed_exile(sink, intent)
    raise TypeError(f"Unsupported p2_b4_38 intent type: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_38_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_38_OPS:
        return None
    if raw_effect.get("p2_b4_38_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_38_version for {op!r}")

    bound = dict(raw_effect)
    actor = bound.get("_actor") or bound.get("player")
    if actor == "$controller" or not actor:
        actor = getattr(item, "controller", None)
    if not isinstance(actor, str) or not actor:
        raise SemanticNodeError(f"Missing controller for {op!r}")
    bound["_actor"] = actor
    bound.setdefault("player", actor)

    source_object_id = bound.get("_source_object_id") or getattr(item, "source_object_id", None)
    if source_object_id is not None:
        bound["_source_object_id"] = source_object_id
        card = host.state.cards.get(source_object_id)
        if card is not None:
            bound.setdefault("_source_ref", card.ref)
    bound.setdefault("_source_ref", str(getattr(item, "stack_id", "")))
    return bound
