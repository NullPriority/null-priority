"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-109`` (``p2-b3-49``).

Cards covered:
1. Obscura Charm (``884eaa3f-b6af-4f0e-b0e7-cd40666986ce``, SNC)
   - ``Choose one —``
     - ``Return target multicolored permanent card with mana value 3 or less
       from your graveyard to the battlefield tapped.``
     - ``Counter target instant or sorcery spell.``
     - ``Destroy target creature or planeswalker with mana value 3 or less.``

2. Parnesse, the Subtle Brush (``c6040e8d-dac3-4bed-8d1d-d7d44aa10c86``, NCC)
   - ``Whenever you or a permanent you control becomes the target of a spell
     or ability an opponent controls, counter that spell or ability unless
     that player pays 4 life.``
   - ``Whenever you copy a spell, up to one target opponent may also copy
     that spell. They may choose new targets for that copy.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..model import StackItem
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

OBSCURA_CHARM_ORACLE_ID = "884eaa3f-b6af-4f0e-b0e7-cd40666986ce"
OBSCURA_CHARM_NAME = "Obscura Charm"
OBSCURA_CHARM_CAPABILITY = "spell.obscura_charm.modal"
OBSCURA_CHARM_TEMPLATE_ID = "p2-b3-49-obscura-charm-v1"
OBSCURA_CHARM_OP = "p2_b3_49_obscura_charm"
OBSCURA_CHARM_HANDLER_ID = "choice.p2_b3_49.obscura_charm.v1"
OBSCURA_CHARM_EVENT = "p2.b3_49.obscura_charm.resolved"

OBSCURA_MODE_RETURN = "return_multicolored_permanent"
OBSCURA_MODE_COUNTER = "counter_instant_or_sorcery"
OBSCURA_MODE_DESTROY = "destroy_creature_or_planeswalker"
OBSCURA_CHARM_MODES: tuple[str, ...] = (
    OBSCURA_MODE_RETURN,
    OBSCURA_MODE_COUNTER,
    OBSCURA_MODE_DESTROY,
)
OBSCURA_CHARM_MAX_MV = 3

PARNESSE_ORACLE_ID = "c6040e8d-dac3-4bed-8d1d-d7d44aa10c86"
PARNESSE_NAME = "Parnesse, the Subtle Brush"
PARNESSE_TAX_CAPABILITY = "trigger.parnesse.target_tax_counter_unless_pay_4_life"
PARNESSE_COPY_CAPABILITY = "trigger.parnesse.copy_spell_share_with_opponent"
PARNESSE_TAX_TEMPLATE_ID = "p2-b3-49-parnesse-tax-trigger-v1"
PARNESSE_COPY_TEMPLATE_ID = "p2-b3-49-parnesse-copy-trigger-v1"
PARNESSE_TAX_OP = "p2_b3_49_parnesse_tax_trigger"
PARNESSE_COPY_OP = "p2_b3_49_parnesse_copy_trigger"
PARNESSE_TAX_HANDLER_ID = "choice.p2_b3_49.parnesse_tax_trigger.v1"
PARNESSE_COPY_HANDLER_ID = "choice.p2_b3_49.parnesse_copy_trigger.v1"
PARNESSE_TAX_EVENT = "p2.b3_49.parnesse.tax_resolved"
PARNESSE_COPY_EVENT = "p2.b3_49.parnesse.copy_shared"
PARNESSE_LIFE_TAX = 4

P2_B3_49_ORACLE_IDS: dict[str, str] = {
    OBSCURA_CHARM_NAME: OBSCURA_CHARM_ORACLE_ID,
    PARNESSE_NAME: PARNESSE_ORACLE_ID,
}

P2_B3_49_OPS: frozenset[str] = frozenset(
    {
        OBSCURA_CHARM_OP,
        PARNESSE_TAX_OP,
        PARNESSE_COPY_OP,
    }
)

