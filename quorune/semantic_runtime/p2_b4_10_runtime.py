"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-130`` (``p2-b4-10``).

Cards covered:
1. Sigardian Zealot (``30aecffc-bbbf-44d0-8002-0ee5982f27b9``, ``{4}{G}``
   Creature — Human Cleric, ``3/3``)
   - ``At the beginning of combat on your turn, choose any number of creatures
     with different powers. Each of them gets +X/+X and gains vigilance until
     end of turn, where X is this creature's power.``
   - CR 507.1 / 603.2 / 613.1f / 613.4c / 702.20.

2. Undead Alchemist (``3807e6fe-0555-4b09-aef2-efd58abaf669``, ``{3}{U}``
   Creature — Zombie, ``4/2``)
   - ``If a Zombie you control would deal combat damage to a player, instead
     that player mills that many cards.``
   - ``Whenever a creature card is put into an opponent's graveyard from their
     library, exile that card and create a 2/2 black Zombie creature token.``
   - CR 111.1 / 120.1 / 400.7 / 603.2 / 614.1a / 701.10 / 701.13.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..model import CardInstance, Event, StackItem
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

SIGARDIAN_ZEALOT_NAME = "Sigardian Zealot"
SIGARDIAN_ZEALOT_ORACLE_ID = "30aecffc-bbbf-44d0-8002-0ee5982f27b9"
SIGARDIAN_ZEALOT_CAPABILITY = (
    "trigger.beginning_of_combat.sigardian_zealot_distinct_power_buff"
)
SIGARDIAN_ZEALOT_TEMPLATE_ID = "p2-b4-10-sigardian-zealot-combat-v1"
SIGARDIAN_ZEALOT_OP = "p2_b4_10_sigardian_zealot_combat"
SIGARDIAN_ZEALOT_HANDLER_ID = "choice.p2_b4_10.sigardian_zealot_combat.v1"
SIGARDIAN_ZEALOT_EVENT = "p2.b4_10.sigardian_zealot.combat_buff"
SIGARDIAN_ZEALOT_BUFF_ANNOTATION = "sigardian_zealot_eot_buffs"
SIGARDIAN_ZEALOT_DEPS: tuple[str, ...] = (
    SIGARDIAN_ZEALOT_CAPABILITY,
    "trigger.placement.apnap",
)

UNDEAD_ALCHEMIST_NAME = "Undead Alchemist"
UNDEAD_ALCHEMIST_ORACLE_ID = "3807e6fe-0555-4b09-aef2-efd58abaf669"
UNDEAD_ALCHEMIST_COMBAT_MILL_CAPABILITY = (
    "damage.replacement.undead_alchemist_zombie_combat_mill"
)
UNDEAD_ALCHEMIST_EXILE_ZOMBIE_CAPABILITY = (
    "trigger.library_to_graveyard.undead_alchemist_exile_and_zombie"
)
UNDEAD_ALCHEMIST_COMBAT_MILL_TEMPLATE_ID = "p2-b4-10-undead-alchemist-combat-mill-v1"
UNDEAD_ALCHEMIST_EXILE_ZOMBIE_TEMPLATE_ID = "p2-b4-10-undead-alchemist-exile-zombie-v1"
UNDEAD_ALCHEMIST_COMBAT_MILL_OP = "p2_b4_10_undead_alchemist_combat_mill"
UNDEAD_ALCHEMIST_EXILE_ZOMBIE_OP = "p2_b4_10_undead_alchemist_exile_zombie"
UNDEAD_ALCHEMIST_COMBAT_MILL_HANDLER_ID = (
    "choice.p2_b4_10.undead_alchemist_combat_mill.v1"
)
UNDEAD_ALCHEMIST_EXILE_ZOMBIE_HANDLER_ID = (
    "choice.p2_b4_10.undead_alchemist_exile_zombie.v1"
)
UNDEAD_ALCHEMIST_COMBAT_MILL_EVENT = "p2.b4_10.undead_alchemist.combat_mill"
UNDEAD_ALCHEMIST_EXILE_ZOMBIE_EVENT = "p2.b4_10.undead_alchemist.exile_and_zombie"
UNDEAD_ALCHEMIST_COMBAT_MILL_DEPS: tuple[str, ...] = (
    UNDEAD_ALCHEMIST_COMBAT_MILL_CAPABILITY,
    "damage.replacement.order",
)
UNDEAD_ALCHEMIST_EXILE_ZOMBIE_DEPS: tuple[str, ...] = (
    UNDEAD_ALCHEMIST_EXILE_ZOMBIE_CAPABILITY,
    "trigger.placement.apnap",
)

