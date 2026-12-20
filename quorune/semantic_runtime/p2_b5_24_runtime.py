"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-204`` (``p2-b5-24``).

Cards covered:
1. Thwip! (``f7d11254-b48a-4016-a035-c0d6642fdfae``)
   - ``Target creature gets +2/+2 and gains flying until end of turn. If it's
     a Spider, you gain 2 life.``

2. Timeline Inquiry (``74a478c8-7498-43a6-ae0b-3964c5815b3d``)
   - ``Teamwork 2``
   - ``Draw three cards. Then discard a card unless this spell was cast using
     teamwork.``
   Reuses ``TeamworkDeclaration`` from
   ``quorune.rules.casting.additional_tap_costs`` and ``FixedTapCostCandidate``
   from ``quorune.rules.activation_costs``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

THWIP_ORACLE_ID = "f7d11254-b48a-4016-a035-c0d6642fdfae"
THWIP_NAME = "Thwip!"
THWIP_CAPABILITY = "spell.thwip.pump_flying_spider_gain_life"
THWIP_TEMPLATE_ID = "p2-b5-24-thwip-v1"
THWIP_OP = "p2_b5_24_thwip"
THWIP_HANDLER_ID = "choice.p2_b5_24.thwip.v1"
THWIP_EVENT = "p2.b5_24.thwip.resolved"
THWIP_BUFF_ANNOTATION = "p2_b5_24_thwip_buffs"
THWIP_BUFF_TAG = "p2_b5_24_thwip"
THWIP_POWER_DELTA = 2
THWIP_TOUGHNESS_DELTA = 2
THWIP_SPIDER_LIFE_GAIN = 2

TIMELINE_INQUIRY_ORACLE_ID = "74a478c8-7498-43a6-ae0b-3964c5815b3d"
TIMELINE_INQUIRY_NAME = "Timeline Inquiry"
TIMELINE_INQUIRY_CAPABILITY = "spell.timeline_inquiry.teamwork_draw_three_or_discard"
TIMELINE_INQUIRY_TEMPLATE_ID = "p2-b5-24-timeline-inquiry-v1"
TIMELINE_INQUIRY_OP = "p2_b5_24_timeline_inquiry"
TIMELINE_INQUIRY_HANDLER_ID = "choice.p2_b5_24.timeline_inquiry.v1"
TIMELINE_INQUIRY_EVENT = "p2.b5_24.timeline_inquiry.drawn"

TIMELINE_INQUIRY_DISCARD_OP = "p2_b5_24_timeline_inquiry_discard"
TIMELINE_INQUIRY_DISCARD_HANDLER_ID = "choice.p2_b5_24.timeline_inquiry_discard.v1"
TIMELINE_INQUIRY_DISCARD_EVENT = "p2.b5_24.timeline_inquiry.discarded"

TEAMWORK_THRESHOLD = 2
TIMELINE_INQUIRY_DRAW_COUNT = 3

P2_B5_24_ORACLE_IDS: dict[str, str] = {
    THWIP_NAME: THWIP_ORACLE_ID,
    TIMELINE_INQUIRY_NAME: TIMELINE_INQUIRY_ORACLE_ID,
}

