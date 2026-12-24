"""Stage B semantic runtime for P2 Bundle ``p2-b3-30`` (``p2-sb-90``).

Cards wired end-to-end:
1. Kayla's Music Box (``8110f15d-82db-4299-a959-09c22475daec``)
   - ``{2}`` Legendary Artifact
   - Ability 0: ``{W}, {T}: Look at the top card of your library, then exile it
     face down. (You may look at it any time.)``
   - Ability 1: ``{T}: Until end of turn, you may play cards you own exiled
     with Kayla's Music Box.``
   - Linked abilities (CR 607.2a): cards exiled are linked to the source's
     ``logical_object_id``. If Kayla's Music Box leaves and re-enters the
     battlefield, it gets a new ``logical_object_id`` and cannot grant play
     permission for cards exiled by its previous incarnation.
   - Hidden information (CR 406.3): exiled cards are face down; only the
     exiling owner may look at them, and public event logs omit card identity.

2. Muzzio, Visionary Architect (``fc2768a5-621b-48de-9160-4dbaeddb3de1``)
   - ``{1}{U}{U}`` Legendary Creature — Human Artificer (1/3)
   - ``{3}{U}, {T}: Look at the top X cards of your library, where X is the
     greatest mana value among artifacts you control. You may put an artifact
     card from among them onto the battlefield. Put the rest on the bottom of
     your library in any order.``
   - X is determined strictly on resolution (CR 608.2g).
   - Hidden information: opponents never see the looked-at cards or bottom order.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping, Sequence

from ..errors import GameRuleError

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

KAYLA_ORACLE_ID = "8110f15d-82db-4299-a959-09c22475daec"
KAYLA_NAME = "Kayla's Music Box"
KAYLA_EXILE_TOP_TEMPLATE_ID = "p2-b3-30-kaylas-music-box-exile-top-v1"
KAYLA_EXILE_TOP_CAPABILITY = "activation.kaylas_music_box.exile_top_face_down"
KAYLA_EXILE_TOP_OP = "p2_b3_30_kayla_exile_top"
KAYLA_EXILE_TOP_DEPS: tuple[str, ...] = (
    KAYLA_EXILE_TOP_CAPABILITY,
    "permanent.tap.effect",
)

KAYLA_GRANT_PLAY_TEMPLATE_ID = "p2-b3-30-kaylas-music-box-grant-play-v1"
KAYLA_GRANT_PLAY_CAPABILITY = "activation.kaylas_music_box.grant_play_exiled"
KAYLA_GRANT_PLAY_OP = "p2_b3_30_kayla_grant_play"
KAYLA_GRANT_PLAY_DEPS: tuple[str, ...] = (
    KAYLA_GRANT_PLAY_CAPABILITY,
    "permanent.tap.effect",
)

MUZZIO_ORACLE_ID = "fc2768a5-621b-48de-9160-4dbaeddb3de1"
MUZZIO_NAME = "Muzzio, Visionary Architect"
MUZZIO_TEMPLATE_ID = "p2-b3-30-muzzio-look-x-artifact-v1"
MUZZIO_CAPABILITY = "activation.muzzio.look_x_put_artifact"
MUZZIO_OP = "p2_b3_30_muzzio_look_x"
MUZZIO_HANDLER_ID = "choice.p2_b3_30.muzzio-look-x.v1"
MUZZIO_DEPS: tuple[str, ...] = (
    MUZZIO_CAPABILITY,
    "permanent.tap.effect",
)

P2_B3_30_OPS: frozenset[str] = frozenset({
    KAYLA_EXILE_TOP_OP,
    KAYLA_GRANT_PLAY_OP,
    MUZZIO_OP,
})

_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


# ---------------------------------------------------------------------------
# Card characteristic & mana helpers
# ---------------------------------------------------------------------------


def _lookup_record(host: Any, card: Any) -> Any | None:
    card_db = getattr(host, "card_db", None)
    if card_db is None or getattr(card, "is_token", False):
        return None
    oid = getattr(card, "oracle_id", None)
    if oid and hasattr(card_db, "lookup_by_oracle_id"):
        try:
            rec = card_db.lookup_by_oracle_id(str(oid))
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if name and hasattr(card_db, "lookup"):
        try:
            return card_db.lookup(str(name))
        except Exception:
            return None
    return None


def _card_types(host: Any, card: Any) -> set[str]:
    """Return casefolded card types for a card object."""
    from ..characteristic_evaluation import type_parts

    public_query = getattr(host, "_public_object_query_result", None)
    if callable(public_query) and getattr(card, "zone", None) == "battlefield":
        try:
            result = public_query(card)
            types = getattr(result, "types", None)
            if types is not None:
                return {str(t).casefold() for t in types if t}
        except Exception:
            pass
    chars = getattr(card, "characteristics", None) or {}
    if isinstance(chars, Mapping):
        raw_types = chars.get("types")
        if raw_types:
            return {str(t).casefold() for t in raw_types if t}
        tl = str(chars.get("type_line") or "")
        if tl:
            types, _, _ = type_parts(tl)
            return {str(t).casefold() for t in types if t}
    rec = _lookup_record(host, card)
    if rec is not None:
        tl = str(getattr(rec, "type_line", "") or "")
        if tl:
            types, _, _ = type_parts(tl)
            return {str(t).casefold() for t in types if t}
    return set()


def card_is_artifact(host: Any, card: Any) -> bool:
    """Return True if ``card`` has the Artifact card type."""
    return "artifact" in _card_types(host, card)


def _mana_value_from_cost(mana_cost: str | None) -> int:
    if not mana_cost:
        return 0
    total = 0
    for token in _MANA_SYMBOL_RE.findall(str(mana_cost)):
        sym = token.strip().upper()
        if not sym or sym == "X":
            continue
        if sym.isdigit():
            total += int(sym)
        elif "/" in sym:
            parts = sym.split("/")
            nums = [int(p) for p in parts if p.isdigit()]
            total += max(nums) if nums else 1
        else:
            total += 1
    return total


def card_mana_value(host: Any, card: Any) -> int:
    """Return the non-negative integer mana value (CR 202.3) of ``card``."""
    chars = getattr(card, "characteristics", None) or {}
    if isinstance(chars, Mapping):
        for key in ("mana_value", "cmc"):
            val = chars.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return max(0, int(val))
        mc = chars.get("mana_cost")
        if isinstance(mc, str) and mc:
            return _mana_value_from_cost(mc)
    rec = _lookup_record(host, card)
    if rec is not None:
        for attr in ("mana_value", "cmc"):
            val = getattr(rec, attr, None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return max(0, int(val))
        mc = getattr(rec, "mana_cost", None)
        if isinstance(mc, str) and mc:
            return _mana_value_from_cost(mc)
    return 0


def greatest_artifact_mana_value(host: Any, controller: str) -> int:
    """Return the greatest mana value among non-phased-out artifacts controlled by ``controller``.

    Returns ``0`` if ``controller`` controls no artifacts.
    """
    best = 0
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out:
            continue
        if card.controller != controller:
            continue
        if card_is_artifact(host, card):
            mv = card_mana_value(host, card)
            if mv > best:
                best = mv
    return best


def _find_card_by_ref(state: Any, ref: str) -> Any | None:
    return next((c for c in state.cards.values() if c.ref == ref), None)


def _current_turn(state: Any) -> int:
    return int(getattr(state, "turn_sequence", 0) or getattr(state, "turn_number", 0) or 0)


def _spend_mana_from_pool(player: Any, required: Mapping[str, int]) -> None:
    """Deduct ``required`` mana symbols from ``player.mana_pool`` (fail-closed)."""
    pool = getattr(player, "mana_pool", None)
    if not isinstance(pool, dict):
        raise GameRuleError("Player has no mana pool available to pay activation cost")
    # Check colored pips first.
    colored_needed = {k: v for k, v in required.items() if k != "GENERIC" and v > 0}
    generic_needed = int(required.get("GENERIC", 0) or 0)
    working = dict(pool)
    for color, amt in colored_needed.items():
        have = int(working.get(color, 0) or 0)
        if have < amt:
            raise GameRuleError(f"Insufficient {color} mana to pay activation cost (need {amt}, have {have})")
        working[color] = have - amt
    if generic_needed > 0:
        for color in ("C", "W", "U", "B", "R", "G"):
            if generic_needed <= 0:
                break
            have = int(working.get(color, 0) or 0)
            take = min(have, generic_needed)
            if take > 0:
                working[color] = have - take
                generic_needed -= take
        if generic_needed > 0:
            raise GameRuleError(f"Insufficient mana to pay generic activation cost ({generic_needed} remaining)")
    pool.clear()
    pool.update(working)


def _validate_tap_source(engine: Any, seat: str, source_ref: str, *, card_name: str, check_summoning_sickness: bool = False) -> Any:
    if getattr(engine.state, "priority_player", None) not in (None, seat):
        raise GameRuleError(f"{seat} does not have priority to activate {card_name}")
    card = _find_card_by_ref(engine.state, source_ref)
    if card is None:
        raise GameRuleError(f"{card_name} source {source_ref!r} not found")
    if card.zone != "battlefield" or card.phased_out:
        raise GameRuleError(f"{card_name} must be on the battlefield and not phased out")
    if card.controller != seat:
        raise GameRuleError(f"{seat} does not control {card_name}")
    if card.tapped:
        raise GameRuleError(f"{card_name} is already tapped")
    if check_summoning_sickness and card_is_artifact(engine, card) is False or check_summoning_sickness:
        if "creature" in _card_types(engine, card):
            sickness_fn = getattr(engine, "_has_summoning_sickness", None)
            if callable(sickness_fn) and sickness_fn(card):
                raise GameRuleError(f"{card_name} has summoning sickness and cannot activate a tap ability")
    return card


def _push_activated_stack_item(
    engine: Any,
    seat: str,
    source_card: Any,
    *,
    op: str,
    label: str,
    semantic_key: str | None = None,
) -> Any:
    from ..entity_models import StackItem

    next_id_fn = getattr(engine, "_next_stack_id", None)
    if callable(next_id_fn):
        stack_id = next_id_fn()
    else:
        stack_id = len(engine.state.stack) + 1
    stack_ref = f"stack:{stack_id}"
    src_lid = str(getattr(source_card, "logical_object_id", "") or source_card.object_id)
    item = StackItem(
        ref=stack_ref,
        stack_id=stack_id,
        label=label,
        kind="activated_ability",
        controller=seat,
        source_object_id=source_card.object_id,
        semantic_key=semantic_key or f"{op}:v1",
        context={
            "event": "activate",
            "op": op,
            "source_ref": source_card.ref,
            "source_logical_object_id": src_lid,
        },
    )
    engine.state.stack.append(item)
    engine._log(
        seat,
        "ability.activate",
        f"{seat} activated {label}.",
        {"source": source_card.ref, "stack_item": stack_ref, "op": op},
        importance=1,
        changed_objects=[source_card.object_id],
        changed_players=[seat],
    )
    return item


# ---------------------------------------------------------------------------
# Linked exile & privacy query helpers (Kayla's Music Box)
# ---------------------------------------------------------------------------


def kayla_exiled_cards_for_source(
    state: Any,
    owner: str,
    source_logical_object_id: str,
) -> tuple[Any, ...]:
    """Return all cards currently in exile owned by ``owner`` and linked to ``source_logical_object_id``."""
    return tuple(
        sorted(
            (
                card
                for card in state.cards.values()
                if card.zone == "exile"
                and card.owner == owner
                and card.annotations.get("exiled_with_source_logical_id") == source_logical_object_id
            ),
            key=lambda c: c.ref,
        )
    )


def kayla_playable_exiled_cards(
    state: Any,
    seat: str,
    *,
    current_turn: int | None = None,
) -> tuple[Any, ...]:
    """Return exiled cards ``seat`` currently has permission to play via Kayla's Music Box."""
    turn = _current_turn(state) if current_turn is None else current_turn
    return tuple(
        sorted(
            (
                card
                for card in state.cards.values()
                if card.zone == "exile"
                and card.owner == seat
                and card.annotations.get("kayla_play_permission_seat") == seat
                and card.annotations.get("kayla_play_permission_turn") == turn
                and card.annotations.get("kayla_play_permission_duration") == "until_end_of_turn"
            ),
            key=lambda c: c.ref,
        )
    )