P2_B4_10_ORACLE_IDS: dict[str, str] = {
    SIGARDIAN_ZEALOT_NAME: SIGARDIAN_ZEALOT_ORACLE_ID,
    UNDEAD_ALCHEMIST_NAME: UNDEAD_ALCHEMIST_ORACLE_ID,
}

P2_B4_10_OPS: frozenset[str] = frozenset(
    {
        SIGARDIAN_ZEALOT_OP,
        UNDEAD_ALCHEMIST_COMBAT_MILL_OP,
        UNDEAD_ALCHEMIST_EXILE_ZOMBIE_OP,
    }
)

P2_B4_10_CAPABILITIES: tuple[str, ...] = (
    SIGARDIAN_ZEALOT_CAPABILITY,
    UNDEAD_ALCHEMIST_COMBAT_MILL_CAPABILITY,
    UNDEAD_ALCHEMIST_EXILE_ZOMBIE_CAPABILITY,
)

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _emit_event(
    sink: Any,
    actor: str | None,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    changed_objects: list[str] | tuple[str, ...] = (),
    changed_players: list[str] | tuple[str, ...] = (),
) -> Event:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        try:
            return log_fn(
                actor,
                code,
                summary,
                dict(details),
                importance=2,
                changed_objects=list(changed_objects),
                changed_players=list(changed_players),
            )
        except TypeError:
            pass
    state = sink.state
    state.event_sequence = int(getattr(state, "event_sequence", 0)) + 1
    event = Event(
        event_id=state.event_sequence,
        revision=int(getattr(state, "revision", 0)),
        turn_sequence=int(getattr(state, "turn_sequence", 0)),
        active_player=getattr(state, "active_player", None),
        phase=str(getattr(state, "phase", "")),
        step=str(getattr(state, "step", "")),
        actor=actor,
        code=code,
        summary=summary,
        details=dict(details),
        visibility="public",
        importance=2,
        changed_objects=list(changed_objects),
        changed_players=list(changed_players),
    )
    state.events.append(event)
    updater = getattr(sink, "_update_yield_change_epochs", None)
    if callable(updater):
        updater(event)
    return event


def _card_db(host: Any) -> Any:
    return getattr(host, "card_db", None) or getattr(host, "db", None)


def _card_type_line(host: Any, card: CardInstance | None) -> str:
    if card is None:
        return ""
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
            if isinstance(data, Mapping):
                tl = data.get("type_line")
                if isinstance(tl, str) and tl.strip():
                    return tl
        except Exception:
            pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    printed_tl = getattr(card, "type_line", None)
    if isinstance(printed_tl, str) and printed_tl.strip():
        return printed_tl
    db = _card_db(host)
    if db is not None:
        oid = getattr(card, "oracle_id", None)
        if oid:
            try:
                rec = db.by_oracle_id(oid)
                if rec is not None and getattr(rec, "type_line", None):
                    return str(rec.type_line)
            except Exception:
                pass
        name = getattr(card, "printed_name", None)
        if name:
            try:
                rec = db.lookup(name)
                if rec is not None and getattr(rec, "type_line", None):
                    return str(rec.type_line)
            except Exception:
                pass
    return ""


def _is_creature_card(host: Any, card: CardInstance | None) -> bool:
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def _is_zombie_card(host: Any, card: CardInstance | None) -> bool:
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, subtypes, _ = type_parts(tl)
    return "zombie" in subtypes and ("creature" in types or "kindred" in types)


def _find_card_by_object_id(state: Any, object_id: str | None) -> CardInstance | None:
    if not object_id:
        return None
    return state.cards.get(object_id)


def _find_card_by_ref(state: Any, ref: str | None) -> CardInstance | None:
    if not ref:
        return None
    for card in state.cards.values():
        if getattr(card, "ref", None) == ref or getattr(card, "object_id", None) == ref:
            return card
    return None


def _is_on_battlefield(state: Any, card: CardInstance | None) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "phased_out", False):
        return False
    ctrl = getattr(card, "controller", None) or getattr(card, "owner", None)
    player = state.players.get(ctrl) if ctrl else None
    if player is None:
        return False
    return card.object_id in player.zones.get("battlefield", ())


def _player_seats(host: Any, actor: str) -> tuple[str, ...]:
    state = host.state
    seats = tuple(getattr(state, "turn_order", None) or state.players.keys())
    active = getattr(state, "active_player", None)
    if active not in seats:
        active = actor if actor in seats else seats[0]
    return apnap_order(seats, active)