P2_B5_24_OPS: frozenset[str] = frozenset(
    {
        THWIP_OP,
        TIMELINE_INQUIRY_OP,
        TIMELINE_INQUIRY_DISCARD_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    for attr in ("turn_sequence", "turn_number"):
        val = getattr(state, attr, None)
        if isinstance(val, int) and not isinstance(val, bool):
            return val
    turn_history = getattr(state, "turn_history", None)
    seq = getattr(turn_history, "turn_sequence", None)
    if isinstance(seq, int) and not isinstance(seq, bool):
        return seq
    return 0


def _card_by_ref(host_or_query: Any, ref: str) -> Any | None:
    if not ref:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return _card_by_ref(host_or_query, identifier)


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if hasattr(host_or_query, "_effective_card_data"):
        try:
            data = host_or_query._effective_card_data(card)
            if isinstance(data, Mapping) and data.get("type_line"):
                return str(data["type_line"])
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("type_line"):
        return str(ann["type_line"])
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is not None:
        name = getattr(card, "printed_name", None) or ""
        if name:
            try:
                row = card_db.lookup(name)
                if row is not None and getattr(row, "type_line", None):
                    return str(row.type_line)
            except Exception:
                pass
    return str(getattr(card, "type_line", "") or "")


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def _is_spider(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    _, subtypes, _ = type_parts(tl)
    return "spider" in subtypes


def _ensure_card_annotations_dict(card: Any) -> dict[str, Any]:
    ann = getattr(card, "annotations", None)
    if isinstance(ann, dict):
        return ann
    new_ann = dict(ann) if isinstance(ann, Mapping) else {}
    card.annotations = new_ann
    return new_ann


def _creature_power(host_or_query: Any, card: Any) -> int:
    if hasattr(host_or_query, "_numeric_stat"):
        try:
            return int(host_or_query._numeric_stat(card.object_id, "power"))
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    power_mod = 0
    if isinstance(ann, Mapping):
        power_mod = int(ann.get("power_mod", 0) or 0)
        if "power" in ann and ann["power"] is not None:
            try:
                return int(ann["power"]) + power_mod
            except (TypeError, ValueError):
                pass
    raw_power = getattr(card, "power", None)
    if raw_power is not None:
        try:
            return int(raw_power) + power_mod
        except (TypeError, ValueError):
            pass
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is not None:
        name = getattr(card, "printed_name", None) or ""
        if name:
            try:
                row = card_db.lookup(name)
                if row is not None and getattr(row, "power", None) is not None:
                    return int(row.power) + power_mod
            except Exception:
                pass
    return power_mod


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: Mapping[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..model import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=_current_turn_sequence(state),
                active_player=str(
                    getattr(state, "active_player", "")
                    or getattr(state, "active_seat", "")
                    or actor
                ),
                phase=str(getattr(state, "phase", "") or ""),
                step=str(getattr(state, "step", "") or ""),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


def _move_card_zone_fallback(
    sink: Any,
    card: Any,
    destination: str,
    *,
    owner: str | None = None,
    controller: str | None = None,
) -> None:
    if hasattr(sink, "move_card"):
        kwargs: dict[str, Any] = {}
        if controller is not None:
            kwargs["controller"] = controller
        try:
            sink.move_card(card.object_id, destination, **kwargs)
            return
        except Exception:
            pass
    state = _resolve_state(sink)
    old_zone = str(getattr(card, "zone", "") or "")
    old_ctrl = str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")
    players = getattr(state, "players", None) or {}
    if old_ctrl in players and old_zone:
        src_list = players[old_ctrl].zones.get(old_zone)
        if isinstance(src_list, list) and card.object_id in src_list:
            src_list.remove(card.object_id)
    dest_seat = owner if destination in ("hand", "graveyard", "library") else controller
    if not dest_seat:
        dest_seat = str(getattr(card, "owner", "") or old_ctrl)
    if dest_seat in players:
        dst_list = players[dest_seat].zones.setdefault(destination, [])
        if card.object_id not in dst_list:
            dst_list.append(card.object_id)
    card.zone = destination
    if controller is not None:
        card.controller = controller
    elif destination in ("hand", "graveyard", "library"):
        card.controller = dest_seat


def _apply_thwip_buff(card: Any, turn_sequence: int) -> dict[str, Any]:
    anns = _ensure_card_annotations_dict(card)
    mods = anns.get("pt_modifiers")
    if not isinstance(mods, list):
        mods = list(mods) if isinstance(mods, (tuple, list)) else []
    pt_entry = {
        "power_delta": THWIP_POWER_DELTA,
        "toughness_delta": THWIP_TOUGHNESS_DELTA,
        "layer": "7c",
        "duration": "until_end_of_turn",
        "source_tag": THWIP_BUFF_TAG,
        "turn_sequence": int(turn_sequence),
    }
    mods.append(pt_entry)
    anns["pt_modifiers"] = mods
    anns["power_mod"] = int(anns.get("power_mod", 0) or 0) + THWIP_POWER_DELTA
    anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) + THWIP_TOUGHNESS_DELTA

    raw_kws = anns.get("keywords")
    kws = list(raw_kws) if isinstance(raw_kws, (list, tuple)) else []
    if not any(str(k).strip().lower() == "flying" for k in kws):
        kws.append("flying")
        granted_flying = True
    else:
        granted_flying = False
    anns["keywords"] = kws

    raw_temp_kws = anns.get("temp_keywords")
    temp_kws = list(raw_temp_kws) if isinstance(raw_temp_kws, (list, tuple)) else []
    temp_kws.append(
        {
            "keyword": "flying",
            "source_tag": THWIP_BUFF_TAG,
            "turn_sequence": int(turn_sequence),
        }
    )
    anns["temp_keywords"] = temp_kws

    buff_entry = {
        "source_tag": THWIP_BUFF_TAG,
        "power_delta": THWIP_POWER_DELTA,
        "toughness_delta": THWIP_TOUGHNESS_DELTA,
        "granted_flying": granted_flying,
        "turn_sequence": int(turn_sequence),
    }
    raw_buffs = anns.get(THWIP_BUFF_ANNOTATION)
    buffs = list(raw_buffs) if isinstance(raw_buffs, (list, tuple)) else []
    buffs.append(buff_entry)
    anns[THWIP_BUFF_ANNOTATION] = buffs
    return buff_entry


def clear_thwip_eot_buffs(state: Any, turn_sequence: int) -> int:
    """Expire Thwip! until-end-of-turn buffs created on ``turn_sequence``."""
    target_turn = int(turn_sequence)
    cleared = 0
    for card in state.cards.values():
        ann = card.annotations if isinstance(card.annotations, Mapping) else None
        if not ann or THWIP_BUFF_ANNOTATION not in ann:
            continue
        raw_buffs = ann.get(THWIP_BUFF_ANNOTATION)
        if not isinstance(raw_buffs, list) or not raw_buffs:
            continue
        keep_buffs: list[dict[str, Any]] = []
        expired_buffs: list[Mapping[str, Any]] = []
        for entry in raw_buffs:
            if isinstance(entry, Mapping) and int(entry.get("turn_sequence", -1)) == target_turn:
                expired_buffs.append(entry)
            else:
                keep_buffs.append(dict(entry) if isinstance(entry, Mapping) else entry)
        if not expired_buffs:
            continue
        anns = _ensure_card_annotations_dict(card)
        anns[THWIP_BUFF_ANNOTATION] = keep_buffs
        for b in expired_buffs:
            anns["power_mod"] = int(anns.get("power_mod", 0) or 0) - int(
                b.get("power_delta", 0) or 0
            )
            anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) - int(
                b.get("toughness_delta", 0) or 0
            )
            cleared += 1
        mods = anns.get("pt_modifiers")
        if isinstance(mods, list):
            anns["pt_modifiers"] = [
                m
                for m in mods
                if not (
                    isinstance(m, Mapping)
                    and m.get("source_tag") == THWIP_BUFF_TAG
                    and int(m.get("turn_sequence", -1)) == target_turn
                )
            ]
        temp_kws = anns.get("temp_keywords")
        if isinstance(temp_kws, list):
            anns["temp_keywords"] = [
                k
                for k in temp_kws
                if not (
                    isinstance(k, Mapping)
                    and k.get("source_tag") == THWIP_BUFF_TAG
                    and int(k.get("turn_sequence", -1)) == target_turn
                )
            ]
        still_has_flying = any(
            isinstance(k, Mapping) and str(k.get("keyword", "")).lower() == "flying"
            for k in (anns.get("temp_keywords") or [])
        )
        if (
            any(b.get("granted_flying") for b in expired_buffs)
            and not still_has_flying
        ):
            kws = anns.get("keywords")
            if isinstance(kws, list):
                anns["keywords"] = [
                    k for k in kws if str(k).strip().lower() != "flying"
                ]
    return cleared


def build_teamwork_declaration(
    host_or_query: Any,
    actor: str,
    teamwork_refs: tuple[str, ...] | list[str] = (),
    *,
    declared: bool | None = None,
    threshold: int = TEAMWORK_THRESHOLD,
) -> Any:
    """Build a ``TeamworkDeclaration`` from candidate creature refs."""
    from ..rules.activation_costs import FixedTapCostCandidate
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    refs = tuple(str(r) for r in teamwork_refs if r)
    if declared is None:
        declared = bool(refs)
    if not declared:
        return TeamworkDeclaration(threshold=threshold, declared=False, identities=())
    identities: list[FixedTapCostCandidate] = []
    seen_ids: set[str] = set()
    for ref in refs:
        card = _card_by_object_id_or_ref(host_or_query, ref)
        if card is None:
            raise SemanticNodeError(f"Unknown teamwork creature ref: {ref}")
        oid = str(getattr(card, "object_id", "") or "")
        if oid in seen_ids:
            raise SemanticNodeError(f"Duplicate teamwork creature ref: {ref}")
        seen_ids.add(oid)
        logical_id = str(getattr(card, "logical_object_id", "") or oid)
        identities.append(
            FixedTapCostCandidate(
                object_id=oid,
                object_ref=str(getattr(card, "ref", "") or ref),
                logical_object_id=logical_id,
            )
        )
    return TeamworkDeclaration(
        threshold=threshold,
        declared=True,
        identities=tuple(identities),
    )


def legal_creatures_for_thwip(host_or_query: Any) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for player in players.values():
        for oid in player.zones.get("battlefield", ()):
            card = cards.get(oid)
            if card is not None and _is_creature(host_or_query, card):
                refs.append(str(card.ref))
    return tuple(refs)


def legal_hand_cards_for_actor(host_or_query: Any, actor: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    player = players.get(actor)
    if player is None:
        return ()
    refs: list[str] = []
    for oid in player.zones.get("hand", ()):
        card = cards.get(oid)
        if card is not None:
            refs.append(str(card.ref))
    return tuple(refs)


def legal_teamwork_creatures(host_or_query: Any, actor: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    cards = getattr(state, "cards", None) or {}
    player = players.get(actor)
    if player is None:
        return ()
    refs: list[str] = []
    for oid in player.zones.get("battlefield", ()):
        card = cards.get(oid)
        if (
            card is not None
            and not bool(getattr(card, "tapped", False))
            and _is_creature(host_or_query, card)
        ):
            refs.append(str(card.ref))
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ThwipIntent:
    actor: str
    source_ref: str
    target_ref: str
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class TimelineInquiryIntent:
    actor: str
    source_ref: str
    used_teamwork: bool = False
    teamwork_refs: tuple[str, ...] = ()
    tap_teamwork_creatures: bool = True
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class TimelineInquiryDiscardIntent:
    actor: str
    source_ref: str
    discard_ref: str
    turn_sequence: int = 0


P2_B5_24_INTENT_TYPES = (
    ThwipIntent,
    TimelineInquiryIntent,
    TimelineInquiryDiscardIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_24_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_24_OPS:
        return None
    if raw_effect.get("p2_b5_24_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_24_version for {op}")

    bound = dict(raw_effect)
    controller = str(
        getattr(item, "controller", "")
        or raw_effect.get("_actor")
        or ""
    )
    if controller:
        bound.setdefault("_actor", controller)

    src_oid = getattr(item, "source_object_id", None) or getattr(
        item, "card_object_id", None
    )
    if src_oid and "_source_ref" not in bound:
        state = _resolve_state(host)
        src_card = (getattr(state, "cards", None) or {}).get(src_oid)
        if src_card is not None:
            bound["_source_ref"] = str(getattr(src_card, "ref", "") or "")
    if "_source_ref" not in bound:
        bound["_source_ref"] = str(getattr(item, "ref", "") or "")

    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping):
        if op == THWIP_OP and "target_ref" not in bound and ctx.get("target_ref"):
            bound["target_ref"] = str(ctx["target_ref"])
        if op == TIMELINE_INQUIRY_OP:
            if "used_teamwork" not in bound and "used_teamwork" in ctx:
                bound["used_teamwork"] = bool(ctx["used_teamwork"])
            if "teamwork_refs" not in bound and ctx.get("teamwork_refs"):
                bound["teamwork_refs"] = tuple(str(r) for r in ctx["teamwork_refs"])
            if "teamwork_declaration" not in bound and ctx.get("teamwork_declaration") is not None:
                bound["teamwork_declaration"] = ctx["teamwork_declaration"]
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_thwip(sink: Any, intent: ThwipIntent) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    target = _card_by_object_id_or_ref(sink, intent.target_ref)
    if target is None or getattr(target, "zone", None) != "battlefield" or not _is_creature(sink, target):
        details = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "resolved": False,
            "reason": "no_legal_target",
            "power_delta": 0,
            "toughness_delta": 0,
            "granted_flying": False,
            "is_spider": False,
            "life_gained": 0,
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            THWIP_EVENT,
            f"{THWIP_NAME}: target no longer legal on battlefield",
            details,
        )
        return actor, details

    buff = _apply_thwip_buff(target, intent.turn_sequence)
    is_spider = _is_spider(sink, target)
    life_gained = 0
    if is_spider:
        players = getattr(state, "players", None) or {}
        player = players.get(actor)
        if player is not None:
            player.life = int(getattr(player, "life", 0)) + THWIP_SPIDER_LIFE_GAIN
            life_gained = THWIP_SPIDER_LIFE_GAIN

    details = {
        "source_ref": intent.source_ref,
        "target_ref": str(getattr(target, "ref", "") or intent.target_ref),
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "resolved": True,
        "power_delta": THWIP_POWER_DELTA,
        "toughness_delta": THWIP_TOUGHNESS_DELTA,
        "granted_flying": bool(buff["granted_flying"]),
        "is_spider": is_spider,
        "life_gained": life_gained,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        THWIP_EVENT,
        (
            f"{THWIP_NAME}: {getattr(target, 'printed_name', target.ref)} gets +2/+2 "
            f"and flying until end of turn"
            + (f"; Spider bonus gained {life_gained} life" if life_gained else "")
        ),
        details,
    )
    return actor, details


def _execute_timeline_inquiry(
    sink: Any, intent: TimelineInquiryIntent
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    players = getattr(state, "players", None) or {}
    player = players.get(actor)
    if player is None:
        raise SemanticNodeError(f"Unknown actor seat for {TIMELINE_INQUIRY_NAME}: {actor}")

    tapped_refs: list[str] = []
    used_teamwork = bool(intent.used_teamwork)
    if used_teamwork and intent.teamwork_refs:
        decl = build_teamwork_declaration(
            sink,
            actor,
            intent.teamwork_refs,
            declared=True,
            threshold=TEAMWORK_THRESHOLD,
        )
        source_card = _card_by_object_id_or_ref(sink, intent.source_ref)
        cards_by_id = getattr(state, "cards", None) or {}
        if intent.tap_teamwork_creatures:
            total_power = 0
            selected_cards: list[Any] = []
            for ident in decl.identities:
                c = cards_by_id.get(ident.object_id)
                if c is None or getattr(c, "zone", None) != "battlefield" or getattr(c, "controller", None) != actor:
                    raise SemanticNodeError(f"Teamwork creature unavailable: {ident.object_ref}")
                if source_card is not None and c.object_id == source_card.object_id:
                    raise SemanticNodeError("Cannot tap spell source for teamwork")
                if bool(getattr(c, "tapped", False)):
                    raise SemanticNodeError(f"Teamwork creature already tapped: {ident.object_ref}")
                if not _is_creature(sink, c):
                    raise SemanticNodeError(f"Teamwork object is not a creature: {ident.object_ref}")
                total_power += _creature_power(sink, c)
                selected_cards.append(c)
            if total_power < decl.threshold:
                raise SemanticNodeError(
                    f"Insufficient total power for teamwork ({total_power} < {decl.threshold})"
                )
            for c in selected_cards:
                c.tapped = True
                tapped_refs.append(str(getattr(c, "ref", "") or c.object_id))

    drawn_refs: list[str] = []
    library = player.zones.setdefault("library", [])
    hand = player.zones.setdefault("hand", [])
    cards = getattr(state, "cards", None) or {}
    for _ in range(TIMELINE_INQUIRY_DRAW_COUNT):
        if not library:
            break
        oid = library.pop(0)
        card = cards.get(oid)
        if card is not None:
            card.zone = "hand"
            card.controller = actor
            if oid not in hand:
                hand.append(oid)
            drawn_refs.append(str(getattr(card, "ref", "") or oid))

    details = {
        "source_ref": intent.source_ref,
        "used_teamwork": used_teamwork,
        "tapped_teamwork_refs": tapped_refs,
        "drawn_count": len(drawn_refs),
        "drawn_refs": drawn_refs,
        "requires_discard": not used_teamwork,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        TIMELINE_INQUIRY_EVENT,
        (
            f"{TIMELINE_INQUIRY_NAME}: drew {len(drawn_refs)} card(s)"
            + (" (cast using teamwork; no discard)" if used_teamwork else " (must discard 1 card)")
        ),
        details,
    )
    return actor, details


def _execute_timeline_inquiry_discard(
    sink: Any, intent: TimelineInquiryDiscardIntent
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.actor
    card = _card_by_object_id_or_ref(sink, intent.discard_ref)
    if card is None or getattr(card, "zone", None) != "hand" or getattr(card, "controller", None) != actor:
        details = {
            "source_ref": intent.source_ref,
            "discard_ref": intent.discard_ref,
            "discarded": False,
            "reason": "card_not_in_hand",
            "turn_sequence": intent.turn_sequence,
        }
        _log_event(
            sink,
            actor,
            TIMELINE_INQUIRY_DISCARD_EVENT,
            f"{TIMELINE_INQUIRY_NAME}: no card discarded (not in hand)",
            details,
        )
        return actor, details

    owner = str(getattr(card, "owner", "") or actor)
    _move_card_zone_fallback(sink, card, "graveyard", owner=owner)
    details = {
        "source_ref": intent.source_ref,
        "discard_ref": str(getattr(card, "ref", "") or intent.discard_ref),
        "discard_object_id": str(getattr(card, "object_id", "") or ""),
        "discarded": True,
        "turn_sequence": intent.turn_sequence,
    }
    _log_event(
        sink,
        actor,
        TIMELINE_INQUIRY_DISCARD_EVENT,
        f"{TIMELINE_INQUIRY_NAME}: discarded {getattr(card, 'printed_name', card.ref)}",
        details,
    )
    return actor, details


def execute_p2_b5_24_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, ThwipIntent):
        return _execute_thwip(sink, intent)
    if isinstance(intent, TimelineInquiryIntent):
        return _execute_timeline_inquiry(sink, intent)
    if isinstance(intent, TimelineInquiryDiscardIntent):
        return _execute_timeline_inquiry_discard(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b5_24 intent: {type(intent).__name__}")