P2_B3_49_CAPABILITIES: frozenset[str] = frozenset(
    {
        OBSCURA_CHARM_CAPABILITY,
        PARNESSE_TAX_CAPABILITY,
        PARNESSE_COPY_CAPABILITY,
    }
)

PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)
COLORS_FIVE: frozenset[str] = frozenset({"W", "U", "B", "R", "G"})


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _state(obj: Any) -> Any:
    return getattr(obj, "state", obj)


def _player(obj: Any, player_id: str) -> Any | None:
    st = _state(obj)
    players = getattr(st, "players", None)
    if isinstance(players, Mapping):
        return players.get(player_id)
    return None


def _all_player_ids(obj: Any) -> list[str]:
    st = _state(obj)
    players = getattr(st, "players", None)
    if isinstance(players, Mapping):
        return list(players.keys())
    return []


def _card_by_ref(obj: Any, ref: str) -> Any | None:
    st = _state(obj)
    cards = getattr(st, "cards", None)
    if not isinstance(cards, Mapping):
        return None
    for card in cards.values():
        if str(getattr(card, "ref", "")) == str(ref):
            return card
        if str(getattr(card, "object_id", "")) == str(ref):
            return card
    return None


def _card_type_line(card: Any, db: Any | None = None) -> str:
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl:
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        atl = ann.get("type_line")
        if isinstance(atl, str) and atl:
            return atl
    if db is not None:
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if name:
            rec = db.lookup(name)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
    return ""


def _card_mana_value(card: Any, db: Any | None = None) -> float:
    for attr in ("mana_value", "cmc"):
        val = getattr(card, attr, None)
        if val is not None:
            try:
                return float(val)
            except (TypeError, ValueError):
                pass
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for key in ("mana_value", "cmc"):
            val = ann.get(key)
            if val is not None:
                try:
                    return float(val)
                except (TypeError, ValueError):
                    pass
    if db is not None:
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if name:
            rec = db.lookup(name)
            if rec is not None and getattr(rec, "mana_value", None) is not None:
                return float(rec.mana_value)
    return 0.0


def _card_colors(card: Any, db: Any | None = None) -> set[str]:
    for attr in ("colors",):
        raw = getattr(card, attr, None)
        if raw is not None and len(raw) > 0:
            return {str(c).upper() for c in raw if str(c).upper() in COLORS_FIVE}
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        raw = ann.get("colors")
        if raw is not None:
            return {str(c).upper() for c in raw if str(c).upper() in COLORS_FIVE}
    if db is not None:
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if name:
            rec = db.lookup(name)
            if rec is not None and getattr(rec, "colors", None) is not None:
                return {str(c).upper() for c in rec.colors if str(c).upper() in COLORS_FIVE}
    return set()


def _card_has_indestructible(card: Any, db: Any | None = None) -> bool:
    kws = getattr(card, "keywords", None) or ()
    if any(str(k).lower() == "indestructible" for k in kws):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("indestructible"):
            return True
        akws = ann.get("keywords") or ()
        if any(str(k).lower() == "indestructible" for k in akws):
            return True
    if db is not None:
        name = getattr(card, "printed_name", None) or getattr(card, "name", None)
        if name:
            rec = db.lookup(name)
            if rec is not None:
                rkws = getattr(rec, "keywords", None) or ()
                if any(str(k).lower() == "indestructible" for k in rkws):
                    return True
    return False


def _is_permanent_card(card: Any, db: Any | None = None) -> bool:
    tl = _card_type_line(card, db)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return bool({str(t).lower() for t in types} & PERMANENT_TYPES)


def _is_multicolored(card: Any, db: Any | None = None) -> bool:
    return len(_card_colors(card, db)) >= 2


def _is_creature_or_planeswalker(card: Any, db: Any | None = None) -> bool:
    tl = _card_type_line(card, db)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    lower_types = {str(t).lower() for t in types}
    return "creature" in lower_types or "planeswalker" in lower_types


