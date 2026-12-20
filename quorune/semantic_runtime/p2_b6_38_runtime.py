"""Stage B runtime handlers, intents, and stack binders for P2 Batch 6
``p2-sb-278`` (``p2-b6-38``).

Cards covered:
1. Tiller of Flesh (Creature — Phyrexian Knight)
   - ``Whenever you cast a spell that targets one or more permanents,
     incubate 2.``

2. Angelic Intervention (Instant)
   - ``Target creature or planeswalker you control gains protection from
     colorless or from the color of your choice until end of turn. If it's a
     creature, put a +1/+1 counter on it.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

TILLER_OF_FLESH_NAME = "Tiller of Flesh"
TILLER_OF_FLESH_TEMPLATE_ID = "p2-b6-38-tiller-of-flesh-v1"
TILLER_OF_FLESH_OP = "p2_b6_38_tiller_of_flesh"
TILLER_OF_FLESH_HANDLER_ID = "choice.p2_b6_38.tiller_of_flesh.v1"
TILLER_OF_FLESH_CAPABILITY = "trigger.tiller_of_flesh.cast_spell_targets_permanent_incubate_2"
TILLER_OF_FLESH_EVENT = "p2.b6_38.tiller_of_flesh.incubated"
TILLER_OF_FLESH_STATS_KEY = "p2_b6_38_tiller_of_flesh_triggers"
TILLER_OF_FLESH_DEFAULT_AMOUNT = 2

ANGELIC_INTERVENTION_NAME = "Angelic Intervention"
ANGELIC_INTERVENTION_TEMPLATE_ID = "p2-b6-38-angelic-intervention-v1"
ANGELIC_INTERVENTION_OP = "p2_b6_38_angelic_intervention"
ANGELIC_INTERVENTION_QUALITY_OP = "p2_b6_38_angelic_intervention_quality"
ANGELIC_INTERVENTION_HANDLER_ID = "choice.p2_b6_38.angelic_intervention.v1"
ANGELIC_INTERVENTION_QUALITY_HANDLER_ID = "choice.p2_b6_38.angelic_intervention_quality.v1"
ANGELIC_INTERVENTION_CAPABILITY = "spell.angelic_intervention.protection_choice_and_creature_counter"
ANGELIC_INTERVENTION_EVENT = "p2.b6_38.angelic_intervention.resolved"
ANGELIC_INTERVENTION_FIZZLE_EVENT = "p2.b6_38.angelic_intervention.fizzled"
ANGELIC_INTERVENTION_PROTECTION_ANNOTATION = "p2_b6_38_angelic_intervention_protection"
ANGELIC_INTERVENTION_STATS_KEY = "p2_b6_38_angelic_intervention_riders"

ANGELIC_PROTECTION_QUALITIES: tuple[str, ...] = (
    "colorless",
    "white",
    "blue",
    "black",
    "red",
    "green",
)

P2_B6_38_OPS: frozenset[str] = frozenset(
    {
        TILLER_OF_FLESH_OP,
        ANGELIC_INTERVENTION_OP,
        ANGELIC_INTERVENTION_QUALITY_OP,
    }
)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    val = getattr(state, "turn_sequence", None)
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
    oid = getattr(card, "oracle_id", None)
    if isinstance(oid, str) and oid:
        by_oid = getattr(card_db, "by_oracle_id", None)
        if callable(by_oid):
            try:
                rec = by_oid(oid)
                if rec is not None:
                    return rec
            except Exception:
                pass
    name = getattr(card, "printed_name", None) or getattr(card, "name", None)
    if not name:
        return None
    try:
        return card_db.lookup(name)
    except Exception:
        return None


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


def _card_types(host_or_query: Any, card: Any) -> frozenset[str]:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return frozenset()
    types, _, _ = type_parts(tl)
    return frozenset(t.lower() for t in types)


def _is_creature(host_or_query: Any, card: Any) -> bool:
    return "creature" in _card_types(host_or_query, card)


def _is_planeswalker(host_or_query: Any, card: Any) -> bool:
    return "planeswalker" in _card_types(host_or_query, card)


def _is_creature_or_planeswalker(host_or_query: Any, card: Any) -> bool:
    types = _card_types(host_or_query, card)
    return "creature" in types or "planeswalker" in types


def _emit_log(sink: Any, actor: str, code: str, summary: str, details: Mapping[str, Any]) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _record_player_stat(state: Any, seat: str, key: str, entry: dict[str, Any]) -> None:
    players = getattr(state, "players", None) or {}
    player = players.get(seat)
    if player is None:
        return
    stats = getattr(player, "stats", None)
    if not isinstance(stats, dict):
        return
    existing = stats.get(key)
    if isinstance(existing, list):
        existing.append(entry)
    else:
        stats[key] = [entry]


# ---------------------------------------------------------------------------
# Public query helpers
# ---------------------------------------------------------------------------

def extract_spell_target_idents(spell_item_or_refs: Any) -> tuple[str, ...]:
    """Extract target identifiers (object IDs, refs, or player tags) from a
    spell stack item, mapping, or explicit sequence."""
    if spell_item_or_refs is None:
        return ()
    if isinstance(spell_item_or_refs, str):
        return (spell_item_or_refs,) if spell_item_or_refs else ()
    if isinstance(spell_item_or_refs, Sequence) and not isinstance(spell_item_or_refs, (str, bytes)):
        out: list[str] = []
        for entry in spell_item_or_refs:
            if isinstance(entry, str) and entry:
                out.append(entry)
            elif isinstance(entry, Mapping):
                for key in ("ref", "object_id", "target_ref", "target"):
                    val = entry.get(key)
                    if isinstance(val, str) and val:
                        out.append(val)
                        break
        return tuple(out)
    if isinstance(spell_item_or_refs, Mapping):
        for key in ("targets", "target_refs", "chosen_targets"):
            if key in spell_item_or_refs:
                return extract_spell_target_idents(spell_item_or_refs.get(key))
        return ()
    # StackItem-like object
    direct = getattr(spell_item_or_refs, "targets", None)
    if direct:
        extracted = extract_spell_target_idents(direct)
        if extracted:
            return extracted
    ctx = getattr(spell_item_or_refs, "context", None)
    if isinstance(ctx, Mapping):
        for key in ("targets", "target_refs", "chosen_targets"):
            if key in ctx and ctx.get(key):
                return extract_spell_target_idents(ctx.get(key))
    return ()


def spell_targets_permanent(host_or_query: Any, spell_item_or_refs: Any) -> bool:
    """Return True iff the cast spell targets at least one battlefield permanent."""
    idents = extract_spell_target_idents(spell_item_or_refs)
    if not idents:
        return False
    for ident in idents:
        if ident.startswith("player:"):
            continue
        card = _card_by_object_id_or_ref(host_or_query, ident)
        if card is not None and getattr(card, "zone", None) == "battlefield":
            return True
    return False


def should_trigger_tiller_of_flesh(
    host_or_query: Any,
    source_card: Any,
    caster_seat: str,
    spell_item_or_refs: Any,
) -> bool:
    """Return True iff Tiller of Flesh triggers on this spell cast (CR 603.1).

    Triggers at most once per cast spell targeting one or more permanents,
    only when the spell is cast by Tiller of Flesh's controller and Tiller of
    Flesh is on the battlefield.
    """
    if source_card is None:
        return False
    if getattr(source_card, "zone", None) != "battlefield":
        return False
    if not caster_seat or caster_seat != getattr(source_card, "controller", None):
        return False
    return spell_targets_permanent(host_or_query, spell_item_or_refs)


def legal_angelic_intervention_targets(host_or_query: Any, controller: str) -> tuple[str, ...]:
    """Return sorted refs of battlefield creatures or planeswalkers controlled
    by ``controller``."""
    if not controller:
        return ()
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        if _is_creature_or_planeswalker(host_or_query, card):
            ref = getattr(card, "ref", None)
            if isinstance(ref, str) and ref:
                refs.append(ref)
    return tuple(sorted(refs))


def has_protection_from_quality(host_or_query: Any, card: Any, quality: str) -> bool:
    """Return True iff ``card`` currently has active end-of-turn protection
    from ``quality`` granted by Angelic Intervention."""
    if card is None or not quality:
        return False
    normalized = quality.strip().lower()
    cur_turn = _current_turn_sequence(host_or_query)
    target_ref = str(getattr(card, "ref", "") or "")
    target_oid = str(getattr(card, "object_id", "") or "")
    state = _resolve_state(host_or_query)

    # Check state-level EOT annotations
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        for entry in state_ann:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("annotation_kind") != ANGELIC_INTERVENTION_PROTECTION_ANNOTATION:
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            if entry.get("target_ref") == target_ref and str(entry.get("protection_from", "")).lower() == normalized:
                return True

    # Check player stats CR 400.7 / EOT riders
    players = getattr(state, "players", None) or {}
    for player in players.values():
        stats = getattr(player, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        riders = stats.get(ANGELIC_INTERVENTION_STATS_KEY)
        if not isinstance(riders, list):
            continue
        for entry in riders:
            if not isinstance(entry, Mapping):
                continue
            if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                continue
            if (
                entry.get("target_ref") == target_ref
                and (not entry.get("target_object_id") or entry.get("target_object_id") == target_oid)
                and str(entry.get("protection_from", "")).lower() == normalized
            ):
                return True

    # Check per-card annotations fallback
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        prot = ann.get(ANGELIC_INTERVENTION_PROTECTION_ANNOTATION)
        if isinstance(prot, list):
            for entry in prot:
                if not isinstance(entry, Mapping):
                    continue
                if entry.get("expires") == "end_of_turn" and entry.get("turn_sequence") != cur_turn:
                    continue
                if str(entry.get("protection_from", "")).lower() == normalized:
                    return True
    return False


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TillerOfFleshIncubateIntent:
    controller: str
    source_ref: str
    amount: int = TILLER_OF_FLESH_DEFAULT_AMOUNT
    trigger_spell_ref: str = ""
    schema_version: int = 1


@dataclass(frozen=True, slots=True)
class AngelicInterventionApplyIntent:
    controller: str
    source_ref: str
    target_ref: str
    protection_quality: str
    schema_version: int = 1


P2_B6_38_INTENT_TYPES: tuple[type, ...] = (
    TillerOfFleshIncubateIntent,
    AngelicInterventionApplyIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_tiller_of_flesh_incubate(
    sink: Any,
    intent: TillerOfFleshIncubateIntent,
) -> tuple[str, tuple[str, ...]]:
    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink)
    amount = int(intent.amount)
    if amount < 0:
        raise SemanticNodeError("Incubate amount must be nonnegative")

    created_refs: tuple[str, ...] = ()
    used_canonical = False
    try:
        from ..incubate_execution import execute_incubate_intent
        from ..incubate_model import IncubateIntent

        if hasattr(sink, "card_db") and hasattr(sink, "state") and hasattr(sink, "_next_object_id"):
            incubate_intent = IncubateIntent(
                actor=intent.controller,
                controller=intent.controller,
                amount=amount,
                source_ref=intent.source_ref,
                reason=f"{TILLER_OF_FLESH_NAME}: incubate {amount}",
            )
            created_refs = tuple(execute_incubate_intent(sink, incubate_intent))
            used_canonical = True
    except Exception:
        # Fallback below handles lightweight unit-test sinks without full engine wiring.
        if used_canonical:
            raise

    if not used_canonical:
        from ..model import CardInstance

        seq = len(getattr(state, "cards", {}) or {}) + 1
        oid = f"token-incubator-{seq}"
        while oid in state.cards:
            seq += 1
            oid = f"token-incubator-{seq}"
        token_ref = f"ref-{oid}"
        counters = {"+1/+1": amount} if amount > 0 else {}
        token_card = CardInstance(
            object_id=oid,
            ref=token_ref,
            oracle_id="",
            printed_name="Incubator",
            counters=counters,
            marked_damage=0,
            annotations={
                "type_line": "Artifact — Incubator",
                "is_incubator": True,
                "transform_cost": "{2}",
                "back_face_name": "Phyrexian",
                "back_face_type_line": "Artifact Creature — Phyrexian",
                "back_face_power": "0",
                "back_face_toughness": "0",
            },
            zone="battlefield",
            owner=intent.controller,
            controller=intent.controller,
            is_token=True,
        )
        state.cards[oid] = token_card
        player = state.players.get(intent.controller)
        if player is not None and "battlefield" in player.zones:
            player.zones["battlefield"].append(oid)
        created_refs = (token_ref,)

    _record_player_stat(
        state,
        intent.controller,
        TILLER_OF_FLESH_STATS_KEY,
        {
            "source_ref": intent.source_ref,
            "trigger_spell_ref": intent.trigger_spell_ref,
            "amount": amount,
            "created_refs": list(created_refs),
            "turn_sequence": turn_seq,
        },
    )
    _emit_log(
        sink,
        intent.controller,
        TILLER_OF_FLESH_EVENT,
        f"{TILLER_OF_FLESH_NAME} incubated {amount}",
        {
            "source_ref": intent.source_ref,
            "trigger_spell_ref": intent.trigger_spell_ref,
            "amount": amount,
            "created_refs": list(created_refs),
            "used_canonical": used_canonical,
        },
    )
    return intent.controller, created_refs


def _execute_angelic_intervention_apply(
    sink: Any,
    intent: AngelicInterventionApplyIntent,
) -> tuple[str, dict[str, Any]]:
    quality = intent.protection_quality.strip().lower()
    if quality not in ANGELIC_PROTECTION_QUALITIES:
        raise SemanticNodeError(f"Illegal protection quality for {ANGELIC_INTERVENTION_NAME}: {quality!r}")

    state = _resolve_state(sink)
    turn_seq = _current_turn_sequence(sink)
    target = _card_by_ref(sink, intent.target_ref)

    # CR 608.2b: Re-check target legality on resolution.
    if (
        target is None
        or getattr(target, "zone", None) != "battlefield"
        or getattr(target, "controller", None) != intent.controller
        or not _is_creature_or_planeswalker(sink, target)
    ):
        payload = {
            "source_ref": intent.source_ref,
            "target_ref": intent.target_ref,
            "protection_from": quality,
            "fizzled": True,
            "counter_added": False,
        }
        _emit_log(
            sink,
            intent.controller,
            ANGELIC_INTERVENTION_FIZZLE_EVENT,
            f"{ANGELIC_INTERVENTION_NAME} fizzled (target no longer legal)",
            payload,
        )
        return intent.controller, payload

    rider = {
        "annotation_kind": ANGELIC_INTERVENTION_PROTECTION_ANNOTATION,
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "target_object_id": str(getattr(target, "object_id", "") or ""),
        "controller": intent.controller,
        "protection_from": quality,
        "expires": "end_of_turn",
        "turn_sequence": turn_seq,
    }

    # Record rider on PlayerState.stats (CR 400.7 safe identity)
    _record_player_stat(state, intent.controller, ANGELIC_INTERVENTION_STATS_KEY, dict(rider))

    # Record on state.annotations if available
    state_ann = getattr(state, "annotations", None)
    if isinstance(state_ann, list):
        state_ann.append(dict(rider))

    # Mirror onto target.annotations if mutable dict
    target_ann = getattr(target, "annotations", None)
    if isinstance(target_ann, dict):
        entries = target_ann.get(ANGELIC_INTERVENTION_PROTECTION_ANNOTATION)
        if isinstance(entries, list):
            entries.append(dict(rider))
        else:
            target_ann[ANGELIC_INTERVENTION_PROTECTION_ANNOTATION] = [dict(rider)]

    counter_added = False
    if _is_creature(sink, target):
        counters = getattr(target, "counters", None)
        if isinstance(counters, dict):
            counters["+1/+1"] = int(counters.get("+1/+1", 0)) + 1
            counter_added = True

    payload = {
        "source_ref": intent.source_ref,
        "target_ref": intent.target_ref,
        "protection_from": quality,
        "expires": "end_of_turn",
        "turn_sequence": turn_seq,
        "counter_added": counter_added,
        "fizzled": False,
    }
    _emit_log(
        sink,
        intent.controller,
        ANGELIC_INTERVENTION_EVENT,
        f"{ANGELIC_INTERVENTION_NAME} granted protection from {quality}"
        + (" and put a +1/+1 counter on it" if counter_added else ""),
        payload,
    )
    return intent.controller, payload


def execute_p2_b6_38_intent(sink: Any, intent: Any) -> Any:
    if isinstance(intent, TillerOfFleshIncubateIntent):
        return _execute_tiller_of_flesh_incubate(sink, intent)
    if isinstance(intent, AngelicInterventionApplyIntent):
        return _execute_angelic_intervention_apply(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b6_38 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b6_38_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B6_38_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if controller == "$controller":
        controller = str(getattr(item, "controller", "") or "")
    source_ref = str(
        raw_effect.get("source_ref")
        or getattr(item, "source_ref", None)
        or getattr(item, "ref", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if op == TILLER_OF_FLESH_OP:
        bound.setdefault("amount", TILLER_OF_FLESH_DEFAULT_AMOUNT)
    elif op == ANGELIC_INTERVENTION_OP:
        targets = extract_spell_target_idents(item)
        if targets and "target_ref" not in bound:
            bound["target_ref"] = targets[0]
    return bound
