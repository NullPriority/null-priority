"""Stage B runtime handlers, binders, and intents for P2 Bundle ``p2-b3-06`` (``p2-sb-66``).

Covers 2 cards:
1. Wilfred Mott (``5a970742-687f-49ed-8822-e2953f4530b6``, ``{3}{W}``)
   - Look to the Stars — At the beginning of your upkeep, put a time counter on
     Wilfred Mott. Then look at the top X cards of your library, where X is the
     number of time counters on Wilfred Mott. You may put a nonland permanent card
     with mana value 3 or less from among them onto the battlefield. Put the rest
     on the bottom of your library in a random order.
     (CR 122.1, 603.2, 608.2h LKI if Wilfred Mott leaves before resolution,
     hidden-info private look, deterministic random bottom ordering.)
2. Zygon Infiltrator (``693c071a-d6b5-4a96-8fe3-8c61fa9406bc``, ``{2}{U}``)
   - Body-print — ``{2}{U}``: Tap another target creature and put a stun counter
     on it. This creature becomes a copy of that creature for as long as that
     creature remains tapped. Activate only as a sorcery.
     (CR 122.1d, 307.5, 602.2, 608.2b, 707.2.)
"""

from __future__ import annotations

import copy
import hashlib
import random
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..characteristic_evaluation import type_parts
from ..counter_placement import place_counters_on_refs
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

WILFRED_NAME = "Wilfred Mott"
WILFRED_ORACLE_ID = "5a970742-687f-49ed-8822-e2953f4530b6"
WILFRED_UPKEEP_OP = "p2_b3_06_wilfred_mott_upkeep"
WILFRED_UPKEEP_HANDLER_ID = "choice.p2-b3-06.wilfred-mott-upkeep.v1"
WILFRED_UPKEEP_CAPABILITY = "trigger.upkeep.wilfred_mott_look_to_the_stars"
WILFRED_UPKEEP_TEMPLATE_ID = "p2-b3-06-wilfred-mott-upkeep-v1"
WILFRED_UPKEEP_DEPS: tuple[str, ...] = (
    "counter.producer.fixed_effect",
    "trigger.placement.apnap",
)
WILFRED_TIME_COUNTER = "time"
WILFRED_MAX_MV = 3

ZYGON_NAME = "Zygon Infiltrator"
ZYGON_ORACLE_ID = "693c071a-d6b5-4a96-8fe3-8c61fa9406bc"
ZYGON_BODY_PRINT_OP = "p2_b3_06_zygon_infiltrator_body_print"
ZYGON_BODY_PRINT_HANDLER_ID = "choice.p2-b3-06.zygon-infiltrator-body-print.v1"
ZYGON_BODY_PRINT_CAPABILITY = "activation.tap_stun_copy.zygon_infiltrator"
ZYGON_BODY_PRINT_TEMPLATE_ID = "p2-b3-06-zygon-infiltrator-body-print-v1"
ZYGON_BODY_PRINT_DEPS: tuple[str, ...] = (
    "counter.producer.fixed_effect",
    "target.revalidate_resolution",
)
ZYGON_STUN_COUNTER = "stun"
ZYGON_COPY_LINK_KEY = "zygon_copy_link"
ZYGON_WATCHERS_KEY = "zygon_copy_watchers"

_NONLAND_PERMANENT_TYPES = frozenset(
    {"artifact", "battle", "creature", "enchantment", "planeswalker"}
)

P2_B3_06_OPS = frozenset({
    WILFRED_UPKEEP_OP,
    ZYGON_BODY_PRINT_OP,
})

P2_B3_06_CAPABILITIES: tuple[str, ...] = (
    WILFRED_UPKEEP_CAPABILITY,
    ZYGON_BODY_PRINT_CAPABILITY,
)