def _card_power(host: Any, card: CardInstance) -> int:
    ann = getattr(card, "annotations", None)
    temp_bonus = 0
    if isinstance(ann, Mapping):
        try:
            temp_bonus = int(ann.get("temp_power_bonus", 0))
        except (TypeError, ValueError):
            temp_bonus = 0
    query_fn = getattr(host, "_public_object_query_result", None)
    if callable(query_fn):
        try:
            row = query_fn(card, _maximum_layer=None)
            eff_p = getattr(row, "effective_power", None)
            if eff_p is not None:
                return int(eff_p) + temp_bonus
        except Exception:
            pass
    if isinstance(ann, Mapping):
        base = ann.get("power")
        if base is not None:
            try:
                counters = getattr(card, "counters", {}) or {}
                c_delta = int(counters.get("+1/+1", 0)) - int(counters.get("-1/-1", 0))
                return int(base) + temp_bonus + c_delta
            except (TypeError, ValueError):
                pass
    printed_p = getattr(card, "power", None)
    if printed_p is not None:
        try:
            return int(printed_p) + temp_bonus
        except (TypeError, ValueError):
            pass
    return temp_bonus


def _card_toughness(host: Any, card: CardInstance) -> int:
    ann = getattr(card, "annotations", None)
    temp_bonus = 0
    if isinstance(ann, Mapping):
        try:
            temp_bonus = int(ann.get("temp_toughness_bonus", 0))
        except (TypeError, ValueError):
            temp_bonus = 0
    query_fn = getattr(host, "_public_object_query_result", None)
    if callable(query_fn):
        try:
            row = query_fn(card, _maximum_layer=None)
            eff_t = getattr(row, "effective_toughness", None)
            if eff_t is not None:
                return int(eff_t) + temp_bonus
        except Exception:
            pass
    if isinstance(ann, Mapping):
        base = ann.get("toughness")
        if base is not None:
            try:
                counters = getattr(card, "counters", {}) or {}
                c_delta = int(counters.get("+1/+1", 0)) - int(counters.get("-1/-1", 0))
                return int(base) + temp_bonus + c_delta
            except (TypeError, ValueError):
                pass
    printed_t = getattr(card, "toughness", None)
    if printed_t is not None:
        try:
            return int(printed_t) + temp_bonus
        except (TypeError, ValueError):
            pass
    return temp_bonus


card_effective_power_p2_b4_10 = _card_power
card_effective_toughness_p2_b4_10 = _card_toughness


def _next_stack_ids(state: Any) -> tuple[str, str]:
    seq = int(getattr(state, "stack_sequence", 0)) + 1
    state.stack_sequence = seq
    return f"stack-{seq}", f"st-{seq}"


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class SigardianZealotCombatIntent:
    actor: str
    source_object_id: str = ""
    source_ref: str = ""
    stack_ref: str = ""
    chosen_refs: tuple[str, ...] = ()
    chosen_object_ids: tuple[str, ...] = ()
    x_power: int | None = None
    reason: str = SIGARDIAN_ZEALOT_NAME


@dataclass(frozen=True, slots=True)
class UndeadAlchemistCombatMillIntent:
    actor: str
    source_object_id: str = ""
    source_ref: str = ""
    zombie_object_id: str = ""
    zombie_ref: str = ""
    damaged_player: str = ""
    amount: int = 0
    is_combat: bool = True
    target_kind: str = "player"
    reason: str = UNDEAD_ALCHEMIST_NAME


@dataclass(frozen=True, slots=True)
class UndeadAlchemistExileZombieIntent:
    actor: str
    source_object_id: str = ""
    source_ref: str = ""
    stack_ref: str = ""
    card_object_id: str = ""
    card_ref: str = ""
    card_owner: str = ""
    reason: str = UNDEAD_ALCHEMIST_NAME


P2_B4_10_INTENT_TYPES = (
    SigardianZealotCombatIntent,
    UndeadAlchemistCombatMillIntent,
    UndeadAlchemistExileZombieIntent,
)

# ---------------------------------------------------------------------------
# Sigardian Zealot helpers
# ---------------------------------------------------------------------------


