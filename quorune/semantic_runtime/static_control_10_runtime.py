"""Consolidated P2 Stage B runtime module: static_control_10_runtime.

Bundles: p2_b3_34_runtime, p2_b7_29_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..mana_provenance import (
    ManaProvenanceLot,
    _store_lots,
    add_mana as add_mana_with_provenance,
    mana_provenance_lots,
)
from ..entity_models import Event, StackItem
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from ..entity_models import StackItem
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_f4d5c2a5 as _ensure_stats_list
from .semantic_runtime_helpers_01 import shared_log_event_94dfe0c7 as _log_event
from .semantic_runtime_helpers_02 import shared_card_by_ref_a5850602 as _card_by_ref
from .semantic_runtime_helpers_01 import shared_card_type_line_09ca151d as _card_type_line


# === p2_b3_34_runtime ===
# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

NECRON_OVERLORD_ORACLE_ID = "2c0de95f-4269-439c-a1bc-faa11348b185"
NECRON_OVERLORD_NAME = "Necron Overlord"
NECRON_OVERLORD_CAPABILITY = "activated.necron_overlord.tap_x_artifacts_lose_life"
NECRON_OVERLORD_TEMPLATE_ID = "p2-b3-34-necron-overlord-v1"
NECRON_OVERLORD_OP = "p2_b3_34_necron_overlord"
NECRON_OVERLORD_HANDLER_ID = "choice.p2_b3_34.necron_overlord.v1"
NECRON_OVERLORD_ABILITY_LABEL = "Relentless March"
NECRON_OVERLORD_ACTIVATED_EVENT = "p2.b3_34.necron_overlord.activated"
NECRON_OVERLORD_RESOLVED_EVENT = "p2.b3_34.necron_overlord.resolved"

NEXOS_ORACLE_ID = "4b9a2d17-205a-49cf-98c3-fd833015da18"
NEXOS_NAME = "Nexos"
NEXOS_CAPABILITY = "static.nexos.grant_basic_land_x_mana_ability"
NEXOS_TEMPLATE_ID = "p2-b3-34-nexos-v1"
NEXOS_OP = "p2_b3_34_nexos_grant_mana_ability"
NEXOS_MANA_RESTRICTION = "x_cost_only"
NEXOS_MANA_AMOUNT = 2
NEXOS_GRANTED_ABILITY_TEXT = (
    '{T}: Add {C}{C}. Spend this mana only on costs that contain {X}.'
)
NEXOS_MANA_ACTIVATED_EVENT = "p2.b3_34.nexos.basic_land_mana_added"

P2_B3_34_ORACLE_IDS: dict[str, str] = {
    NECRON_OVERLORD_NAME: NECRON_OVERLORD_ORACLE_ID,
    NEXOS_NAME: NEXOS_ORACLE_ID,
}

P2_B3_34_OPS: frozenset[str] = frozenset(
    {
        NECRON_OVERLORD_OP,
        NEXOS_OP,
    }
)

_MANA_COLORS: tuple[str, ...] = ("C", "W", "U", "B", "R", "G")
_MANA_PROVENANCE_KEY = "mana_provenance_v1"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _emit_event(host: Any, code: str, summary: str, details: dict[str, Any]) -> None:
    """Emit an engine Event using ``host._log`` when available."""
    state = getattr(host, "state", host)
    turn_seq = int(getattr(state, "turn_sequence", 0) or 0)
    log_fn = getattr(host, "_log", None)
    if callable(log_fn):
        actor = details.get("controller")
        log_fn(actor, code, summary, dict(details))
        return
    events = getattr(state, "events", None)
    if isinstance(events, list):
        events.append(
            Event(
                code=code,
                summary=summary,
                details=details,
                turn_sequence=turn_seq,
            )
        )


def _player_is_active(state: Any, seat: str) -> bool:
    player = state.players.get(seat)
    if player is None:
        return False
    if not getattr(player, "in_game", True):
        return False
    if getattr(player, "eliminated", False):
        return False
    if getattr(player, "conceded", False):
        return False
    if getattr(player, "has_lost", False):
        return False
    return True


def _card_type_parts(host: Any, card: Any) -> tuple[set[str], set[str], set[str]]:
    """Return casefolded ``(types, subtypes, supertypes)`` for ``card``."""
    t_set: set[str] = set()
    s_set: set[str] = set()
    sup_set: set[str] = set()

    eff_fn = getattr(host, "_effective_card_data", None)
    if callable(eff_fn):
        try:
            eff = eff_fn(card)
            if isinstance(eff, Mapping):
                raw_tl = str(eff.get("type_line") or "")
                if raw_tl:
                    types, subtypes, supertypes = type_parts(raw_tl)
                    t_set |= {str(t).casefold() for t in types if t}
                    s_set |= {str(s).casefold() for s in subtypes if s}
                    sup_set |= {str(p).casefold() for p in supertypes if p}
                for key, target in (
                    ("types", t_set),
                    ("subtypes", s_set),
                    ("supertypes", sup_set),
                ):
                    vals = eff.get(key)
                    if vals:
                        target |= {str(v).casefold() for v in vals if v}
                if t_set or s_set or sup_set:
                    return t_set, s_set, sup_set
        except Exception:
            pass

    chars = getattr(card, "characteristics", None)
    if isinstance(chars, Mapping):
        for key, target in (
            ("types", t_set),
            ("subtypes", s_set),
            ("supertypes", sup_set),
        ):
            vals = chars.get(key)
            if vals:
                target |= {str(v).casefold() for v in vals if v}
        tl = str(chars.get("type_line") or "")
        if tl:
            types, subtypes, supertypes = type_parts(tl)
            t_set |= {str(t).casefold() for t in types if t}
            s_set |= {str(s).casefold() for s in subtypes if s}
            sup_set |= {str(p).casefold() for p in supertypes if p}
        if t_set or s_set or sup_set:
            return t_set, s_set, sup_set

    tl = str(getattr(card, "type_line", "") or "")
    if not tl:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping):
            tl = str(ann.get("type_line") or "")
    if not tl:
        db = getattr(host, "db", None)
        if db is not None:
            lookup = getattr(db, "lookup", None)
            name = str(getattr(card, "printed_name", "") or "")
            if callable(lookup) and name:
                try:
                    rec = lookup(name)
                    tl = str(getattr(rec, "type_line", "") or "")
                except Exception:
                    tl = ""
    if tl:
        types, subtypes, supertypes = type_parts(tl)
        t_set |= {str(t).casefold() for t in types if t}
        s_set |= {str(s).casefold() for s in subtypes if s}
        sup_set |= {str(p).casefold() for p in supertypes if p}
    return t_set, s_set, sup_set


def _card_matches_identity(card: Any, *, name: str, oracle_id: str) -> bool:
    cid = str(getattr(card, "oracle_id", "") or "")
    if cid and cid == oracle_id:
        return True
    printed = str(getattr(card, "printed_name", "") or getattr(card, "name", "") or "")
    return printed.casefold() == name.casefold()


def _card_is_summoning_sick(state: Any, card: Any) -> bool:
    if getattr(card, "summoning_sick", False):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("summoning_sick"):
        return True
    entered = int(getattr(card, "entered_battlefield_turn_sequence", 0) or 0)
    current = int(getattr(state, "turn_sequence", 0) or 0)
    return entered > 0 and current > 0 and entered == current


def _card_has_haste(host: Any, card: Any) -> bool:
    kws = set()
    raw_kws = getattr(card, "keywords", ()) or ()
    kws |= {str(k).casefold() for k in raw_kws if k}
    eff_fn = getattr(host, "_effective_card_data", None)
    if callable(eff_fn):
        try:
            eff = eff_fn(card)
            if isinstance(eff, Mapping):
                kws |= {str(k).casefold() for k in (eff.get("keywords") or ()) if k}
        except Exception:
            pass
    return "haste" in kws


def _set_provenance_lots(player: Any, lots: Sequence[ManaProvenanceLot]) -> None:
    _store_lots(player, lots)


def _add_restricted_mana(
    player: Any,
    color: str,
    amount: int,
    *,
    restriction: str | None = None,
    source_ref: str | None = None,
) -> None:
    """Add ``amount`` mana of ``color`` to ``player.mana_pool`` and provenance."""
    if amount <= 0:
        return
    add_mana_with_provenance(
        player,
        {color: amount},
        restriction=restriction,
        source_ref=source_ref,
    )


def _pay_generic_x_mana(player: Any, amount: int) -> dict[str, int]:
    """Pay ``amount`` generic mana for an ``{X}`` cost from ``player.mana_pool``.

    Prefers ``x_cost_only`` provenance lots first (since they are restricted to
    X-cost payments), then remaining unrestricted mana in ``player.mana_pool``.
    Raises ``SemanticNodeError`` if insufficient legal mana is available.
    """
    if amount == 0:
        return {}
    if amount < 0:
        raise SemanticNodeError("Necron Overlord X value must be non-negative.")

    pool = player.mana_pool
    total_available = sum(int(pool.get(c, 0)) for c in _MANA_COLORS)
    if total_available < amount:
        raise SemanticNodeError(
            f"Insufficient mana to pay {{{amount}}} for {NECRON_OVERLORD_NAME} "
            f"(available: {total_available})."
        )

    spent: dict[str, int] = {}
    remaining = amount

    # 1. Spend x_cost_only provenance lots first (legal because cost has {X}).
    lots = list(mana_provenance_lots(player))
    new_lots: list[ManaProvenanceLot] = []
    restricted_available: dict[str, int] = {}
    for lot in lots:
        for color, qty in lot.bundle:
            restricted_available[color] = restricted_available.get(color, 0) + qty

    for lot in lots:
        if remaining > 0 and lot.restriction == NEXOS_MANA_RESTRICTION:
            updated_bundle: list[tuple[str, int]] = []
            for color, qty in lot.bundle:
                take = min(remaining, qty, int(pool.get(color, 0)))
                if take > 0:
                    pool[color] = int(pool.get(color, 0)) - take
                    spent[color] = spent.get(color, 0) + take
                    remaining -= take
                    restricted_available[color] = max(0, restricted_available.get(color, 0) - take)
                leftover = qty - take
                if leftover > 0:
                    updated_bundle.append((color, leftover))
            if updated_bundle:
                new_lots.append(
                    ManaProvenanceLot(
                        bundle=tuple(updated_bundle),
                        snow=lot.snow,
                        restriction=lot.restriction,
                        retention=lot.retention,
                        treasure=lot.treasure,
                        source_ref=lot.source_ref,
                        producer_identity=lot.producer_identity,
                    )
                )
        else:
            new_lots.append(lot)

    # 2. Spend unrestricted mana from the pool (do not consume other restricted lots).
    if remaining > 0:
        for color in _MANA_COLORS:
            if remaining <= 0:
                break
            in_pool = int(pool.get(color, 0))
            reserved = restricted_available.get(color, 0)
            unrestricted = max(0, in_pool - reserved)
            take = min(remaining, unrestricted)
            if take > 0:
                pool[color] = in_pool - take
                spent[color] = spent.get(color, 0) + take
                remaining -= take

    if remaining > 0:
        # Roll back pool changes on failure so state stays consistent.
        for color, qty in spent.items():
            pool[color] = int(pool.get(color, 0)) + qty
        raise SemanticNodeError(
            f"Insufficient legal mana to pay {{{amount}}} for {NECRON_OVERLORD_NAME}."
        )

    _set_provenance_lots(player, new_lots)
    return spent


def _next_stack_id(state: Any) -> int:
    counter = getattr(state, "next_stack_id", None)
    if isinstance(counter, int):
        state.next_stack_id = counter + 1
        return counter
    stack = getattr(state, "stack", ())
    return len(stack) + 1


# ---------------------------------------------------------------------------
# Card 1: Necron Overlord
# ---------------------------------------------------------------------------


def legal_necron_overlord_artifact_candidates(
    host: Any,
    controller: str,
    source_id: str,
) -> list[Any]:
    """Return untapped artifacts ``controller`` controls other than ``source_id``.

    Per CR 602.2b / CR 601.2h, ``{T}`` taps Necron Overlord itself, so it
    cannot be tapped again as one of the X artifacts in its own cost.
    """
    state = getattr(host, "state", host)
    player = state.players.get(controller)
    if player is None:
        return []
    result: list[Any] = []
    for oid in player.zones["battlefield"]:
        if oid == source_id:
            continue
        card = state.cards.get(oid)
        if card is None:
            continue
        if getattr(card, "phased_out", False):
            continue
        if getattr(card, "controller", None) != controller:
            continue
        if getattr(card, "tapped", False):
            continue
        types, _, _ = _card_type_parts(host, card)
        if "artifact" in types:
            result.append(card)
    return result


def legal_necron_overlord_opponents(host: Any, controller: str) -> list[str]:
    """Return active opponents of ``controller`` in APNAP order."""
    state = getattr(host, "state", host)
    ordered = apnap_order(tuple(state.turn_order), controller)
    return [seat for seat in ordered if seat != controller and _player_is_active(state, seat)]


def activate_necron_overlord_ability(
    host: Any,
    controller: str,
    source_id: str,
    x_value: int,
    artifact_ids: Sequence[str],
    target_opponent: str,
    *,
    pay_mana: bool = True,
    check_summoning_sickness: bool = True,
) -> StackItem:
    """Pay costs and put Necron Overlord's Relentless March onto the stack."""
    state = getattr(host, "state", host)
    player = state.players.get(controller)
    if player is None or not _player_is_active(state, controller):
        raise SemanticNodeError(f"Controller {controller!r} is not an active player.")

    if source_id not in player.zones["battlefield"]:
        raise SemanticNodeError(
            f"{NECRON_OVERLORD_NAME} ({source_id}) is not on {controller}'s battlefield."
        )
    source = state.cards.get(source_id)
    if source is None or getattr(source, "phased_out", False):
        raise SemanticNodeError(f"{NECRON_OVERLORD_NAME} ({source_id}) is not available.")
    if getattr(source, "controller", None) != controller:
        raise SemanticNodeError(f"{controller} does not control {NECRON_OVERLORD_NAME}.")
    if getattr(source, "tapped", False):
        raise SemanticNodeError(f"{NECRON_OVERLORD_NAME} is already tapped.")

    if check_summoning_sickness and _card_is_summoning_sick(state, source):
        types, _, _ = _card_type_parts(host, source)
        if "creature" in types and not _card_has_haste(host, source):
            raise SemanticNodeError(
                f"{NECRON_OVERLORD_NAME} cannot activate a {{T}} ability while summoning sick."
            )

    if type(x_value) is not int or x_value < 0:
        raise SemanticNodeError("Relentless March X must be a non-negative integer.")

    legal_opponents = legal_necron_overlord_opponents(host, controller)
    if target_opponent not in legal_opponents:
        raise SemanticNodeError(
            f"{target_opponent!r} is not a legal target opponent for {NECRON_OVERLORD_NAME}."
        )

    chosen_ids = tuple(artifact_ids)
    if len(chosen_ids) != x_value:
        raise SemanticNodeError(
            f"Relentless March requires tapping exactly {x_value} untapped artifacts "
            f"(got {len(chosen_ids)})."
        )
    if len(set(chosen_ids)) != len(chosen_ids):
        raise SemanticNodeError("Cannot tap the same artifact more than once.")
    if source_id in chosen_ids:
        raise SemanticNodeError(
            f"{NECRON_OVERLORD_NAME} cannot tap itself as one of the X artifacts "
            f"because it is tapped for {{T}}."
        )

    legal_map = {
        c.object_id: c for c in legal_necron_overlord_artifact_candidates(host, controller, source_id)
    }
    for oid in chosen_ids:
        if oid not in legal_map:
            raise SemanticNodeError(
                f"Object {oid!r} is not a legal untapped artifact controlled by {controller}."
            )

    # Pay {X} mana (prefers x_cost_only lots such as Nexos mana).
    spent_mana: dict[str, int] = {}
    if pay_mana and x_value > 0:
        spent_mana = _pay_generic_x_mana(player, x_value)

    # Pay {T} and tap X untapped artifacts.
    source.tapped = True
    for oid in chosen_ids:
        legal_map[oid].tapped = True

    stack_id = str(_next_stack_id(state))
    item = StackItem(
        stack_id=stack_id,
        ref=str(getattr(source, "ref", None) or f"stack:{stack_id}"),
        kind="ability",
        controller=controller,
        label=NECRON_OVERLORD_ABILITY_LABEL,
        source_object_id=source_id,
        targets=[f"player:{target_opponent}"],
        x_value=x_value,
        context={
            "source_name": NECRON_OVERLORD_NAME,
            "template_id": NECRON_OVERLORD_TEMPLATE_ID,
            "x_value": x_value,
            "target_opponent": target_opponent,
            "tapped_artifact_ids": list(chosen_ids),
            "spent_mana": spent_mana,
            "effects": [
                {
                    "op": NECRON_OVERLORD_OP,
                    "p2_b3_34_version": 1,
                    "player": "$controller",
                    "source_id": source_id,
                    "x_value": x_value,
                    "target_opponent": target_opponent,
                    "tapped_artifact_ids": list(chosen_ids),
                }
            ],
        },
    )
    if hasattr(state, "stack") and isinstance(state.stack, list):
        state.stack.append(item)

    _emit_event(
        host,
        NECRON_OVERLORD_ACTIVATED_EVENT,
        f"{controller} activates {NECRON_OVERLORD_NAME}'s {NECRON_OVERLORD_ABILITY_LABEL} (X={x_value}) targeting {target_opponent}.",
        {
            "controller": controller,
            "source_id": source_id,
            "x_value": x_value,
            "target_opponent": target_opponent,
            "tapped_artifact_ids": list(chosen_ids),
            "spent_mana": spent_mana,
            "stack_id": stack_id,
        },
    )
    return item


