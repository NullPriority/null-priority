"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-264`` (``p2-b6-24``).

Cards covered:
1. Rooftop Bypass (``ba0d177f-c8e9-4db3-b5cf-40ed2b63e111``)
   - ``Whenever one or more nontoken creatures you control deal combat damage
     to a player, create a 1/1 black Assassin creature token with menace.``

2. Afterlife Insurance (``05501e88-d4c3-4474-92a9-c02ab15b107b``)
   - ``Creatures you control gain afterlife 1 until end of turn. Draw a card.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

ROOFTOP_BYPASS_ORACLE_ID = "ba0d177f-c8e9-4db3-b5cf-40ed2b63e111"
ROOFTOP_BYPASS_NAME = "Rooftop Bypass"
ROOFTOP_BYPASS_TEMPLATE_ID = "p2-b6-24-rooftop-bypass-v1"
ROOFTOP_BYPASS_OP = "p2_b6_24_rooftop_bypass"
ROOFTOP_BYPASS_HANDLER_ID = "choice.p2_b6_24.rooftop_bypass.v1"
ROOFTOP_BYPASS_CAPABILITY = (
    "triggered.rooftop_bypass.nontoken_combat_damage_create_assassin_token"
)
ROOFTOP_BYPASS_EVENT = "p2.b6_24.rooftop_bypass.resolved"

AFTERLIFE_INSURANCE_ORACLE_ID = "05501e88-d4c3-4474-92a9-c02ab15b107b"
AFTERLIFE_INSURANCE_NAME = "Afterlife Insurance"
AFTERLIFE_INSURANCE_TEMPLATE_ID = "p2-b6-24-afterlife-insurance-v1"
AFTERLIFE_INSURANCE_OP = "p2_b6_24_afterlife_insurance"
AFTERLIFE_INSURANCE_HANDLER_ID = "choice.p2_b6_24.afterlife_insurance.v1"
AFTERLIFE_INSURANCE_CAPABILITY = (
    "spell.afterlife_insurance.grant_afterlife_1_and_draw"
)
AFTERLIFE_INSURANCE_EVENT = "p2.b6_24.afterlife_insurance.resolved"
AFTERLIFE_INSURANCE_TOKEN_EVENT = "p2.b6_24.afterlife_insurance.token_created"
AFTERLIFE_INSURANCE_ANNOTATION = "p2_b6_24_afterlife_insurance"
AFTERLIFE_INSURANCE_STATS_KEY = "p2_b6_24_afterlife_insurance_grants"

P2_B6_24_ORACLE_IDS: dict[str, str] = {
    ROOFTOP_BYPASS_NAME: ROOFTOP_BYPASS_ORACLE_ID,
    AFTERLIFE_INSURANCE_NAME: AFTERLIFE_INSURANCE_ORACLE_ID,
}

