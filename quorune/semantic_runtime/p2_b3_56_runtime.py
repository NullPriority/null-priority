"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-116`` (``p2-b3-56``).

Cards covered:
1. Krark's Thumb (``a97c8482-775c-4f11-9872-25b4f9bfcb1a``)
   - ``If you would flip a coin, instead flip two coins and ignore one.``

2. Mirror March (``945eaa8b-0ba5-45a6-a02a-763e5bfe3af8``)
   - ``Whenever a nontoken creature you control enters, flip a coin until you
     lose a flip. For each flip you won, create a token that's a copy of that
     creature. Those tokens gain haste. Exile them at the beginning of the next
     end step.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from ..characteristic_evaluation import type_parts
from ..rules.random_selection import flip_fixed_coin
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

KRARKS_THUMB_ORACLE_ID = "a97c8482-775c-4f11-9872-25b4f9bfcb1a"
KRARKS_THUMB_NAME = "Krark's Thumb"
KRARKS_THUMB_CAPABILITY = "replacement.krarks_thumb.flip_two_ignore_one"
KRARKS_THUMB_TEMPLATE_ID = "p2-b3-56-krarks-thumb-flip-replacement-v1"
KRARKS_THUMB_OP = "p2_b3_56_krarks_thumb_flip_replacement"
KRARKS_THUMB_HANDLER_ID = "choice.p2_b3_56.krarks_thumb_flip_replacement.v1"
KRARKS_THUMB_REPLACED_EVENT = "p2.b3_56.krarks_thumb.replaced"

MIRROR_MARCH_ORACLE_ID = "945eaa8b-0ba5-45a6-a02a-763e5bfe3af8"
MIRROR_MARCH_NAME = "Mirror March"
MIRROR_MARCH_CAPABILITY = "trigger.mirror_march.nontoken_etb_coin_copy_haste"
MIRROR_MARCH_TEMPLATE_ID = "p2-b3-56-mirror-march-etb-trigger-v1"
MIRROR_MARCH_OP = "p2_b3_56_mirror_march_etb_trigger"
MIRROR_MARCH_HANDLER_ID = "choice.p2_b3_56.mirror_march_etb_trigger.v1"
MIRROR_MARCH_RESOLVED_EVENT = "p2.b3_56.mirror_march.resolved"
MIRROR_MARCH_EXILED_EVENT = "p2.b3_56.mirror_march.tokens_exiled"
MIRROR_MARCH_DELAYED_EXILE_KIND = "mirror_march_delayed_exile"
MAX_MIRROR_MARCH_FLIPS = 64

P2_B3_56_ORACLE_IDS: dict[str, str] = {
    KRARKS_THUMB_NAME: KRARKS_THUMB_ORACLE_ID,
    MIRROR_MARCH_NAME: MIRROR_MARCH_ORACLE_ID,
}

