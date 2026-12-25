"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-259`` (``p2-b6-19``).

Cards covered:
1. Kaervek, the Punisher (``fa9a6083-75ab-41ae-b607-39d21d9a3d3a``)
   - ``Whenever you commit a crime, exile up to one target black card from your
     graveyard and copy it. You may cast the copy. If you do, you lose 2 life.``

2. Laughing Jasper Flint (``bd7c5a8b-cf62-41e1-a664-b16e3e5d142b``)
   - ``Creatures you control but don't own are Mercenaries in addition to their
     other types.``
   - ``At the beginning of your upkeep, exile the top X cards of target
     opponent's library, where X is the number of outlaws you control. Until end
     of turn, you may cast spells from among those cards, and mana of any type
     can be spent to cast those spells.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
from .op_guarded_effect_binder import make_op_guarded_host_effect_binder

from .context import (
    card_has_semantic_capability,
    shared_player_stats,
    shared_resolve_state_cards,
    shared_resolve_state_player,
)
from .semantic_runtime_helpers_03 import shared_bind_controller_source_fields as _bind_source_fields
from ..characteristic_evaluation import type_parts
from .card_type_queries import card_record_for as shared_card_record_for

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

KAERVEK_ORACLE_ID = "fa9a6083-75ab-41ae-b607-39d21d9a3d3a"
KAERVEK_NAME = "Kaervek, the Punisher"
KAERVEK_TEMPLATE_ID = "p2-b6-19-kaervek-the-punisher-v1"
KAERVEK_OP = "p2_b6_19_kaervek_the_punisher"
KAERVEK_CAST_COPY_OP = "p2_b6_19_kaervek_cast_copy"
KAERVEK_HANDLER_ID = "choice.p2_b6_19.kaervek_the_punisher.v1"
KAERVEK_CAST_COPY_HANDLER_ID = "choice.p2_b6_19.kaervek_cast_copy.v1"
KAERVEK_CAPABILITY = (
    "trigger.kaervek_the_punisher.crime_exile_copy_black_graveyard_cast_lose_life"
)
KAERVEK_EVENT = "p2.b6_19.kaervek_the_punisher.resolved"
KAERVEK_LIFE_LOSS = 2
KAERVEK_DECISION_CAST = "cast"
KAERVEK_DECISION_DECLINE = "decline"

JASPER_ORACLE_ID = "bd7c5a8b-cf62-41e1-a664-b16e3e5d142b"
JASPER_NAME = "Laughing Jasper Flint"
JASPER_STATIC_TEMPLATE_ID = "p2-b6-19-laughing-jasper-flint-static-v1"
JASPER_UPKEEP_TEMPLATE_ID = "p2-b6-19-laughing-jasper-flint-upkeep-v1"
JASPER_STATIC_OP = "p2_b6_19_laughing_jasper_flint_static"
JASPER_OP = "p2_b6_19_laughing_jasper_flint"
JASPER_HANDLER_ID = "choice.p2_b6_19.laughing_jasper_flint.v1"
JASPER_STATIC_CAPABILITY = (
    "static.laughing_jasper_flint.stolen_creatures_are_mercenaries"
)
JASPER_UPKEEP_CAPABILITY = (
    "trigger.laughing_jasper_flint.upkeep_exile_outlaws_cast_any_mana"
)
JASPER_EVENT = "p2.b6_19.laughing_jasper_flint.resolved"
JASPER_PERMISSIONS_STATS_KEY = "p2_b6_19_jasper_exile_permissions"

OUTLAW_SUBTYPES: frozenset[str] = frozenset(
    {"assassin", "mercenary", "pirate", "rogue", "warlock"}
)
PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)

P2_B6_19_ORACLE_IDS: dict[str, str] = {
    KAERVEK_NAME: KAERVEK_ORACLE_ID,
    JASPER_NAME: JASPER_ORACLE_ID,
}

