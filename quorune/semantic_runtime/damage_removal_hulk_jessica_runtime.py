"""Stage B runtime handlers, intents, and stack binders for P2 Batch 5
``p2-sb-201`` (``p2-b5-21``).

Cards covered:
1. HULK SMASH! (``5f97d49c-d0fa-4776-9455-93c1a172cd83``)
   - ``Teamwork 4`` (reusing ``TeamworkDeclaration`` and ``FixedTapCostCandidate``
     from ``quorune.rules.casting.additional_tap_costs``).
   - ``Choose one. If this spell was cast using teamwork, choose both instead.``
     ``• Destroy target noncreature artifact.``
     ``• Target creature you control deals damage equal to its power to target
     creature an opponent controls.``

2. Jessica Jones, Private Eye (``6677cd5a-0785-499b-ba99-f6bdcfb196d5``)
   - ``{T}, Put a stun counter on Jessica Jones: Exile the top X cards of your
     library, where X is Jessica Jones's power. You may play those cards this
     turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Mapping

from .context import (
    SemanticNodeError,
    shared_player_stats,
    shared_require_version_flag,
    shared_resolve_state_cards,
    shared_resolve_state_player,
)

if TYPE_CHECKING:
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

HULK_SMASH_ORACLE_ID = "5f97d49c-d0fa-4776-9455-93c1a172cd83"
HULK_SMASH_NAME = "HULK SMASH!"
HULK_SMASH_CAPABILITY = "spell.hulk_smash.teamwork_modal_destroy_artifact_or_bite"
HULK_SMASH_TEMPLATE_ID = "p2-b5-21-hulk-smash-v1"
HULK_SMASH_OP = "p2_b5_21_hulk_smash"
HULK_SMASH_HANDLER_ID = "choice.p2_b5_21.hulk_smash.v1"
HULK_SMASH_EVENT = "p2.b5_21.hulk_smash.resolved"
HULK_SMASH_TEAMWORK_EVENT = "p2.b5_21.hulk_smash.teamwork_paid"
HULK_SMASH_ANNOTATION = "p2_b5_21_hulk_smash"
HULK_SMASH_TEAMWORK_THRESHOLD = 4

HULK_SMASH_MODE_DESTROY_ARTIFACT = "destroy_noncreature_artifact"
HULK_SMASH_MODE_BITE_DAMAGE = "bite_damage"
HULK_SMASH_MODE_BOTH = "both"
HULK_SMASH_SINGLE_MODES: tuple[str, ...] = (
    HULK_SMASH_MODE_DESTROY_ARTIFACT,
    HULK_SMASH_MODE_BITE_DAMAGE,
)
HULK_SMASH_ALL_MODES: tuple[str, ...] = (
    HULK_SMASH_MODE_DESTROY_ARTIFACT,
    HULK_SMASH_MODE_BITE_DAMAGE,
    HULK_SMASH_MODE_BOTH,
)

JESSICA_JONES_ORACLE_ID = "6677cd5a-0785-499b-ba99-f6bdcfb196d5"
JESSICA_JONES_NAME = "Jessica Jones, Private Eye"
JESSICA_JONES_CAPABILITY = "activation.jessica_jones.tap_stun_impulse_exile_power"
JESSICA_JONES_TEMPLATE_ID = "p2-b5-21-jessica-jones-impulse-v1"
JESSICA_JONES_OP = "p2_b5_21_jessica_jones_impulse"
JESSICA_JONES_HANDLER_ID = "choice.p2_b5_21.jessica_jones_impulse.v1"
JESSICA_JONES_EVENT = "p2.b5_21.jessica_jones.impulse_resolved"
JESSICA_JONES_ACTIVATE_EVENT = "p2.b5_21.jessica_jones.activated"
JESSICA_JONES_CONSUME_EVENT = "p2.b5_21.jessica_jones.permission_consumed"
JESSICA_JONES_PLAY_STATS_KEY = "p2_b5_21_jessica_jones_play_permissions"
JESSICA_JONES_ANNOTATION = "p2_b5_21_jessica_jones_impulse"
STUN_COUNTER_NAME = "stun"

P2_B5_21_ORACLE_IDS: dict[str, str] = {
    HULK_SMASH_NAME: HULK_SMASH_ORACLE_ID,
    JESSICA_JONES_NAME: JESSICA_JONES_ORACLE_ID,
}

P2_B5_21_OPS: frozenset[str] = frozenset(
    {
        HULK_SMASH_OP,
        JESSICA_JONES_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_05 import (
    shared_is_targetable_by_keywords_and_protections,
    shared_sorted_oid_battlefield_target_refs,
)


from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence


from .semantic_runtime_helpers_02 import shared_card_by_ref_fb1de3e9 as _card_by_ref


from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_457fd0d8 as _card_by_object_id_or_ref


from .semantic_runtime_helpers_01 import shared_card_controller_0e92d43a as _card_controller


from .semantic_runtime_helpers_01 import shared_card_owner_b8fc6491 as _card_owner


from .semantic_runtime_helpers_01 import shared_on_battlefield_b40dc9a3 as _on_battlefield


from .semantic_runtime_helpers_02 import shared_in_exile_1ce0ba5a as _in_exile




from .semantic_runtime_helpers_02 import shared_lookup_card_record_f7917812 as _lookup_card_record




from .semantic_runtime_helpers_03 import shared_is_creature_72afb50a as _is_creature


from .semantic_runtime_helpers_03 import shared_is_artifact_312bca10 as _is_artifact


def _is_noncreature_artifact(host_or_query: Any, card: Any) -> bool:
    return _is_artifact(host_or_query, card) and not _is_creature(host_or_query, card)


from .semantic_runtime_helpers_03 import shared_card_keywords_d2a2fa31 as _card_keywords


def _is_targetable_by_hulk_smash(
    host_or_query: Any,
    card: Any,
    actor: str,
) -> bool:
    """Respect shroud, hexproof (for opponents), and protection from red/instants."""
    return shared_is_targetable_by_keywords_and_protections(
        host_or_query,
        card,
        actor,
        keywords_fn=_card_keywords,
        controller_fn=_card_controller,
        blocked_keywords=("protection from red", "protection from instants", "protection from everything"),
        blocked_protection_tokens=("red", "r", "instant", "instants", "everything"),
    )


def _is_indestructible(host_or_query: Any, card: Any) -> bool:
    if "indestructible" in _card_keywords(host_or_query, card):
        return True
    ann = getattr(card, "annotations", None)
    return isinstance(ann, Mapping) and ann.get("indestructible") is True


def _card_power(host_or_query: Any, card: Any) -> int:
    """Compute effective power using Layer 7c when available."""
    if card is None:
        return 0
    def _parse_int(val: Any) -> int | None:
        if isinstance(val, bool) or val is None:
            return None
        if isinstance(val, int):
            return val
        if isinstance(val, str) and (s := val.strip()).lstrip("-").isdigit() and s not in ("", "-"):
            return int(s)
        return None
    oid = getattr(card, "object_id", None)
    hosts = (host_or_query, getattr(host_or_query, "host", None))
    if oid:
        for obj in hosts:
            if obj is None or not callable(fn := getattr(obj, "effective_power", None)):
                continue
            try:
                try:
                    v = _parse_int(fn(str(oid), _maximum_layer=None))
                except TypeError:
                    v = _parse_int(fn(str(oid)))
                if v is not None:
                    return v
            except Exception:
                continue
    if oid is not None:
        for obj in hosts:
            if obj is None or not callable(fn := getattr(obj, "_numeric_stat", None)):
                continue
            try:
                if (v := _parse_int(fn(oid, "power"))) is not None:
                    return v
            except Exception:
                continue
    ann = getattr(card, "annotations", None)
    base = _parse_int(ann.get("power")) if isinstance(ann, Mapping) else None
    if base is None and (rec := _lookup_card_record(host_or_query, card)) is not None:
        base = _parse_int(getattr(rec, "power", None))
    if base is None:
        base = _parse_int(getattr(card, "power", None))
    total = 0 if base is None else base
    cmap = getattr(card, "counters", None)
    if isinstance(cmap, Mapping):
        total += (_parse_int(cmap.get("+1/+1")) or 0) - (_parse_int(cmap.get("-1/-1")) or 0)
    if isinstance(ann, Mapping):
        total += _parse_int(ann.get("power_mod")) or 0
    return total


from .semantic_runtime_helpers_01 import shared_ensure_stats_list_f4d5c2a5 as _ensure_stats_list






from .semantic_runtime_helpers_03 import shared_log_event_b593ccdd as _log_event
from .semantic_runtime_helpers_03 import shared_build_teamwork_declaration_explicit


def _move_card_safely(
    sink: Any,
    object_id: str,
    dest: str,
    *,
    controller: str | None = None,
    exiling_controller: str | None = None,
    reason: str = "",
) -> bool:
    state = _resolve_state(sink)
    card = (getattr(state, "cards", None) or {}).get(object_id)
    if card is None:
        return False
    prev_zone = str(getattr(card, "zone", "") or "").lower()
    if dest.lower() == "exile" and exiling_controller is not None:
        owner = getattr(sink, "zone_transition_owner", None)
        if owner is None:
            try:
                from ..zone_transitions import ZoneTransitionOwner

                engine = getattr(sink, "engine", None)
                if engine is not None and hasattr(ZoneTransitionOwner, "move_card"):
                    try:
                        owner = ZoneTransitionOwner(engine)
                    except Exception:
                        owner = None
                elif hasattr(sink, "state") and hasattr(ZoneTransitionOwner, "move_card"):
                    try:
                        owner = ZoneTransitionOwner(sink)
                    except Exception:
                        owner = None
            except Exception:
                owner = None
        if owner is not None and callable(getattr(owner, "move_card", None)):
            try:
                owner.move_card(
                    object_id,
                    dest,
                    exiling_controller=exiling_controller,
                )
                return str(getattr(card, "zone", "") or "").lower() == dest.lower()
            except Exception:
                pass
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        try:
            if controller is not None:
                move_fn(object_id, dest, controller=controller)
            else:
                move_fn(object_id, dest)
            return str(getattr(card, "zone", "") or "").lower() == dest.lower()
        except Exception:
            pass
    engine = getattr(sink, "engine", None)
    if engine is not None and callable(getattr(engine, "move_card", None)):
        try:
            if controller is not None:
                engine.move_card(object_id, dest, controller=controller)
            else:
                engine.move_card(object_id, dest)
            return str(getattr(card, "zone", "") or "").lower() == dest.lower()
        except Exception:
            pass
    # Fallback zone list manipulation for lightweight state tests
    players = getattr(state, "players", None) or {}
    card_owner = _card_owner(card)
    pstate = players.get(card_owner)
    if pstate is not None:
        zones = getattr(pstate, "zones", None)
        if isinstance(zones, Mapping):
            old_list = zones.get(prev_zone)
            if isinstance(old_list, list) and object_id in old_list:
                old_list.remove(object_id)
            dest_list = zones.get(dest.lower())
            if isinstance(dest_list, list) and object_id not in dest_list:
                dest_list.append(object_id)
    card.zone = dest.lower()
    if controller is not None:
        card.controller = controller
    return True


def _normalize_hulk_smash_mode(raw: Any) -> str:
    if raw is None:
        return ""
    if isinstance(raw, int) and not isinstance(raw, bool):
        if raw == 0:
            return HULK_SMASH_MODE_DESTROY_ARTIFACT
        if raw == 1:
            return HULK_SMASH_MODE_BITE_DAMAGE
        if raw == 2:
            return HULK_SMASH_MODE_BOTH
        return ""
    text = str(raw).strip().lower()
    if text in ("0", HULK_SMASH_MODE_DESTROY_ARTIFACT, "destroy_artifact", "artifact", "mode_0"):
        return HULK_SMASH_MODE_DESTROY_ARTIFACT
    if text in ("1", HULK_SMASH_MODE_BITE_DAMAGE, "bite", "damage", "mode_1"):
        return HULK_SMASH_MODE_BITE_DAMAGE
    if text in ("2", HULK_SMASH_MODE_BOTH, "all", "teamwork"):
        return HULK_SMASH_MODE_BOTH
    return ""


# ---------------------------------------------------------------------------
# Teamwork helper (reuses TeamworkDeclaration)
# ---------------------------------------------------------------------------

def build_teamwork_declaration(
    host_or_query: Any,
    creature_refs: tuple[str, ...] | list[str],
    *,
    declared: bool | None = None,
    threshold: int = HULK_SMASH_TEAMWORK_THRESHOLD,
) -> TeamworkDeclaration:
    """Build a ``TeamworkDeclaration`` from battlefield creature refs."""
    return shared_build_teamwork_declaration_explicit(
        host_or_query,
        creature_refs,
        threshold=threshold,
        declared=declared,
        error_cls=ValueError,
        error_message="Unknown creature for teamwork: {ref}",
    )


def pay_hulk_smash_teamwork(
    host: Any,
    seat: str,
    source_card: Any,
    declaration: TeamworkDeclaration,
) -> tuple[Any, ...]:
    """Validate and pay the Teamwork 4 additional tap cost via ``TeamworkDeclaration``."""
    selected = declaration.payment(host, seat, source_card)
    for card in selected:
        card.tapped = True
    if selected:
        _log_event(
            host,
            seat,
            HULK_SMASH_TEAMWORK_EVENT,
            f"{HULK_SMASH_NAME} teamwork cost paid by tapping {len(selected)} creature(s)",
            {
                "source_ref": str(getattr(source_card, "ref", "") or ""),
                "source_object_id": str(getattr(source_card, "object_id", "") or ""),
                "controller": seat,
                "threshold": declaration.threshold,
                "tapped_refs": [str(getattr(c, "ref", "") or "") for c in selected],
                "total_power": sum(_card_power(host, c) for c in selected),
            },
        )
    return selected


# ---------------------------------------------------------------------------
# Legal query helpers
# ---------------------------------------------------------------------------

def legal_hulk_smash_artifact_targets(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return refs of noncreature artifacts on the battlefield targetable by HULK SMASH!"""
    return shared_sorted_oid_battlefield_target_refs(
        host_or_query,
        actor,
        on_battlefield_fn=_on_battlefield,
        kind_fn=_is_noncreature_artifact,
        targetable_fn=_is_targetable_by_hulk_smash,
    )