def kayla_can_view_face_down(card: Any, viewer_seat: str) -> bool:
    """Return True iff ``viewer_seat`` may look at a card exiled face down by Kayla's Music Box."""
    if not getattr(card, "face_down", False):
        return True
    viewers = card.annotations.get("exiled_face_down_viewers") or ()
    return viewer_seat in viewers


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class KaylaExileTopIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    reason: str = KAYLA_NAME


@dataclass(frozen=True, slots=True)
class KaylaGrantPlayIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    reason: str = KAYLA_NAME


@dataclass(frozen=True, slots=True)
class MuzzioLookXIntent:
    actor: str
    stack_ref: str
    x_value: int
    looked_at_refs: tuple[str, ...]
    selected_artifact_ref: str | None = None
    bottom_order: tuple[str, ...] = ()
    reason: str = MUZZIO_NAME


P2_B3_30_INTENT_TYPES = (
    KaylaExileTopIntent,
    KaylaGrantPlayIntent,
    MuzzioLookXIntent,
)


# ---------------------------------------------------------------------------
# Activation helpers
# ---------------------------------------------------------------------------


def activate_kayla_exile_top(
    engine: Any,
    seat: str,
    source_ref: str,
    *,
    pay_mana: bool = True,
    reason: str = KAYLA_NAME,
) -> Any:
    """Activate Kayla's Music Box's ``{W}, {T}`` ability."""
    from ..tap_state import set_permanent_tapped

    card = _validate_tap_source(engine, seat, source_ref, card_name=KAYLA_NAME)
    if pay_mana:
        _spend_mana_from_pool(engine.state.players[seat], {"W": 1})
    set_permanent_tapped(
        engine,
        card.ref,
        actor=seat,
        tapped=True,
        reason=reason,
        logical_object_id=card.logical_object_id,
    )
    return _push_activated_stack_item(
        engine,
        seat,
        card,
        op=KAYLA_EXILE_TOP_OP,
        label=f"{KAYLA_NAME}: Exile top card face down",
    )


