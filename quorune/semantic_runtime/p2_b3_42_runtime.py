"""Stage B runtime handlers, intents, and stack binders for P2 Batch 3
``p2-sb-102`` (``p2-b3-42``).

Cards covered:
1. Bess, Soul Nourisher (``df72b5d6-6f9e-4d6b-acf6-7dec4ff35468``, NCC)
   - ``Whenever one or more other creatures you control with base power and
     toughness 1/1 enter, put a +1/+1 counter on Bess.``
   - ``Whenever Bess attacks, each other creature you control with base power
     and toughness 1/1 gets +X/+X until end of turn, where X is the number of
     +1/+1 counters on Bess.``

2. Change of Plans (``b2f43df5-ec64-4375-b67f-b198732ab0b1``, NCC)
   - ``Each of X target creatures you control connive. You may have any number
     of them phase out.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..continuous_effect_model import ContinuousObjectIdentity, ContinuousOperation, Layer
from ..continuous_effect_state import (
    ResolutionEffectSource,
    create_resolution_continuous_effect,
)
from ..phasing import phase_out_permanents
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BESS_ORACLE_ID = "df72b5d6-6f9e-4d6b-acf6-7dec4ff35468"
BESS_NAME = "Bess, Soul Nourisher"
BESS_ETB_CAPABILITY = "trigger.bess_soul_nourisher.etb_base_1_1_counter"
BESS_ATTACK_CAPABILITY = "trigger.bess_soul_nourisher.attack_base_1_1_pump"
BESS_ETB_TEMPLATE_ID = "p2-b3-42-bess-etb-v1"
BESS_ATTACK_TEMPLATE_ID = "p2-b3-42-bess-attack-v1"
BESS_ETB_OP = "p2_b3_42_bess_etb"
BESS_ATTACK_OP = "p2_b3_42_bess_attack"
BESS_ETB_HANDLER_ID = "choice.p2_b3_42.bess_etb.v1"
BESS_ATTACK_HANDLER_ID = "choice.p2_b3_42.bess_attack.v1"
BESS_ETB_EVENT = "p2.b3_42.bess.etb_counter"
BESS_ATTACK_EVENT = "p2.b3_42.bess.attack_pump"
BESS_BATCH_ANNOTATION_KEY = "_p2_b3_42_seen_etb_batches"

CHANGE_OF_PLANS_ORACLE_ID = "b2f43df5-ec64-4375-b67f-b198732ab0b1"
CHANGE_OF_PLANS_NAME = "Change of Plans"
CHANGE_OF_PLANS_CAPABILITY = "spell.change_of_plans.x_targets_connive_and_phase_out"
CHANGE_OF_PLANS_TEMPLATE_ID = "p2-b3-42-change-of-plans-v1"
CHANGE_OF_PLANS_OP = "p2_b3_42_change_of_plans"
CHANGE_OF_PLANS_HANDLER_ID = "choice.p2_b3_42.change_of_plans.v1"
CHANGE_OF_PLANS_EVENT = "p2.b3_42.change_of_plans.resolved"
CHANGE_OF_PLANS_CONNIVE_EVENT = "p2.b3_42.change_of_plans.connive"

P2_B3_42_ORACLE_IDS: dict[str, str] = {
    BESS_NAME: BESS_ORACLE_ID,
    CHANGE_OF_PLANS_NAME: CHANGE_OF_PLANS_ORACLE_ID,
}

P2_B3_42_OPS: frozenset[str] = frozenset(
    {
        BESS_ETB_OP,
        BESS_ATTACK_OP,
        CHANGE_OF_PLANS_OP,
    }
)


# ---------------------------------------------------------------------------
# Characteristic & identity helpers
# ---------------------------------------------------------------------------

def _card_by_ref(sink: Any, ref: str | None) -> Any | None:
    if not ref:
        return None
    return next(
        (card for card in sink.state.cards.values() if card.ref == ref),
        None,
    )


def _card_type_line(host: Any, card: Any) -> str:
    eff = getattr(host, "_effective_card_data", None)
    if callable(eff):
        try:
            data = eff(card)
        except Exception:
            data = None
        if isinstance(data, Mapping):
            tl = data.get("type_line")
            if isinstance(tl, str) and tl.strip():
                return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        tl = ann.get("type_line")
        if isinstance(tl, str) and tl.strip():
            return tl
    card_db = getattr(host, "card_db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if card_db is not None and oracle_id:
        rec = card_db.by_oracle_id(oracle_id)
        if rec is not None and getattr(rec, "type_line", None):
            return str(rec.type_line)
    return ""


def is_creature_card(host: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _card_type_line(host, card)
    if tl:
        types, _, _ = type_parts(tl)
        return "creature" in types
    return False


def is_land_card(host: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _card_type_line(host, card)
    if tl:
        types, _, _ = type_parts(tl)
        return "land" in types
    return False


def _parse_base_stat(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def base_power_and_toughness(host: Any, card: Any) -> tuple[int, int] | None:
    """Return a creature's base power and toughness, ignoring +1/+1 counters
    and temporary/anthem layer 7c modifiers (CR 208 / CR 613.4b)."""
    if card is None or not is_creature_card(host, card):
        return None

    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        # Explicit base P/T override (e.g., layer 7b effect or token metadata)
        base_pt = ann.get("set_base_pt")
        if isinstance(base_pt, (list, tuple)) and len(base_pt) == 2:
            bp = _parse_base_stat(base_pt[0])
            bt = _parse_base_stat(base_pt[1])
            if bp is not None and bt is not None:
                return (bp, bt)
        if "base_power" in ann and "base_toughness" in ann:
            bp = _parse_base_stat(ann.get("base_power"))
            bt = _parse_base_stat(ann.get("base_toughness"))
            if bp is not None and bt is not None:
                return (bp, bt)
        # Copy overrides carry printed P/T when present
        copy_overrides = ann.get("copy_overrides")
        if isinstance(copy_overrides, Mapping):
            cp = _parse_base_stat(copy_overrides.get("power"))
            ct = _parse_base_stat(copy_overrides.get("toughness"))
            if cp is not None and ct is not None:
                return (cp, ct)
        # Token / synthetic card power & toughness annotations
        if "power" in ann and "toughness" in ann:
            ap = _parse_base_stat(ann.get("power"))
            at = _parse_base_stat(ann.get("toughness"))
            if ap is not None and at is not None:
                return (ap, at)

    card_db = getattr(host, "card_db", None)
    oracle_id = getattr(card, "oracle_id", None)
    if card_db is not None and oracle_id:
        rec = card_db.by_oracle_id(oracle_id)
        if rec is not None:
            rp = _parse_base_stat(getattr(rec, "power", None))
            rt = _parse_base_stat(getattr(rec, "toughness", None))
            if rp is not None and rt is not None:
                return (rp, rt)
    return None


def is_base_1_1_creature(host: Any, card: Any) -> bool:
    pt = base_power_and_toughness(host, card)
    return pt == (1, 1)


def _plus_one_counter_count(card: Any) -> int:
    if card is None:
        return 0
    counters = getattr(card, "counters", None)
    if not isinstance(counters, Mapping):
        return 0
    return max(0, int(counters.get("+1/+1", 0) or 0))


def _record_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
    *,
    changed_objects: list[str] | None = None,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            code,
            summary,
            details,
            importance=1,
            changed_objects=changed_objects or [],
        )


def _add_plus_one_counter(card: Any, amount: int = 1) -> int:
    if amount <= 0:
        return _plus_one_counter_count(card)
    counters = dict(getattr(card, "counters", None) or {})
    new_count = int(counters.get("+1/+1", 0) or 0) + amount
    counters["+1/+1"] = new_count
    card.counters = counters
    return new_count


def _extract_entering_refs(event_context: Mapping[str, Any] | None) -> tuple[str, ...]:
    if not isinstance(event_context, Mapping):
        return ()
    refs: list[str] = []
    for list_key in ("cards", "entering_cards", "objects"):
        raw = event_context.get(list_key)
        if isinstance(raw, (list, tuple)):
            for entry in raw:
                if isinstance(entry, str) and entry:
                    refs.append(entry)
                elif isinstance(entry, Mapping):
                    ref = entry.get("card") or entry.get("ref")
                    if isinstance(ref, str) and ref:
                        refs.append(ref)
    if not refs:
        single = event_context.get("card") or event_context.get("ref")
        if isinstance(single, str) and single:
            refs.append(single)
    # Deduplicate preserving order
    seen: set[str] = set()
    ordered: list[str] = []
    for ref in refs:
        if ref not in seen:
            seen.add(ref)
            ordered.append(ref)
    return tuple(ordered)


def _target_is_legal_controlled_creature(
    host: Any,
    card: Any | None,
    *,
    actor: str,
    expected_logical_id: str | None,
) -> bool:
    if card is None:
        return False
    if getattr(card, "zone", None) != "battlefield":
        return False
    if getattr(card, "phased_out", False):
        return False
    if getattr(card, "controller", None) != actor:
        return False
    if expected_logical_id and getattr(card, "logical_object_id", None) != expected_logical_id:
        return False
    return is_creature_card(host, card)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BessEtbCounterIntent:
    actor: str
    source_object_id: str | None
    source_logical_object_id: str | None
    entering_refs: tuple[str, ...]
    batch_key: str | None = None
    reason: str = BESS_NAME


@dataclass(frozen=True, slots=True)
class BessAttackPumpIntent:
    actor: str
    source_object_id: str | None
    source_logical_object_id: str | None
    lki_plus_one_counters: int = 0
    stack_ref: str | None = None
    reason: str = BESS_NAME


@dataclass(frozen=True, slots=True)
class ChangeOfPlansDrawIntent:
    actor: str
    target_ref: str
    reason: str = CHANGE_OF_PLANS_NAME


@dataclass(frozen=True, slots=True)
class ChangeOfPlansDiscardIntent:
    actor: str
    target_ref: str
    expected_target_logical_id: str | None
    discard_ref: str
    reason: str = CHANGE_OF_PLANS_NAME


@dataclass(frozen=True, slots=True)
class ChangeOfPlansPhaseOutIntent:
    actor: str
    phase_out_refs: tuple[str, ...]
    legal_refs: tuple[str, ...]
    reason: str = CHANGE_OF_PLANS_NAME


P2_B3_42_INTENT_TYPES = (
    BessEtbCounterIntent,
    BessAttackPumpIntent,
    ChangeOfPlansDrawIntent,
    ChangeOfPlansDiscardIntent,
    ChangeOfPlansPhaseOutIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_bess_etb(sink: Any, intent: BessEtbCounterIntent) -> tuple[str, dict[str, Any]]:
    source = (
        sink.state.cards.get(intent.source_object_id)
        if intent.source_object_id
        else None
    )
    if (
        source is None
        or getattr(source, "zone", None) != "battlefield"
        or getattr(source, "phased_out", False)
        or (
            intent.source_logical_object_id
            and getattr(source, "logical_object_id", None) != intent.source_logical_object_id
        )
    ):
        details = {"triggered": False, "reason": "source_left_battlefield", "counters_added": 0}
        _record_event(sink, intent.actor, BESS_ETB_EVENT, f"{BESS_NAME} is no longer on the battlefield.", details)
        return intent.actor, details

    # Deduplicate simultaneous batch triggers if a batch_key was supplied
    if intent.batch_key:
        ann = dict(getattr(source, "annotations", None) or {})
        seen_batches = list(ann.get(BESS_BATCH_ANNOTATION_KEY) or ())
        if intent.batch_key in seen_batches:
            details = {
                "triggered": False,
                "reason": "duplicate_batch",
                "batch_key": intent.batch_key,
                "counters_added": 0,
            }
            _record_event(sink, intent.actor, BESS_ETB_EVENT, f"{BESS_NAME} already triggered for this batch.", details)
            return intent.actor, details
        seen_batches.append(intent.batch_key)
        ann[BESS_BATCH_ANNOTATION_KEY] = seen_batches
        source.annotations = ann

    qualifying: list[str] = []
    for ref in intent.entering_refs:
        card = _card_by_ref(sink, ref)
        if card is None:
            continue
        if card.object_id == source.object_id or card.ref == source.ref:
            continue
        if getattr(card, "controller", None) != intent.actor:
            continue
        if getattr(card, "zone", None) != "battlefield":
            continue
        if is_base_1_1_creature(sink, card):
            qualifying.append(card.ref)

    if not qualifying:
        details = {"triggered": False, "reason": "no_qualifying_base_1_1", "counters_added": 0}
        _record_event(sink, intent.actor, BESS_ETB_EVENT, f"{BESS_NAME}: no qualifying base 1/1 creature entered.", details)
        return intent.actor, details

    new_count = _add_plus_one_counter(source, 1)
    details = {
        "triggered": True,
        "source": source.ref,
        "qualifying_refs": qualifying,
        "counters_added": 1,
        "total_plus_one_counters": new_count,
    }
    _record_event(
        sink,
        intent.actor,
        BESS_ETB_EVENT,
        f"Put a +1/+1 counter on {BESS_NAME} (now {new_count}).",
        details,
        changed_objects=[source.object_id],
    )
    return intent.actor, details


def _execute_bess_attack(sink: Any, intent: BessAttackPumpIntent) -> tuple[str, dict[str, Any]]:
    source = (
        sink.state.cards.get(intent.source_object_id)
        if intent.source_object_id
        else None
    )
    source_on_bf = (
        source is not None
        and getattr(source, "zone", None) == "battlefield"
        and not getattr(source, "phased_out", False)
        and (
            not intent.source_logical_object_id
            or getattr(source, "logical_object_id", None) == intent.source_logical_object_id
        )
    )
    x = _plus_one_counter_count(source) if source_on_bf else max(0, int(intent.lki_plus_one_counters))

    affected_cards: list[Any] = []
    if x > 0:
        for oid in sink.state.players[intent.actor].zones["battlefield"]:
            card = sink.state.cards.get(oid)
            if card is None or getattr(card, "phased_out", False):
                continue
            if getattr(card, "controller", None) != intent.actor:
                continue
            if intent.source_object_id and card.object_id == intent.source_object_id:
                continue
            if is_base_1_1_creature(sink, card):
                affected_cards.append(card)

    affected_refs = [card.ref for card in affected_cards]
    if x > 0 and affected_cards:
        if getattr(sink.state, "continuous_effects", None) is not None:
            res_source = ResolutionEffectSource(
                stack_ref=intent.stack_ref or f"bess-attack:{intent.source_object_id or ''}",
                object_id=intent.source_object_id,
                logical_object_id=intent.source_logical_object_id,
            )
            create_resolution_continuous_effect(
                sink,
                source=res_source,
                targets=tuple(affected_cards),
                layer=Layer.POWER_TOUGHNESS,
                sublayer="7c",
                operations=(
                    ContinuousOperation("modify_power_toughness", [x, x]),
                ),
            )
        else:
            for card in affected_cards:
                until_end = card.annotations.setdefault("until_end_of_turn", {})
                until_end["power"] = int(until_end.get("power", 0)) + x
                until_end["toughness"] = int(until_end.get("toughness", 0)) + x

    details = {
        "x": x,
        "affected_refs": affected_refs,
        "source_on_battlefield": source_on_bf,
    }
    _record_event(
        sink,
        intent.actor,
        BESS_ATTACK_EVENT,
        f"{BESS_NAME} gave {len(affected_refs)} other base 1/1 creature(s) +{x}/+{x} until end of turn.",
        details,
        changed_objects=[card.object_id for card in affected_cards],
    )
    return intent.actor, details


def _execute_change_of_plans_draw(sink: Any, intent: ChangeOfPlansDrawIntent) -> tuple[str, dict[str, Any]]:
    draw_fn = getattr(sink, "_draw_cards", None)
    drawn: list[str] = []
    if callable(draw_fn):
        result = draw_fn(intent.actor, 1, reason=intent.reason)
        if isinstance(result, (list, tuple)):
            drawn = [str(x) for x in result]
    else:
        lib = sink.state.players[intent.actor].zones["library"]
        if lib:
            top_oid = lib[-1]
            move_fn = getattr(sink, "move_card", None)
            if callable(move_fn):
                move_fn(top_oid, "hand", controller=intent.actor, reason=intent.reason)
                drawn = [top_oid]
    details = {"target_ref": intent.target_ref, "drawn_count": len(drawn)}
    return intent.actor, details


def _execute_change_of_plans_discard(sink: Any, intent: ChangeOfPlansDiscardIntent) -> tuple[str, dict[str, Any]]:
    discard_card = _card_by_ref(sink, intent.discard_ref)
    if discard_card is None or getattr(discard_card, "zone", None) != "hand":
        raise SemanticNodeError(f"Connive discard card {intent.discard_ref!r} is not in hand")
    if getattr(discard_card, "owner", None) != intent.actor:
        raise SemanticNodeError(f"Connive discard card {intent.discard_ref!r} is not owned by {intent.actor}")

    discard_is_nonland = not is_land_card(sink, discard_card)
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(
            discard_card.object_id,
            "graveyard",
            controller=discard_card.owner,
            reason=f"{intent.reason} (connive discard)",
        )
    else:
        hand = sink.state.players[intent.actor].zones["hand"]
        if discard_card.object_id in hand:
            hand.remove(discard_card.object_id)
        gy = sink.state.players[discard_card.owner].zones["graveyard"]
        gy.append(discard_card.object_id)
        discard_card.zone = "graveyard"

    counter_added = False
    target_card = _card_by_ref(sink, intent.target_ref)
    if (
        discard_is_nonland
        and target_card is not None
        and _target_is_legal_controlled_creature(
            sink,
            target_card,
            actor=intent.actor,
            expected_logical_id=intent.expected_target_logical_id,
        )
    ):
        _add_plus_one_counter(target_card, 1)
        counter_added = True

    details = {
        "target_ref": intent.target_ref,
        "discarded_ref": intent.discard_ref,
        "discarded_nonland": discard_is_nonland,
        "counter_added": counter_added,
    }
    changed = [discard_card.object_id]
    if counter_added and target_card is not None:
        changed.append(target_card.object_id)
    _record_event(
        sink,
        intent.actor,
        CHANGE_OF_PLANS_CONNIVE_EVENT,
        f"{intent.target_ref} connived (discarded {intent.discard_ref}, nonland={discard_is_nonland}).",
        details,
        changed_objects=changed,
    )
    return intent.actor, details


def _execute_change_of_plans_phase_out(sink: Any, intent: ChangeOfPlansPhaseOutIntent) -> tuple[str, dict[str, Any]]:
    identities: list[ContinuousObjectIdentity] = []
    for ref in intent.phase_out_refs:
        card = _card_by_ref(sink, ref)
        if (
            card is not None
            and getattr(card, "zone", None) == "battlefield"
            and not getattr(card, "phased_out", False)
            and getattr(card, "controller", None) == intent.actor
        ):
            identities.append(ContinuousObjectIdentity(card.object_id, card.logical_object_id))

    phased_refs: tuple[str, ...] = ()
    if identities:
        phased_refs = phase_out_permanents(
            sink,
            tuple(identities),
            actor=intent.actor,
            reason=intent.reason,
        )

    details = {
        "legal_refs": list(intent.legal_refs),
        "chosen_phase_out_refs": list(intent.phase_out_refs),
        "phased_out_refs": list(phased_refs),
    }
    _record_event(
        sink,
        intent.actor,
        CHANGE_OF_PLANS_EVENT,
        f"{CHANGE_OF_PLANS_NAME} resolved: {len(intent.legal_refs)} connived, {len(phased_refs)} phased out.",
        details,
        changed_objects=[ident.object_id for ident in identities],
    )
    return intent.actor, details


def execute_p2_b3_42_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, BessEtbCounterIntent):
        return _execute_bess_etb(sink, intent)
    if isinstance(intent, BessAttackPumpIntent):
        return _execute_bess_attack(sink, intent)
    if isinstance(intent, ChangeOfPlansDrawIntent):
        return _execute_change_of_plans_draw(sink, intent)
    if isinstance(intent, ChangeOfPlansDiscardIntent):
        return _execute_change_of_plans_discard(sink, intent)
    if isinstance(intent, ChangeOfPlansPhaseOutIntent):
        return _execute_change_of_plans_phase_out(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_42 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b3_42_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B3_42_OPS:
        return None
    if raw_effect.get("p2_b3_42_version") != 1:
        raise ValueError(f"{op} requires p2_b3_42_version == 1")

    ctx = getattr(item, "context", None) or {}
    actor = str(raw_effect.get("_actor") or item.controller)

    if op == BESS_ETB_OP:
        event_ctx = ctx.get("event_context") if isinstance(ctx.get("event_context"), Mapping) else {}
        entering_refs = tuple(raw_effect.get("_entering_refs") or _extract_entering_refs(event_ctx))
        batch_key = raw_effect.get("_batch_key")
        if batch_key is None and isinstance(event_ctx, Mapping):
            raw_bk = event_ctx.get("batch_key") or event_ctx.get("event_batch_id")
            if raw_bk is not None:
                batch_key = str(raw_bk)
        return {
            **dict(raw_effect),
            "_actor": actor,
            "_source_object_id": getattr(item, "source_object_id", None),
            "_source_logical_object_id": ctx.get("source_logical_object_id"),
            "_entering_refs": entering_refs,
            "_batch_key": batch_key,
        }

    if op == BESS_ATTACK_OP:
        source_oid = getattr(item, "source_object_id", None)
        source_card = host.state.cards.get(source_oid) if source_oid else None
        lki_counters = int(
            raw_effect.get(
                "_lki_plus_one_counters",
                ctx.get("source_plus_one_counters", _plus_one_counter_count(source_card)),
            )
            or 0
        )
        return {
            **dict(raw_effect),
            "_actor": actor,
            "_source_object_id": source_oid,
            "_source_logical_object_id": ctx.get("source_logical_object_id"),
            "_lki_plus_one_counters": lki_counters,
            "_stack_ref": getattr(item, "ref", None),
        }

    if op == CHANGE_OF_PLANS_OP:
        if "_phase" in raw_effect:
            return {
                **dict(raw_effect),
                "_actor": actor,
                "_target_refs": tuple(raw_effect.get("_target_refs") or ()),
                "_target_logical_ids": tuple(raw_effect.get("_target_logical_ids") or ()),
                "_legal_refs": tuple(raw_effect.get("_legal_refs") or ()),
                "_target_index": int(raw_effect.get("_target_index", 0)),
            }
        raw_targets = tuple(
            raw_effect.get("_target_refs")
            or ctx.get("target_refs")
            or getattr(item, "targets", ())
            or ()
        )
        target_refs: list[str] = []
        target_logical_ids: list[str] = []
        for t in raw_targets:
            ref = str(t)
            if not ref:
                continue
            card = _card_by_ref(host, ref)
            target_refs.append(ref)
            target_logical_ids.append(card.logical_object_id if card is not None else "")
        return {
            **dict(raw_effect),
            "_actor": actor,
            "_phase": "connive",
            "_subphase": "draw",
            "_target_refs": tuple(target_refs),
            "_target_logical_ids": tuple(target_logical_ids),
            "_legal_refs": (),
            "_target_index": 0,
        }

    return None


__all__ = [
    "BESS_ATTACK_CAPABILITY",
    "BESS_ATTACK_EVENT",
    "BESS_ATTACK_HANDLER_ID",
    "BESS_ATTACK_OP",
    "BESS_ATTACK_TEMPLATE_ID",
    "BESS_BATCH_ANNOTATION_KEY",
    "BESS_ETB_CAPABILITY",
    "BESS_ETB_EVENT",
    "BESS_ETB_HANDLER_ID",
    "BESS_ETB_OP",
    "BESS_ETB_TEMPLATE_ID",
    "BESS_NAME",
    "BESS_ORACLE_ID",
    "BessAttackPumpIntent",
    "BessEtbCounterIntent",
    "CHANGE_OF_PLANS_CAPABILITY",
    "CHANGE_OF_PLANS_CONNIVE_EVENT",
    "CHANGE_OF_PLANS_EVENT",
    "CHANGE_OF_PLANS_HANDLER_ID",
    "CHANGE_OF_PLANS_NAME",
    "CHANGE_OF_PLANS_OP",
    "CHANGE_OF_PLANS_ORACLE_ID",
    "CHANGE_OF_PLANS_TEMPLATE_ID",
    "ChangeOfPlansDiscardIntent",
    "ChangeOfPlansDrawIntent",
    "ChangeOfPlansPhaseOutIntent",
    "P2_B3_42_INTENT_TYPES",
    "P2_B3_42_OPS",
    "P2_B3_42_ORACLE_IDS",
    "base_power_and_toughness",
    "bind_p2_b3_42_effect",
    "execute_p2_b3_42_intent",
    "is_base_1_1_creature",
    "is_creature_card",
    "is_land_card",
]
