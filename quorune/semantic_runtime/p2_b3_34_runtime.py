"""Stage B semantic runtime for P2 Batch 3 ``p2-sb-94`` (``p2-b3-34``).

Cards wired:
1. Necron Overlord (``2c0de95f-4269-439c-a1bc-faa11348b185``)
   - ``{2}{B}{B}`` Artifact Creature — Necron Noble (2/5)
   - ``Relentless March — {X}, {T}, Tap X untapped artifacts you control:
     Target opponent loses X life.``
   - Because Necron Overlord is itself an artifact, paying ``{T}`` taps it
     first, so it cannot be chosen as one of the X untapped artifacts to tap
     for its own activation cost (CR 602.2b / CR 601.2h).
   - X may be 0 (cost ``{0}, {T}``, tap 0 artifacts, target opponent loses 0
     life).
   - Integrates with ``x_cost_only`` mana provenance (e.g. mana added via
     Nexos's granted basic-land ability) because the activation cost contains
     ``{X}``.
   - Revalidates the target opponent on resolution (CR 608.2b): fizzles with
     no life loss if the target opponent has left the game.

2. Nexos (``4b9a2d17-205a-49cf-98c3-fd833015da18``)
   - ``{1}{G}`` Creature — Human Tyranid Advisor (2/2)
   - ``Strategic Coordinator — Basic lands you control have "{T}: Add {C}{C}.
     Spend this mana only on costs that contain {X}."``
   - Grants the additional mana ability only while Nexos is on the battlefield
     under the land's controller and not phased out (CR 613.1f).
   - Applies only to permanents with both supertype ``Basic`` and type ``Land``.
   - Produces ``{C}{C}`` tagged with ``restriction="x_cost_only"`` in mana
     provenance (CR 106.6), matching ``quorune.mana_restrictions``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from ..mana_provenance import ManaProvenanceLot, mana_provenance_lots
from ..model import Event, StackItem
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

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
        log_fn(code, summary, **details)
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


def _serialize_provenance_lot(lot: ManaProvenanceLot) -> dict[str, Any]:
    return {
        "bundle": [[color, int(amount)] for color, amount in lot.bundle],
        "snow": bool(lot.snow),
        "restriction": lot.restriction,
        "retention": lot.retention,
        "treasure": bool(lot.treasure),
        "source_ref": lot.source_ref,
        "producer_identity": list(lot.producer_identity) if lot.producer_identity is not None else None,
    }


def _set_provenance_lots(player: Any, lots: Sequence[ManaProvenanceLot]) -> None:
    counters = getattr(player, "counters", None)
    if not isinstance(counters, dict):
        return
    if lots:
        counters[_MANA_PROVENANCE_KEY] = [_serialize_provenance_lot(lot) for lot in lots]
    else:
        counters.pop(_MANA_PROVENANCE_KEY, None)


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
    pool = player.mana_pool
    pool[color] = int(pool.get(color, 0)) + amount
    if restriction is None:
        return
    existing = list(mana_provenance_lots(player))
    existing.append(
        ManaProvenanceLot(
            bundle=((color, amount),),
            restriction=restriction,
            source_ref=source_ref,
        )
    )
    _set_provenance_lots(player, existing)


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
    ordered = apnap_order(state, controller)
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

    if check_summoning_sickness and getattr(source, "summoning_sick", False):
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
