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

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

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

def _resolve_state(host_or_query: Any) -> Any:
    return getattr(host_or_query, "state", host_or_query)


def _current_turn_sequence(host_or_query: Any) -> int:
    state = _resolve_state(host_or_query)
    for attr in ("turn_sequence", "turn_number"):
        val = getattr(state, attr, None)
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


def _card_by_object_id_or_ref(host_or_query: Any, identifier: str) -> Any | None:
    if not identifier:
        return None
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    card = cards.get(identifier)
    if card is not None:
        return card
    return _card_by_ref(host_or_query, identifier)


def _card_controller(card: Any) -> str:
    return str(getattr(card, "controller", "") or getattr(card, "owner", "") or "")


def _card_owner(card: Any) -> str:
    return str(getattr(card, "owner", "") or getattr(card, "controller", "") or "")


def _on_battlefield(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "battlefield"


def _in_exile(card: Any) -> bool:
    return str(getattr(card, "zone", "") or "").lower() == "exile"


def _resolve_card_db(host_or_query: Any) -> Any | None:
    for attr in ("card_db", "db"):
        db = getattr(host_or_query, attr, None)
        if db is not None:
            return db
    host = getattr(host_or_query, "host", None)
    if host is not None:
        for attr in ("card_db", "db"):
            db = getattr(host, attr, None)
            if db is not None:
                return db
    return None


def _lookup_card_record(host_or_query: Any, card: Any) -> Any | None:
    rec = getattr(card, "card_record", None) or getattr(card, "record", None)
    if rec is not None:
        return rec
    db = _resolve_card_db(host_or_query)
    if db is None:
        return None
    oracle_id = str(getattr(card, "oracle_id", "") or "")
    if oracle_id and hasattr(db, "by_oracle_id"):
        try:
            found = db.by_oracle_id(oracle_id)
            if found is not None:
                return found
        except Exception:
            pass
    name = str(getattr(card, "printed_name", "") or "")
    if name and hasattr(db, "lookup"):
        try:
            found = db.lookup(name)
            if found is not None:
                return found
        except Exception:
            pass
    return None


def _card_type_line(host_or_query: Any, card: Any) -> str:
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_tl = getattr(rec, "type_line", None)
        if isinstance(rec_tl, str) and rec_tl.strip():
            return rec_tl
    return ""


def _is_creature(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        if "creature" in types:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("is_creature") is True:
            return True
        if ann.get("token_types") and "creature" in {
            str(t).lower() for t in ann.get("token_types") or ()
        }:
            return True
    return False


def _is_artifact(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if tl:
        types, _subtypes, _supertypes = type_parts(tl)
        if "artifact" in types:
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("is_artifact") is True:
            return True
        if ann.get("token_types") and "artifact" in {
            str(t).lower() for t in ann.get("token_types") or ()
        }:
            return True
    return False


def _is_noncreature_artifact(host_or_query: Any, card: Any) -> bool:
    return _is_artifact(host_or_query, card) and not _is_creature(host_or_query, card)


def _card_keywords(host_or_query: Any, card: Any) -> set[str]:
    kws: set[str] = set()
    raw_kws = getattr(card, "keywords", None)
    if raw_kws:
        for k in raw_kws:
            kws.add(str(k).strip().lower())
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        for field in ("keywords", "granted_keywords", "temporary_keywords"):
            vals = ann.get(field)
            if isinstance(vals, (list, tuple, set, frozenset)):
                for k in vals:
                    kws.add(str(k).strip().lower())
            elif isinstance(vals, Mapping):
                for k in vals.keys():
                    kws.add(str(k).strip().lower())
    rec = _lookup_card_record(host_or_query, card)
    if rec is not None:
        rec_kws = getattr(rec, "keywords", None)
        if rec_kws:
            for k in rec_kws:
                kws.add(str(k).strip().lower())
    return kws


def _is_targetable_by_hulk_smash(
    host_or_query: Any,
    card: Any,
    actor: str,
) -> bool:
    """Respect shroud, hexproof (for opponents), and protection from red/instants."""
    kws = _card_keywords(host_or_query, card)
    if "shroud" in kws:
        return False
    controller = _card_controller(card)
    if controller != actor and "hexproof" in kws:
        return False
    if (
        "protection from red" in kws
        or "protection from instants" in kws
        or "protection from everything" in kws
    ):
        return False
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("shroud") is True:
            return False
        if controller != actor and ann.get("hexproof") is True:
            return False
        prot = ann.get("protection") or ()
        if isinstance(prot, (list, tuple, set, frozenset)):
            prot_lower = {str(p).strip().lower() for p in prot}
            if prot_lower & {"red", "r", "instant", "instants", "everything"}:
                return False
    return True


def _is_indestructible(host_or_query: Any, card: Any) -> bool:
    kws = _card_keywords(host_or_query, card)
    if "indestructible" in kws:
        return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("indestructible") is True:
        return True
    return False


def _card_power(host_or_query: Any, card: Any) -> int:
    """Compute effective power using Layer 7c when available."""
    oid = str(getattr(card, "object_id", "") or "")
    host = getattr(host_or_query, "host", host_or_query)
    if oid and hasattr(host, "effective_power"):
        try:
            val = host.effective_power(oid, _maximum_layer=None)
            if isinstance(val, int) and not isinstance(val, bool):
                return val
        except TypeError:
            try:
                val = host.effective_power(oid)
                if isinstance(val, int) and not isinstance(val, bool):
                    return val
            except Exception:
                pass
        except Exception:
            pass
    if oid and hasattr(host, "_numeric_stat"):
        try:
            val = host._numeric_stat(oid, "power")
            if isinstance(val, int) and not isinstance(val, bool):
                return val
        except Exception:
            pass
    base_power = 0
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping) and ann.get("power") is not None:
        try:
            base_power = int(ann["power"])
        except (TypeError, ValueError):
            base_power = 0
    else:
        rec = _lookup_card_record(host_or_query, card)
        raw_power = getattr(rec, "power", None) if rec is not None else getattr(card, "power", None)
        if raw_power is not None:
            try:
                base_power = int(raw_power)
            except (TypeError, ValueError):
                base_power = 0
    mod = 0
    if isinstance(ann, Mapping):
        try:
            mod += int(ann.get("power_mod", 0) or 0)
        except (TypeError, ValueError):
            pass
    counters = getattr(card, "counters", None)
    if isinstance(counters, Mapping):
        mod += int(counters.get("+1/+1", 0) or 0)
        mod -= int(counters.get("-1/-1", 0) or 0)
    return base_power + mod


def _ensure_stats_list(pstate: Any, key: str) -> list[dict[str, Any]]:
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, dict):
        stats = {}
        pstate.stats = stats
    existing = stats.get(key)
    if not isinstance(existing, list):
        existing = []
        stats[key] = existing
    return existing


def _ensure_annotations_list(state: Any) -> list[dict[str, Any]]:
    anns = getattr(state, "annotations", None)
    if not isinstance(anns, list):
        anns = []
        state.annotations = anns
    return anns


def _ensure_card_annotations_dict(card: Any) -> dict[str, Any]:
    anns = getattr(card, "annotations", None)
    if not isinstance(anns, dict):
        anns = dict(anns) if isinstance(anns, Mapping) else {}
        card.annotations = anns
    return anns


def _log_event(
    sink: Any,
    actor: str,
    code: str,
    summary: str,
    details: dict[str, Any],
) -> None:
    if hasattr(sink, "_log"):
        sink._log(actor, code, summary, dict(details))
        return
    state = _resolve_state(sink)
    events = getattr(state, "events", None)
    if isinstance(events, list):
        from ..model import Event

        events.append(
            Event(
                event_id=len(events) + 1,
                revision=int(getattr(state, "revision", len(events) + 1) or (len(events) + 1)),
                turn_sequence=_current_turn_sequence(sink),
                active_player=getattr(state, "active_player", None),
                phase=str(getattr(state, "phase", "") or "main"),
                step=str(getattr(state, "step", "") or "main"),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )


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
    from ..rules.activation_costs import FixedTapCostCandidate
    from ..rules.casting.additional_tap_costs import TeamworkDeclaration

    if declared is False or (declared is None and not creature_refs):
        return TeamworkDeclaration(threshold=threshold, declared=False, identities=())
    identities: list[FixedTapCostCandidate] = []
    for ref in creature_refs:
        card = _card_by_object_id_or_ref(host_or_query, str(ref))
        if card is None:
            raise ValueError(f"Unknown creature for teamwork: {ref}")
        identities.append(
            FixedTapCostCandidate(
                object_id=str(card.object_id),
                object_ref=str(card.ref),
                logical_object_id=str(getattr(card, "logical_object_id", card.object_id)),
            )
        )
    return TeamworkDeclaration(
        threshold=threshold,
        declared=True,
        identities=tuple(identities),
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
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in sorted(cards.keys()):
        card = cards[oid]
        if not _on_battlefield(card):
            continue
        if not _is_noncreature_artifact(host_or_query, card):
            continue
        if not _is_targetable_by_hulk_smash(host_or_query, card, actor):
            continue
        ref = str(getattr(card, "ref", "") or "")
        if ref:
            refs.append(ref)
    return tuple(refs)


def legal_hulk_smash_source_creatures(
    host_or_query: Any,
    actor: str,
) -> tuple[str, ...]:
    """Return refs of creatures controlled by ``actor`` targetable by HULK SMASH!"""
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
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
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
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
    if raw_effect.get("p2_b5_21_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b5_21_version for {op}")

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
    state = _resolve_state(host_or_query)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return ()
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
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
    state = _resolve_state(host)
    players = getattr(state, "players", None) or {}
    pstate = players.get(seat)
    if pstate is None:
        return False
    stats = getattr(pstate, "stats", None)
    if not isinstance(stats, Mapping):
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