def sigardian_zealot_eligible_creatures(host: Any) -> list[dict[str, Any]]:
    """Return metadata for every creature currently on the battlefield."""
    state = host.state
    result: list[dict[str, Any]] = []
    seen: set[str] = set()
    for seat in _player_seats(host, getattr(state, "active_player", "") or ""):
        player = state.players.get(seat)
        if player is None:
            continue
        for oid in player.zones.get("battlefield", ()):
            if oid in seen:
                continue
            card = state.cards.get(oid)
            if card is None or not _is_on_battlefield(state, card):
                continue
            if not _is_creature_card(host, card):
                continue
            seen.add(oid)
            result.append(
                {
                    "object_id": card.object_id,
                    "ref": card.ref,
                    "name": card.printed_name,
                    "controller": card.controller or seat,
                    "power": _card_power(host, card),
                }
            )
    return result


def validate_distinct_powers(
    power_by_ref: Mapping[str, int],
    chosen_refs: tuple[str, ...] | list[str],
) -> None:
    """Raise ``ValueError`` if any chosen ref is illegal, duplicated, or shares a power."""
    seen_refs: set[str] = set()
    seen_powers: dict[int, str] = {}
    for ref in chosen_refs:
        if ref not in power_by_ref:
            raise ValueError(f"Illegal {SIGARDIAN_ZEALOT_NAME} creature choice: {ref!r}")
        if ref in seen_refs:
            raise ValueError(f"Duplicate {SIGARDIAN_ZEALOT_NAME} creature choice: {ref!r}")
        seen_refs.add(ref)
        power = int(power_by_ref[ref])
        if power in seen_powers:
            raise ValueError(
                f"{SIGARDIAN_ZEALOT_NAME} requires creatures with different powers: "
                f"{seen_powers[power]!r} and {ref!r} both have power {power}"
            )
        seen_powers[power] = ref


def apply_sigardian_zealot_eot_buff(
    card: CardInstance,
    x_power: int,
    turn_sequence: int,
) -> dict[str, Any]:
    """Apply ``+X/+X`` and vigilance until end of ``turn_sequence`` on ``card``."""
    ann = dict(card.annotations) if isinstance(card.annotations, Mapping) else {}
    raw_buffs = ann.get(SIGARDIAN_ZEALOT_BUFF_ANNOTATION)
    buffs = list(raw_buffs) if isinstance(raw_buffs, list) else []
    delta = int(x_power)
    buff_entry: dict[str, Any] = {
        "turn_sequence": int(turn_sequence),
        "power_delta": delta,
        "toughness_delta": delta,
        "keyword": "vigilance",
    }
    buffs.append(buff_entry)
    ann[SIGARDIAN_ZEALOT_BUFF_ANNOTATION] = buffs

    ann["temp_power_bonus"] = int(ann.get("temp_power_bonus", 0)) + delta
    ann["temp_toughness_bonus"] = int(ann.get("temp_toughness_bonus", 0)) + delta

    raw_kws = ann.get("keywords")
    kws = list(raw_kws) if isinstance(raw_kws, (list, tuple)) else []
    if not any(str(k).strip().lower() == "vigilance" for k in kws):
        kws.append("vigilance")
        buff_entry["granted_vigilance"] = True
    else:
        buff_entry["granted_vigilance"] = False
    ann["keywords"] = kws

    raw_temp_kws = ann.get("temp_keywords")
    temp_kws = list(raw_temp_kws) if isinstance(raw_temp_kws, (list, tuple)) else []
    temp_kws.append({"keyword": "vigilance", "turn_sequence": int(turn_sequence)})
    ann["temp_keywords"] = temp_kws

    card.annotations = ann
    return buff_entry