def activate_kayla_grant_play(
    engine: Any,
    seat: str,
    source_ref: str,
    *,
    reason: str = KAYLA_NAME,
) -> Any:
    """Activate Kayla's Music Box's ``{T}`` ability."""
    from ..tap_state import set_permanent_tapped

    card = _validate_tap_source(engine, seat, source_ref, card_name=KAYLA_NAME)
    set_permanent_tapped(
        engine,
        card.ref,
        actor=seat,
        tapped=True,
        reason=reason,
        logical_object_id=card.logical_object_id,
    )
    return _push_activated_stack_item(
        engine,
        seat,
        card,
        op=KAYLA_GRANT_PLAY_OP,
        label=f"{KAYLA_NAME}: Play exiled cards until end of turn",
    )


def activate_muzzio_look_x(
    engine: Any,
    seat: str,
    source_ref: str,
    *,
    pay_mana: bool = True,
    reason: str = MUZZIO_NAME,
) -> Any:
    """Activate Muzzio, Visionary Architect's ``{3}{U}, {T}`` ability."""
    from ..tap_state import set_permanent_tapped

    card = _validate_tap_source(
        engine,
        seat,
        source_ref,
        card_name=MUZZIO_NAME,
        check_summoning_sickness=True,
    )
    if pay_mana:
        _spend_mana_from_pool(engine.state.players[seat], {"GENERIC": 3, "U": 1})
    set_permanent_tapped(
        engine,
        card.ref,
        actor=seat,
        tapped=True,
        reason=reason,
        logical_object_id=card.logical_object_id,
    )
    return _push_activated_stack_item(
        engine,
        seat,
        card,
        op=MUZZIO_OP,
        label=f"{MUZZIO_NAME}: Look at top X cards",
    )


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------