# ---------------------------------------------------------------------------
# Card 2: Nexos
# ---------------------------------------------------------------------------


def nexos_is_active_for_controller(host: Any, controller: str) -> bool:
    """Return True iff ``controller`` controls an active Nexos on the battlefield."""
    state = getattr(host, "state", host)
    player = state.players.get(controller)
    if player is None:
        return False
    for oid in player.zones["battlefield"]:
        card = state.cards.get(oid)
        if card is None:
            continue
        if getattr(card, "phased_out", False):
            continue
        if getattr(card, "controller", None) != controller:
            continue
        if _card_matches_identity(card, name=NEXOS_NAME, oracle_id=NEXOS_ORACLE_ID):
            return True
    return False


def is_basic_land(host: Any, card: Any) -> bool:
    """Return True iff ``card`` has both supertype ``Basic`` and type ``Land``."""
    types, _, supertypes = _card_type_parts(host, card)
    return "basic" in supertypes and "land" in types


def eligible_nexos_basic_lands(host: Any, controller: str) -> list[Any]:
    """Return non-phased-out basic lands controlled by ``controller``."""
    if not nexos_is_active_for_controller(host, controller):
        return []
    state = getattr(host, "state", host)
    player = state.players.get(controller)
    if player is None:
        return []
    lands: list[Any] = []
    for oid in player.zones["battlefield"]:
        card = state.cards.get(oid)
        if card is None or getattr(card, "phased_out", False):
            continue
        if getattr(card, "controller", None) != controller:
            continue
        if is_basic_land(host, card):
            lands.append(card)
    return lands


