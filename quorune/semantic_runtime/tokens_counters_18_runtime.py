"""Consolidated P2 Stage B runtime module: tokens_counters_18_runtime.

Bundles: p2_b6_38_runtime, p2_b7_15_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from .context import (
    SemanticNodeError,
    shared_bind_controller_source,
    shared_player_stats,
    shared_resolve_state_cards,
    shared_resolve_state_player,
)
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_3606e6e2 as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_2de45d10 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_01 import shared_emit_log_fbd20abb as _emit_log
from ..entity_models import CardInstance
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_789c30e6 as _ensure_stats_list
from .semantic_runtime_helpers_01 import shared_ensure_stats_dict_c290c436 as _ensure_stats_dict
from .semantic_runtime_helpers_03 import shared_log_event_1bf4bccd as _log_event
from .semantic_runtime_helpers_03 import shared_bind_controller_source_fields as _bind_source_fields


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


# === p2_b6_38_runtime ===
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




def _is_creature_or_planeswalker(host_or_query: Any, card: Any) -> bool:
    types = _card_types(host_or_query, card)
    return "creature" in types or "planeswalker" in types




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
    state, cards = shared_resolve_state_cards(host_or_query, _resolve_state)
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
        from ..entity_models import CardInstance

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
    bound = shared_bind_controller_source(raw_effect, controller, source_ref)
    if op == TILLER_OF_FLESH_OP:
        bound.setdefault("amount", TILLER_OF_FLESH_DEFAULT_AMOUNT)
    elif op == ANGELIC_INTERVENTION_OP:
        targets = extract_spell_target_idents(item)
        if targets and "target_ref" not in bound:
            bound["target_ref"] = targets[0]
    return bound


# === p2_b7_15_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

STARNHEIM_UNLEASHED_NAME = "Starnheim Unleashed"
STARNHEIM_UNLEASHED_TEMPLATE_ID = "p2-b7-15-starnheim-unleashed-v1"
STARNHEIM_UNLEASHED_OP = "p2_b7_15_starnheim_unleashed"
STARNHEIM_UNLEASHED_HANDLER_ID = "choice.p2_b7_15.starnheim_unleashed.v1"
STARNHEIM_UNLEASHED_CAPABILITY = (
    "spell.starnheim_unleashed.create_angel_warrior_tokens_foretold_x"
)
STARNHEIM_UNLEASHED_EVENT = "p2.b7_15.starnheim_unleashed.resolved"
STARNHEIM_UNLEASHED_STATS_KEY = "p2_b7_15_starnheim_unleashed_records"
STARNHEIM_UNLEASHED_TOKEN_SEQ_KEY = "p2_b7_15_token_seq"
ANGEL_WARRIOR_TOKEN_SPEC: dict[str, Any] = {
    "printed_name": "Angel Warrior",
    "type_line": "Token Creature — Angel Warrior",
    "types": ("Creature",),
    "subtypes": ("Angel", "Warrior"),
    "colors": ("W",),
    "power": 4,
    "toughness": 4,
    "keywords": ("flying", "vigilance"),
    "token_kind": "angel_warrior_4_4",
}

STONEBINDERS_FAMILIAR_NAME = "Stonebinder's Familiar"
STONEBINDERS_FAMILIAR_TEMPLATE_ID = "p2-b7-15-stonebinders-familiar-v1"
STONEBINDERS_FAMILIAR_OP = "p2_b7_15_stonebinders_familiar"
STONEBINDERS_FAMILIAR_HANDLER_ID = "choice.p2_b7_15.stonebinders_familiar.v1"
STONEBINDERS_FAMILIAR_CAPABILITY = (
    "trigger.stonebinders_familiar.exile_during_turn_once_counter"
)
STONEBINDERS_FAMILIAR_EVENT = "p2.b7_15.stonebinders_familiar.resolved"
STONEBINDERS_FAMILIAR_STATS_KEY = "p2_b7_15_stonebinders_familiar_records"
STONEBINDERS_FAMILIAR_TRIGGER_HISTORY_KEY = (
    "p2_b7_15_stonebinders_familiar_triggered_turns"
)

P2_B7_15_OPS: frozenset[str] = frozenset(
    {
        STARNHEIM_UNLEASHED_OP,
        STONEBINDERS_FAMILIAR_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------





def _active_player(host_or_query: Any) -> str:
    state = _resolve_state(host_or_query)
    val = getattr(state, "active_player", None)
    if isinstance(val, str) and val:
        return val
    current_turn = getattr(state, "current_turn", None)
    if current_turn is not None:
        cp = getattr(current_turn, "active_player", None)
        if isinstance(cp, str) and cp:
            return cp
    return ""








def _next_token_seq(pstate: Any) -> int:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        setattr(pstate, "stats", stats)
    current = int(stats.get(STARNHEIM_UNLEASHED_TOKEN_SEQ_KEY, 0) or 0) + 1
    stats[STARNHEIM_UNLEASHED_TOKEN_SEQ_KEY] = current
    return current




def _create_angel_warrior_token(sink: Any, controller: str) -> str:
    """Create a 4/4 white Angel Warrior creature token with flying and vigilance."""
    state, pstate = shared_resolve_state_player(sink, controller, _resolve_state)
    if pstate is None:
        return ""
    seq = _next_token_seq(pstate)
    turn_seq = _current_turn_sequence(sink)
    token_kind = ANGEL_WARRIOR_TOKEN_SPEC["token_kind"]
    object_id = f"token-p2-b7-15-{controller}-{token_kind}-{seq}"
    ref = f"ref:{object_id}"
    annotations: dict[str, Any] = {
        "type_line": ANGEL_WARRIOR_TOKEN_SPEC["type_line"],
        "types": list(ANGEL_WARRIOR_TOKEN_SPEC["types"]),
        "subtypes": list(ANGEL_WARRIOR_TOKEN_SPEC["subtypes"]),
        "colors": list(ANGEL_WARRIOR_TOKEN_SPEC["colors"]),
        "keywords": list(ANGEL_WARRIOR_TOKEN_SPEC["keywords"]),
        "power": ANGEL_WARRIOR_TOKEN_SPEC["power"],
        "toughness": ANGEL_WARRIOR_TOKEN_SPEC["toughness"],
        "token_kind": token_kind,
        "created_by": STARNHEIM_UNLEASHED_NAME,
    }
    token = CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=f"token:{token_kind}",
        printed_name=ANGEL_WARRIOR_TOKEN_SPEC["printed_name"],
        marked_damage=0,
        annotations=annotations,
        zone="battlefield",
        owner=controller,
        controller=controller,
        is_token=True,
        entered_battlefield_turn_sequence=turn_seq,
    )
    cards = getattr(state, "cards", None)
    if isinstance(cards, dict):
        cards[object_id] = token
    zones = getattr(pstate, "zones", None)
    if isinstance(zones, dict):
        battlefield = zones.get("battlefield")
        if not isinstance(battlefield, list):
            battlefield = []
            zones["battlefield"] = battlefield
        battlefield.append(object_id)
    return ref


# ---------------------------------------------------------------------------
# Starnheim Unleashed helpers
# ---------------------------------------------------------------------------

def starnheim_was_foretold(
    effect: Mapping[str, Any],
    item: Any | None = None,
) -> bool:
    """Return True iff Starnheim Unleashed was cast using foretell."""
    if "was_foretold" in effect:
        return bool(effect["was_foretold"])
    if "foretold" in effect:
        return bool(effect["foretold"])
    for key in ("cast_mode", "cast_lifecycle", "alternative_cost"):
        val = effect.get(key)
        if isinstance(val, str) and val.strip().lower() == "foretell":
            return True
    item_ctx = getattr(item, "context", None) if item is not None else None
    if isinstance(item_ctx, Mapping):
        if "was_foretold" in item_ctx:
            return bool(item_ctx["was_foretold"])
        if "foretold" in item_ctx:
            return bool(item_ctx["foretold"])
        for key in ("cast_mode", "cast_lifecycle", "alternative_cost"):
            val = item_ctx.get(key)
            if isinstance(val, str) and val.strip().lower() == "foretell":
                return True
    if item is not None:
        cast_mode = getattr(item, "cast_mode", None)
        if isinstance(cast_mode, str) and cast_mode.strip().lower() == "foretell":
            return True
    return False


def starnheim_x_value(
    effect: Mapping[str, Any],
    item: Any | None = None,
) -> int:
    """Extract the chosen X value (clamped to >= 0)."""
    for key in ("x_value", "chosen_x", "x"):
        if key in effect and effect[key] is not None:
            try:
                return max(0, int(effect[key]))
            except (TypeError, ValueError):
                return 0
    item_ctx = getattr(item, "context", None) if item is not None else None
    if isinstance(item_ctx, Mapping):
        for key in ("x_value", "chosen_x", "x"):
            if key in item_ctx and item_ctx[key] is not None:
                try:
                    return max(0, int(item_ctx[key]))
                except (TypeError, ValueError):
                    return 0
    if item is not None:
        for attr in ("x_value", "chosen_x"):
            val = getattr(item, attr, None)
            if val is not None:
                try:
                    return max(0, int(val))
                except (TypeError, ValueError):
                    return 0
    return 0


def starnheim_token_count(*, was_foretold: bool, x_value: int) -> int:
    """Compute the number of Angel Warrior tokens to create."""
    if was_foretold:
        return max(0, int(x_value))
    return 1


# ---------------------------------------------------------------------------
# Stonebinder's Familiar helpers
# ---------------------------------------------------------------------------

def stonebinders_familiar_has_triggered_this_turn(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    *,
    turn_sequence: int | None = None,
) -> bool:
    """Return True if ``source_ref`` has already triggered during ``turn_sequence``."""
    state, pstate = shared_resolve_state_player(host_or_query, controller, _resolve_state)
    stats = shared_player_stats(pstate)
    if stats is None:
        return False
    history = stats.get(STONEBINDERS_FAMILIAR_TRIGGER_HISTORY_KEY)
    if not isinstance(history, Mapping):
        return False
    turns = history.get(source_ref)
    if not isinstance(turns, list):
        return False
    tseq = _current_turn_sequence(state) if turn_sequence is None else int(turn_sequence)
    return tseq in turns


def stonebinders_familiar_count_exiled_cards(
    host_or_query: Any,
    exiled_refs: Sequence[str] = (),
    *,
    exiled_card_count: int | None = None,
) -> int:
    """Count non-token cards exiled in the event (CR 111.6: tokens are not cards)."""
    if exiled_refs:
        count = 0
        for ref in exiled_refs:
            card = _card_by_ref(host_or_query, str(ref))
            if card is None:
                # Unknown ref treated as a card only if not prefixed as token.
                if not str(ref).startswith("ref:token-"):
                    count += 1
                continue
            if getattr(card, "is_token", False):
                continue
            if not getattr(card, "is_card_object", True):
                continue
            count += 1
        return count
    if exiled_card_count is not None:
        try:
            return max(0, int(exiled_card_count))
        except (TypeError, ValueError):
            return 0
    return 0


def stonebinders_familiar_should_trigger(
    host_or_query: Any,
    controller: str,
    source_ref: str,
    *,
    exiled_refs: Sequence[str] = (),
    exiled_card_count: int | None = None,
    active_player: str = "",
    turn_sequence: int | None = None,
) -> tuple[bool, str]:
    """Return ``(should_trigger, reason)`` for Stonebinder's Familiar."""
    if not controller:
        return False, "missing_controller"
    source_card = _card_by_ref(host_or_query, source_ref) if source_ref else None
    if source_card is None or getattr(source_card, "zone", None) != "battlefield":
        return False, "source_not_on_battlefield"
    if str(getattr(source_card, "controller", "") or "") != controller:
        return False, "controller_mismatch"
    eff_active = active_player or _active_player(host_or_query)
    if eff_active and eff_active != controller:
        return False, "not_controllers_turn"
    card_count = stonebinders_familiar_count_exiled_cards(
        host_or_query,
        exiled_refs,
        exiled_card_count=exiled_card_count,
    )
    if card_count <= 0:
        return False, "no_cards_exiled"
    tseq = _current_turn_sequence(host_or_query) if turn_sequence is None else int(turn_sequence)
    if stonebinders_familiar_has_triggered_this_turn(
        host_or_query, controller, source_ref, turn_sequence=tseq
    ):
        return False, "already_triggered_this_turn"
    return True, "triggered"


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class StarnheimUnleashedIntent:
    controller: str
    source_ref: str
    was_foretold: bool
    x_value: int
    token_count: int