def clear_sigardian_zealot_eot_buffs(state: Any, turn_sequence: int) -> int:
    """Expire Sigardian Zealot until-end-of-turn buffs created on ``turn_sequence``."""
    target_turn = int(turn_sequence)
    cleared = 0
    for card in state.cards.values():
        ann = card.annotations if isinstance(card.annotations, Mapping) else None
        if not ann or SIGARDIAN_ZEALOT_BUFF_ANNOTATION not in ann:
            continue
        raw_buffs = ann.get(SIGARDIAN_ZEALOT_BUFF_ANNOTATION)
        if not isinstance(raw_buffs, list) or not raw_buffs:
            continue
        kept: list[dict[str, Any]] = []
        removed: list[dict[str, Any]] = []
        for entry in raw_buffs:
            if isinstance(entry, Mapping) and int(entry.get("turn_sequence", -1)) == target_turn:
                removed.append(dict(entry))
            else:
                kept.append(entry)
        if not removed:
            continue
        new_ann = dict(ann)
        p_sub = sum(int(e.get("power_delta", 0)) for e in removed)
        t_sub = sum(int(e.get("toughness_delta", 0)) for e in removed)
        new_ann["temp_power_bonus"] = int(new_ann.get("temp_power_bonus", 0)) - p_sub
        new_ann["temp_toughness_bonus"] = int(new_ann.get("temp_toughness_bonus", 0)) - t_sub
        if kept:
            new_ann[SIGARDIAN_ZEALOT_BUFF_ANNOTATION] = kept
        else:
            new_ann.pop(SIGARDIAN_ZEALOT_BUFF_ANNOTATION, None)

        raw_temp_kws = new_ann.get("temp_keywords")
        if isinstance(raw_temp_kws, list):
            new_temp_kws = [
                kw
                for kw in raw_temp_kws
                if not (
                    isinstance(kw, Mapping)
                    and str(kw.get("keyword", "")).lower() == "vigilance"
                    and int(kw.get("turn_sequence", -1)) == target_turn
                )
            ]
            new_ann["temp_keywords"] = new_temp_kws
        else:
            new_temp_kws = []

        granted_any = any(bool(e.get("granted_vigilance")) for e in removed)
        still_granted = any(
            isinstance(e, Mapping) and bool(e.get("granted_vigilance")) for e in kept
        ) or any(
            isinstance(kw, Mapping) and str(kw.get("keyword", "")).lower() == "vigilance"
            for kw in new_temp_kws
        )
        if granted_any and not still_granted:
            raw_kws = new_ann.get("keywords")
            if isinstance(raw_kws, list):
                new_ann["keywords"] = [
                    k for k in raw_kws if str(k).strip().lower() != "vigilance"
                ]

        card.annotations = new_ann
        cleared += len(removed)
    return cleared


def queue_sigardian_zealot_combat_triggers(
    host: Any,
    active_player: str,
) -> list[StackItem]:
    """Queue beginning-of-combat triggers for Sigardian Zealots controlled by ``active_player``."""
    state = host.state
    player = state.players.get(active_player)
    if player is None:
        return []
    queued: list[StackItem] = []
    for oid in list(player.zones.get("battlefield", ())):
        card = state.cards.get(oid)
        if card is None or not _is_on_battlefield(state, card):
            continue
        if card.printed_name != SIGARDIAN_ZEALOT_NAME and getattr(card, "oracle_id", None) != SIGARDIAN_ZEALOT_ORACLE_ID:
            continue
        stack_id, stack_ref = _next_stack_ids(state)
        effect = {
            "op": SIGARDIAN_ZEALOT_OP,
            "p2_b4_10_version": 1,
            "controller": active_player,
            "source_object_id": card.object_id,
            "source_ref": card.ref,
            "stack_ref": stack_ref,
        }
        item = StackItem(
            ref=stack_ref,
            stack_id=stack_id,
            label=f"{SIGARDIAN_ZEALOT_NAME} (beginning of combat)",
            kind="trigger",
            controller=active_player,
            card_object_id=None,
            source_ref=card.ref,
            context={"effects": [effect], "source_object_id": card.object_id},
        )
        state.stack.append(item)
        queued.append(item)
    return queued


# ---------------------------------------------------------------------------
# Undead Alchemist helpers
# ---------------------------------------------------------------------------


def find_active_undead_alchemist(
    host: Any,
    controller: str,
) -> CardInstance | None:
    """Return an unphased Undead Alchemist controlled by ``controller`` on the battlefield."""
    state = host.state
    player = state.players.get(controller)
    if player is None:
        return None
    for oid in player.zones.get("battlefield", ()):
        card = state.cards.get(oid)
        if card is None or not _is_on_battlefield(state, card):
            continue
        if (
            card.printed_name == UNDEAD_ALCHEMIST_NAME
            or getattr(card, "oracle_id", None) == UNDEAD_ALCHEMIST_ORACLE_ID
        ):
            return card
    return None


def _do_mill(host: Any, target_player: str, count: int, reason: str) -> list[CardInstance]:
    from ..milling import MillRequest, mill_cards

    if count <= 0:
        return []
    result = mill_cards(host, MillRequest(target_player, target_player, count, reason))
    if isinstance(result, Mapping):
        cards = result.get("cards") or result.get("milled_cards") or ()
        return list(cards)
    moved_refs = getattr(result, "moved_refs", None) or getattr(result, "milled_refs", None) or ()
    out: list[CardInstance] = []
    for ref in moved_refs:
        card = _find_card_by_ref(host.state, ref)
        if card is not None:
            out.append(card)
    if not out:
        moved_ids = getattr(result, "moved_object_ids", None) or ()
        for oid in moved_ids:
            card = _find_card_by_object_id(host.state, oid)
            if card is not None:
                out.append(card)
    return out