def nexos_granted_mana_ability_spec(source_id: str) -> dict[str, Any]:
    """Return the canonical descriptor for the mana ability granted by Nexos."""
    return {
        "source_id": source_id,
        "granted_by": NEXOS_NAME,
        "template_id": NEXOS_TEMPLATE_ID,
        "text": NEXOS_GRANTED_ABILITY_TEXT,
        "tap_source": True,
        "is_mana_ability": True,
        "mana_produced": {"C": NEXOS_MANA_AMOUNT},
        "mana_spend_restriction": NEXOS_MANA_RESTRICTION,
    }


def granted_abilities_for_land(host: Any, land: Any) -> list[dict[str, Any]]:
    """Return abilities granted to ``land`` by an active Nexos."""
    if land is None or getattr(land, "phased_out", False):
        return []
    controller = getattr(land, "controller", None)
    if not controller:
        return []
    state = getattr(host, "state", host)
    player = state.players.get(controller)
    if player is None or land.object_id not in player.zones["battlefield"]:
        return []
    if not nexos_is_active_for_controller(host, controller):
        return []
    if not is_basic_land(host, land):
        return []
    return [nexos_granted_mana_ability_spec(land.object_id)]


def activate_nexos_basic_land_mana_ability(
    host: Any,
    controller: str,
    land_id: str,
) -> dict[str, Any]:
    """Tap a basic land you control for ``{C}{C}`` restricted to ``x_cost_only``."""
    state = getattr(host, "state", host)
    player = state.players.get(controller)
    if player is None or not _player_is_active(state, controller):
        raise SemanticNodeError(f"Controller {controller!r} is not an active player.")
    if not nexos_is_active_for_controller(host, controller):
        raise SemanticNodeError(
            f"{controller} does not control an active {NEXOS_NAME}."
        )
    if land_id not in player.zones["battlefield"]:
        raise SemanticNodeError(f"Land {land_id!r} is not on {controller}'s battlefield.")
    land = state.cards.get(land_id)
    if land is None or getattr(land, "phased_out", False):
        raise SemanticNodeError(f"Land {land_id!r} is not available.")
    if getattr(land, "controller", None) != controller:
        raise SemanticNodeError(f"{controller} does not control land {land_id!r}.")
    if not is_basic_land(host, land):
        raise SemanticNodeError(
            f"{NEXOS_NAME} only grants the mana ability to basic lands."
        )
    if getattr(land, "tapped", False):
        raise SemanticNodeError(f"Land {land_id!r} is already tapped.")

    land.tapped = True
    _add_restricted_mana(
        player,
        "C",
        NEXOS_MANA_AMOUNT,
        restriction=NEXOS_MANA_RESTRICTION,
        source_ref=getattr(land, "ref", None),
    )

    result = {
        "controller": controller,
        "land_id": land_id,
        "mana_added": {"C": NEXOS_MANA_AMOUNT},
        "restriction": NEXOS_MANA_RESTRICTION,
    }
    _emit_event(
        host,
        NEXOS_MANA_ACTIVATED_EVENT,
        f"{controller} taps {getattr(land, 'printed_name', land_id)} for {{C}}{{C}} (spend only on costs that contain {{X}}).",
        result,
    )
    return result