P2_B6_19_OPS: frozenset[str] = frozenset(
    {
        KAERVEK_OP,
        KAERVEK_CAST_COPY_OP,
        JASPER_STATIC_OP,
        JASPER_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state


from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence


def _card_by_object_id_or_ref(host_or_query: Any, ident: str) -> Any | None:
    if not ident:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    if ident in cards:
        return cards[ident]
    return next(
        (card for card in cards.values() if getattr(card, "ref", None) == ident),
        None,
    )


def _card_record_for(host_or_query: Any, card: Any) -> Any | None:
    return shared_card_record_for(host_or_query, card, by_oid_mode="callable_or_mapping", lookup_mode="direct")


def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl:
            return ann_tl
    rec = _card_record_for(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl:
            return rec_tl
    return ""


def _card_type_parts_lower(host_or_query: Any, card: Any) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return (frozenset(), frozenset(), frozenset())
    types, subtypes, supertypes = type_parts(tl)
    return (
        frozenset(t.lower() for t in types),
        frozenset(s.lower() for s in subtypes),
        frozenset(sp.lower() for sp in supertypes),
    )


def _card_colors(host_or_query: Any, card: Any) -> frozenset[str]:
    if card is None:
        return frozenset()
    seen: set[str] = set()
    def _add(val: Any) -> None:
        s = str(val).strip().upper()
        if s:
            seen.add(s)
    def _from_mc(mc: Any) -> None:
        if isinstance(mc, str) and mc:
            for tok in re.findall(r"\{([^}]+)\}", mc):
                for ch in tok.upper():
                    if ch in ("W", "U", "B", "R", "G"):
                        _add(ch)
    c_raw = getattr(card, "colors", None)
    if isinstance(c_raw, (list, tuple, set, frozenset)):
        for c in c_raw:
            _add(c)
    if not seen:
        anns = getattr(card, "annotations", None)
        if isinstance(anns, Mapping):
            raw = anns.get("colors")
            if isinstance(raw, (list, tuple, set, frozenset)):
                for c in raw:
                    _add(c)
            if not seen:
                _from_mc(anns.get("mana_cost"))
    if not seen:
        rec = _card_record_for(host_or_query, card)
        if rec is not None:
            raw = getattr(rec, "colors", None)
            if isinstance(raw, (list, tuple, set, frozenset)):
                for c in raw:
                    _add(c)
            if not seen:
                _from_mc(getattr(rec, "mana_cost", None))
    return frozenset(seen)


def is_black_card(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` is black."""
    return "B" in _card_colors(host_or_query, card)


def is_permanent_card(host_or_query: Any, card: Any) -> bool:
    """Return True if ``card`` has at least one permanent card type."""
    types, _, _ = _card_type_parts_lower(host_or_query, card)
    return bool(types & PERMANENT_TYPES)


from .semantic_runtime_helpers_01 import shared_is_in_game_player_22edccac as _is_in_game_player


from .semantic_runtime_helpers_01 import shared_log_event_01936d56 as _log_event


from .semantic_runtime_helpers_02 import shared_ensure_stats_list_f601924e as _ensure_stats_list
from .zone_move_intent import ZoneMoveRequest, dispatch_zone_move
import re


def _move_card_to_exile(sink: Any, card: Any, exiling_controller: str) -> None:
    if card is None:
        return
    oid = str(getattr(card, "object_id", "") or "")
    if not oid:
        return
    dispatch_zone_move(
        sink,
        card,
        ZoneMoveRequest(
            object_id=oid,
            destination="exile",
            controller=None,
            exiling_controller=exiling_controller or None,
            tapped=False,
        ),
    )


def _lose_life(sink: Any, seat: str, amount: int) -> None:
    if amount <= 0:
        return
    state, pstate = shared_resolve_state_player(sink, seat, _resolve_state)
    if pstate is None:
        return
    current_life = getattr(pstate, "life", 40)
    pstate.life = int(current_life) - int(amount)


# ---------------------------------------------------------------------------
# Kaervek, the Punisher query helpers
# ---------------------------------------------------------------------------

def is_crime(
    host_or_query: Any,
    controller: str,
    *,
    target_seat: str = "",
    target_ref: str = "",
) -> bool:
    """CR 700.13: Targeting an opponent, anything they control, or a card in
    their graveyard is committing a crime."""
    state = _resolve_state(host_or_query)
    if target_seat and target_seat != controller and _is_in_game_player(state, target_seat):
        return True
    if target_ref:
        card = _card_by_object_id_or_ref(host_or_query, target_ref)
        if card is not None:
            zone = str(getattr(card, "zone", "") or "")
            if zone == "graveyard":
                owner = str(getattr(card, "owner", "") or "")
                if owner and owner != controller:
                    return True
            elif zone in ("battlefield", "stack"):
                ctrl = str(getattr(card, "controller", "") or "")
                if ctrl and ctrl != controller:
                    return True
        stack = getattr(state, "stack", None) or []
        for si in stack:
            if str(getattr(si, "ref", "") or "") == target_ref:
                ctrl = str(getattr(si, "controller", "") or "")
                if ctrl and ctrl != controller:
                    return True
    return False


def legal_graveyard_black_cards(
    host_or_query: Any, controller: str
) -> tuple[str, ...]:
    """Return sorted refs of black cards in ``controller``'s graveyard."""
    state, cards = shared_resolve_state_cards(host_or_query, _resolve_state)
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "graveyard":
            continue
        if getattr(card, "owner", None) != controller:
            continue
        if is_black_card(host_or_query, card):
            ref = str(getattr(card, "ref", "") or "")
            if ref:
                refs.append(ref)
    refs.sort()
    return tuple(refs)


# ---------------------------------------------------------------------------
# Laughing Jasper Flint query helpers
# ---------------------------------------------------------------------------

def legal_opponents(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted seats of in-game opponents of ``controller``."""
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    result: list[str] = []
    for seat, pstate in players.items():
        if seat == controller:
            continue
        if bool(getattr(pstate, "in_game", True)):
            result.append(str(seat))
    return tuple(sorted(result))


def controller_has_jasper_flint(host_or_query: Any, controller: str) -> bool:
    """Return True if ``controller`` controls Laughing Jasper Flint on the battlefield."""
    state, cards = shared_resolve_state_cards(host_or_query, _resolve_state)
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        if card_has_semantic_capability(card, (JASPER_STATIC_CAPABILITY, JASPER_UPKEEP_CAPABILITY)):
            return True
    return False


def effective_subtypes_for_jasper(
    host_or_query: Any, card: Any, controller: str
) -> frozenset[str]:
    """Return lowercase subtypes for ``card``, adding ``"mercenary"`` when
    Laughing Jasper Flint's static ability applies."""
    types, subtypes, _ = _card_type_parts_lower(host_or_query, card)
    if (
        getattr(card, "zone", None) == "battlefield"
        and getattr(card, "controller", None) == controller
        and getattr(card, "owner", None) != controller
        and "creature" in types
        and controller_has_jasper_flint(host_or_query, controller)
    ):
        return subtypes | frozenset({"mercenary"})
    return subtypes


def count_controlled_outlaws(host_or_query: Any, controller: str) -> int:
    """CR 700.12: Count permanents controlled by ``controller`` that are
    Assassins, Mercenaries, Pirates, Rogues, or Warlocks (including stolen
    creatures made Mercenaries by Laughing Jasper Flint)."""
    state, cards = shared_resolve_state_cards(host_or_query, _resolve_state)
    count = 0
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        subtypes = effective_subtypes_for_jasper(host_or_query, card, controller)
        if subtypes & OUTLAW_SUBTYPES:
            count += 1
    return count


def jasper_exiled_card_castable(
    host_or_query: Any,
    controller: str,
    card_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if ``controller`` currently has permission from Laughing
    Jasper Flint to cast ``card_ref`` from exile."""
    state, pstate = shared_resolve_state_player(host_or_query, controller, _resolve_state)
    stats = shared_player_stats(pstate)
    if stats is None:
        return False
    entries = stats.get(JASPER_PERMISSIONS_STATS_KEY)
    if not isinstance(entries, list):
        return False
    cur_turn = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        if int(entry.get("expires_turn", -1)) != cur_turn:
            continue
        exiled_refs = entry.get("exiled_refs") or ()
        if card_ref in exiled_refs:
            return True
    return False


def jasper_any_type_mana_allowed(
    host_or_query: Any,
    controller: str,
    card_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if mana of any type may be spent to cast ``card_ref`` under
    Laughing Jasper Flint's permission."""
    state, pstate = shared_resolve_state_player(host_or_query, controller, _resolve_state)
    stats = shared_player_stats(pstate)
    if stats is None:
        return False
    entries = stats.get(JASPER_PERMISSIONS_STATS_KEY)
    if not isinstance(entries, list):
        return False
    cur_turn = _current_turn_sequence(host_or_query) if turn_sequence is None else turn_sequence
    for entry in entries:
        if not isinstance(entry, Mapping):
            continue
        if int(entry.get("expires_turn", -1)) != cur_turn:
            continue
        if entry.get("mana_of_any_type") and card_ref in (entry.get("exiled_refs") or ()):
            return True
    return False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class KaervekThePunisherIntent:
    controller: str
    source_ref: str
    target_card_ref: str = ""
    cast_copy: bool = False
    capability: str = KAERVEK_CAPABILITY
    event_code: str = KAERVEK_EVENT


@dataclass(frozen=True)
class LaughingJasperFlintIntent:
    controller: str
    source_ref: str
    opponent_seat: str
    outlaw_count: int = 0
    turn_sequence: int = 0
    capability: str = JASPER_UPKEEP_CAPABILITY
    event_code: str = JASPER_EVENT


P2_B6_19_INTENT_TYPES = (
    KaervekThePunisherIntent,
    LaughingJasperFlintIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_kaervek_the_punisher(
    sink: Any, intent: KaervekThePunisherIntent
) -> tuple[str, dict[str, Any]]:
    from ..entity_models import StackItem

    actor = intent.controller
    if not intent.target_card_ref:
        details: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_card_ref": "",
            "exiled": False,
            "copied": False,
            "cast_copy": False,
            "life_lost": 0,
        }
        _log_event(
            sink,
            actor,
            KAERVEK_EVENT,
            f"{KAERVEK_NAME}: chose no target card",
            details,
        )
        return actor, details

    card = _card_by_object_id_or_ref(sink, intent.target_card_ref)
    if (
        card is None
        or getattr(card, "zone", None) != "graveyard"
        or getattr(card, "owner", None) != actor
        or not is_black_card(sink, card)
    ):
        details = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "target_card_ref": intent.target_card_ref,
            "exiled": False,
            "copied": False,
            "cast_copy": False,
            "life_lost": 0,
            "reason": "illegal_target",
        }
        _log_event(
            sink,
            actor,
            KAERVEK_EVENT,
            f"{KAERVEK_NAME}: target card no longer legal",
            details,
        )
        return actor, details

    printed_name = str(getattr(card, "printed_name", "") or "Card")
    becomes_token = is_permanent_card(sink, card)
    _move_card_to_exile(sink, card, exiling_controller=actor)

    copy_ref = ""
    life_lost = 0
    if intent.cast_copy:
        state = _resolve_state(sink)
        stack = getattr(state, "stack", None)
        if not isinstance(stack, list):
            stack = []
            setattr(state, "stack", stack)
        copy_index = sum(
            1
            for si in stack
            if str(getattr(si, "stack_id", "") or "").startswith("kaervek_copy_")
        ) + 1
        copy_stack_id = f"kaervek_copy_{copy_index}"
        copy_ref = f"stack:{copy_stack_id}"
        copy_item = StackItem(
            ref=copy_ref,
            stack_id=copy_stack_id,
            label=f"{printed_name} (Copy)",
            kind="spell_copy",
            controller=actor,
            source_object_id=str(getattr(card, "object_id", "") or ""),
            card_object_id=None,
            context={
                "is_copy": True,
                "copied_from_ref": str(getattr(card, "ref", "") or intent.target_card_ref),
                "copied_by_source_ref": intent.source_ref,
                "becomes_token": becomes_token,
                "printed_name": printed_name,
            },
        )
        stack.append(copy_item)
        _lose_life(sink, actor, KAERVEK_LIFE_LOSS)
        life_lost = KAERVEK_LIFE_LOSS

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "target_card_ref": str(getattr(card, "ref", "") or intent.target_card_ref),
        "printed_name": printed_name,
        "exiled": True,
        "copied": True,
        "cast_copy": bool(intent.cast_copy),
        "copy_ref": copy_ref,
        "becomes_token": becomes_token,
        "life_lost": life_lost,
    }
    _log_event(
        sink,
        actor,
        KAERVEK_EVENT,
        f"{KAERVEK_NAME}: exiled and copied {printed_name} (cast={intent.cast_copy}, life_lost={life_lost})",
        details,
    )
    return actor, details


def _execute_laughing_jasper_flint(
    sink: Any, intent: LaughingJasperFlintIntent
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    actor = intent.controller
    opp = intent.opponent_seat
    cur_turn = intent.turn_sequence or _current_turn_sequence(sink)

    if not opp or opp == actor or not _is_in_game_player(state, opp):
        details: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "controller": actor,
            "opponent_seat": opp,
            "outlaw_count": 0,
            "exiled_refs": [],
            "mana_of_any_type": False,
            "reason": "no_legal_opponent",
        }
        _log_event(
            sink,
            actor,
            JASPER_EVENT,
            f"{JASPER_NAME}: no legal target opponent",
            details,
        )
        return actor, details

    outlaw_count = count_controlled_outlaws(sink, actor)
    if outlaw_count <= 0 and intent.outlaw_count > 0:
        outlaw_count = intent.outlaw_count

    players = getattr(state, "players", None) or {}
    opp_state = players.get(opp)
    opp_lib = list((getattr(opp_state, "zones", None) or {}).get("library") or [])
    cards = getattr(state, "cards", None) or {}

    to_exile_oids = opp_lib[: max(0, outlaw_count)]
    exiled_refs: list[str] = []
    exiled_oids: list[str] = []
    for oid in to_exile_oids:
        card = cards.get(oid)
        if card is None:
            continue
        _move_card_to_exile(sink, card, exiling_controller=actor)
        exiled_oids.append(str(oid))
        exiled_refs.append(str(getattr(card, "ref", "") or oid))

    actor_state = players.get(actor)
    if actor_state is not None and exiled_refs:
        perms = _ensure_stats_list(actor_state, JASPER_PERMISSIONS_STATS_KEY)
        perms.append(
            {
                "source_ref": intent.source_ref,
                "controller": actor,
                "owner": opp,
                "exiled_refs": list(exiled_refs),
                "exiled_object_ids": list(exiled_oids),
                "expires_turn": cur_turn,
                "mana_of_any_type": True,
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "controller": actor,
        "opponent_seat": opp,
        "outlaw_count": outlaw_count,
        "exiled_count": len(exiled_refs),
        "exiled_refs": exiled_refs,
        "exiled_object_ids": exiled_oids,
        "expires_turn": cur_turn,
        "mana_of_any_type": bool(exiled_refs),
    }
    _log_event(
        sink,
        actor,
        JASPER_EVENT,
        f"{JASPER_NAME}: exiled {len(exiled_refs)} card(s) from {opp} (X={outlaw_count})",
        details,
    )
    return actor, details


def execute_p2_b6_19_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, KaervekThePunisherIntent):
        return _execute_kaervek_the_punisher(sink, intent)
    if isinstance(intent, LaughingJasperFlintIntent):
        return _execute_laughing_jasper_flint(sink, intent)
    raise TypeError(f"Unsupported p2_b6_19 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def _bind_p2_b6_19_effect_impl(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
    op: Any,
) -> dict[str, Any]:
    controller, source_ref, bound = _bind_source_fields(item, raw_effect, op)
    if op == JASPER_OP:
        bound["outlaw_count"] = count_controlled_outlaws(host, controller)
        bound["turn_sequence"] = _current_turn_sequence(host)
    return bound


bind_p2_b6_19_effect = make_op_guarded_host_effect_binder(
    P2_B6_19_OPS,
    _bind_p2_b6_19_effect_impl,
)