P2_B6_24_OPS: frozenset[str] = frozenset(
    {
        ROOFTOP_BYPASS_OP,
        AFTERLIFE_INSURANCE_OP,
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


def _card_by_object_id_or_ref(host_or_query: Any, ident: str) -> Any | None:
    if not ident:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ident in cards:
        return cards[ident]
    return _card_by_ref(host_or_query, ident)


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    card_db = getattr(host_or_query, "card_db", None)
    if card_db is None:
        return None
    oracle_id = getattr(card, "oracle_id", None)
    if oracle_id and callable(getattr(card_db, "by_oracle_id", None)):
        rec = card_db.by_oracle_id(oracle_id)
        if rec is not None:
            return rec
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    if card is None:
        return False
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        ann_types = annotations.get("types")
        if isinstance(ann_types, (list, tuple, set, frozenset)):
            if any(str(t).lower() == "creature" for t in ann_types):
                return True
        tok_def = annotations.get("token_definition")
        if isinstance(tok_def, Mapping):
            t_types = tok_def.get("types")
            if isinstance(t_types, (list, tuple, set, frozenset)):
                if any(str(t).lower() == "creature" for t in t_types):
                    return True
    rec = _card_record_for(host_or_query, card)
    type_line = getattr(rec, "type_line", "") if rec is not None else ""
    if type_line:
        types, _subtypes, _supertypes = type_parts(type_line)
        return "creature" in types
    return False


def _is_token_card(card: Any) -> bool:
    if card is None:
        return False
    if bool(getattr(card, "is_token", False)):
        return True
    annotations = getattr(card, "annotations", None)
    if isinstance(annotations, Mapping):
        if bool(annotations.get("is_token", False)):
            return True
        if isinstance(annotations.get("token_definition"), Mapping):
            return True
    return False


def _next_token_ids(state: Any, prefix: str) -> tuple[str, str]:
    cards = getattr(state, "cards", None) or {}
    idx = 1
    while True:
        oid = f"{prefix}_{idx}"
        ref = f"tok_{prefix}_{idx}"
        if oid not in cards and not any(
            getattr(c, "ref", None) == ref for c in cards.values()
        ):
            return oid, ref
        idx += 1


def _create_token_instance(
    sink: Any,
    controller: str,
    *,
    name: str,
    power: int,
    toughness: int,
    colors: tuple[str, ...],
    subtypes: tuple[str, ...],
    keywords: tuple[str, ...],
    source_ref: str,
    prefix: str,
) -> Any:
    from ..model import CardInstance

    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink)
    oid, ref = _next_token_ids(state, prefix)
    token_def = {
        "name": name,
        "types": ["creature"],
        "subtypes": list(subtypes),
        "colors": list(colors),
        "power": power,
        "toughness": toughness,
        "keywords": list(keywords),
        "is_token": True,
    }
    token = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=f"token:{prefix}:{name.lower()}",
        printed_name=name,
        marked_damage=0,
        annotations={
            "is_token": True,
            "token_definition": token_def,
            "types": ["creature"],
            "subtypes": list(subtypes),
            "colors": list(colors),
            "power": power,
            "toughness": toughness,
            "keywords": list(keywords),
            "created_by_source_ref": source_ref,
        },
        zone="battlefield",
        owner=controller,
        controller=controller,
        is_token=True,
        entered_battlefield_turn_sequence=turn_seq,
    )
    state.cards[oid] = token
    player = state.players.get(controller)
    if player is not None:
        bf = player.zones.setdefault("battlefield", [])
        if oid not in bf:
            bf.append(oid)
    return token