def _resolve_source_ids(host: Any, item: Any) -> tuple[str, str]:
    src_oid = str(getattr(item, "source_object_id", None) or getattr(item, "card_object_id", None) or "")
    src_lid = ""
    ctx = getattr(item, "context", None)
    if isinstance(ctx, Mapping):
        src_lid = str(ctx.get("source_logical_object_id") or "")
    if src_oid and not src_lid:
        src_card = host.state.cards.get(src_oid)
        if src_card is not None:
            src_lid = str(getattr(src_card, "logical_object_id", "") or src_oid)
    if not src_lid:
        src_lid = src_oid
    return src_oid, src_lid


def bind_p2_b3_30_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> Any | None:
    """Bind ``p2_b3_30_*`` raw effects from a resolving StackItem to intents or choice effects."""
    op = raw_effect.get("op")
    actor = str(item.controller)
    stack_ref = str(item.ref)

    if op == KAYLA_EXILE_TOP_OP:
        src_oid, src_lid = _resolve_source_ids(host, item)
        return KaylaExileTopIntent(
            actor=actor,
            stack_ref=stack_ref,
            source_object_id=src_oid,
            source_logical_object_id=src_lid,
            reason=KAYLA_NAME,
        )

    if op == KAYLA_GRANT_PLAY_OP:
        src_oid, src_lid = _resolve_source_ids(host, item)
        return KaylaGrantPlayIntent(
            actor=actor,
            stack_ref=stack_ref,
            source_object_id=src_oid,
            source_logical_object_id=src_lid,
            reason=KAYLA_NAME,
        )

    if op == MUZZIO_OP:
        x_value = greatest_artifact_mana_value(host, actor)
        player = host.state.players.get(actor)
        library = list(player.zones.get("library", ())) if player is not None else []
        top_ids = library[-x_value:] if x_value > 0 and library else []
        # Top-to-bottom order for presentation
        looked_at_refs = tuple(
            host.state.cards[oid].ref
            for oid in reversed(top_ids)
            if oid in host.state.cards
        )
        artifact_refs = tuple(
            host.state.cards[oid].ref
            for oid in reversed(top_ids)
            if oid in host.state.cards and card_is_artifact(host, host.state.cards[oid])
        )
        # If no cards to look at, resolve immediately as a clean no-op intent.
        if not looked_at_refs:
            return MuzzioLookXIntent(
                actor=actor,
                stack_ref=stack_ref,
                x_value=x_value,
                looked_at_refs=(),
                selected_artifact_ref=None,
                bottom_order=(),
                reason=MUZZIO_NAME,
            )
        return {
            "op": MUZZIO_OP,
            "p2_b3_30_version": 1,
            "player": actor,
            "controller": actor,
            "stack_ref": stack_ref,
            "x_value": x_value,
            "looked_at_refs": looked_at_refs,
            "artifact_refs": artifact_refs,
        }

    return None


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------