@dataclass(frozen=True)
class StonebindersFamiliarIntent:
    controller: str
    source_ref: str
    exiled_refs: tuple[str, ...]
    exiled_card_count: int
    turn_sequence: int
    active_player: str
    qualifying: bool
    reason: str


P2_B7_15_INTENT_TYPES: tuple[type, ...] = (
    StarnheimUnleashedIntent,
    StonebindersFamiliarIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_starnheim_unleashed(
    sink: Any,
    intent: StarnheimUnleashedIntent,
) -> tuple[str, dict[str, Any]]:
    state, pstate = shared_resolve_state_player(sink, intent.controller, _resolve_state)
    count = starnheim_token_count(
        was_foretold=intent.was_foretold,
        x_value=intent.x_value,
    )
    created_refs: list[str] = []
    if pstate is not None:
        for _ in range(count):
            ref = _create_angel_warrior_token(sink, intent.controller)
            if ref:
                created_refs.append(ref)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "was_foretold": bool(intent.was_foretold),
        "x_value": int(intent.x_value),
        "requested_count": count,
        "created_count": len(created_refs),
        "created_refs": created_refs,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, STARNHEIM_UNLEASHED_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        STARNHEIM_UNLEASHED_EVENT,
        f"{STARNHEIM_UNLEASHED_NAME}: created {len(created_refs)} Angel Warrior token(s)"
        + (" (foretold)" if intent.was_foretold else ""),
        details,
    )
    return intent.controller, details


