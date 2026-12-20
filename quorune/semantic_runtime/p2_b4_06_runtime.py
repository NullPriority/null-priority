"""Stage B runtime handlers, intents, and stack binders for P2 Batch 4
``p2-sb-126`` (``p2-b4-06``).

Cards covered:
1. Urge to Feed (``c9f2f0ae-5869-43dc-a225-4dfe3d37c166``, WWK)
   - ``{B}{B}`` Instant
   - ``Target creature gets -3/-3 until end of turn. You may tap any number of
     untapped Vampire creatures you control. If you do, put a +1/+1 counter on
     each of those Vampires.``
   - Re-validates the target creature at resolution (CR 608.2b): if illegal,
     the entire spell fizzles and no Vampires may be tapped.
   - Applies Layer 7c ``UNTIL_END_OF_TURN`` ``modify_power_toughness(-3, -3)``
     and then taps each chosen untapped Vampire creature the controller controls
     and puts a ``+1/+1`` counter on it before SBAs are checked (so a toughness-3
     Vampire targeting itself survives at 1 toughness).

2. Biogenic Upgrade (``30812870-87c0-469c-95a5-811d5a181e72``, RNA)
   - ``{4}{G}{G}`` Sorcery
   - ``Distribute three +1/+1 counters among one, two, or three target
     creatures, then double the number of +1/+1 counters on each of those
     creatures.``
   - Each target must receive at least 1 counter; total must equal 3.
   - At resolution, illegal targets are skipped and their allocated counters
     are lost (NOT redistributed). If all targets are illegal, the spell
     fizzles. For each legal target, adds its allocated ``+1/+1`` counters,
     then doubles the number of ``+1/+1`` counters on it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError

# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

URGE_TO_FEED_ORACLE_ID = "c9f2f0ae-5869-43dc-a225-4dfe3d37c166"
URGE_TO_FEED_NAME = "Urge to Feed"
URGE_TO_FEED_CAPABILITY = "spell.urge_to_feed.minus_3_tap_vampires_counters"
URGE_TO_FEED_TEMPLATE_ID = "p2-b4-06-urge-to-feed-v1"
URGE_TO_FEED_OP = "p2_b4_06_urge_to_feed"
URGE_TO_FEED_TAP_OP = "p2_b4_06_urge_to_feed_tap_vampires"
URGE_TO_FEED_HANDLER_ID = "choice.p2_b4_06.urge_to_feed.v1"
URGE_TO_FEED_TAP_HANDLER_ID = "choice.p2_b4_06.urge_to_feed_tap_vampires.v1"
URGE_TO_FEED_EVENT = "p2.b4_06.urge_to_feed.resolved"

BIOGENIC_UPGRADE_ORACLE_ID = "30812870-87c0-469c-95a5-811d5a181e72"
BIOGENIC_UPGRADE_NAME = "Biogenic Upgrade"
BIOGENIC_UPGRADE_CAPABILITY = "spell.biogenic_upgrade.distribute_and_double_counters"
BIOGENIC_UPGRADE_TEMPLATE_ID = "p2-b4-06-biogenic-upgrade-v1"
BIOGENIC_UPGRADE_OP = "p2_b4_06_biogenic_upgrade"
BIOGENIC_UPGRADE_DIST_OP = "p2_b4_06_biogenic_upgrade_distribute"
BIOGENIC_UPGRADE_HANDLER_ID = "choice.p2_b4_06.biogenic_upgrade.v1"
BIOGENIC_UPGRADE_DIST_HANDLER_ID = "choice.p2_b4_06.biogenic_upgrade_distribute.v1"
BIOGENIC_UPGRADE_EVENT = "p2.b4_06.biogenic_upgrade.resolved"

BIOGENIC_TOTAL_COUNTERS = 3
BIOGENIC_DIST_FIRST_2_SECOND_1 = "first_2_second_1"
BIOGENIC_DIST_FIRST_1_SECOND_2 = "first_1_second_2"
BIOGENIC_DIST_OPTIONS: tuple[str, ...] = (
    BIOGENIC_DIST_FIRST_2_SECOND_1,
    BIOGENIC_DIST_FIRST_1_SECOND_2,
)

P2_B4_06_ORACLE_IDS: dict[str, str] = {
    URGE_TO_FEED_NAME: URGE_TO_FEED_ORACLE_ID,
    BIOGENIC_UPGRADE_NAME: BIOGENIC_UPGRADE_ORACLE_ID,
}

P2_B4_06_OPS: frozenset[str] = frozenset(
    {
        URGE_TO_FEED_OP,
        URGE_TO_FEED_TAP_OP,
        BIOGENIC_UPGRADE_OP,
        BIOGENIC_UPGRADE_DIST_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _card_by_ref(host: Any, ref: str | None) -> Any | None:
    if not ref:
        return None
    state = getattr(host, "state", None)
    if state is None:
        return None
    return next(
        (card for card in state.cards.values() if getattr(card, "ref", None) == ref),
        None,
    )


def _card_type_line(host: Any, card: Any) -> str:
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
    db = getattr(host, "db", None)
    if db is not None and getattr(card, "oracle_id", None):
        try:
            rec = db.by_oracle_id(card.oracle_id)
            if rec is not None and getattr(rec, "type_line", None):
                return str(rec.type_line)
        except Exception:
            pass
    return ""


def _is_on_battlefield(card: Any) -> bool:
    return (
        card is not None
        and getattr(card, "zone", None) == "battlefield"
        and not bool(getattr(card, "phased_out", False))
    )


def is_creature_card(host: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, _, _ = type_parts(tl)
    return "creature" in types


def is_vampire_creature_card(host: Any, card: Any) -> bool:
    if card is None:
        return False
    tl = _card_type_line(host, card)
    if not tl:
        return False
    types, subtypes, _ = type_parts(tl)
    return "creature" in types and "vampire" in subtypes


def battlefield_creature_refs(host: Any) -> tuple[str, ...]:
    state = getattr(host, "state", None)
    if state is None:
        return ()
    refs = [
        str(card.ref)
        for card in state.cards.values()
        if _is_on_battlefield(card)
        and is_creature_card(host, card)
        and getattr(card, "ref", None)
    ]
    return tuple(sorted(set(refs)))


def untapped_controlled_vampire_refs(host: Any, controller: str) -> tuple[str, ...]:
    state = getattr(host, "state", None)
    if state is None:
        return ()
    refs = [
        str(card.ref)
        for card in state.cards.values()
        if _is_on_battlefield(card)
        and getattr(card, "controller", None) == controller
        and not bool(getattr(card, "tapped", False))
        and is_vampire_creature_card(host, card)
        and getattr(card, "ref", None)
    ]
    return tuple(sorted(set(refs)))


def validate_biogenic_distribution(
    target_refs: tuple[str, ...],
    distribution: tuple[tuple[str, int], ...],
) -> tuple[tuple[str, int], ...]:
    if not (1 <= len(target_refs) <= 3):
        raise SemanticNodeError("Biogenic Upgrade requires 1, 2, or 3 target creatures")
    if len(set(target_refs)) != len(target_refs):
        raise SemanticNodeError("Biogenic Upgrade targets must be distinct")
    if len(distribution) != len(target_refs):
        raise SemanticNodeError("Biogenic Upgrade distribution must match target count")
    dist_map: dict[str, int] = {}
    total = 0
    for ref, amount in distribution:
        if type(ref) is not str or not ref:
            raise SemanticNodeError("Biogenic Upgrade distribution ref must be a non-empty string")
        if type(amount) is not int or isinstance(amount, bool) or amount < 1:
            raise SemanticNodeError("Each Biogenic Upgrade target must receive at least 1 counter")
        if ref in dist_map:
            raise SemanticNodeError("Biogenic Upgrade distribution contains duplicate target")
        dist_map[ref] = amount
        total += amount
    if set(dist_map.keys()) != set(target_refs):
        raise SemanticNodeError("Biogenic Upgrade distribution keys must match target_refs")
    if total != BIOGENIC_TOTAL_COUNTERS:
        raise SemanticNodeError(
            f"Biogenic Upgrade must distribute exactly {BIOGENIC_TOTAL_COUNTERS} counters (got {total})"
        )
    return tuple((ref, dist_map[ref]) for ref in target_refs)


def _turn_sequence(sink: Any) -> int:
    state = getattr(sink, "state", None)
    return int(getattr(state, "turn_sequence", 0) or 0)


def _record_annotation(sink: Any, entry: dict[str, Any]) -> None:
    state = getattr(sink, "state", None)
    if state is None:
        return
    annotations = getattr(state, "annotations", None)
    if isinstance(annotations, list):
        annotations.append(dict(entry))


def _emit_log(
    sink: Any, actor: str, code: str, summary: str, details: dict[str, Any]
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(actor, code, summary, dict(details))


def _resolution_source(sink: Any, source_ref: str | None) -> Any:
    from ..continuous_effect_state import ResolutionEffectSource

    source_card = _card_by_ref(sink, source_ref)
    source_oid = getattr(source_card, "object_id", None) if source_card is not None else None
    source_lid = (
        str(getattr(source_card, "logical_object_id", "") or "") or None
        if source_card is not None
        else None
    )
    return ResolutionEffectSource(
        object_id=source_oid,
        logical_object_id=source_lid,
        stack_ref=source_ref,
    )


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class UrgeToFeedIntent:
    actor: str
    source_ref: str
    target_ref: str
    vampire_refs: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class BiogenicUpgradeIntent:
    actor: str
    source_ref: str
    distribution: tuple[tuple[str, int], ...]


P2_B4_06_INTENT_TYPES: tuple[type, ...] = (
    UrgeToFeedIntent,
    BiogenicUpgradeIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def execute_urge_to_feed_intent(
    sink: Any, intent: UrgeToFeedIntent
) -> tuple[str, dict[str, Any]]:
    from ..continuous_effect_model import (
        ContinuousEffectDuration,
        ContinuousOperation,
        Layer,
    )
    from ..continuous_effect_state import create_resolution_continuous_effect

    turn_seq = _turn_sequence(sink)
    target = _card_by_ref(sink, intent.target_ref)
    if not _is_on_battlefield(target) or not is_creature_card(sink, target):
        details: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "controller": intent.actor,
            "target_ref": intent.target_ref,
            "fizzled": True,
            "reason": "illegal_target",
            "tapped_vampires": [],
            "counters_added": {},
        }
        _record_annotation(
            sink,
            {
                "kind": "p2_b4_06_urge_to_feed",
                "turn_sequence": turn_seq,
                **details,
            },
        )
        _emit_log(
            sink,
            intent.actor,
            URGE_TO_FEED_EVENT,
            f"{URGE_TO_FEED_NAME} fizzled because {intent.target_ref} is not a legal target.",
            details,
        )
        return intent.actor, details

    source = _resolution_source(sink, intent.source_ref)
    create_resolution_continuous_effect(
        sink,
        source=source,
        targets=(target,),
        layer=Layer.POWER_TOUGHNESS,
        sublayer="7c",
        operations=(ContinuousOperation("modify_power_toughness", (-3, -3)),),
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
    )

    tapped_vampires: list[str] = []
    counters_added: dict[str, int] = {}
    seen: set[str] = set()
    for vamp_ref in intent.vampire_refs:
        if vamp_ref in seen:
            continue
        seen.add(vamp_ref)
        vamp = _card_by_ref(sink, vamp_ref)
        if not _is_on_battlefield(vamp):
            continue
        if getattr(vamp, "controller", None) != intent.actor:
            continue
        if bool(getattr(vamp, "tapped", False)):
            continue
        if not is_vampire_creature_card(sink, vamp):
            continue
        vamp.tapped = True
        vamp.counters["+1/+1"] = int(vamp.counters.get("+1/+1", 0)) + 1
        tapped_vampires.append(str(vamp.ref))
        counters_added[str(vamp.ref)] = int(vamp.counters["+1/+1"])

    details = {
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "target_ref": intent.target_ref,
        "fizzled": False,
        "power_delta": -3,
        "toughness_delta": -3,
        "duration": "until_end_of_turn",
        "tapped_vampires": tapped_vampires,
        "counters_added": counters_added,
    }
    _record_annotation(
        sink,
        {
            "kind": "p2_b4_06_urge_to_feed",
            "turn_sequence": turn_seq,
            **details,
        },
    )
    _emit_log(
        sink,
        intent.actor,
        URGE_TO_FEED_EVENT,
        (
            f"{URGE_TO_FEED_NAME}: {intent.target_ref} gets -3/-3 until end of turn; "
            f"tapped {len(tapped_vampires)} Vampire(s) and added a +1/+1 counter to each."
        ),
        details,
    )
    return intent.actor, details


def execute_biogenic_upgrade_intent(
    sink: Any, intent: BiogenicUpgradeIntent
) -> tuple[str, dict[str, Any]]:
    turn_seq = _turn_sequence(sink)
    target_refs = tuple(ref for ref, _ in intent.distribution)
    validated = validate_biogenic_distribution(target_refs, intent.distribution)

    legal_targets: list[tuple[Any, int]] = []
    skipped_targets: list[dict[str, Any]] = []
    for ref, count in validated:
        card = _card_by_ref(sink, ref)
        if not _is_on_battlefield(card) or not is_creature_card(sink, card):
            skipped_targets.append({"target_ref": ref, "lost_counters": count})
        else:
            legal_targets.append((card, count))

    if not legal_targets:
        details: dict[str, Any] = {
            "source_ref": intent.source_ref,
            "controller": intent.actor,
            "fizzled": True,
            "reason": "all_targets_illegal",
            "applied": [],
            "skipped": skipped_targets,
        }
        _record_annotation(
            sink,
            {
                "kind": "p2_b4_06_biogenic_upgrade",
                "turn_sequence": turn_seq,
                **details,
            },
        )
        _emit_log(
            sink,
            intent.actor,
            BIOGENIC_UPGRADE_EVENT,
            f"{BIOGENIC_UPGRADE_NAME} fizzled because all targets are illegal.",
            details,
        )
        return intent.actor, details

    applied: list[dict[str, Any]] = []
    # Step 1: Distribute allocated +1/+1 counters to each legal target.
    snapshots: list[tuple[Any, int, int]] = []
    for card, count in legal_targets:
        before = int(card.counters.get("+1/+1", 0))
        card.counters["+1/+1"] = before + count
        snapshots.append((card, before, count))

    # Step 2: Double the number of +1/+1 counters on each legal target.
    for card, before, count in snapshots:
        after_distribute = int(card.counters.get("+1/+1", 0))
        card.counters["+1/+1"] = after_distribute + after_distribute
        final_count = int(card.counters["+1/+1"])
        applied.append(
            {
                "target_ref": str(card.ref),
                "before": before,
                "distributed": count,
                "after_distribute": after_distribute,
                "doubled_added": after_distribute,
                "final": final_count,
            }
        )

    details = {
        "source_ref": intent.source_ref,
        "controller": intent.actor,
        "fizzled": False,
        "applied": applied,
        "skipped": skipped_targets,
    }
    _record_annotation(
        sink,
        {
            "kind": "p2_b4_06_biogenic_upgrade",
            "turn_sequence": turn_seq,
            **details,
        },
    )
    _emit_log(
        sink,
        intent.actor,
        BIOGENIC_UPGRADE_EVENT,
        (
            f"{BIOGENIC_UPGRADE_NAME}: distributed and doubled +1/+1 counters on "
            f"{len(applied)} creature(s) ({len(skipped_targets)} illegal target(s) skipped)."
        ),
        details,
    )
    return intent.actor, details


def execute_p2_b4_06_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, UrgeToFeedIntent):
        return execute_urge_to_feed_intent(sink, intent)
    if isinstance(intent, BiogenicUpgradeIntent):
        return execute_biogenic_upgrade_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_06 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_06_effect(
    host: Any, item: Any, raw_effect: Mapping[str, Any]
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_06_OPS:
        return None
    if raw_effect.get("p2_b4_06_version") != 1:
        raise SemanticNodeError(f"Invalid p2_b4_06_version for op {op!r}")

    bound = dict(raw_effect)
    actor = getattr(item, "controller", None) or bound.get("_actor")
    if isinstance(actor, str) and actor:
        bound["_actor"] = actor

    source_ref = getattr(item, "source_ref", None) or getattr(item, "ref", None)
    if isinstance(source_ref, str) and source_ref and not bound.get("_source_ref"):
        bound["_source_ref"] = source_ref

    targets = getattr(item, "targets", None)
    if targets:
        if op == URGE_TO_FEED_OP and not bound.get("_target_ref"):
            first = targets[0]
            if isinstance(first, str) and first:
                bound["_target_ref"] = first
        elif op == BIOGENIC_UPGRADE_OP and not bound.get("_target_refs"):
            t_refs = tuple(t for t in targets if isinstance(t, str) and t)
            if t_refs:
                bound["_target_refs"] = t_refs

    return bound