def can_spend_nexos_mana_on_cost(
    *,
    cost_contains_x: bool,
    restriction: str = NEXOS_MANA_RESTRICTION,
) -> bool:
    """Return True iff mana with ``restriction`` can be spent on the cost (CR 106.6)."""
    if restriction == NEXOS_MANA_RESTRICTION:
        return bool(cost_contains_x)
    return True


# ---------------------------------------------------------------------------
# Intents & dispatcher hooks
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class NecronOverlordIntent:
    controller: str
    source_id: str
    x_value: int
    target_opponent: str
    tapped_artifact_ids: tuple[str, ...] = ()
    label: str = NECRON_OVERLORD_NAME


@dataclass(frozen=True)
class NexosGrantManaAbilityIntent:
    controller: str
    source_id: str = ""
    label: str = NEXOS_NAME


P2_B3_34_INTENT_TYPES: tuple[type, ...] = (
    NecronOverlordIntent,
    NexosGrantManaAbilityIntent,
)


def execute_p2_b3_34_intent(sink: Any, intent: Any) -> Any:
    """Execute a ``p2-b3-34`` intent through ``sink``."""
    host = getattr(sink, "host", sink)
    state = getattr(host, "state", host)

    if isinstance(intent, NecronOverlordIntent):
        target = intent.target_opponent
        if not _player_is_active(state, target) or target == intent.controller:
            _emit_event(
                host,
                NECRON_OVERLORD_RESOLVED_EVENT,
                f"{NECRON_OVERLORD_NAME}'s {NECRON_OVERLORD_ABILITY_LABEL} fizzles (illegal target {target}).",
                {
                    "controller": intent.controller,
                    "source_id": intent.source_id,
                    "target_opponent": target,
                    "x_value": intent.x_value,
                    "life_lost": 0,
                    "fizzled": True,
                },
            )
            return intent.controller, {"fizzled": True, "life_lost": 0}

        life_to_lose = max(0, int(intent.x_value))
        player = state.players[target]
        before = int(player.life)
        lose_life_fn = getattr(sink, "lose_life", None)
        if callable(lose_life_fn) and life_to_lose > 0:
            lose_life_fn(target, life_to_lose, source_id=intent.source_id)
        elif life_to_lose > 0:
            player.life = before - life_to_lose
        actual_lost = before - int(player.life)

        details = {
            "controller": intent.controller,
            "source_id": intent.source_id,
            "target_opponent": target,
            "x_value": intent.x_value,
            "life_lost": actual_lost,
            "fizzled": False,
        }
        _emit_event(
            host,
            NECRON_OVERLORD_RESOLVED_EVENT,
            f"{target} loses {actual_lost} life to {NECRON_OVERLORD_NAME}'s {NECRON_OVERLORD_ABILITY_LABEL}.",
            details,
        )
        return intent.controller, details

    if isinstance(intent, NexosGrantManaAbilityIntent):
        return intent.controller, {
            "granted": nexos_is_active_for_controller(host, intent.controller),
            "mana_spend_restriction": NEXOS_MANA_RESTRICTION,
        }

    raise TypeError(f"Unsupported p2-b3-34 intent: {type(intent).__name__}")