def _execute_stonebinders_familiar(
    sink: Any,
    intent: StonebindersFamiliarIntent,
) -> tuple[str, dict[str, Any]]:
    state, pstate = shared_resolve_state_player(sink, intent.controller, _resolve_state)
    tseq = int(intent.turn_sequence)

    counter_added = False
    counters_after = 0
    reason = intent.reason

    if intent.qualifying:
        source_card = _card_by_ref(sink, intent.source_ref)
        if source_card is None or getattr(source_card, "zone", None) != "battlefield":
            reason = "source_left_battlefield"
        elif stonebinders_familiar_has_triggered_this_turn(
            sink, intent.controller, intent.source_ref, turn_sequence=tseq
        ):
            reason = "already_triggered_this_turn"
        else:
            counters = getattr(source_card, "counters", None)
            if not isinstance(counters, dict):
                counters = {}
                setattr(source_card, "counters", counters)
            counters["+1/+1"] = int(counters.get("+1/+1", 0) or 0) + 1
            counters_after = counters["+1/+1"]
            counter_added = True
            reason = "counter_added"
            if pstate is not None:
                history = _ensure_stats_dict(
                    pstate, STONEBINDERS_FAMILIAR_TRIGGER_HISTORY_KEY
                )
                turns = history.get(intent.source_ref)
                if not isinstance(turns, list):
                    turns = []
                    history[intent.source_ref] = turns
                if tseq not in turns:
                    turns.append(tseq)

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "controller": intent.controller,
        "turn_sequence": tseq,
        "active_player": intent.active_player,
        "exiled_refs": list(intent.exiled_refs),
        "exiled_card_count": int(intent.exiled_card_count),
        "qualifying": bool(intent.qualifying),
        "counter_added": counter_added,
        "counters_after": counters_after,
        "reason": reason,
    }
    if pstate is not None:
        _ensure_stats_list(pstate, STONEBINDERS_FAMILIAR_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        STONEBINDERS_FAMILIAR_EVENT,
        f"{STONEBINDERS_FAMILIAR_NAME}: "
        + ("put a +1/+1 counter on itself" if counter_added else f"no counter ({reason})"),
        details,
    )
    return intent.controller, details


def execute_p2_b7_15_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, StarnheimUnleashedIntent):
        return _execute_starnheim_unleashed(sink, intent)
    if isinstance(intent, StonebindersFamiliarIntent):
        return _execute_stonebinders_familiar(sink, intent)
    raise TypeError(f"Unsupported p2_b7_15 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_15_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_15_OPS:
        return None
    controller, source_ref, bound = _bind_source_fields(item, raw_effect, op)

    item_ctx = getattr(item, "context", None)
    if isinstance(item_ctx, Mapping):
        if op == STARNHEIM_UNLEASHED_OP:
            for key in (
                "was_foretold",
                "foretold",
                "cast_mode",
                "cast_lifecycle",
                "alternative_cost",
                "x_value",
                "chosen_x",
                "x",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]
        elif op == STONEBINDERS_FAMILIAR_OP:
            for key in (
                "exiled_refs",
                "exiled_card_count",
                "active_player",
                "turn_sequence",
                "qualifying",
            ):
                if key not in bound and key in item_ctx:
                    bound[key] = item_ctx[key]

    return bound