def execute_kayla_exile_top_intent(
    sink: Any,
    intent: KaylaExileTopIntent,
) -> dict[str, Any]:
    """Exile the top card of ``intent.actor``'s library face down, linked to this incarnation."""
    player = sink.state.players.get(intent.actor)
    if player is None or not player.in_game:
        return {"exiled": None, "reason": "player_not_in_game"}

    library = player.zones.get("library", [])
    if not library:
        sink._log(
            intent.actor,
            "kaylas_music_box.library_empty",
            f"{KAYLA_NAME}: {intent.actor}'s library is empty; nothing exiled.",
            {"controller": intent.actor, "source": intent.source_logical_object_id},
            importance=1,
            changed_players=[intent.actor],
        )
        return {"exiled": None, "reason": "library_empty"}

    top_oid = library[-1]
    top_card = sink.move_card(top_oid, "exile", reason=intent.reason, log=False)

    # Mark face down and link strictly to this permanent's logical_object_id (CR 406.3 / 607.2a).
    top_card.face_down = True
    top_card.annotations["exiled_with_source_logical_id"] = intent.source_logical_object_id
    top_card.annotations["exiled_with_source_name"] = KAYLA_NAME
    top_card.annotations["exiled_face_down_viewers"] = [intent.actor]
    top_card.annotations["exiled_by_seat"] = intent.actor

    # Public log intentionally omits card printed_name / oracle_id to preserve hidden info.
    sink._log(
        intent.actor,
        "zone.exile_face_down",
        f"{intent.actor} exiled the top card of their library face down ({KAYLA_NAME}).",
        {
            "controller": intent.actor,
            "source_logical_object_id": intent.source_logical_object_id,
            "face_down": True,
            "object_ref": top_card.ref,
            "reason": intent.reason,
        },
        importance=1,
        changed_objects=[top_oid],
        changed_players=[intent.actor],
    )
    return {
        "exiled": top_card.ref,
        "face_down": True,
        "source_logical_object_id": intent.source_logical_object_id,
    }