P2_B3_06_ORACLE_IDS: dict[str, str] = {
    WILFRED_NAME: WILFRED_ORACLE_ID,
    ZYGON_NAME: ZYGON_ORACLE_ID,
}


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _invalidate_host_cache(host: Any) -> None:
    if hasattr(host, "_invalidate_characteristic_cache"):
        host._invalidate_characteristic_cache()
    elif hasattr(host, "_characteristic_cache") and isinstance(host._characteristic_cache, dict):
        host._characteristic_cache.clear()


def _card_by_ref(host: Any, ref: str) -> Any | None:
    return next((c for c in host.state.cards.values() if c.ref == ref), None)


def _current_resolving_item(
    sink: Any,
    stack_ref: str,
    actor: str,
    allowed_kinds: frozenset[str],
) -> Any:
    for item in reversed(sink.state.stack):
        if item.ref == stack_ref:
            if (
                item.controller != actor
                or item.kind not in allowed_kinds
                or item.context.get("currently_resolving") is not True
            ):
                raise SemanticNodeError("Stack item is not currently resolving for this actor")
            return item
    raise SemanticNodeError(f"Resolving stack item not found: {stack_ref}")


def _source_identity_for_item(host: Any, item: Any) -> tuple[str, str, str]:
    source_oid = str(item.source_object_id or "")
    source_logical = str(item.context.get("source_logical_object_id") or "")
    source_ref = str(item.context.get("source_ref") or "")
    if source_oid:
        card = host.state.cards.get(source_oid)
        if card is not None:
            if not source_logical:
                source_logical = str(card.logical_object_id or "")
            if not source_ref:
                source_ref = str(card.ref or "")
    if not source_oid and source_ref:
        card = _card_by_ref(host, source_ref)
        if card is not None:
            source_oid = str(card.object_id or "")
            if not source_logical:
                source_logical = str(card.logical_object_id or "")
    return source_oid, source_logical, source_ref


def _card_mana_value(host: Any, card: Any) -> int | None:
    eff = host._effective_card_data(card) if hasattr(host, "_effective_card_data") else {}
    raw = eff.get("mana_value")
    if raw is None:
        raw = eff.get("cmc")
    if raw is None:
        rec = host.card_record(card) if callable(getattr(host, "card_record", None)) else None
        if rec is not None:
            raw = getattr(rec, "mana_value", None)
    if isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        return int(raw)
    return None


def is_wilfred_eligible_card(type_line: str, mana_value: int | None) -> bool:
    """Return True if card is a nonland permanent with mana value 3 or less."""
    if mana_value is None or mana_value > WILFRED_MAX_MV:
        return False
    types, _, _ = type_parts(str(type_line or ""))
    folded = {t.casefold() for t in types}
    if "land" in folded:
        return False
    return bool(folded & _NONLAND_PERMANENT_TYPES)


def _snapshot_copiable_values(host: Any, card: Any) -> dict[str, Any]:
    if hasattr(host, "_copyable_characteristics"):
        return copy.deepcopy(dict(host._copyable_characteristics(card)))
    eff = host._effective_card_data(card)
    return {
        "name": eff.get("name", ""),
        "mana_cost": eff.get("mana_cost", ""),
        "mana_value": eff.get("mana_value", 0),
        "type_line": eff.get("type_line", ""),
        "oracle_text": eff.get("oracle_text", ""),
        "colors": list(eff.get("colors") or ()),
        "keywords": list(eff.get("keywords") or ()),
        "power": eff.get("power"),
        "toughness": eff.get("toughness"),
        "loyalty": eff.get("loyalty"),
        "defense": eff.get("defense"),
    }


def _deterministic_shuffle_refs(state: Any, stack_ref: str, refs: list[str]) -> list[str]:
    if len(refs) <= 1:
        return list(refs)
    seed_material = f"{getattr(state, 'seed', 0)}:{getattr(state, 'turn_number', 0)}:{stack_ref}:{','.join(refs)}"
    digest = hashlib.sha256(seed_material.encode("utf-8")).digest()
    rng = random.Random(int.from_bytes(digest[:8], "big"))
    out = list(refs)
    rng.shuffle(out)
    return out