def bind_p2_b3_34_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> Any | None:
    """Bind a raw ``p2-b3-34`` effect dict from a stack item into an intent."""
    op = str(raw_effect.get("op") or "")
    if op not in P2_B3_34_OPS:
        return None
    meta = getattr(item, "context", None) or getattr(item, "metadata", None) or {}
    controller = str(getattr(item, "controller", "") or meta.get("controller") or "")
    source_id = str(
        raw_effect.get("source_id")
        or getattr(item, "source_object_id", "")
        or getattr(item, "source_id", "")
        or ""
    )

    if op == NECRON_OVERLORD_OP:
        x_value = int(raw_effect.get("x_value", meta.get("x_value", 0)) or 0)
        target_opponent = str(
            raw_effect.get("target_opponent") or meta.get("target_opponent") or ""
        )
        if not target_opponent:
            for tgt in getattr(item, "targets", ()) or ():
                if isinstance(tgt, str) and tgt.startswith("player:"):
                    target_opponent = tgt.split(":", 1)[1]
                    break
        tapped_ids = tuple(
            raw_effect.get("tapped_artifact_ids")
            or meta.get("tapped_artifact_ids")
            or ()
        )
        return NecronOverlordIntent(
            controller=controller,
            source_id=source_id,
            x_value=x_value,
            target_opponent=target_opponent,
            tapped_artifact_ids=tapped_ids,
        )

    if op == NEXOS_OP:
        return NexosGrantManaAbilityIntent(
            controller=controller,
            source_id=source_id,
        )

    return None


# === p2_b7_29_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

FIRES_OF_INVENTION_NAME = "Fires of Invention"
FIRES_RESTRICTION_TEMPLATE_ID = "p2-b7-29-fires-of-invention-restriction-v1"
FIRES_RESTRICTION_OP = "p2_b7_29_fires_of_invention_restriction"
FIRES_RESTRICTION_HANDLER_ID = "choice.p2_b7_29.fires_of_invention_restriction.v1"
FIRES_RESTRICTION_CAPABILITY = "static.fires_of_invention.cast_only_your_turn_max_two"
FIRES_RESTRICTION_EVENT = "p2.b7_29.fires_of_invention.restriction"
FIRES_RESTRICTION_STATS_KEY = "p2_b7_29_fires_of_invention_restrictions"

FIRES_FREE_CAST_TEMPLATE_ID = "p2-b7-29-fires-of-invention-free-cast-v1"
FIRES_FREE_CAST_OP = "p2_b7_29_fires_of_invention_free_cast"
FIRES_FREE_CAST_HANDLER_ID = "choice.p2_b7_29.fires_of_invention_free_cast.v1"
FIRES_FREE_CAST_CAPABILITY = "static.fires_of_invention.cast_without_paying_mv_le_lands"
FIRES_FREE_CAST_EVENT = "p2.b7_29.fires_of_invention.free_cast"
FIRES_FREE_CAST_STATS_KEY = "p2_b7_29_fires_of_invention_free_casts"
FIRES_SPELLS_CAST_STATS_KEY = "p2_b7_29_spells_cast_this_turn"
FIRES_MAX_SPELLS_PER_TURN = 2