def replace_zombie_combat_damage_with_mill(
    host: Any,
    *,
    source_card: CardInstance | None,
    damaged_player: str,
    amount: int,
    is_combat: bool = True,
    target_kind: str = "player",
    queue_triggers: bool = True,
) -> dict[str, Any]:
    """Apply Undead Alchemist's combat-damage-to-mill replacement effect.

    Returns a dict with ``replaced`` (bool), ``prevented_damage`` (int),
    ``milled_count`` (int), ``milled_refs`` (tuple[str, ...]), and
    ``queued_triggers`` (tuple[StackItem, ...]).
    """
    if (
        not is_combat
        or target_kind != "player"
        or type(amount) is not int
        or amount <= 0
        or source_card is None
    ):
        return {
            "replaced": False,
            "prevented_damage": 0,
            "milled_count": 0,
            "milled_refs": (),
            "queued_triggers": (),
        }
    if not _is_zombie_card(host, source_card):
        return {
            "replaced": False,
            "prevented_damage": 0,
            "milled_count": 0,
            "milled_refs": (),
            "queued_triggers": (),
        }
    controller = getattr(source_card, "controller", None) or ""
    alchemist = find_active_undead_alchemist(host, controller)
    if alchemist is None:
        return {
            "replaced": False,
            "prevented_damage": 0,
            "milled_count": 0,
            "milled_refs": (),
            "queued_triggers": (),
        }

    milled_cards = _do_mill(host, damaged_player, amount, UNDEAD_ALCHEMIST_NAME)
    milled_refs = tuple(c.ref for c in milled_cards)
    queued: list[StackItem] = []
    if queue_triggers and milled_cards:
        for card in milled_cards:
            if getattr(card, "zone", None) == "graveyard":
                queued.extend(
                    queue_undead_alchemist_triggers_for_card(
                        host,
                        card=card,
                        owner=getattr(card, "owner", damaged_player),
                        from_zone="library",
                    )
                )

    _emit_event(
        host,
        controller,
        UNDEAD_ALCHEMIST_COMBAT_MILL_EVENT,
        (
            f"{UNDEAD_ALCHEMIST_NAME}: replaced {amount} combat damage from "
            f"{source_card.printed_name} to {damaged_player} with milling {len(milled_cards)} card(s)."
        ),
        {
            "source_ref": alchemist.ref,
            "zombie_object_id": source_card.object_id,
            "zombie_ref": source_card.ref,
            "damaged_player": damaged_player,
            "prevented_damage": amount,
            "milled_count": len(milled_cards),
            "milled_refs": milled_refs,
        },
        changed_objects=tuple(c.object_id for c in milled_cards),
        changed_players=(damaged_player,),
    )
    return {
        "replaced": True,
        "prevented_damage": amount,
        "milled_count": len(milled_cards),
        "milled_refs": milled_refs,
        "queued_triggers": tuple(queued),
    }


def queue_undead_alchemist_triggers_for_card(
    host: Any,
    *,
    card: CardInstance,
    owner: str,
    from_zone: str,
) -> list[StackItem]:
    """Queue Undead Alchemist triggers when a creature card goes from an opponent's library to graveyard."""
    if from_zone != "library":
        return []
    if not _is_creature_card(host, card):
        return []
    state = host.state
    queued: list[StackItem] = []
    for seat in _player_seats(host, owner):
        if seat == owner:
            # Must be an *opponent's* graveyard.
            continue
        alchemist = find_active_undead_alchemist(host, seat)
        if alchemist is None:
            continue
        stack_id, stack_ref = _next_stack_ids(state)
        effect = {
            "op": UNDEAD_ALCHEMIST_EXILE_ZOMBIE_OP,
            "p2_b4_10_version": 1,
            "controller": seat,
            "source_object_id": alchemist.object_id,
            "source_ref": alchemist.ref,
            "stack_ref": stack_ref,
            "card_object_id": card.object_id,
            "card_ref": card.ref,
            "card_owner": owner,
        }
        item = StackItem(
            ref=stack_ref,
            stack_id=stack_id,
            label=f"{UNDEAD_ALCHEMIST_NAME}: exile {card.printed_name} and create a 2/2 black Zombie token",
            kind="trigger",
            controller=seat,
            card_object_id=None,
            source_ref=alchemist.ref,
            context={"effects": [effect], "source_object_id": alchemist.object_id},
        )
        state.stack.append(item)
        queued.append(item)
    return queued


# ---------------------------------------------------------------------------
# Execution dispatch
# ---------------------------------------------------------------------------