def _stack_items(obj: Any) -> list[Any]:
    st = _state(obj)
    stack = getattr(st, "stack", None)
    if isinstance(stack, list):
        return stack
    if isinstance(stack, tuple):
        return list(stack)
    return []


def _stack_item_by_ref(obj: Any, ref: str) -> Any | None:
    for item in _stack_items(obj):
        if str(getattr(item, "ref", "")) == str(ref):
            return item
        if str(getattr(item, "stack_id", "")) == str(ref):
            return item
    return None


def _is_instant_or_sorcery_spell(item: Any, obj: Any) -> bool:
    kind = str(getattr(item, "kind", "")).lower()
    if "ability" in kind:
        return False
    db = getattr(obj, "db", None)
    # Check backing card ref if present
    card_ref = getattr(item, "card_ref", None) or getattr(item, "ref", None)
    card = _card_by_ref(obj, str(card_ref)) if card_ref else None
    if card is not None:
        tl = _card_type_line(card, db)
        if tl:
            types, _, _ = type_parts(tl)
            lower_types = {str(t).lower() for t in types}
            return "instant" in lower_types or "sorcery" in lower_types
    # Fallback to label / annotations / db lookup
    ann = getattr(item, "annotations", None)
    if isinstance(ann, Mapping):
        atl = ann.get("type_line")
        if isinstance(atl, str) and atl:
            types, _, _ = type_parts(atl)
            lower_types = {str(t).lower() for t in types}
            return "instant" in lower_types or "sorcery" in lower_types
    label = getattr(item, "label", None)
    if db is not None and isinstance(label, str) and label:
        rec = db.lookup(label)
        if rec is not None and getattr(rec, "type_line", None):
            types, _, _ = type_parts(str(rec.type_line))
            lower_types = {str(t).lower() for t in types}
            return "instant" in lower_types or "sorcery" in lower_types
    return False


def _remove_card_from_all_zones(obj: Any, card: Any) -> str | None:
    st = _state(obj)
    oid = getattr(card, "object_id", None)
    ref = getattr(card, "ref", None)
    for pid, player in getattr(st, "players", {}).items():
        zones = getattr(player, "zones", None)
        if not isinstance(zones, Mapping):
            continue
        for zname, zlist in zones.items():
            if not isinstance(zlist, list):
                continue
            for idx in range(len(zlist) - 1, -1, -1):
                entry = zlist[idx]
                if entry == oid or entry == ref:
                    zlist.pop(idx)
                    return f"{pid}:{zname}"
    return None


def _emit_event(
    sink: Any,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    changed_players: list[str] | None = None,
    actor: str = "",
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))
        return
    st = _state(sink)
    annotations = getattr(st, "annotations", None)
    if isinstance(annotations, list):
        annotations.append(
            {
                "code": code,
                "actor": actor,
                "summary": summary,
                "details": dict(details),
            }
        )


def _counter_stack_item(sink: Any, stack_item: Any) -> bool:
    st = _state(sink)
    stack = getattr(st, "stack", None)
    if not isinstance(stack, list):
        return False
    target_id = getattr(stack_item, "stack_id", None)
    target_ref = getattr(stack_item, "ref", None)
    removed_idx: int | None = None
    for idx, entry in enumerate(stack):
        if entry is stack_item:
            removed_idx = idx
            break
        if target_id and getattr(entry, "stack_id", None) == target_id:
            removed_idx = idx
            break
        if target_ref and getattr(entry, "ref", None) == target_ref:
            removed_idx = idx
            break
    if removed_idx is None:
        return False
    removed = stack.pop(removed_idx)

    kind = str(getattr(removed, "kind", "")).lower()
    if "copy" in kind or "ability" in kind:
        return True

    # Move backing card to owner's graveyard if it exists in state.cards
    card_ref = getattr(removed, "card_ref", None) or getattr(removed, "ref", None)
    card = _card_by_ref(sink, str(card_ref)) if card_ref else None
    if card is not None:
        owner = getattr(card, "owner", None) or getattr(removed, "controller", None)
        _remove_card_from_all_zones(sink, card)
        owner_player = _player(sink, str(owner)) if owner else None
        if owner_player is not None:
            gy = owner_player.zones.setdefault("graveyard", [])
            oid = getattr(card, "object_id", None)
            if oid is not None and oid not in gy:
                gy.append(oid)
            setattr(card, "zone", "graveyard")
    return True