def _safe_log(sink: Any, actor: str, code: str, summary: str, details: dict[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _draw_one_card(sink: Any, controller: str) -> str | None:
    draw_fn = getattr(sink, "draw_cards", None)
    if callable(draw_fn):
        try:
            drawn = draw_fn(controller, 1)
            if isinstance(drawn, (list, tuple)) and drawn:
                return str(drawn[0])
            return None
        except Exception:
            pass
    state = _resolve_state(sink)
    player = state.players.get(controller)
    if player is None:
        return None
    library = player.zones.setdefault("library", [])
    if not library:
        return None
    top_oid = library.pop(0)
    card = state.cards.get(top_oid)
    if card is not None:
        card.zone = "hand"
        card.controller = controller
    hand = player.zones.setdefault("hand", [])
    if top_oid not in hand:
        hand.append(top_oid)
    return getattr(card, "ref", top_oid) if card is not None else top_oid


# ---------------------------------------------------------------------------
# Rooftop Bypass helpers
# ---------------------------------------------------------------------------

def rooftop_bypass_trigger_batches(
    host_or_query: Any,
    controller: str,
    combat_damage_entries: list[Mapping[str, Any]] | tuple[Mapping[str, Any], ...],
) -> dict[str, tuple[str, ...]]:
    """Group qualifying combat damage events by damaged player (CR 603.2c).

    Returns a mapping ``{damaged_player_seat: (nontoken_dealer_refs...)}``
    for each player dealt combat damage by one or more nontoken creatures
    controlled by ``controller``.
    """
    grouped: dict[str, list[str]] = {}
    for entry in combat_damage_entries:
        if not isinstance(entry, Mapping):
            continue
        amount = entry.get("amount", 0)
        if not isinstance(amount, int) or isinstance(amount, bool) or amount <= 0:
            continue
        if not bool(entry.get("is_combat", True)):
            continue
        damaged_player = str(entry.get("damaged_player") or entry.get("target_player") or "")
        if not damaged_player:
            continue
        source_ident = str(
            entry.get("source_ref")
            or entry.get("source_object_id")
            or entry.get("dealer_ref")
            or ""
        )
        card = _card_by_object_id_or_ref(host_or_query, source_ident)
        if card is None:
            continue
        if getattr(card, "controller", None) != controller:
            continue
        if _is_token_card(card):
            continue
        if not _is_creature_card(host_or_query, card):
            continue
        ref = getattr(card, "ref", source_ident)
        bucket = grouped.setdefault(damaged_player, [])
        if ref not in bucket:
            bucket.append(ref)
    return {seat: tuple(refs) for seat, refs in grouped.items() if refs}


# ---------------------------------------------------------------------------
# Afterlife Insurance helpers
# ---------------------------------------------------------------------------

def controlled_battlefield_creature_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        if _is_creature_card(host_or_query, card):
            ref = getattr(card, "ref", None)
            if isinstance(ref, str) and ref:
                refs.append(ref)
    return tuple(refs)


def afterlife_value_for_card(
    host_or_query: Any,
    card: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    if card is None:
        return 0
    seq = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    annotations = getattr(card, "annotations", None)
    if not isinstance(annotations, Mapping):
        return 0
    grants = annotations.get(AFTERLIFE_INSURANCE_ANNOTATION)
    if not isinstance(grants, (list, tuple)):
        return 0
    total = 0
    for grant in grants:
        if not isinstance(grant, Mapping):
            continue
        expires = grant.get("expires_turn_sequence")
        if isinstance(expires, int) and expires != seq:
            continue
        val = grant.get("value", 0)
        if isinstance(val, int) and not isinstance(val, bool) and val > 0:
            total += val
    return total


def resolve_afterlife_death_triggers(
    sink: Any,
    controller: str,
    dying_card: Any,
    *,
    turn_sequence: int | None = None,
) -> list[str]:
    """Create 1/1 white and black Spirit creature tokens with flying for each
    active afterlife grant on ``dying_card``."""
    count = afterlife_value_for_card(sink, dying_card, turn_sequence=turn_sequence)
    if count <= 0:
        return []
    source_ref = str(getattr(dying_card, "ref", "") or getattr(dying_card, "object_id", ""))
    created_refs: list[str] = []
    for _ in range(count):
        token = _create_token_instance(
            sink,
            controller,
            name="Spirit",
            power=1,
            toughness=1,
            colors=("W", "B"),
            subtypes=("spirit",),
            keywords=("flying",),
            source_ref=source_ref,
            prefix="afterlife_spirit",
        )
        created_refs.append(token.ref)
    _safe_log(
        sink,
        controller,
        AFTERLIFE_INSURANCE_TOKEN_EVENT,
        f"Afterlife created {len(created_refs)} Spirit token(s)",
        {
            "controller": controller,
            "dying_ref": source_ref,
            "token_refs": created_refs,
            "afterlife_total": count,
        },
    )
    return created_refs


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RooftopBypassIntent:
    controller: str
    source_ref: str
    stack_ref: str
    damaged_player: str = ""
    dealer_refs: tuple[str, ...] = ()


@dataclass(frozen=True)
class AfterlifeInsuranceIntent:
    controller: str
    source_ref: str
    stack_ref: str
    turn_sequence: int = 0
    affected_refs: tuple[str, ...] = ()


P2_B6_24_INTENT_TYPES = (
    RooftopBypassIntent,
    AfterlifeInsuranceIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def execute_rooftop_bypass_intent(sink: Any, intent: RooftopBypassIntent) -> tuple[str, Any]:
    if intent.dealer_refs:
        qualifying = [
            ref
            for ref in intent.dealer_refs
            if (card := _card_by_object_id_or_ref(sink, ref)) is not None
            and not _is_token_card(card)
            and _is_creature_card(sink, card)
            and getattr(card, "controller", None) == intent.controller
        ]
        if not qualifying:
            _safe_log(
                sink,
                intent.controller,
                ROOFTOP_BYPASS_EVENT,
                "Rooftop Bypass skipped: no qualifying nontoken creatures",
                {
                    "controller": intent.controller,
                    "source_ref": intent.source_ref,
                    "damaged_player": intent.damaged_player,
                    "created_token_ref": None,
                },
            )
            return intent.controller, {"created_token_ref": None, "skipped": True}
    else:
        qualifying = []

    token = _create_token_instance(
        sink,
        intent.controller,
        name="Assassin",
        power=1,
        toughness=1,
        colors=("B",),
        subtypes=("assassin",),
        keywords=("menace",),
        source_ref=intent.source_ref,
        prefix="rooftop_assassin",
    )
    _safe_log(
        sink,
        intent.controller,
        ROOFTOP_BYPASS_EVENT,
        "Rooftop Bypass created a 1/1 black Assassin creature token with menace",
        {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "damaged_player": intent.damaged_player,
            "dealer_refs": list(qualifying),
            "created_token_ref": token.ref,
            "created_token_id": token.object_id,
        },
    )
    return intent.controller, {
        "created_token_ref": token.ref,
        "created_token_id": token.object_id,
        "damaged_player": intent.damaged_player,
        "dealer_refs": tuple(qualifying),
    }


def execute_afterlife_insurance_intent(
    sink: Any, intent: AfterlifeInsuranceIntent
) -> tuple[str, Any]:
    state = _resolve_state(sink)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)
    target_refs = (
        intent.affected_refs
        if intent.affected_refs
        else controlled_battlefield_creature_refs(sink, intent.controller)
    )
    affected: list[str] = []
    for ref in target_refs:
        card = _card_by_object_id_or_ref(sink, ref)
        if card is None:
            continue
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != intent.controller:
            continue
        if not _is_creature_card(sink, card):
            continue
        annotations = getattr(card, "annotations", None)
        if not isinstance(annotations, dict):
            annotations = dict(annotations) if isinstance(annotations, Mapping) else {}
            card.annotations = annotations
        grants = annotations.get(AFTERLIFE_INSURANCE_ANNOTATION)
        if not isinstance(grants, list):
            grants = list(grants) if isinstance(grants, tuple) else []
        grants.append(
            {
                "keyword": "afterlife",
                "value": 1,
                "expires_turn_sequence": turn_seq,
                "source_ref": intent.source_ref,
                "granted_controller": intent.controller,
            }
        )
        annotations[AFTERLIFE_INSURANCE_ANNOTATION] = grants
        affected.append(getattr(card, "ref", ref))

    player = state.players.get(intent.controller)
    if player is not None and hasattr(player, "stats") and isinstance(player.stats, dict):
        history = player.stats.setdefault(AFTERLIFE_INSURANCE_STATS_KEY, [])
        if isinstance(history, list):
            history.append(
                {
                    "turn_sequence": turn_seq,
                    "source_ref": intent.source_ref,
                    "affected_refs": list(affected),
                    "value": 1,
                }
            )

    drawn_ref = _draw_one_card(sink, intent.controller)
    _safe_log(
        sink,
        intent.controller,
        AFTERLIFE_INSURANCE_EVENT,
        f"Afterlife Insurance granted afterlife 1 to {len(affected)} creature(s) and drew a card",
        {
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "turn_sequence": turn_seq,
            "affected_refs": affected,
            "drawn_ref": drawn_ref,
        },
    )
    return intent.controller, {
        "affected_refs": tuple(affected),
        "turn_sequence": turn_seq,
        "drawn_ref": drawn_ref,
    }


def execute_p2_b6_24_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, RooftopBypassIntent):
        return execute_rooftop_bypass_intent(sink, intent)
    if isinstance(intent, AfterlifeInsuranceIntent):
        return execute_afterlife_insurance_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b6_24 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_24_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> Any | None:
    op = raw_effect.get("op")
    if op not in P2_B6_24_OPS:
        return None
    controller = getattr(item, "controller", "")
    stack_ref = getattr(item, "ref", "")
    source_obj_id = getattr(item, "source_object_id", None)
    source_ref = ""
    if source_obj_id:
        source_card = _card_by_object_id_or_ref(host, str(source_obj_id))
        source_ref = getattr(source_card, "ref", str(source_obj_id)) if source_card else str(source_obj_id)
    ctx = getattr(item, "context", None) or {}
    if op == ROOFTOP_BYPASS_OP:
        damaged_player = str(raw_effect.get("damaged_player") or ctx.get("damaged_player") or "")
        raw_dealers = raw_effect.get("dealer_refs") or ctx.get("dealer_refs") or ()
        dealer_refs = tuple(str(r) for r in raw_dealers if r)
        return {
            **dict(raw_effect),
            "controller": controller,
            "stack_ref": stack_ref,
            "source_ref": source_ref,
            "damaged_player": damaged_player,
            "dealer_refs": list(dealer_refs),
        }
    if op == AFTERLIFE_INSURANCE_OP:
        turn_seq = _current_turn_sequence(host)
        return {
            **dict(raw_effect),
            "controller": controller,
            "stack_ref": stack_ref,
            "source_ref": source_ref,
            "turn_sequence": turn_seq,
        }
    return None