def execute_kayla_grant_play_intent(
    sink: Any,
    intent: KaylaGrantPlayIntent,
) -> dict[str, Any]:
    """Until end of turn, grant ``intent.actor`` permission to play cards they own exiled with this Kayla's Music Box."""
    player = sink.state.players.get(intent.actor)
    if player is None or not player.in_game:
        return {"granted": (), "reason": "player_not_in_game"}

    turn = _current_turn(sink.state)
    linked = kayla_exiled_cards_for_source(sink.state, intent.actor, intent.source_logical_object_id)
    granted_refs: list[str] = []
    changed_oids: list[str] = []

    for card in linked:
        card.annotations["kayla_play_permission_seat"] = intent.actor
        card.annotations["kayla_play_permission_turn"] = turn
        card.annotations["kayla_play_permission_source_lid"] = intent.source_logical_object_id
        card.annotations["kayla_play_permission_duration"] = "until_end_of_turn"
        granted_refs.append(card.ref)
        changed_oids.append(card.object_id)

    sink._log(
        intent.actor,
        "effect.grant_play_exiled",
        f"{intent.actor} may play {len(granted_refs)} card(s) exiled with {KAYLA_NAME} until end of turn.",
        {
            "controller": intent.actor,
            "source_logical_object_id": intent.source_logical_object_id,
            "count": len(granted_refs),
            "turn": turn,
            "duration": "until_end_of_turn",
            "reason": intent.reason,
        },
        importance=1,
        changed_objects=changed_oids,
        changed_players=[intent.actor],
    )
    return {
        "granted": tuple(granted_refs),
        "turn": turn,
        "duration": "until_end_of_turn",
    }