def _destroy_permanent(sink: Any, card: Any) -> tuple[bool, str]:
    db = getattr(sink, "db", None)
    if _card_has_indestructible(card, db):
        return False, "indestructible"
    owner = getattr(card, "owner", None) or getattr(card, "controller", None)
    is_token = bool(getattr(card, "is_token", False))
    _remove_card_from_all_zones(sink, card)
    if is_token:
        return True, "token_destroyed"
    owner_player = _player(sink, str(owner)) if owner else None
    if owner_player is not None:
        gy = owner_player.zones.setdefault("graveyard", [])
        oid = getattr(card, "object_id", None)
        if oid is not None and oid not in gy:
            gy.append(oid)
        setattr(card, "zone", "graveyard")
    return True, "destroyed"


# ---------------------------------------------------------------------------
# Legal target collectors (used by choice handlers & tests)
# ---------------------------------------------------------------------------

def collect_obscura_return_targets(obj: Any, actor: str) -> tuple[str, ...]:
    player = _player(obj, actor)
    if player is None:
        return ()
    db = getattr(obj, "db", None)
    gy = player.zones.get("graveyard", [])
    refs: list[str] = []
    for oid in gy:
        card = _card_by_ref(obj, str(oid))
        if card is None:
            continue
        if not _is_permanent_card(card, db):
            continue
        if not _is_multicolored(card, db):
            continue
        if _card_mana_value(card, db) > OBSCURA_CHARM_MAX_MV:
            continue
        refs.append(str(getattr(card, "ref", oid)))
    return tuple(refs)


def collect_obscura_counter_targets(
    obj: Any, *, exclude_ref: str | None = None
) -> tuple[str, ...]:
    refs: list[str] = []
    for item in _stack_items(obj):
        iref = str(getattr(item, "ref", "") or getattr(item, "stack_id", ""))
        if not iref:
            continue
        if exclude_ref and (
            iref == str(exclude_ref)
            or str(getattr(item, "stack_id", "")) == str(exclude_ref)
        ):
            continue
        if _is_instant_or_sorcery_spell(item, obj):
            refs.append(iref)
    return tuple(refs)


def collect_obscura_destroy_targets(obj: Any) -> tuple[str, ...]:
    st = _state(obj)
    db = getattr(obj, "db", None)
    refs: list[str] = []
    for player in getattr(st, "players", {}).values():
        bf = player.zones.get("battlefield", [])
        for oid in bf:
            card = _card_by_ref(obj, str(oid))
            if card is None:
                continue
            if not _is_creature_or_planeswalker(card, db):
                continue
            if _card_mana_value(card, db) > OBSCURA_CHARM_MAX_MV:
                continue
            refs.append(str(getattr(card, "ref", oid)))
    return tuple(refs)


def collect_obscura_legal_modes(
    obj: Any, actor: str, *, exclude_ref: str | None = None
) -> tuple[str, ...]:
    modes: list[str] = []
    if collect_obscura_return_targets(obj, actor):
        modes.append(OBSCURA_MODE_RETURN)
    if collect_obscura_counter_targets(obj, exclude_ref=exclude_ref):
        modes.append(OBSCURA_MODE_COUNTER)
    if collect_obscura_destroy_targets(obj):
        modes.append(OBSCURA_MODE_DESTROY)
    return tuple(modes)


def collect_parnesse_opponents(obj: Any, controller: str) -> tuple[str, ...]:
    return tuple(pid for pid in _all_player_ids(obj) if pid != controller)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ObscuraCharmIntent:
    actor: str
    controller: str
    mode: str
    target_ref: str | None = None
    source_ref: str | None = None
    reason: str = "obscura_charm"