P2_B3_56_OPS: frozenset[str] = frozenset(
    {
        KRARKS_THUMB_OP,
        MIRROR_MARCH_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _card_by_ref(sink: Any, ref: str) -> Any | None:
    if not ref:
        return None
    return next(
        (card for card in sink.state.cards.values() if card.ref == ref),
        None,
    )


def _card_on_battlefield(state: Any, card: Any) -> bool:
    if card is None:
        return False
    oid = getattr(card, "object_id", None)
    controller = getattr(card, "controller", None)
    players = getattr(state, "players", None)
    if isinstance(players, Mapping) and controller in players:
        bf = players[controller].zones.get("battlefield")
        if bf is not None and oid is not None and oid in bf:
            return True
    return getattr(card, "zone", None) == "battlefield"


def _is_token(card: Any) -> bool:
    if bool(getattr(card, "is_token", False)):
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and bool(ann.get("is_token")):
        return True
    return False


def _card_type_line(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    printed_tl = getattr(card, "type_line", None)
    if isinstance(printed_tl, str) and printed_tl.strip():
        return printed_tl
    db = getattr(host, "db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def _card_record(host: Any, card: Any) -> Any | None:
    db = getattr(host, "db", None)
    if db is None:
        return None
    oid = getattr(card, "oracle_id", None)
    if oid:
        try:
            rec = db.by_oracle_id(oid)
            if rec is not None:
                return rec
        except Exception:
            pass
    name = getattr(card, "printed_name", None)
    if name:
        try:
            return db.lookup(name)
        except Exception:
            pass
    return None


def _get_seed(sink: Any) -> Any:
    state = getattr(sink, "state", None)
    cfg = getattr(state, "config", None) or getattr(sink, "config", None)
    return getattr(cfg, "seed", 0)


def _emit_event(
    sink: Any,
    event_code: str,
    summary: str,
    details: dict[str, Any],
    *,
    actor: str,
    importance: int = 2,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, event_code, summary, dict(details), importance=importance)


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    anns = getattr(state, "annotations", None)
    if not isinstance(anns, list):
        anns = []
        state.annotations = anns
    return anns


def _is_krarks_thumb(card: Any) -> bool:
    if card is None:
        return False
    if getattr(card, "oracle_id", None) == KRARKS_THUMB_ORACLE_ID:
        return True
    return getattr(card, "printed_name", None) == KRARKS_THUMB_NAME


def count_krarks_thumbs(state: Any, controller: str) -> int:
    """Count Krark's Thumbs on the battlefield controlled by ``controller``."""
    count = 0
    for card in state.cards.values():
        if getattr(card, "controller", None) != controller:
            continue
        if not _card_on_battlefield(state, card):
            continue
        if _is_krarks_thumb(card):
            count += 1
    return count


def krarks_thumb_flip_count(state: Any, controller: str) -> int:
    """Return how many coins ``controller`` flips for each coin-flip event (2^k)."""
    return 1 << count_krarks_thumbs(state, controller)


def sample_coins_with_krarks_thumb(
    *,
    seed: Any,
    instruction_key: str,
    seat: str,
    thumb_count: int = 0,
    sampler: Callable[..., bool] = flip_fixed_coin,
) -> tuple[bool, ...]:
    """Sample 2^thumb_count coins deterministically for one coin-flip event."""
    if thumb_count < 0:
        raise SemanticNodeError("thumb_count must be non-negative")
    if thumb_count == 0:
        return (bool(sampler(seed=seed, instruction_key=instruction_key, seat=seat)),)
    num_coins = 1 << thumb_count
    return tuple(
        bool(
            sampler(
                seed=seed,
                instruction_key=f"{instruction_key}|thumb:{idx}",
                seat=seat,
            )
        )
        for idx in range(num_coins)
    )


def resolve_krarks_thumb_choice(
    flips: tuple[bool, ...],
    kept_index: int,
) -> tuple[bool, tuple[int, ...]]:
    """Select ``flips[kept_index]`` and return ``(kept_won, ignored_indices)``."""
    if not flips:
        raise SemanticNodeError("Cannot resolve Krark's Thumb choice with no flips")
    if not (0 <= kept_index < len(flips)):
        raise SemanticNodeError(
            f"Invalid kept_index {kept_index} for {len(flips)} flips"
        )
    ignored = tuple(i for i in range(len(flips)) if i != kept_index)
    return bool(flips[kept_index]), ignored


def is_nontoken_creature_controlled_by(host: Any, card: Any, actor: str) -> bool:
    """Return True iff ``card`` is a nontoken creature controlled by ``actor``."""
    if card is None:
        return False
    if getattr(card, "controller", None) != actor:
        return False
    if _is_token(card):
        return False
    tl = _card_type_line(host, card)
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in {str(t).lower() for t in types}


def _parse_int_stat(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        try:
            return int(stripped)
        except ValueError:
            return default
    return default


def snapshot_creature_characteristics(host: Any, card: Any) -> dict[str, Any]:
    """Snapshot copiable characteristics of ``card`` for Mirror March token copy,
    with ``Haste`` added.
    """
    rec = _card_record(host, card)
    ann = getattr(card, "annotations", None)
    ann_map = ann if isinstance(ann, Mapping) else {}

    name = str(
        getattr(card, "printed_name", None)
        or (getattr(rec, "name", None) if rec is not None else None)
        or "Creature"
    )
    oracle_id = getattr(card, "oracle_id", None) or (
        getattr(rec, "oracle_id", None) if rec is not None else None
    )
    raw_tl = _card_type_line(host, card) or (
        str(getattr(rec, "type_line", "")) if rec is not None else "Creature"
    )
    types, subtypes, supertypes = type_parts(raw_tl)
    if "creature" not in {str(t).lower() for t in types}:
        types = {*types, "creature"}
    token_tl = raw_tl if raw_tl.startswith("Token ") else f"Token {raw_tl}"

    power_raw = ann_map.get("power")
    if power_raw is None and rec is not None:
        power_raw = getattr(rec, "power", None)
    toughness_raw = ann_map.get("toughness")
    if toughness_raw is None and rec is not None:
        toughness_raw = getattr(rec, "toughness", None)

    colors_raw = ann_map.get("colors")
    if colors_raw is None and rec is not None:
        colors_raw = getattr(rec, "colors", None)
    colors = list(colors_raw) if isinstance(colors_raw, (list, tuple)) else []

    mana_cost = str(
        ann_map.get("mana_cost")
        or (getattr(rec, "mana_cost", None) if rec is not None else None)
        or ""
    )
    mana_value = _parse_int_stat(
        ann_map.get("mana_value")
        if ann_map.get("mana_value") is not None
        else (getattr(rec, "mana_value", 0) if rec is not None else 0),
        0,
    )

    kw_raw = ann_map.get("keywords")
    if kw_raw is None and rec is not None:
        kw_raw = getattr(rec, "keywords", None)
    keywords = [str(k) for k in kw_raw] if isinstance(kw_raw, (list, tuple, set)) else []
    if not any(k.lower() == "haste" for k in keywords):
        keywords.append("Haste")

    oracle_text = str(
        ann_map.get("oracle_text")
        or (getattr(rec, "oracle_text", None) if rec is not None else None)
        or ""
    )

    return {
        "name": name,
        "oracle_id": oracle_id,
        "type_line": token_tl,
        "types": list(types),
        "subtypes": list(subtypes),
        "supertypes": list(supertypes),
        "colors": colors,
        "power": _parse_int_stat(power_raw, 0),
        "toughness": _parse_int_stat(toughness_raw, 0),
        "mana_cost": mana_cost,
        "mana_value": mana_value,
        "keywords": keywords,
        "oracle_text": oracle_text,
    }


def simulate_mirror_march_flips(
    *,
    seed: Any,
    instruction_key: str,
    seat: str,
    thumb_count: int = 0,
    keep_outcome: str = "win",
    max_flips: int = MAX_MIRROR_MARCH_FLIPS,
    sampler: Callable[..., bool] = flip_fixed_coin,
) -> tuple[int, tuple[dict[str, Any], ...]]:
    """Run Mirror March's flip-until-you-lose loop with Krark's Thumb support.

    Returns ``(won_count, flip_records)``.
    """
    won_count = 0
    records: list[dict[str, Any]] = []
    for flip_index in range(max_flips):
        coins = sample_coins_with_krarks_thumb(
            seed=seed,
            instruction_key=f"{instruction_key}|flip:{flip_index}",
            seat=seat,
            thumb_count=thumb_count,
            sampler=sampler,
        )
        if len(coins) == 1:
            kept_index = 0
        elif keep_outcome == "lose" and False in coins:
            kept_index = coins.index(False)
        elif True in coins:
            kept_index = coins.index(True)
        else:
            kept_index = 0
        won, ignored = resolve_krarks_thumb_choice(coins, kept_index)
        records.append(
            {
                "flip_index": flip_index,
                "coins": list(coins),
                "kept_index": kept_index,
                "ignored_indices": list(ignored),
                "won": won,
                "thumb_count": thumb_count,
            }
        )
        if won:
            won_count += 1
        else:
            break
    return won_count, tuple(records)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class KrarksThumbFlipReplacementIntent:
    """Apply Krark's Thumb replacement to a single coin flip event."""

    actor: str
    source_ref: str
    instruction_key: str
    flips: tuple[bool, ...]
    kept_index: int
    reason: str = "Krark's Thumb coin flip replacement"

    def __post_init__(self) -> None:
        if not self.actor or not isinstance(self.actor, str):
            raise SemanticNodeError("KrarksThumbFlipReplacementIntent requires actor")
        if not self.flips:
            raise SemanticNodeError("KrarksThumbFlipReplacementIntent requires flips")
        if not (0 <= self.kept_index < len(self.flips)):
            raise SemanticNodeError(
                f"KrarksThumbFlipReplacementIntent invalid kept_index: {self.kept_index}"
            )


@dataclass(frozen=True, slots=True)
class MirrorMarchEtbTriggerIntent:
    """Resolve Mirror March's ETB trigger: create hasty token copies for each
    won flip and register the delayed end-step exile trigger.
    """

    actor: str
    source_ref: str
    target_creature_ref: str
    won_count: int
    flip_records: tuple[tuple[str, Any], ...] = ()
    token_characteristics: tuple[tuple[str, Any], ...] = ()
    instruction_key: str = ""
    thumb_count: int = 0
    reason: str = "Mirror March ETB trigger"

    def __post_init__(self) -> None:
        if not self.actor or not isinstance(self.actor, str):
            raise SemanticNodeError("MirrorMarchEtbTriggerIntent requires actor")
        if self.won_count < 0:
            raise SemanticNodeError("MirrorMarchEtbTriggerIntent won_count must be >= 0")


P2_B3_56_INTENT_TYPES = (
    KrarksThumbFlipReplacementIntent,
    MirrorMarchEtbTriggerIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_p2_b3_56_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, KrarksThumbFlipReplacementIntent):
        return intent.actor, _execute_krarks_thumb_flip_replacement(sink, intent)
    if isinstance(intent, MirrorMarchEtbTriggerIntent):
        return intent.actor, _execute_mirror_march_etb_trigger(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_56 intent: {type(intent).__name__}")


def _execute_krarks_thumb_flip_replacement(
    sink: Any, intent: KrarksThumbFlipReplacementIntent
) -> dict[str, Any]:
    kept_won, ignored_indices = resolve_krarks_thumb_choice(
        intent.flips, intent.kept_index
    )
    details = {
        "player": intent.actor,
        "source_ref": intent.source_ref,
        "instruction_key": intent.instruction_key,
        "flips": list(intent.flips),
        "kept_index": intent.kept_index,
        "ignored_indices": list(ignored_indices),
        "won": kept_won,
    }
    _emit_event(
        sink,
        KRARKS_THUMB_REPLACED_EVENT,
        f"{KRARKS_THUMB_NAME} replaced {intent.actor}'s flip: flipped {len(intent.flips)} coins, kept index {intent.kept_index} ({'won' if kept_won else 'lost'}).",
        details,
        actor=intent.actor,
    )
    _emit_event(
        sink,
        "coin.flip",
        f"{intent.actor} flipped a coin and {'won' if kept_won else 'lost'}.",
        {"player": intent.actor, "won": kept_won, "source_ref": intent.source_ref},
        actor=intent.actor,
    )
    return details


def _execute_mirror_march_etb_trigger(
    sink: Any, intent: MirrorMarchEtbTriggerIntent
) -> dict[str, Any]:
    from ..token_creation import create_tokens

    target = _card_by_ref(sink, intent.target_creature_ref)
    if intent.token_characteristics:
        chars = dict(intent.token_characteristics)
    elif target is not None:
        chars = snapshot_creature_characteristics(sink, target)
    else:
        _emit_event(
            sink,
            MIRROR_MARCH_RESOLVED_EVENT,
            f"{MIRROR_MARCH_NAME} found no entering creature characteristics to copy.",
            {
                "controller": intent.actor,
                "source_ref": intent.source_ref,
                "target_ref": intent.target_creature_ref,
                "won_count": 0,
                "token_refs": [],
                "skipped_reason": "no_characteristics",
            },
            actor=intent.actor,
        )
        return {"won_count": 0, "token_refs": [], "skipped_reason": "no_characteristics"}

    # Ensure Haste is always present on the copied characteristics
    kws = list(chars.get("keywords") or [])
    if not any(str(k).lower() == "haste" for k in kws):
        kws.append("Haste")
    chars["keywords"] = kws

    flip_list = [dict(rec) if isinstance(rec, Mapping) else {"raw": rec} for rec in intent.flip_records]
    for rec in flip_list:
        if "won" in rec:
            _emit_event(
                sink,
                "coin.flip",
                f"{intent.actor} flipped a coin for {MIRROR_MARCH_NAME} and {'won' if rec['won'] else 'lost'}.",
                {
                    "player": intent.actor,
                    "won": bool(rec["won"]),
                    "source_ref": intent.source_ref,
                    "flip_index": rec.get("flip_index", 0),
                    "thumb_count": intent.thumb_count,
                },
                actor=intent.actor,
            )

    token_refs: tuple[str, ...] = ()
    delayed_exile_id: str | None = None
    if intent.won_count > 0:
        token_name = str(chars.get("name") or "Creature")
        created_refs = create_tokens(
            sink,
            intent.actor,
            name=token_name,
            quantity=intent.won_count,
            tapped=False,
            characteristics=dict(chars),
            reason=intent.reason,
        )
        token_refs = tuple(str(r) for r in created_refs)
        for ref in token_refs:
            tok = _card_by_ref(sink, ref)
            if tok is not None:
                if not isinstance(getattr(tok, "annotations", None), dict):
                    tok.annotations = {}
                tok.annotations["is_token"] = True
                tok.annotations["has_haste"] = True
                tok.annotations["summoning_sick"] = False
                tok.annotations["mirror_march_source_ref"] = intent.source_ref
                tok.annotations["copied_from_ref"] = intent.target_creature_ref
                existing_kws = list(tok.annotations.get("keywords") or [])
                if not any(str(k).lower() == "haste" for k in existing_kws):
                    existing_kws.append("Haste")
                tok.annotations["keywords"] = existing_kws
                for key in ("power", "toughness", "type_line", "colors", "mana_cost", "mana_value", "oracle_text"):
                    if key in chars and key not in tok.annotations:
                        tok.annotations[key] = chars[key]

        anns = _ensure_annotations_list(sink.state)
        turn_seq = getattr(sink.state, "turn_sequence", 0)
        delayed_exile_id = f"mirror_march_exile:{intent.source_ref}:{turn_seq}:{len(anns)}"
        anns.append(
            {
                "kind": MIRROR_MARCH_DELAYED_EXILE_KIND,
                "id": delayed_exile_id,
                "source_ref": intent.source_ref,
                "controller": intent.actor,
                "token_refs": list(token_refs),
                "created_turn": turn_seq,
                "resolved": False,
            }
        )

    result = {
        "controller": intent.actor,
        "source_ref": intent.source_ref,
        "target_ref": intent.target_creature_ref,
        "won_count": intent.won_count,
        "thumb_count": intent.thumb_count,
        "token_refs": list(token_refs),
        "delayed_exile_id": delayed_exile_id,
        "flips": flip_list,
    }
    _emit_event(
        sink,
        MIRROR_MARCH_RESOLVED_EVENT,
        f"{MIRROR_MARCH_NAME} won {intent.won_count} flip(s) and created {len(token_refs)} token cop(ies) with haste.",
        result,
        actor=intent.actor,
    )
    return result


def execute_mirror_march_end_step_exile(
    sink: Any,
    *,
    controller: str | None = None,
    delayed_exile_id: str | None = None,
) -> dict[str, Any]:
    """Execute pending Mirror March delayed exile triggers at the beginning of
    the next end step. Moves each token still on the battlefield to exile.
    """
    state = sink.state
    anns = _ensure_annotations_list(state)
    exiled_refs: list[str] = []
    skipped_refs: list[str] = []
    resolved_ids: list[str] = []

    for entry in anns:
        if not isinstance(entry, dict):
            continue
        if entry.get("kind") != MIRROR_MARCH_DELAYED_EXILE_KIND:
            continue
        if entry.get("resolved"):
            continue
        if controller is not None and entry.get("controller") != controller:
            continue
        if delayed_exile_id is not None and entry.get("id") != delayed_exile_id:
            continue

        entry_controller = str(entry.get("controller") or "")
        entry_exiled: list[str] = []
        for ref in entry.get("token_refs") or []:
            tok = _card_by_ref(sink, str(ref))
            if tok is None or not _card_on_battlefield(state, tok):
                skipped_refs.append(str(ref))
                continue
            moved = False
            move_fn = getattr(sink, "move_card", None)
            if callable(move_fn):
                try:
                    move_fn(tok.object_id, "exile", controller=tok.controller)
                    moved = True
                except TypeError:
                    try:
                        move_fn(tok.object_id, "exile")
                        moved = True
                    except Exception:
                        moved = False
            if not moved:
                players = getattr(state, "players", None)
                if isinstance(players, Mapping) and tok.controller in players:
                    bf = players[tok.controller].zones.get("battlefield")
                    if isinstance(bf, list) and tok.object_id in bf:
                        bf.remove(tok.object_id)
                    exile_zone = players[tok.controller].zones.get("exile")
                    if isinstance(exile_zone, list) and tok.object_id not in exile_zone:
                        exile_zone.append(tok.object_id)
                tok.zone = "exile"
            exiled_refs.append(str(ref))
            entry_exiled.append(str(ref))

        entry["resolved"] = True
        resolved_ids.append(str(entry.get("id") or ""))
        _emit_event(
            sink,
            MIRROR_MARCH_EXILED_EVENT,
            f"{MIRROR_MARCH_NAME} exiled {len(entry_exiled)} token(s) at end step.",
            {
                "controller": entry_controller,
                "delayed_exile_id": entry.get("id"),
                "source_ref": entry.get("source_ref"),
                "exiled_refs": entry_exiled,
            },
            actor=entry_controller or "system",
        )

    return {
        "resolved_ids": resolved_ids,
        "exiled_refs": exiled_refs,
        "skipped_refs": skipped_refs,
    }


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_56_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_56_OPS:
        return None
    if raw_effect.get("p2_b3_56_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b3_56 effect version for {op!r}")

    actor = getattr(item, "controller", None)
    if type(actor) is not str or not actor:
        raise SemanticNodeError(f"{op} requires a valid controller")

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if type(source_ref) is not str or not source_ref:
        raise SemanticNodeError(f"{op} requires a valid source_ref")

    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref
    bound["_stack_ref"] = getattr(item, "ref", None)

    ctx = getattr(item, "context", None)
    if op == MIRROR_MARCH_OP and isinstance(ctx, Mapping):
        for key in ("target_ref", "entering_ref", "subject_ref"):
            if key in ctx and ctx[key]:
                bound.setdefault("_target_ref", str(ctx[key]))
                break
        if "_target_ref" in bound:
            target = _card_by_ref(host, bound["_target_ref"])
            if target is not None and is_nontoken_creature_controlled_by(host, target, actor):
                chars = snapshot_creature_characteristics(host, target)
                bound["_token_characteristics"] = tuple(sorted(chars.items()))
    return bound


__all__ = [
    "KRARKS_THUMB_CAPABILITY",
    "KRARKS_THUMB_HANDLER_ID",
    "KRARKS_THUMB_NAME",
    "KRARKS_THUMB_OP",
    "KRARKS_THUMB_ORACLE_ID",
    "KRARKS_THUMB_REPLACED_EVENT",
    "KRARKS_THUMB_TEMPLATE_ID",
    "MAX_MIRROR_MARCH_FLIPS",
    "MIRROR_MARCH_CAPABILITY",
    "MIRROR_MARCH_DELAYED_EXILE_KIND",
    "MIRROR_MARCH_EXILED_EVENT",
    "MIRROR_MARCH_HANDLER_ID",
    "MIRROR_MARCH_NAME",
    "MIRROR_MARCH_OP",
    "MIRROR_MARCH_ORACLE_ID",
    "MIRROR_MARCH_RESOLVED_EVENT",
    "MIRROR_MARCH_TEMPLATE_ID",
    "P2_B3_56_INTENT_TYPES",
    "P2_B3_56_OPS",
    "P2_B3_56_ORACLE_IDS",
    "KrarksThumbFlipReplacementIntent",
    "MirrorMarchEtbTriggerIntent",
    "bind_p2_b3_56_effect",
    "count_krarks_thumbs",
    "execute_mirror_march_end_step_exile",
    "execute_p2_b3_56_intent",
    "is_nontoken_creature_controlled_by",
    "krarks_thumb_flip_count",
    "resolve_krarks_thumb_choice",
    "sample_coins_with_krarks_thumb",
    "simulate_mirror_march_flips",
    "snapshot_creature_characteristics",
]