LUCKY_CLOVER_NAME = "Lucky Clover"
LUCKY_CLOVER_TEMPLATE_ID = "p2-b7-29-lucky-clover-v1"
LUCKY_CLOVER_OP = "p2_b7_29_lucky_clover"
LUCKY_CLOVER_HANDLER_ID = "choice.p2_b7_29.lucky_clover.v1"
LUCKY_CLOVER_CAPABILITY = "trigger.lucky_clover.copy_adventure_spell_new_targets"
LUCKY_CLOVER_EVENT = "p2.b7_29.lucky_clover.copied"
LUCKY_CLOVER_STATS_KEY = "p2_b7_29_lucky_clover_copies"

P2_B7_29_OPS: frozenset[str] = frozenset(
    {FIRES_RESTRICTION_OP, FIRES_FREE_CAST_OP, LUCKY_CLOVER_OP}
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------









def _card_by_oid(host_or_query: Any, oid: str) -> Any | None:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    return cards.get(oid)


def _stack_item_by_ref(host_or_query: Any, ref: str) -> Any | None:
    state = _resolve_state(host_or_query)
    stack = getattr(state, "stack", None) or ()
    for entry in stack:
        if str(getattr(entry, "ref", "")) == ref:
            return entry
    return None




def _card_mana_value(host_or_query: Any, card: Any) -> float | None:
    if card is None:
        return None
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        ann_mv = annotations.get("mana_value")
        if isinstance(ann_mv, (int, float)) and not isinstance(ann_mv, bool):
            return float(ann_mv)
    oracle_id = getattr(card, "oracle_id", None)
    card_db = getattr(host_or_query, "card_db", None)
    if oracle_id and card_db is not None:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                entry = by_oid(oracle_id)
                mv = getattr(entry, "mana_value", None)
                if isinstance(mv, (int, float)) and not isinstance(mv, bool):
                    return float(mv)
            except Exception:
                pass
    return None


def count_controlled_lands(host_or_query: Any, controller: str) -> int:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    count = 0
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        tl = _card_type_line(host_or_query, card)
        if tl:
            types, _subtypes, _supertypes = type_parts(tl)
            if "land" in types:
                count += 1
    return count


def _resolve_is_your_turn(
    host_or_query: Any,
    controller: str,
    effect: Mapping[str, Any] | None = None,
    item: Any = None,
) -> bool:
    if effect is not None:
        raw = effect.get("is_your_turn")
        if isinstance(raw, bool):
            return raw
    context = getattr(item, "context", None) if item is not None else None
    if isinstance(context, Mapping):
        raw = context.get("is_your_turn")
        if isinstance(raw, bool):
            return raw
    state = _resolve_state(host_or_query)
    current_turn = getattr(state, "current_turn", None)
    if current_turn is not None:
        active_seat = getattr(current_turn, "active_seat", None) or getattr(
            current_turn, "active_player", None
        )
        if isinstance(active_seat, str) and active_seat:
            return active_seat == controller
    return True


def _resolve_spells_cast_this_turn(
    host_or_query: Any,
    controller: str,
    effect: Mapping[str, Any] | None = None,
    item: Any = None,
) -> int:
    if effect is not None:
        raw = effect.get("spells_cast_this_turn")
        if isinstance(raw, int) and not isinstance(raw, bool):
            return max(0, raw)
    context = getattr(item, "context", None) if item is not None else None
    if isinstance(context, Mapping):
        raw = context.get("spells_cast_this_turn")
        if isinstance(raw, int) and not isinstance(raw, bool):
            return max(0, raw)
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(controller)
    stats = getattr(pstate, "stats", None) if pstate is not None else None
    if isinstance(stats, Mapping):
        for key in (FIRES_SPELLS_CAST_STATS_KEY, "spells_cast_this_turn"):
            val = stats.get(key)
            if isinstance(val, int) and not isinstance(val, bool):
                return max(0, val)
    return 0


def can_cast_under_fires_of_invention(
    host_or_query: Any,
    controller: str,
    *,
    is_your_turn: bool | None = None,
    spells_cast_this_turn: int | None = None,
) -> tuple[bool, str | None]:
    """CR 101.2 / 601.2 cast restriction check for Fires of Invention."""
    your_turn = (
        _resolve_is_your_turn(host_or_query, controller)
        if is_your_turn is None
        else bool(is_your_turn)
    )
    if not your_turn:
        return False, "not_your_turn"
    cast_count = (
        _resolve_spells_cast_this_turn(host_or_query, controller)
        if spells_cast_this_turn is None
        else max(0, int(spells_cast_this_turn))
    )
    if cast_count >= FIRES_MAX_SPELLS_PER_TURN:
        return False, "max_two_spells_per_turn"
    return True, None


def can_cast_free_with_fires_of_invention(
    host_or_query: Any,
    controller: str,
    spell_mana_value: int | float,
    *,
    is_your_turn: bool | None = None,
    spells_cast_this_turn: int | None = None,
    land_count: int | None = None,
) -> tuple[bool, str | None]:
    """CR 118.9 / 202.3 free-cast check for Fires of Invention."""
    allowed, reason = can_cast_under_fires_of_invention(
        host_or_query,
        controller,
        is_your_turn=is_your_turn,
        spells_cast_this_turn=spells_cast_this_turn,
    )
    if not allowed:
        return False, reason
    lands = (
        count_controlled_lands(host_or_query, controller)
        if land_count is None
        else max(0, int(land_count))
    )
    if float(spell_mana_value) > float(lands):
        return False, "mana_value_exceeds_lands"
    return True, None


def _resolve_spell_mana_value(
    host_or_query: Any,
    effect: Mapping[str, Any],
    item: Any,
) -> float | None:
    for mapping in (effect, getattr(item, "context", None)):
        if isinstance(mapping, Mapping):
            raw_mv = mapping.get("mana_value")
            if isinstance(raw_mv, (int, float)) and not isinstance(raw_mv, bool):
                return float(raw_mv)
    card_ref = str(effect.get("card_ref") or "")
    if not card_ref:
        ctx = getattr(item, "context", None)
        if isinstance(ctx, Mapping):
            card_ref = str(ctx.get("card_ref") or "")
    if card_ref:
        card = _card_by_ref(host_or_query, card_ref)
        mv = _card_mana_value(host_or_query, card)
        if mv is not None:
            return mv
    return None


def is_adventure_instant_or_sorcery(
    host_or_query: Any,
    card_or_type: Any,
    context: Mapping[str, Any] | None = None,
) -> bool:
    """CR 715.3 check for whether a spell is an Adventure instant or sorcery."""
    if isinstance(card_or_type, str):
        tl = card_or_type
        is_adv_flag = False
    else:
        tl = _card_type_line(host_or_query, card_or_type)
        annotations = getattr(card_or_type, "annotations", None) or {}
        is_adv_flag = isinstance(annotations, Mapping) and annotations.get("is_adventure") is True
    if isinstance(context, Mapping):
        if context.get("is_adventure") is True:
            is_adv_flag = True
        ctx_tl = context.get("spell_type_line") or context.get("type_line")
        if isinstance(ctx_tl, str) and ctx_tl.strip():
            tl = ctx_tl
    if not tl:
        return False
    types, subtypes, _supertypes = type_parts(tl)
    is_inst_or_sorc = "instant" in types or "sorcery" in types
    return is_inst_or_sorc and ("adventure" in subtypes or is_adv_flag)


def _resolve_target_refs(raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        return tuple(str(x) for x in raw if x)
    return ()


def _resolve_adventure_spell_info(
    host_or_query: Any,
    effect: Mapping[str, Any],
    item: Any,
) -> tuple[str, str, bool, tuple[str, ...], tuple[str, ...]]:
    ctx = getattr(item, "context", None)
    ctx_map = ctx if isinstance(ctx, Mapping) else {}
    spell_ref = str(
        effect.get("spell_ref")
        or ctx_map.get("spell_ref")
        or ctx_map.get("cast_spell_ref")
        or ""
    )
    spell_label = str(
        effect.get("spell_label")
        or ctx_map.get("spell_label")
        or ""
    )
    spell_obj = None
    if spell_ref:
        spell_obj = _stack_item_by_ref(host_or_query, spell_ref) or _card_by_ref(
            host_or_query, spell_ref
        )
        if spell_obj is not None and not spell_label:
            spell_label = str(
                getattr(spell_obj, "label", "")
                or getattr(spell_obj, "printed_name", "")
                or spell_ref
            )
    if not spell_label:
        spell_label = spell_ref or "Adventure Spell"

    type_line = str(
        effect.get("spell_type_line")
        or ctx_map.get("spell_type_line")
        or effect.get("type_line")
        or ctx_map.get("type_line")
        or ""
    )
    merged_ctx = dict(ctx_map)
    if effect.get("is_adventure") is True:
        merged_ctx["is_adventure"] = True
    if type_line:
        merged_ctx["spell_type_line"] = type_line

    target_obj: Any = spell_obj
    if spell_obj is not None and hasattr(spell_obj, "card_object_id"):
        card_oid = getattr(spell_obj, "card_object_id", None)
        if card_oid:
            linked_card = _card_by_oid(host_or_query, card_oid)
            if linked_card is not None:
                target_obj = linked_card
    if target_obj is None and type_line:
        target_obj = type_line

    eligible = is_adventure_instant_or_sorcery(host_or_query, target_obj, merged_ctx)

    original_targets = _resolve_target_refs(
        effect.get("original_targets")
        if "original_targets" in effect
        else ctx_map.get("original_targets")
    )
    if not original_targets and spell_obj is not None:
        original_targets = _resolve_target_refs(getattr(spell_obj, "targets", None))

    legal_new_targets = _resolve_target_refs(
        effect.get("legal_target_refs")
        if "legal_target_refs" in effect
        else ctx_map.get("legal_target_refs")
    )
    return spell_ref, spell_label, eligible, original_targets, legal_new_targets


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FiresOfInventionRestrictionIntent:
    controller: str
    source_ref: str
    source_object_id: str
    is_your_turn: bool
    spells_cast_this_turn: int
    can_cast: bool
    reason: str | None


@dataclass(frozen=True, slots=True)
class FiresOfInventionFreeCastIntent:
    controller: str
    source_ref: str
    source_object_id: str
    card_ref: str
    mana_value: float | None
    land_count: int
    use_free_cast: bool
    allowed: bool
    reason: str | None


@dataclass(frozen=True, slots=True)
class LuckyCloverCopyIntent:
    controller: str
    source_ref: str
    source_object_id: str
    spell_ref: str
    spell_label: str
    copy_stack_id: str
    copy_ref: str
    original_targets: tuple[str, ...]
    chosen_targets: tuple[str, ...]
    changed_targets: bool
    copied: bool
    reason: str | None = None


P2_B7_29_INTENT_TYPES: tuple[type, ...] = (
    FiresOfInventionRestrictionIntent,
    FiresOfInventionFreeCastIntent,
    LuckyCloverCopyIntent,
)


# ---------------------------------------------------------------------------
# Execution
# ---------------------------------------------------------------------------

def _execute_fires_restriction(
    sink: Any,
    intent: FiresOfInventionRestrictionIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(
            f"Unknown controller for {FIRES_OF_INVENTION_NAME}: {intent.controller!r}"
        )
    details: dict[str, Any] = {
        "card_name": FIRES_OF_INVENTION_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "is_your_turn": intent.is_your_turn,
        "spells_cast_this_turn": intent.spells_cast_this_turn,
        "max_spells_per_turn": FIRES_MAX_SPELLS_PER_TURN,
        "can_cast": intent.can_cast,
        "reason": intent.reason,
    }
    _ensure_stats_list(pstate, FIRES_RESTRICTION_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        FIRES_RESTRICTION_EVENT,
        f"{FIRES_OF_INVENTION_NAME}: can_cast={intent.can_cast} "
        f"(your_turn={intent.is_your_turn}, cast={intent.spells_cast_this_turn})",
        details,
    )
    return intent.controller, details


def _execute_fires_free_cast(
    sink: Any,
    intent: FiresOfInventionFreeCastIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(
            f"Unknown controller for {FIRES_OF_INVENTION_NAME}: {intent.controller!r}"
        )
    if intent.use_free_cast:
        if intent.mana_value is None:
            raise SemanticNodeError(
                f"{FIRES_OF_INVENTION_NAME}: mana value required to cast without paying mana cost"
            )
        allowed, reason = can_cast_free_with_fires_of_invention(
            sink,
            intent.controller,
            intent.mana_value,
            land_count=intent.land_count,
        )
        if not allowed:
            raise SemanticNodeError(
                f"{FIRES_OF_INVENTION_NAME}: cannot cast spell without paying mana cost ({reason})"
            )
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            stats = {}
            pstate.stats = stats
        current = int(stats.get(FIRES_SPELLS_CAST_STATS_KEY, 0) or 0)
        stats[FIRES_SPELLS_CAST_STATS_KEY] = current + 1

    details: dict[str, Any] = {
        "card_name": FIRES_OF_INVENTION_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "card_ref": intent.card_ref,
        "mana_value": intent.mana_value,
        "land_count": intent.land_count,
        "use_free_cast": intent.use_free_cast,
        "allowed": intent.allowed,
        "alternative_cost": "without_paying_mana_cost" if intent.use_free_cast else None,
        "reason": intent.reason,
    }
    _ensure_stats_list(pstate, FIRES_FREE_CAST_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        FIRES_FREE_CAST_EVENT,
        f"{FIRES_OF_INVENTION_NAME}: free_cast={intent.use_free_cast} "
        f"(card={intent.card_ref!r}, mv={intent.mana_value}, lands={intent.land_count})",
        details,
    )
    return intent.controller, details


def _execute_lucky_clover(
    sink: Any,
    intent: LuckyCloverCopyIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    pstate = players.get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(
            f"Unknown controller for {LUCKY_CLOVER_NAME}: {intent.controller!r}"
        )

    if intent.copied:
        stack = getattr(state, "stack", None)
        if isinstance(stack, list):
            copy_item = StackItem(
                stack_id=intent.copy_stack_id,
                ref=intent.copy_ref,
                kind="spell_copy",
                controller=intent.controller,
                label=f"{intent.spell_label} (Copy)",
                card_object_id=None,
                source_object_id=intent.source_object_id or None,
                targets=list(intent.chosen_targets),
                context={
                    "is_copy": True,
                    "is_adventure": True,
                    "copied_from": intent.spell_ref,
                    "original_targets": list(intent.original_targets),
                    "targets": list(intent.chosen_targets),
                    "changed_targets": intent.changed_targets,
                    "copied_by": LUCKY_CLOVER_NAME,
                },
            )
            stack.append(copy_item)

    details: dict[str, Any] = {
        "card_name": LUCKY_CLOVER_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "spell_ref": intent.spell_ref,
        "spell_label": intent.spell_label,
        "copied": intent.copied,
        "copy_stack_id": intent.copy_stack_id if intent.copied else None,
        "copy_ref": intent.copy_ref if intent.copied else None,
        "original_targets": list(intent.original_targets),
        "chosen_targets": list(intent.chosen_targets),
        "changed_targets": intent.changed_targets,
        "reason": intent.reason,
    }
    _ensure_stats_list(pstate, LUCKY_CLOVER_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        LUCKY_CLOVER_EVENT,
        f"{LUCKY_CLOVER_NAME}: copied={intent.copied} spell={intent.spell_label!r} "
        f"changed_targets={intent.changed_targets}",
        details,
    )
    return intent.controller, details


def execute_p2_b7_29_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, FiresOfInventionRestrictionIntent):
        return _execute_fires_restriction(sink, intent)
    if isinstance(intent, FiresOfInventionFreeCastIntent):
        return _execute_fires_free_cast(sink, intent)
    if isinstance(intent, LuckyCloverCopyIntent):
        return _execute_lucky_clover(sink, intent)
    raise TypeError(f"Unsupported p2_b7_29 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_29_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_29_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    source_object_id = str(
        raw_effect.get("source_object_id")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if source_object_id:
        bound["source_object_id"] = source_object_id
    if op == FIRES_RESTRICTION_OP:
        bound["is_your_turn"] = _resolve_is_your_turn(host, controller, raw_effect, item)
        bound["spells_cast_this_turn"] = _resolve_spells_cast_this_turn(
            host, controller, raw_effect, item
        )
    elif op == FIRES_FREE_CAST_OP:
        bound["land_count"] = count_controlled_lands(host, controller)
        mv = _resolve_spell_mana_value(host, raw_effect, item)
        if mv is not None:
            bound["mana_value"] = mv
    elif op == LUCKY_CLOVER_OP:
        spell_ref, spell_label, eligible, orig_targets, legal_targets = (
            _resolve_adventure_spell_info(host, raw_effect, item)
        )
        bound["spell_ref"] = spell_ref
        bound["spell_label"] = spell_label
        bound["is_adventure_eligible"] = eligible
        bound["original_targets"] = list(orig_targets)
        bound["legal_target_refs"] = list(legal_targets)
    return bound