def execute_muzzio_look_x_intent(
    sink: Any,
    intent: MuzzioLookXIntent,
) -> dict[str, Any]:
    """Execute Muzzio's resolution: optionally put one artifact onto the battlefield, rest on bottom in chosen order."""
    player = sink.state.players.get(intent.actor)
    if player is None or not player.in_game:
        return {"put_on_battlefield": None, "bottom_refs": (), "x_value": intent.x_value}

    if not intent.looked_at_refs:
        sink._log(
            intent.actor,
            "library.look_empty",
            f"{MUZZIO_NAME}: X={intent.x_value}; no cards looked at.",
            {"controller": intent.actor, "x_value": intent.x_value, "reason": intent.reason},
            importance=1,
            changed_players=[intent.actor],
        )
        return {"put_on_battlefield": None, "bottom_refs": (), "x_value": intent.x_value}

    looked_cards: list[Any] = []
    for ref in intent.looked_at_refs:
        card = _find_card_by_ref(sink.state, ref)
        if card is None or card.zone != "library" or card.owner != intent.actor:
            raise ValueError(f"{MUZZIO_NAME}: looked-at card {ref!r} is no longer in {intent.actor}'s library")
        looked_cards.append(card)

    looked_set = {c.ref for c in looked_cards}
    selected = intent.selected_artifact_ref
    if selected is not None:
        if selected not in looked_set:
            raise ValueError(f"{MUZZIO_NAME}: selected card {selected!r} was not among the looked-at cards")
        sel_card = _find_card_by_ref(sink.state, selected)
        if sel_card is None or not card_is_artifact(sink, sel_card):
            raise ValueError(f"{MUZZIO_NAME}: selected card {selected!r} is not an artifact card")
        expected_remaining = looked_set - {selected}
    else:
        sel_card = None
        expected_remaining = looked_set

    if intent.bottom_order:
        bottom_order = tuple(intent.bottom_order)
    else:
        # Deterministic fallback order preserving non-selected looked-at sequence.
        bottom_order = tuple(ref for ref in intent.looked_at_refs if ref in expected_remaining)

    if len(bottom_order) != len(expected_remaining) or set(bottom_order) != expected_remaining:
        raise ValueError(
            f"{MUZZIO_NAME}: bottom_order must be an exact permutation of remaining looked-at cards"
        )

    # Remove all looked-at cards from library first while keeping untouched cards in order.
    library = player.zones["library"]
    looked_oids = {c.object_id for c in looked_cards}
    remaining_library = [oid for oid in library if oid not in looked_oids]

    # Put selected artifact card onto the battlefield under actor's control.
    put_ref: str | None = None
    changed_oids: list[str] = []
    if sel_card is not None:
        sel_card = sink.move_card(
            sel_card.object_id,
            "battlefield",
            controller=intent.actor,
            reason=intent.reason,
        )
        put_ref = sel_card.ref
        changed_oids.append(sel_card.object_id)

    # Put the rest on the bottom of library in chosen order (index 0 = very bottom).
    bottom_oids: list[str] = []
    for ref in bottom_order:
        card = _find_card_by_ref(sink.state, ref)
        if card is not None:
            bottom_oids.append(card.object_id)
            changed_oids.append(card.object_id)

    player.zones["library"] = bottom_oids + remaining_library

    # Public log reveals only the artifact put onto the battlefield and counts (hidden info safe).
    sink._log(
        intent.actor,
        "muzzio.look_x_resolved",
        f"{MUZZIO_NAME}: {intent.actor} looked at top {len(looked_cards)} card(s), "
        f"put {1 if put_ref else 0} artifact onto the battlefield, and put {len(bottom_oids)} on the bottom.",
        {
            "controller": intent.actor,
            "x_value": intent.x_value,
            "looked_count": len(looked_cards),
            "put_on_battlefield": put_ref,
            "bottom_count": len(bottom_oids),
            "reason": intent.reason,
        },
        importance=1,
        changed_objects=changed_oids,
        changed_players=[intent.actor],
    )
    return {
        "put_on_battlefield": put_ref,
        "bottom_refs": bottom_order,
        "x_value": intent.x_value,
    }


def execute_p2_b3_30_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, KaylaExileTopIntent):
        return execute_kayla_exile_top_intent(sink, intent)
    if isinstance(intent, KaylaGrantPlayIntent):
        return execute_kayla_grant_play_intent(sink, intent)
    if isinstance(intent, MuzzioLookXIntent):
        return execute_muzzio_look_x_intent(sink, intent)
    raise TypeError(f"Unsupported p2-b3-30 intent: {type(intent).__name__}")


P2_B3_30_HANDLERS: tuple[Any, ...] = ()