def _player_library_oids(state: Any, seat: str) -> list[str]:
    player = state.players.get(seat)
    if player is None:
        return []
    zones = getattr(player, "zones", None)
    if isinstance(zones, dict) and "library" in zones:
        return zones["library"]
    return getattr(player, "library", [])


def _move_card_to_battlefield(sink: Any, card: Any, controller: str, *, reason: str) -> None:
    if hasattr(sink, "_move_card_zone"):
        sink._move_card_zone(card, "battlefield", controller=controller, reason=reason)
        return
    if hasattr(sink, "move_card"):
        sink.move_card(card.object_id, "battlefield", controller=controller, reason=reason)
        return
    # Minimal fallback if helper name differs.
    owner = card.owner
    src_zone = card.zone
    owner_player = sink.state.players[owner]
    if src_zone in owner_player.zones and card.object_id in owner_player.zones[src_zone]:
        owner_player.zones[src_zone].remove(card.object_id)
    ctrl_player = sink.state.players[controller]
    if card.object_id not in ctrl_player.zones["battlefield"]:
        ctrl_player.zones["battlefield"].append(card.object_id)
    card.zone = "battlefield"
    card.controller = controller
    card.tapped = False
    card.summoning_sick = True
    card.zone_timestamp = sink._next_zone_timestamp() if hasattr(sink, "_next_zone_timestamp") else card.zone_timestamp + 1
    _invalidate_host_cache(sink)


# ---------------------------------------------------------------------------
# Zygon Infiltrator copy link synchronization
# ---------------------------------------------------------------------------

def _unregister_zygon_watcher(target: Any, source_oid: str) -> None:
    if target is None:
        return
    ann = dict(target.annotations or {})
    watchers = list(ann.get(ZYGON_WATCHERS_KEY) or [])
    new_watchers = [w for w in watchers if w != source_oid]
    if new_watchers != watchers:
        if new_watchers:
            ann[ZYGON_WATCHERS_KEY] = new_watchers
        else:
            ann.pop(ZYGON_WATCHERS_KEY, None)
        target.annotations = ann


def _end_zygon_copy_on_card(host: Any, src_card: Any) -> bool:
    ann = dict(src_card.annotations or {})
    link = ann.pop(ZYGON_COPY_LINK_KEY, None)
    if not isinstance(link, Mapping):
        return False
    prev_overrides = link.get("prev_copy_overrides")
    if prev_overrides is not None:
        ann["copy_overrides"] = copy.deepcopy(prev_overrides)
    else:
        ann.pop("copy_overrides", None)
    src_card.annotations = ann
    target_oid = str(link.get("target_object_id") or "")
    if target_oid:
        _unregister_zygon_watcher(host.state.cards.get(target_oid), str(src_card.object_id))
    return True


def sync_zygon_copy_links(host: Any) -> int:
    """End any Zygon Infiltrator copy effect whose linked target is no longer tapped on the battlefield."""
    changed = 0
    for card in list(host.state.cards.values()):
        ann = card.annotations or {}
        link = ann.get(ZYGON_COPY_LINK_KEY)
        if not isinstance(link, Mapping):
            continue
        if (
            card.zone != "battlefield"
            or card.phased_out
            or (
                link.get("source_logical_object_id")
                and str(card.logical_object_id) != str(link["source_logical_object_id"])
            )
        ):
            if _end_zygon_copy_on_card(host, card):
                changed += 1
            continue
        target_oid = str(link.get("target_object_id") or "")
        target_lid = str(link.get("target_logical_object_id") or "")
        target = host.state.cards.get(target_oid) if target_oid else None
        still_tapped = (
            target is not None
            and target.zone == "battlefield"
            and not target.phased_out
            and bool(target.tapped)
            and (not target_lid or str(target.logical_object_id) == target_lid)
        )
        if not still_tapped:
            if _end_zygon_copy_on_card(host, card):
                changed += 1
    if changed:
        _invalidate_host_cache(host)
    return changed


# ---------------------------------------------------------------------------
# Binder
# ---------------------------------------------------------------------------