def execute_p2_b4_10_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, SigardianZealotCombatIntent):
        return intent.actor, _execute_sigardian_zealot_combat(sink, intent)
    if isinstance(intent, UndeadAlchemistCombatMillIntent):
        return intent.actor, _execute_undead_alchemist_combat_mill(sink, intent)
    if isinstance(intent, UndeadAlchemistExileZombieIntent):
        return intent.actor, _execute_undead_alchemist_exile_zombie(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_10 intent type: {type(intent).__name__}")


def _execute_sigardian_zealot_combat(
    sink: Any,
    intent: SigardianZealotCombatIntent,
) -> dict[str, Any]:
    state = sink.state
    turn_seq = int(getattr(state, "turn_sequence", 0))
    source = _find_card_by_object_id(state, intent.source_object_id) or _find_card_by_ref(
        state, intent.source_ref
    )
    if intent.x_power is not None:
        x_power = int(intent.x_power)
    elif source is not None and _is_on_battlefield(state, source):
        x_power = _card_power(sink, source)
    else:
        x_power = 0

    chosen_targets: list[CardInstance] = []
    seen_oids: set[str] = set()
    for oid in intent.chosen_object_ids:
        card = _find_card_by_object_id(state, oid)
        if card is not None and _is_on_battlefield(state, card) and card.object_id not in seen_oids:
            chosen_targets.append(card)
            seen_oids.add(card.object_id)
    if not chosen_targets and intent.chosen_refs:
        for ref in intent.chosen_refs:
            card = _find_card_by_ref(state, ref)
            if card is not None and _is_on_battlefield(state, card) and card.object_id not in seen_oids:
                chosen_targets.append(card)
                seen_oids.add(card.object_id)

    buffed_refs: list[str] = []
    buffed_oids: list[str] = []
    for card in chosen_targets:
        apply_sigardian_zealot_eot_buff(card, x_power, turn_seq)
        buffed_refs.append(card.ref)
        buffed_oids.append(card.object_id)

    _emit_event(
        sink,
        intent.actor,
        SIGARDIAN_ZEALOT_EVENT,
        (
            f"{SIGARDIAN_ZEALOT_NAME}: {len(buffed_refs)} creature(s) got "
            f"+{x_power}/+{x_power} and gained vigilance until end of turn."
        ),
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "stack_ref": intent.stack_ref,
            "x_power": x_power,
            "buffed_refs": tuple(buffed_refs),
            "buffed_object_ids": tuple(buffed_oids),
            "keyword": "vigilance",
            "turn_sequence": turn_seq,
        },
        changed_objects=tuple(buffed_oids),
        changed_players=(intent.actor,),
    )
    return {
        "x_power": x_power,
        "buffed_count": len(buffed_refs),
        "buffed_refs": tuple(buffed_refs),
        "buffed_object_ids": tuple(buffed_oids),
    }


def _execute_undead_alchemist_combat_mill(
    sink: Any,
    intent: UndeadAlchemistCombatMillIntent,
) -> dict[str, Any]:
    state = sink.state
    zombie = _find_card_by_object_id(state, intent.zombie_object_id) or _find_card_by_ref(
        state, intent.zombie_ref
    )
    return replace_zombie_combat_damage_with_mill(
        sink,
        source_card=zombie,
        damaged_player=intent.damaged_player,
        amount=intent.amount,
        is_combat=intent.is_combat,
        target_kind=intent.target_kind,
    )