@dataclass(frozen=True, slots=True)
class ParnesseTaxIntent:
    actor: str
    controller: str
    opponent_id: str
    spell_or_ability_ref: str
    paid: bool
    source_ref: str | None = None
    reason: str = "parnesse_tax_trigger"


@dataclass(frozen=True, slots=True)
class ParnesseCopyIntent:
    actor: str
    controller: str
    opponent_id: str | None
    copied_spell_ref: str
    accepted: bool
    new_targets: tuple[str, ...] = ()
    source_ref: str | None = None
    reason: str = "parnesse_copy_trigger"


P2_B3_49_INTENT_TYPES = (
    ObscuraCharmIntent,
    ParnesseTaxIntent,
    ParnesseCopyIntent,
)


# ---------------------------------------------------------------------------
# Execution dispatch
# ---------------------------------------------------------------------------

def execute_p2_b3_49_intent(sink: Any, intent: Any) -> dict[str, Any]:
    if isinstance(intent, ObscuraCharmIntent):
        return _execute_obscura_charm(sink, intent)
    if isinstance(intent, ParnesseTaxIntent):
        return _execute_parnesse_tax(sink, intent)
    if isinstance(intent, ParnesseCopyIntent):
        return _execute_parnesse_copy(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_49 intent: {type(intent).__name__}")


def _execute_obscura_charm(sink: Any, intent: ObscuraCharmIntent) -> dict[str, Any]:
    db = getattr(sink, "db", None)
    outcome = "fizzled"
    detail: dict[str, Any] = {
        "controller": intent.controller,
        "mode": intent.mode,
        "target_ref": intent.target_ref,
    }

    if intent.mode == OBSCURA_MODE_RETURN and intent.target_ref:
        card = _card_by_ref(sink, intent.target_ref)
        player = _player(sink, intent.controller)
        if (
            card is not None
            and player is not None
            and getattr(card, "object_id", None) in player.zones.get("graveyard", [])
            and _is_permanent_card(card, db)
            and _is_multicolored(card, db)
            and _card_mana_value(card, db) <= OBSCURA_CHARM_MAX_MV
        ):
            _remove_card_from_all_zones(sink, card)
            bf = player.zones.setdefault("battlefield", [])
            oid = getattr(card, "object_id", None)
            if oid is not None and oid not in bf:
                bf.append(oid)
            setattr(card, "zone", "battlefield")
            setattr(card, "controller", intent.controller)
            setattr(card, "tapped", True)
            outcome = "returned_tapped"
            detail["card_name"] = getattr(card, "printed_name", None) or getattr(card, "name", None)

    elif intent.mode == OBSCURA_MODE_COUNTER and intent.target_ref:
        item = _stack_item_by_ref(sink, intent.target_ref)
        if item is not None and _is_instant_or_sorcery_spell(item, sink):
            if _counter_stack_item(sink, item):
                outcome = "countered"
                detail["countered_label"] = getattr(item, "label", None)

    elif intent.mode == OBSCURA_MODE_DESTROY and intent.target_ref:
        card = _card_by_ref(sink, intent.target_ref)
        if (
            card is not None
            and _is_creature_or_planeswalker(card, db)
            and _card_mana_value(card, db) <= OBSCURA_CHARM_MAX_MV
        ):
            destroyed, destroy_reason = _destroy_permanent(sink, card)
            outcome = destroy_reason if destroyed else "protected_indestructible"
            detail["card_name"] = getattr(card, "printed_name", None) or getattr(card, "name", None)

    detail["outcome"] = outcome
    _emit_event(
        sink,
        OBSCURA_CHARM_EVENT,
        f"{OBSCURA_CHARM_NAME} ({intent.mode}) -> {outcome}.",
        detail,
        changed_players=[intent.controller],
        actor=intent.actor,
    )
    return detail


def _execute_parnesse_tax(sink: Any, intent: ParnesseTaxIntent) -> dict[str, Any]:
    opponent = _player(sink, intent.opponent_id)
    item = _stack_item_by_ref(sink, intent.spell_or_ability_ref)
    current_life = int(getattr(opponent, "life", 0)) if opponent is not None else 0

    paid = False
    countered = False
    if intent.paid and opponent is not None and current_life >= PARNESSE_LIFE_TAX:
        opponent.life = current_life - PARNESSE_LIFE_TAX
        paid = True
    elif item is not None:
        countered = _counter_stack_item(sink, item)

    detail = {
        "controller": intent.controller,
        "opponent_id": intent.opponent_id,
        "spell_or_ability_ref": intent.spell_or_ability_ref,
        "paid": paid,
        "countered": countered,
        "life_paid": PARNESSE_LIFE_TAX if paid else 0,
    }
    summary = (
        f"{intent.opponent_id} paid {PARNESSE_LIFE_TAX} life for {PARNESSE_NAME}."
        if paid
        else f"{PARNESSE_NAME} countered {intent.spell_or_ability_ref}."
    )
    _emit_event(
        sink,
        PARNESSE_TAX_EVENT,
        summary,
        detail,
        changed_players=[intent.opponent_id, intent.controller],
        actor=intent.actor,
    )
    return detail


def _execute_parnesse_copy(sink: Any, intent: ParnesseCopyIntent) -> dict[str, Any]:
    st = _state(sink)
    copied = False
    copy_ref: str | None = None

    if intent.opponent_id and intent.accepted and intent.opponent_id != intent.controller:
        orig_item = _stack_item_by_ref(sink, intent.copied_spell_ref)
        stack = getattr(st, "stack", None)
        if isinstance(stack, list) and orig_item is not None:
            seq = len(stack) + 1
            copy_ref = f"copy:{intent.copied_spell_ref}:{intent.opponent_id}:{seq}"
            orig_label = str(getattr(orig_item, "label", "Spell"))
            new_item = StackItem(
                ref=copy_ref,
                stack_id=copy_ref,
                label=f"{orig_label} (Copy)",
                kind="spell_copy",
                controller=intent.opponent_id,
            )
            stack.append(new_item)
            copied = True

    detail = {
        "controller": intent.controller,
        "opponent_id": intent.opponent_id,
        "copied_spell_ref": intent.copied_spell_ref,
        "accepted": bool(intent.accepted),
        "copied": copied,
        "copy_ref": copy_ref,
        "new_targets": tuple(intent.new_targets),
    }
    summary = (
        f"{intent.opponent_id} copied {intent.copied_spell_ref} via {PARNESSE_NAME}."
        if copied
        else f"{PARNESSE_NAME} copy offer declined or skipped."
    )
    _emit_event(
        sink,
        PARNESSE_COPY_EVENT,
        summary,
        detail,
        changed_players=[p for p in (intent.controller, intent.opponent_id) if p],
        actor=intent.actor,
    )
    return detail


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_49_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_49_OPS:
        return None
    if raw_effect.get("p2_b3_49_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b3_49_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    details = getattr(item, "event_details", None) or getattr(item, "details", None)
    if isinstance(details, Mapping):
        if op == PARNESSE_TAX_OP:
            opp = details.get("opponent_id") or details.get("controller") or details.get("caster")
            if isinstance(opp, str) and opp and not bound.get("_opponent_id"):
                bound["_opponent_id"] = opp
            spell_ref = details.get("spell_or_ability_ref") or details.get("stack_ref") or details.get("source_ref")
            if isinstance(spell_ref, str) and spell_ref and not bound.get("_spell_or_ability_ref"):
                bound["_spell_or_ability_ref"] = spell_ref
        elif op == PARNESSE_COPY_OP:
            copied_ref = details.get("copied_spell_ref") or details.get("spell_ref") or details.get("stack_ref")
            if isinstance(copied_ref, str) and copied_ref and not bound.get("_copied_spell_ref"):
                bound["_copied_spell_ref"] = copied_ref

    return bound