def legal_hulk_smash_source_creatures(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return refs of creatures controlled by ``actor`` targetable by HULK SMASH!"""
    state, cards = shared_resolve_state_cards(host_or_query, _resolve_state)
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if _card_controller(card) != actor:
            continue
        if not _is_creature(host_or_query, card):
            continue
        if not _is_targetable_by_hulk_smash(host_or_query, card, actor):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def legal_hulk_smash_opponent_creatures(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return refs of creatures controlled by opponents targetable by HULK SMASH!"""
    state, cards = shared_resolve_state_cards(host_or_query, _resolve_state)
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if _card_controller(card) == actor:
            continue
        if not _is_creature(host_or_query, card):
            continue
        if not _is_targetable_by_hulk_smash(host_or_query, card, actor):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class HulkSmashIntent:
    actor: str
    source_ref: str = ""
    teamwork_used: bool = False
    mode: str = ""
    artifact_target_ref: str = ""
    source_creature_ref: str = ""
    target_creature_ref: str = ""
    turn_sequence: int = 0


@dataclass(frozen=True)
class JessicaJonesImpulseIntent:
    actor: str
    source_ref: str = ""
    source_object_id: str = ""
    lki_power: int | None = None
    cost_already_paid: bool = False
    ignore_summoning_sickness: bool = False
    turn_sequence: int = 0


P2_B5_21_INTENT_TYPES = (
    HulkSmashIntent,
    JessicaJonesImpulseIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b5_21_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = str(raw_effect.get("op") or "")
    if op not in P2_B5_21_OPS:
        return None
    shared_require_version_flag(raw_effect, "p2_b5_21_version", op)

    bound = dict(raw_effect)
    controller = str(
        bound.get("_actor")
        or getattr(item, "controller", "")
        or ""
    )
    bound["_actor"] = controller

    source_ref = str(bound.get("_source_ref") or "")
    source_oid = str(
        bound.get("_source_object_id")
        or getattr(item, "source_object_id", "")
        or getattr(item, "card_object_id", "")
        or ""
    )
    source_card = _card_by_object_id_or_ref(host, source_oid) if source_oid else None
    if not source_ref and source_card is not None:
        source_ref = str(getattr(source_card, "ref", "") or "")
    if not source_oid and source_card is not None:
        source_oid = str(getattr(source_card, "object_id", "") or "")
    bound["_source_ref"] = source_ref
    bound["_source_object_id"] = source_oid

    item_ctx = getattr(item, "context", None)
    if op == HULK_SMASH_OP:
        if isinstance(item_ctx, Mapping):
            if "teamwork_used" not in bound and item_ctx.get("teamwork_used") is not None:
                bound["teamwork_used"] = bool(item_ctx["teamwork_used"])
            if "mode" not in bound and item_ctx.get("mode") is not None:
                bound["mode"] = _normalize_hulk_smash_mode(item_ctx["mode"])
            if "artifact_target_ref" not in bound and item_ctx.get("artifact_target_ref") is not None:
                bound["artifact_target_ref"] = str(item_ctx["artifact_target_ref"] or "")
            if "source_creature_ref" not in bound and item_ctx.get("source_creature_ref") is not None:
                bound["source_creature_ref"] = str(item_ctx["source_creature_ref"] or "")
            if "target_creature_ref" not in bound and item_ctx.get("target_creature_ref") is not None:
                bound["target_creature_ref"] = str(item_ctx["target_creature_ref"] or "")
        if bound.get("teamwork_used") is True:
            bound["mode"] = HULK_SMASH_MODE_BOTH
    elif op == JESSICA_JONES_OP:
        if isinstance(item_ctx, Mapping):
            if "lki_power" not in bound and item_ctx.get("lki_power") is not None:
                bound["lki_power"] = int(item_ctx["lki_power"])
            if "cost_already_paid" not in bound and item_ctx.get("cost_already_paid") is not None:
                bound["cost_already_paid"] = bool(item_ctx["cost_already_paid"])
            if "ignore_summoning_sickness" not in bound and item_ctx.get("ignore_summoning_sickness") is not None:
                bound["ignore_summoning_sickness"] = bool(item_ctx["ignore_summoning_sickness"])
        if "lki_power" not in bound and source_card is not None and _on_battlefield(source_card):
            bound["lki_power"] = _card_power(host, source_card)

    return bound


# ---------------------------------------------------------------------------
# Executor — HULK SMASH!
# ---------------------------------------------------------------------------

def _execute_hulk_smash(
    sink: Any,
    intent: HulkSmashIntent,
) -> tuple[str, dict[str, Any]]:
    actor = intent.actor
    source = _card_by_ref(sink, intent.source_ref) if intent.source_ref else None
    source_oid = str(getattr(source, "object_id", "") or "") if source is not None else ""
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    if intent.teamwork_used:
        do_artifact = True
        do_bite = True
        mode = HULK_SMASH_MODE_BOTH
    else:
        mode = _normalize_hulk_smash_mode(intent.mode)
        do_artifact = mode in (HULK_SMASH_MODE_DESTROY_ARTIFACT, HULK_SMASH_MODE_BOTH)
        do_bite = mode in (HULK_SMASH_MODE_BITE_DAMAGE, HULK_SMASH_MODE_BOTH)

    artifact_destroyed = False
    artifact_indestructible = False
    artifact_reason = ""
    if do_artifact:
        art_ref = intent.artifact_target_ref
        if not art_ref:
            artifact_reason = "no_target"
        else:
            art = _card_by_ref(sink, art_ref)
            if art is None or not _on_battlefield(art):
                artifact_reason = "not_on_battlefield"
            elif not _is_noncreature_artifact(sink, art):
                artifact_reason = "not_noncreature_artifact"
            elif not _is_targetable_by_hulk_smash(sink, art, actor):
                artifact_reason = "illegal_target"
            elif _is_indestructible(sink, art):
                artifact_indestructible = True
                artifact_reason = "indestructible"
            else:
                artifact_destroyed = _move_card_safely(
                    sink,
                    str(art.object_id),
                    "graveyard",
                    reason=HULK_SMASH_ANNOTATION,
                )
                artifact_reason = "destroyed" if artifact_destroyed else "move_failed"

    damage_dealt = 0
    bite_resolved = False
    bite_reason = ""
    if do_bite:
        src_ref = intent.source_creature_ref
        tgt_ref = intent.target_creature_ref
        if not src_ref or not tgt_ref:
            bite_reason = "missing_target"
        else:
            src_card = _card_by_ref(sink, src_ref)
            tgt_card = _card_by_ref(sink, tgt_ref)
            if src_card is None or not _on_battlefield(src_card):
                bite_reason = "source_not_on_battlefield"
            elif tgt_card is None or not _on_battlefield(tgt_card):
                bite_reason = "target_not_on_battlefield"
            elif _card_controller(src_card) != actor:
                bite_reason = "source_not_controlled"
            elif _card_controller(tgt_card) == actor:
                bite_reason = "target_not_opponent_controlled"
            elif not _is_creature(sink, src_card) or not _is_creature(sink, tgt_card):
                bite_reason = "not_creature"
            elif (
                not _is_targetable_by_hulk_smash(sink, src_card, actor)
                or not _is_targetable_by_hulk_smash(sink, tgt_card, actor)
            ):
                bite_reason = "illegal_target"
            else:
                power = _card_power(sink, src_card)
                damage_dealt = max(0, power)
                if damage_dealt > 0:
                    prev = int(getattr(tgt_card, "marked_damage", 0) or 0)
                    tgt_card.marked_damage = prev + damage_dealt
                bite_resolved = True
                bite_reason = "dealt_damage" if damage_dealt > 0 else "zero_damage"

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "source_object_id": source_oid,
        "controller": actor,
        "teamwork_used": bool(intent.teamwork_used),
        "mode": mode,
        "artifact_target_ref": intent.artifact_target_ref,
        "artifact_destroyed": artifact_destroyed,
        "artifact_indestructible": artifact_indestructible,
        "artifact_reason": artifact_reason,
        "source_creature_ref": intent.source_creature_ref,
        "target_creature_ref": intent.target_creature_ref,
        "damage_dealt": damage_dealt,
        "bite_resolved": bite_resolved,
        "bite_reason": bite_reason,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        actor,
        HULK_SMASH_EVENT,
        f"{HULK_SMASH_NAME} resolved (mode={mode}, teamwork={intent.teamwork_used})",
        details,
    )
    return HULK_SMASH_EVENT, details


# ---------------------------------------------------------------------------
# Executor & lifecycle helpers — Jessica Jones, Private Eye
# ---------------------------------------------------------------------------

def activate_jessica_jones_ability(
    host: Any,
    seat: str,
    source_card: Any,
    *,
    ignore_summoning_sickness: bool = False,
) -> JessicaJonesImpulseIntent:
    """Validate and pay ``{T}, Put a stun counter on Jessica Jones`` cost and
    return the impulse-exile intent capturing LKI power."""
    if not _on_battlefield(source_card):
        raise SemanticNodeError(f"{JESSICA_JONES_NAME} must be on the battlefield")
    if _card_controller(source_card) != seat:
        raise SemanticNodeError(f"{seat} does not control {JESSICA_JONES_NAME}")
    if bool(getattr(source_card, "tapped", False)):
        raise SemanticNodeError(f"{JESSICA_JONES_NAME} is already tapped")
    if not ignore_summoning_sickness:
        ann = getattr(source_card, "annotations", None)
        sick = bool(
            getattr(source_card, "summoning_sick", False)
            or (isinstance(ann, Mapping) and ann.get("summoning_sick") is True)
        )
        if sick and "haste" not in _card_keywords(host, source_card):
            raise SemanticNodeError(f"{JESSICA_JONES_NAME} has summoning sickness")

    lki_power = _card_power(host, source_card)
    source_card.tapped = True
    counters = getattr(source_card, "counters", None)
    if not isinstance(counters, dict):
        counters = {}
        source_card.counters = counters
    counters[STUN_COUNTER_NAME] = int(counters.get(STUN_COUNTER_NAME, 0) or 0) + 1

    turn_seq = _current_turn_sequence(host)
    _log_event(
        host,
        seat,
        JESSICA_JONES_ACTIVATE_EVENT,
        f"{JESSICA_JONES_NAME} activated (stun={counters[STUN_COUNTER_NAME]}, lki_power={lki_power})",
        {
            "source_ref": str(getattr(source_card, "ref", "") or ""),
            "source_object_id": str(getattr(source_card, "object_id", "") or ""),
            "controller": seat,
            "stun_counters": counters[STUN_COUNTER_NAME],
            "lki_power": lki_power,
            "turn_sequence": turn_seq,
        },
    )
    return JessicaJonesImpulseIntent(
        actor=seat,
        source_ref=str(getattr(source_card, "ref", "") or ""),
        source_object_id=str(getattr(source_card, "object_id", "") or ""),
        lki_power=lki_power,
        cost_already_paid=True,
        ignore_summoning_sickness=ignore_summoning_sickness,
        turn_sequence=turn_seq,
    )


def _execute_jessica_jones_impulse(
    sink: Any,
    intent: JessicaJonesImpulseIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    actor = intent.actor
    actor_pstate = players.get(actor)
    turn_seq = intent.turn_sequence or _current_turn_sequence(sink)

    source = None
    if intent.source_object_id:
        source = _card_by_object_id_or_ref(sink, intent.source_object_id)
    if source is None and intent.source_ref:
        source = _card_by_ref(sink, intent.source_ref)

    if not intent.cost_already_paid and source is not None:
        if not _on_battlefield(source):
            raise SemanticNodeError(f"{JESSICA_JONES_NAME} must be on the battlefield to pay cost")
        if _card_controller(source) != actor:
            raise SemanticNodeError(f"{actor} does not control {JESSICA_JONES_NAME}")
        if bool(getattr(source, "tapped", False)):
            raise SemanticNodeError(f"{JESSICA_JONES_NAME} is already tapped")
        if not intent.ignore_summoning_sickness:
            ann = getattr(source, "annotations", None)
            sick = bool(
                getattr(source, "summoning_sick", False)
                or (isinstance(ann, Mapping) and ann.get("summoning_sick") is True)
            )
            if sick and "haste" not in _card_keywords(sink, source):
                raise SemanticNodeError(f"{JESSICA_JONES_NAME} has summoning sickness")
        source.tapped = True
        counters = getattr(source, "counters", None)
        if not isinstance(counters, dict):
            counters = {}
            source.counters = counters
        counters[STUN_COUNTER_NAME] = int(counters.get(STUN_COUNTER_NAME, 0) or 0) + 1

    if source is not None and _on_battlefield(source):
        raw_x = _card_power(sink, source)
    elif intent.lki_power is not None:
        raw_x = int(intent.lki_power)
    elif source is not None:
        raw_x = _card_power(sink, source)
    else:
        raw_x = 0

    exile_count = max(0, raw_x)
    exiled_refs: list[str] = []
    exiled_oids: list[str] = []

    if actor_pstate is not None and exile_count > 0:
        zones = getattr(actor_pstate, "zones", None)
        library = zones.get("library") if isinstance(zones, Mapping) else None
        if isinstance(library, list):
            for _ in range(exile_count):
                if not library:
                    break
                top_oid = str(library[-1])
                top_card = (getattr(state, "cards", None) or {}).get(top_oid)
                if top_card is None:
                    break
                moved = _move_card_safely(
                    sink,
                    top_oid,
                    "exile",
                    exiling_controller=actor,
                    reason=JESSICA_JONES_ANNOTATION,
                )
                if not moved:
                    break
                top_ref = str(getattr(top_card, "ref", "") or "")
                exiled_oids.append(top_oid)
                exiled_refs.append(top_ref)
                riders = _ensure_stats_list(actor_pstate, JESSICA_JONES_PLAY_STATS_KEY)
                riders.append(
                    {
                        "object_id": top_oid,
                        "ref": top_ref,
                        "controller": actor,
                        "owner": _card_owner(top_card),
                        "source_ref": intent.source_ref,
                        "source_object_id": intent.source_object_id,
                        "turn_sequence": turn_seq,
                        "consumed": False,
                        "tag": JESSICA_JONES_ANNOTATION,
                    }
                )

    details: dict[str, Any] = {
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "controller": actor,
        "power_x": raw_x,
        "exile_count": exile_count,
        "exiled_object_ids": exiled_oids,
        "exiled_refs": exiled_refs,
        "turn_sequence": turn_seq,
    }
    _log_event(
        sink,
        actor,
        JESSICA_JONES_EVENT,
        f"{JESSICA_JONES_NAME} exiled {len(exiled_oids)} card(s) (X={raw_x})",
        details,
    )
    return JESSICA_JONES_EVENT, details


def jessica_jones_play_permissions(
    host_or_query: Any,
    seat: str,
) -> tuple[dict[str, Any], ...]:
    """Return active, unexpired, unconsumed CR 400.7 play-this-turn permissions."""
    state, pstate = shared_resolve_state_player(host_or_query, seat, _resolve_state)
    stats = shared_player_stats(pstate)
    if stats is None:
        return ()
    riders = stats.get(JESSICA_JONES_PLAY_STATS_KEY)
    if not isinstance(riders, list):
        return ()
    turn_seq = _current_turn_sequence(host_or_query)
    active: list[dict[str, Any]] = []
    for entry in riders:
        if not isinstance(entry, Mapping):
            continue
        if entry.get("consumed") is True:
            continue
        if int(entry.get("turn_sequence", -1)) != turn_seq:
            continue
        oid = str(entry.get("object_id") or "")
        card = (getattr(state, "cards", None) or {}).get(oid)
        if card is None or not _in_exile(card):
            continue
        active.append(dict(entry))
    return tuple(active)


def consume_jessica_jones_play_permission(
    host: Any,
    seat: str,
    object_id_or_ref: str,
) -> bool:
    """Consume an active play-this-turn permission for ``object_id_or_ref``."""
    state, pstate = shared_resolve_state_player(host, seat, _resolve_state)
    stats = shared_player_stats(pstate)
    if stats is None:
        return False
    riders = stats.get(JESSICA_JONES_PLAY_STATS_KEY)
    if not isinstance(riders, list):
        return False
    turn_seq = _current_turn_sequence(host)
    for entry in riders:
        if not isinstance(entry, dict):
            continue
        if entry.get("consumed") is True:
            continue
        if int(entry.get("turn_sequence", -1)) != turn_seq:
            continue
        if object_id_or_ref in (entry.get("object_id"), entry.get("ref")):
            oid = str(entry.get("object_id") or "")
            card = (getattr(state, "cards", None) or {}).get(oid)
            if card is None or not _in_exile(card):
                return False
            entry["consumed"] = True
            _log_event(
                host,
                seat,
                JESSICA_JONES_CONSUME_EVENT,
                f"Consumed {JESSICA_JONES_NAME} play permission for {object_id_or_ref}",
                {
                    "object_id": oid,
                    "ref": str(entry.get("ref") or ""),
                    "controller": seat,
                    "turn_sequence": turn_seq,
                },
            )
            return True
    return False


def cleanup_jessica_jones_permissions(
    host: Any,
    *,
    turn_sequence: int | None = None,
) -> int:
    """Expire Jessica Jones play-this-turn permissions for ``turn_sequence``."""
    state = _resolve_state(host)
    players = getattr(state, "players", None) or {}
    target_turn = _current_turn_sequence(host) if turn_sequence is None else turn_sequence
    removed = 0
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, dict):
            continue
        riders = stats.get(JESSICA_JONES_PLAY_STATS_KEY)
        if not isinstance(riders, list):
            continue
        kept = [
            entry
            for entry in riders
            if not (isinstance(entry, Mapping) and int(entry.get("turn_sequence", -1)) <= target_turn)
        ]
        removed += len(riders) - len(kept)
        stats[JESSICA_JONES_PLAY_STATS_KEY] = kept
    return removed


# ---------------------------------------------------------------------------
# Intent dispatcher
# ---------------------------------------------------------------------------

def execute_p2_b5_21_intent(
    sink: Any,
    intent: Any,
) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, HulkSmashIntent):
        return _execute_hulk_smash(sink, intent)
    if isinstance(intent, JessicaJonesImpulseIntent):
        return _execute_jessica_jones_impulse(sink, intent)
    raise TypeError(f"Unsupported p2_b5_21 intent: {type(intent).__name__}")