def _execute_undead_alchemist_exile_zombie(
    sink: Any,
    intent: UndeadAlchemistExileZombieIntent,
) -> dict[str, Any]:
    from ..token_creation import create_tokens
    from ..zone_transitions import ZoneTransitionOwner

    state = sink.state
    reason = intent.reason or UNDEAD_ALCHEMIST_NAME
    target = _find_card_by_object_id(state, intent.card_object_id) or _find_card_by_ref(
        state, intent.card_ref
    )

    exiled = False
    exiled_ref: str | None = None
    changed_objects: list[str] = []
    if target is not None and getattr(target, "zone", None) == "graveyard":
        ZoneTransitionOwner(sink).move_card(
            target.object_id,
            "exile",
            exiling_controller=intent.actor,
            reason=reason,
        )
        exiled = getattr(target, "zone", None) == "exile"
        if exiled:
            exiled_ref = target.ref
            changed_objects.append(target.object_id)

    # CR 608.2c: token creation does NOT depend on whether the card was still in the graveyard.
    created_refs = tuple(
        create_tokens(
            sink,
            intent.actor,
            name="Zombie",
            quantity=1,
            tapped=False,
            characteristics={
                "type_line": "Creature \u2014 Zombie",
                "card_types": ["Creature"],
                "subtypes": ["Zombie"],
                "colors": ["B"],
                "power": 2,
                "toughness": 2,
            },
            reason=reason,
        )
    )

    _emit_event(
        sink,
        intent.actor,
        UNDEAD_ALCHEMIST_EXILE_ZOMBIE_EVENT,
        (
            f"{UNDEAD_ALCHEMIST_NAME}: "
            + (f"exiled {target.printed_name} and " if exiled and target is not None else "")
            + f"created {len(created_refs)} 2/2 black Zombie creature token(s)."
        ),
        {
            "controller": intent.actor,
            "source_ref": intent.source_ref,
            "stack_ref": intent.stack_ref,
            "card_object_id": intent.card_object_id,
            "card_ref": intent.card_ref,
            "card_owner": intent.card_owner,
            "exiled": exiled,
            "exiled_ref": exiled_ref,
            "token_refs": created_refs,
        },
        changed_objects=tuple(changed_objects),
        changed_players=(intent.actor,),
    )
    return {
        "exiled": exiled,
        "exiled_ref": exiled_ref,
        "token_refs": created_refs,
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------


def bind_p2_b4_10_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_10_OPS:
        return None
    if raw_effect.get("p2_b4_10_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b4_10_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("controller") or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["controller"] = actor
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("source_ref"):
        bound["source_ref"] = source_ref

    stack_ref = getattr(item, "ref", None)
    if isinstance(stack_ref, str) and stack_ref and not bound.get("stack_ref"):
        bound["stack_ref"] = stack_ref

    return bound


__all__ = [
    "P2_B4_10_CAPABILITIES",
    "P2_B4_10_INTENT_TYPES",
    "P2_B4_10_OPS",
    "P2_B4_10_ORACLE_IDS",
    "SIGARDIAN_ZEALOT_BUFF_ANNOTATION",
    "SIGARDIAN_ZEALOT_CAPABILITY",
    "SIGARDIAN_ZEALOT_DEPS",
    "SIGARDIAN_ZEALOT_EVENT",
    "SIGARDIAN_ZEALOT_HANDLER_ID",
    "SIGARDIAN_ZEALOT_NAME",
    "SIGARDIAN_ZEALOT_OP",
    "SIGARDIAN_ZEALOT_ORACLE_ID",
    "SIGARDIAN_ZEALOT_TEMPLATE_ID",
    "UNDEAD_ALCHEMIST_COMBAT_MILL_CAPABILITY",
    "UNDEAD_ALCHEMIST_COMBAT_MILL_DEPS",
    "UNDEAD_ALCHEMIST_COMBAT_MILL_EVENT",
    "UNDEAD_ALCHEMIST_COMBAT_MILL_HANDLER_ID",
    "UNDEAD_ALCHEMIST_COMBAT_MILL_OP",
    "UNDEAD_ALCHEMIST_COMBAT_MILL_TEMPLATE_ID",
    "UNDEAD_ALCHEMIST_EXILE_ZOMBIE_CAPABILITY",
    "UNDEAD_ALCHEMIST_EXILE_ZOMBIE_DEPS",
    "UNDEAD_ALCHEMIST_EXILE_ZOMBIE_EVENT",
    "UNDEAD_ALCHEMIST_EXILE_ZOMBIE_HANDLER_ID",
    "UNDEAD_ALCHEMIST_EXILE_ZOMBIE_OP",
    "UNDEAD_ALCHEMIST_EXILE_ZOMBIE_TEMPLATE_ID",
    "UNDEAD_ALCHEMIST_NAME",
    "UNDEAD_ALCHEMIST_ORACLE_ID",
    "SigardianZealotCombatIntent",
    "UndeadAlchemistCombatMillIntent",
    "UndeadAlchemistExileZombieIntent",
    "apply_sigardian_zealot_eot_buff",
    "bind_p2_b4_10_effect",
    "card_effective_power_p2_b4_10",
    "card_effective_toughness_p2_b4_10",
    "clear_sigardian_zealot_eot_buffs",
    "execute_p2_b4_10_intent",
    "find_active_undead_alchemist",
    "queue_sigardian_zealot_combat_triggers",
    "queue_undead_alchemist_triggers_for_card",
    "replace_zombie_combat_damage_with_mill",
    "sigardian_zealot_eligible_creatures",
    "validate_distinct_powers",
]