def bind_p2_b3_06_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind resolving stack item facts for ``p2_b3_06`` operations."""
    op = raw_effect.get("op")
    if op not in P2_B3_06_OPS:
        return None
    if item.context.get("currently_resolving") is not True:
        raise ValueError(f"{op} requires a currently resolving stack item")

    # Short-circuit multi-step continuations already bound by a choice handler.
    if "stage" in raw_effect:
        return dict(raw_effect)

    source_oid, source_lid, source_ref = _source_identity_for_item(host, item)

    if op == WILFRED_UPKEEP_OP:
        if item.kind not in {"triggered_ability", "triggered_ability_copy"}:
            raise ValueError(f"{op} requires a resolving triggered ability")
        src_card = host.state.cards.get(source_oid) if source_oid else None
        lki_time_counters = 0
        if src_card is not None:
            lki_time_counters = int(src_card.counters.get(WILFRED_TIME_COUNTER, 0) or 0)
        elif "source_counters" in item.context and isinstance(item.context["source_counters"], Mapping):
            lki_time_counters = int(item.context["source_counters"].get(WILFRED_TIME_COUNTER, 0) or 0)
        return {
            "op": WILFRED_UPKEEP_OP,
            "p2_b3_06_version": 1,
            "stage": "init",
            "player": item.controller,
            "controller": item.controller,
            "stack_ref": item.ref,
            "source_object_id": source_oid,
            "source_logical_object_id": source_lid,
            "source_ref": source_ref,
            "lki_time_counters": lki_time_counters,
        }

    if op == ZYGON_BODY_PRINT_OP:
        if item.kind not in {"activated_ability", "activated_ability_copy"}:
            raise ValueError(f"{op} requires a resolving activated ability")
        bound: dict[str, Any] = {
            "op": ZYGON_BODY_PRINT_OP,
            "p2_b3_06_version": 1,
            "stage": "target",
            "player": item.controller,
            "controller": item.controller,
            "stack_ref": item.ref,
            "source_object_id": source_oid,
            "source_logical_object_id": source_lid,
            "source_ref": source_ref,
        }
        prebound = item.context.get("target")
        if prebound is None and isinstance(item.context.get("targets"), (list, tuple)) and item.context["targets"]:
            prebound = item.context["targets"][0]
        if prebound is not None:
            bound["prebound_target"] = str(prebound)
        return bound

    return None


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WilfredMottAddCounterIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    reason: str = WILFRED_NAME


@dataclass(frozen=True, slots=True)
class WilfredMottResolveIntent:
    actor: str
    stack_ref: str
    looked_refs: tuple[str, ...]
    chosen_ref: str | None
    reason: str = WILFRED_NAME


@dataclass(frozen=True, slots=True)
class ZygonBodyPrintIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    target_ref: str | None
    reason: str = ZYGON_NAME


P2_B3_06_INTENT_TYPES = (
    WilfredMottAddCounterIntent,
    WilfredMottResolveIntent,
    ZygonBodyPrintIntent,
)


# ---------------------------------------------------------------------------
# Executors
# ---------------------------------------------------------------------------

def _execute_wilfred_add_counter(sink: Any, intent: WilfredMottAddCounterIntent) -> tuple[str, dict[str, Any]]:
    _current_resolving_item(
        sink,
        intent.stack_ref,
        intent.actor,
        frozenset({"triggered_ability", "triggered_ability_copy"}),
    )
    src_card = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
    if (
        src_card is None
        or src_card.zone != "battlefield"
        or src_card.phased_out
        or (
            intent.source_logical_object_id
            and str(src_card.logical_object_id) != intent.source_logical_object_id
        )
    ):
        return intent.actor, {"counter_added": False, "time_counters_after": 0}
    results = place_counters_on_refs(
        sink,
        actor=intent.actor,
        object_refs=(src_card.ref,),
        counter_name=WILFRED_TIME_COUNTER,
        amount=1,
        reason=intent.reason,
        source_ref=src_card.object_id,
    )
    after = int(src_card.counters.get(WILFRED_TIME_COUNTER, 0) or 0)
    if results:
        after = int(results[0].after)
    return intent.actor, {"counter_added": True, "time_counters_after": after}


def _execute_wilfred_resolve(sink: Any, intent: WilfredMottResolveIntent) -> tuple[str, dict[str, Any]]:
    _current_resolving_item(
        sink,
        intent.stack_ref,
        intent.actor,
        frozenset({"triggered_ability", "triggered_ability_copy"}),
    )
    lib_oids = _player_library_oids(sink.state, intent.actor)
    oid_to_card = sink.state.cards
    looked_cards: list[Any] = []
    for ref in intent.looked_refs:
        card = _card_by_ref(sink, ref)
        if card is not None and card.zone == "library" and card.owner == intent.actor and card.object_id in lib_oids:
            looked_cards.append(card)

    put_ref: str | None = None
    remaining_cards: list[Any] = []
    for card in looked_cards:
        if put_ref is None and intent.chosen_ref and card.ref == intent.chosen_ref:
            eff = sink._effective_card_data(card) if hasattr(sink, "_effective_card_data") else {}
            tl = str(eff.get("type_line") or "")
            mv = _card_mana_value(sink, card)
            if is_wilfred_eligible_card(tl, mv):
                put_ref = card.ref
                continue
        remaining_cards.append(card)

    if put_ref is not None:
        chosen_card = _card_by_ref(sink, put_ref)
        if chosen_card is not None:
            _move_card_to_battlefield(sink, chosen_card, intent.actor, reason=intent.reason)

    # Remove remaining looked-at cards from their current positions and place them
    # on the bottom of the library (index 0 in bottom-to-top list representation).
    lib_oids = _player_library_oids(sink.state, intent.actor)
    remaining_oids = {c.object_id for c in remaining_cards}
    remaining_refs = [c.ref for c in remaining_cards]
    shuffled_refs = _deterministic_shuffle_refs(sink.state, intent.stack_ref, remaining_refs)
    ref_to_oid = {c.ref: c.object_id for c in remaining_cards}
    ordered_bottom_oids = [ref_to_oid[r] for r in shuffled_refs]

    if remaining_oids:
        new_lib = [oid for oid in lib_oids if oid not in remaining_oids]
        # Top of library is the end of the list (index -1) in Quorune; bottom is index 0.
        lib_oids[:] = ordered_bottom_oids + new_lib

    # Log outcome without leaking the identity of bottomed library cards to opponents.
    if hasattr(sink, "_log"):
        sink._log(
            intent.actor,
            "wilfred_mott.look_resolved",
            (
                f"{intent.actor} put {put_ref} onto the battlefield and put "
                f"{len(ordered_bottom_oids)} card(s) on the bottom of their library."
                if put_ref is not None
                else f"{intent.actor} put {len(ordered_bottom_oids)} card(s) on the bottom of their library."
            ),
            {
                "stack": intent.stack_ref,
                "looked_count": len(looked_cards),
                "put_onto_battlefield": put_ref,
                "bottomed_count": len(ordered_bottom_oids),
            },
            importance=1,
            changed_players=[intent.actor],
        )

    return intent.actor, {
        "looked_count": len(looked_cards),
        "put_onto_battlefield": put_ref,
        "bottomed_count": len(ordered_bottom_oids),
    }


def _execute_zygon_body_print(sink: Any, intent: ZygonBodyPrintIntent) -> tuple[str, dict[str, Any]]:
    _current_resolving_item(
        sink,
        intent.stack_ref,
        intent.actor,
        frozenset({"activated_ability", "activated_ability_copy"}),
    )
    if not intent.target_ref:
        return intent.actor, {"target_ref": None, "tapped": False, "stun_after": 0, "became_copy": False}

    target = _card_by_ref(sink, intent.target_ref)
    if target is None or target.zone != "battlefield" or target.phased_out:
        return intent.actor, {"target_ref": None, "tapped": False, "stun_after": 0, "became_copy": False}
    if str(target.object_id) == str(intent.source_object_id):
        return intent.actor, {"target_ref": None, "tapped": False, "stun_after": 0, "became_copy": False}

    eff = sink._effective_card_data(target)
    types, _, _ = type_parts(str(eff.get("type_line") or ""))
    if "creature" not in {t.casefold() for t in types}:
        return intent.actor, {"target_ref": None, "tapped": False, "stun_after": 0, "became_copy": False}
    kws = {str(k).casefold() for k in (eff.get("keywords") or ())}
    if "shroud" in kws or ("hexproof" in kws and target.controller != intent.actor):
        return intent.actor, {"target_ref": None, "tapped": False, "stun_after": 0, "became_copy": False}

    # 1. Tap the target creature (if not already tapped).
    if not target.tapped:
        if hasattr(sink, "_tap_permanent"):
            sink._tap_permanent(target, actor=intent.actor, reason=intent.reason)
        else:
            target.tapped = True

    # 2. Put a stun counter on it.
    results = place_counters_on_refs(
        sink,
        actor=intent.actor,
        object_refs=(target.ref,),
        counter_name=ZYGON_STUN_COUNTER,
        amount=1,
        reason=intent.reason,
        source_ref=intent.source_object_id,
    )
    stun_after = int(target.counters.get(ZYGON_STUN_COUNTER, 0) or 0)
    if results:
        stun_after = int(results[0].after)

    # 3. Zygon Infiltrator becomes a copy of that creature for as long as it remains tapped.
    became_copy = False
    src_card = sink.state.cards.get(intent.source_object_id) if intent.source_object_id else None
    if (
        src_card is not None
        and src_card.zone == "battlefield"
        and not src_card.phased_out
        and target.tapped
        and (
            not intent.source_logical_object_id
            or str(src_card.logical_object_id) == intent.source_logical_object_id
        )
    ):
        overrides = _snapshot_copiable_values(sink, target)
        src_ann = dict(src_card.annotations or {})
        existing_link = src_ann.get(ZYGON_COPY_LINK_KEY)
        if isinstance(existing_link, Mapping):
            old_target_oid = str(existing_link.get("target_object_id") or "")
            if old_target_oid and old_target_oid != str(target.object_id):
                _unregister_zygon_watcher(sink.state.cards.get(old_target_oid), str(src_card.object_id))
            prev_copy_overrides = existing_link.get("prev_copy_overrides")
        else:
            prev_copy_overrides = copy.deepcopy(src_ann.get("copy_overrides")) if "copy_overrides" in src_ann else None

        src_ann[ZYGON_COPY_LINK_KEY] = {
            "source_object_id": str(src_card.object_id),
            "source_logical_object_id": str(src_card.logical_object_id),
            "target_object_id": str(target.object_id),
            "target_logical_object_id": str(target.logical_object_id),
            "prev_copy_overrides": prev_copy_overrides,
        }
        src_ann["copy_overrides"] = overrides
        src_card.annotations = src_ann

        target_ann = dict(target.annotations or {})
        watchers = list(target_ann.get(ZYGON_WATCHERS_KEY) or [])
        src_oid_str = str(src_card.object_id)
        if src_oid_str not in watchers:
            watchers.append(src_oid_str)
            target_ann[ZYGON_WATCHERS_KEY] = watchers
            target.annotations = target_ann

        _invalidate_host_cache(sink)
        became_copy = True

    return intent.actor, {
        "target_ref": target.ref,
        "tapped": bool(target.tapped),
        "stun_after": stun_after,
        "became_copy": became_copy,
    }


def execute_p2_b3_06_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, WilfredMottAddCounterIntent):
        return _execute_wilfred_add_counter(sink, intent)
    if isinstance(intent, WilfredMottResolveIntent):
        return _execute_wilfred_resolve(sink, intent)
    if isinstance(intent, ZygonBodyPrintIntent):
        return _execute_zygon_body_print(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_06 intent: {type(intent).__name__}")
