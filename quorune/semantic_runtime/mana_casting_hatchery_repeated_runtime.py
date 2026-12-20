"""Stage B live CommanderEngine runtimes, bindings, and intents for P2 ``p2-sb-70`` (``p2-b3-10``).

Cards covered:
1. Hatchery Sliver (``6227fb65-d7ef-4bc6-a076-9aa10941632c``)
   - Node 0: ``Replicate {1}{G}`` (When you cast this spell, copy it for each time you
     paid its replicate cost.)
   - Node 1: Each Sliver spell you cast has replicate. The replicate cost is equal to
     its mana cost. (A copy of a permanent spell becomes a token.)
   - CR 702.56a-b, CR 707.10f.
2. Repeated Reverberation (``9a664735-6e38-407f-9d2f-a6d279cd6309``)
   - Node 0: When you next cast an instant spell, cast a sorcery spell, or activate a
     loyalty ability this turn, copy that spell or ability twice. You may choose new
     targets for the copies.
   - CR 115.7d, CR 603.7, CR 606, CR 707.10.
"""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..characteristic_evaluation import type_parts
from ..entity_models import DelayedTrigger, StackItem
from ..replacement.immutable import FrozenMap, freeze_value, thaw_value
from .context import card_has_semantic_capability, ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from .mana_casting_07_runtime import (
    _capture_stack_copy_snapshot,
    legal_retarget_candidates_for_snapshot,
    parse_ordinary_mana_cost_requirements,
)

# ---------------------------------------------------------------------------
# Identifiers & dependency constants
# ---------------------------------------------------------------------------

HATCHERY_SLIVER_NAME = "Hatchery Sliver"
HATCHERY_SLIVER_ORACLE_ID = "6227fb65-d7ef-4bc6-a076-9aa10941632c"
HATCHERY_SLIVER_REPLICATE_TEMPLATE_ID = "p2-b3-10-hatchery-sliver-replicate-v1"
HATCHERY_SLIVER_GRANT_TEMPLATE_ID = "p2-b3-10-hatchery-sliver-grant-v1"
HATCHERY_SLIVER_REPLICATE_CAPABILITY = "keyword.hatchery_sliver.replicate_permanent_spell"
HATCHERY_SLIVER_GRANT_CAPABILITY = "continuous.grant.sliver_spells_replicate_mana_cost"
HATCHERY_SLIVER_REPLICATE_OP = "p2_b3_10_hatchery_sliver_replicate"
HATCHERY_SLIVER_GRANT_OP = "p2_b3_10_hatchery_sliver_grant"
HATCHERY_SLIVER_REPLICATE_HANDLER_ID = "p2.b3_10.hatchery-sliver-replicate.v1"
HATCHERY_SLIVER_GRANT_HANDLER_ID = "p2.b3_10.hatchery-sliver-grant.v1"
HATCHERY_SLIVER_RUNTIME_DEPS: tuple[str, ...] = (
    "casting.additional_cost.replicate_fixed_mana",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
)

REPEATED_REVERBERATION_NAME = "Repeated Reverberation"
REPEATED_REVERBERATION_ORACLE_ID = "9a664735-6e38-407f-9d2f-a6d279cd6309"
REPEATED_REVERBERATION_TEMPLATE_ID = "p2-b3-10-repeated-reverberation-resolve-v1"
REPEATED_REVERBERATION_CAPABILITY = (
    "spell.repeated_reverberation.next_instant_sorcery_or_loyalty_copy_twice"
)
REPEATED_REVERBERATION_SCHEDULE_OP = "p2_b3_10_repeated_reverberation_schedule"
REPEATED_REVERBERATION_COPY_OP = "p2_b3_10_repeated_reverberation_copy"
REPEATED_REVERBERATION_SCHEDULE_HANDLER_ID = "p2.b3_10.repeated-reverberation-schedule.v1"
REPEATED_REVERBERATION_COPY_HANDLER_ID = "choice.p2_b3_10.repeated-reverberation-copy.v1"
REPEATED_REVERBERATION_SEMANTIC_KEY = "p2_b3_10:repeated_reverberation_copy:v1"
REPEATED_REVERBERATION_DELAYED_EVENT = "p2_b3_10.repeated_reverberation.next_cast_or_loyalty"
REPEATED_REVERBERATION_SNAPSHOT_CONTEXT = "p2_b3_10_repeated_reverberation_snapshot"
REPEATED_REVERBERATION_COPY_COUNT = 2
REPEATED_REVERBERATION_RUNTIME_DEPS: tuple[str, ...] = (
    "trigger.delayed.next_cast_spell_copy",
    "trigger.event.normalized_spell_cast",
    "trigger.event.loyalty_ability_activation",
    "trigger.placement.apnap",
    "target.revalidate_resolution",
)

P2_B3_10_ORACLE_IDS: dict[str, str] = {
    HATCHERY_SLIVER_NAME: HATCHERY_SLIVER_ORACLE_ID,
    REPEATED_REVERBERATION_NAME: REPEATED_REVERBERATION_ORACLE_ID,
}

P2_B3_10_OPS: frozenset[str] = frozenset({
    HATCHERY_SLIVER_REPLICATE_OP,
    HATCHERY_SLIVER_GRANT_OP,
    REPEATED_REVERBERATION_SCHEDULE_OP,
    REPEATED_REVERBERATION_COPY_OP,
})

# ---------------------------------------------------------------------------
# Hatchery Sliver helpers (CR 702.56a-b, CR 707.10f)
# ---------------------------------------------------------------------------


def _program_has_op(program: Any, op: str) -> bool:
    effects = getattr(program, "effects", ()) or ()
    return any(isinstance(effect, Mapping) and effect.get("op") == op for effect in effects)


def _card_type_line(host: Any, card: Any) -> str:
    if card is None:
        return ""
    if callable(getattr(host, "card_record", None)):
        record = host.card_record(card)
        tl = str(getattr(record, "type_line", None) or "")
        if tl:
            return tl
    if callable(getattr(host, "_effective_card_data", None)):
        data = host._effective_card_data(card) or {}
        tl = str(data.get("type_line") or "")
        if tl:
            return tl
    card_db = getattr(host, "card_db", None)
    if card_db is not None and getattr(card, "printed_name", None):
        rec = card_db.get(card.printed_name) if hasattr(card_db, "get") else None
        if rec is not None and getattr(rec, "type_line", None):
            return str(rec.type_line)
    return ""


def _card_mana_cost(host: Any, card: Any) -> str | None:
    if card is None:
        return None
    if callable(getattr(host, "card_record", None)):
        record = host.card_record(card)
        if record is not None and getattr(record, "mana_cost", None):
            return str(record.mana_cost)
    if callable(getattr(host, "_effective_card_data", None)):
        data = host._effective_card_data(card) or {}
        if data.get("mana_cost"):
            return str(data["mana_cost"])
    card_db = getattr(host, "card_db", None)
    if card_db is not None and getattr(card, "printed_name", None):
        rec = card_db.get(card.printed_name) if hasattr(card_db, "get") else None
        if rec is not None and getattr(rec, "mana_cost", None):
            return str(rec.mana_cost)
    return None


def _is_sliver_card(host: Any, card: Any) -> bool:
    tl = _card_type_line(host, card)
    if not tl:
        return False
    _, subtypes, _ = type_parts(tl)
    return any(s.casefold() == "sliver" for s in subtypes)


def _controlled_hatchery_slivers(host: Any, controller: str) -> list[Any]:
    cards = getattr(getattr(host, "state", None), "cards", {}) or {}
    semantics = getattr(host, "semantics", {}) or {}
    matched: list[Any] = []
    for card in cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        if getattr(card, "phased_out", False) or getattr(card, "face_down", False):
            continue
        if card_has_semantic_capability(card, (HATCHERY_SLIVER_REPLICATE_CAPABILITY, HATCHERY_SLIVER_GRANT_CAPABILITY)):
            matched.append(card)
            continue
        sem_key = getattr(card, "semantic_key", None)
        if sem_key and _program_has_op(semantics.get(sem_key), HATCHERY_SLIVER_GRANT_OP):
            matched.append(card)
    return sorted(matched, key=lambda c: str(getattr(c, "object_id", "")))


def hatchery_sliver_printed_replicate_spec(host: Any, card: Any) -> Any | None:
    """Return Hatchery Sliver's printed ``Replicate {1}{G}`` spec if applicable."""
    from ..replicate_model import FixedManaReplicateSpec

    if card is None or getattr(card, "face_down", False) or getattr(card, "is_spell_copy", False):
        return None
    if not card_has_semantic_capability(card, (HATCHERY_SLIVER_REPLICATE_CAPABILITY, HATCHERY_SLIVER_GRANT_CAPABILITY)):
        return None
    req = parse_ordinary_mana_cost_requirements("{1}{G}")
    if req is None:
        return None
    return FixedManaReplicateSpec(instance_id="hatchery_sliver_printed", requirements=FrozenMap(req))


def hatchery_sliver_granted_replicate_specs(
    host: Any,
    card: Any,
    *,
    seat: str | None = None,
) -> tuple[Any, ...]:
    """Return granted ``FixedManaReplicateSpec`` instances from live Hatchery Slivers.

    CR 702.56a-b: Each Hatchery Sliver you control grants an independent replicate
    instance to each Sliver spell you cast, with replicate cost equal to its mana cost.
    Copies of permanent spells become tokens when they resolve (CR 707.10f).
    """
    from ..replicate_model import FixedManaReplicateSpec

    if card is None or getattr(card, "face_down", False) or getattr(card, "is_spell_copy", False):
        return ()
    if not _is_sliver_card(host, card):
        return ()
    caster = seat if seat is not None else (card.controller if card.zone == "stack" else card.owner)
    if not caster:
        return ()
    slivers = _controlled_hatchery_slivers(host, str(caster))
    if not slivers:
        return ()
    req = parse_ordinary_mana_cost_requirements(_card_mana_cost(host, card))
    if req is None:
        return ()
    specs: list[FixedManaReplicateSpec] = []
    for sliver in slivers:
        ident = str(getattr(sliver, "logical_object_id", None) or getattr(sliver, "object_id", "0"))
        safe_id = re.sub(r"[^A-Za-z0-9_-]+", "_", ident).strip("_") or "0"
        specs.append(
            FixedManaReplicateSpec(
                instance_id=f"hatchery_{safe_id}",
                requirements=FrozenMap(req),
            )
        )
    return tuple(specs)


def hatchery_sliver_replicate_specs(
    host: Any,
    card: Any,
    *,
    seat: str | None = None,
) -> tuple[Any, ...]:
    """Return all printed + granted ``FixedManaReplicateSpec`` instances for a Sliver spell."""
    printed = hatchery_sliver_printed_replicate_spec(host, card)
    granted = hatchery_sliver_granted_replicate_specs(host, card, seat=seat)
    return ((printed,) + granted) if printed is not None else granted


def bind_hatchery_sliver_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    del host, item
    return dict(raw_effect)


# ---------------------------------------------------------------------------
# Repeated Reverberation intents, triggers & execution (CR 603.7, CR 707.10)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class RepeatedReverberationScheduleIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None
    source_logical_object_id: str | None
    copy_count: int = REPEATED_REVERBERATION_COPY_COUNT
    reason: str = "Repeated Reverberation delayed copy trigger"

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Repeated Reverberation schedule intent requires nonempty actor/stack_ref/reason")
        if type(self.copy_count) is not int or self.copy_count < 1:
            raise SemanticNodeError("Repeated Reverberation copy_count must be a positive integer")


@dataclass(frozen=True, slots=True)
class RepeatedReverberationCopyIntent:
    actor: str
    stack_ref: str
    snapshot: Mapping[str, Any]
    copy_count: int = REPEATED_REVERBERATION_COPY_COUNT
    new_targets_list: tuple[tuple[str, ...], ...] = ()
    reason: str = "Repeated Reverberation copy"

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Repeated Reverberation copy intent requires nonempty actor/stack_ref/reason")
        if not isinstance(self.snapshot, Mapping):
            raise SemanticNodeError("Repeated Reverberation copy intent requires a snapshot mapping")
        if type(self.copy_count) is not int or self.copy_count < 1:
            raise SemanticNodeError("Repeated Reverberation copy_count must be a positive integer")


def execute_repeated_reverberation_schedule_intent(
    sink: Any,
    intent: RepeatedReverberationScheduleIntent,
) -> str:
    """Register a one-shot end-of-turn ``DelayedTrigger`` for Repeated Reverberation."""
    state = sink.state
    turn_seq = int(getattr(state, "turn_sequence", 0))
    ref = sink._next_ref("DT")
    trigger_id = sink._stable_runtime_id("delayed_trigger", ref)
    trigger = DelayedTrigger(
        trigger_id=trigger_id,
        ref=ref,
        controller=intent.actor,
        label=f"{REPEATED_REVERBERATION_NAME} — copy next instant, sorcery, or loyalty ability twice",
        source_object_id=intent.source_object_id,
        source_logical_object_id=intent.source_logical_object_id,
        event_kind=REPEATED_REVERBERATION_DELAYED_EVENT,
        condition={
            "p2_b3_10_version": 1,
            "copy_count": intent.copy_count,
            "matches": ["instant_spell", "sorcery_spell", "loyalty_ability"],
        },
        stack_template={
            "semantic_key": REPEATED_REVERBERATION_SEMANTIC_KEY,
            "dynamic_effects": [
                {
                    "op": REPEATED_REVERBERATION_COPY_OP,
                    "p2_b3_10_version": 1,
                    "copy_count": intent.copy_count,
                }
            ],
        },
        once=True,
        created_turn_sequence=turn_seq,
        expires_turn_sequence=turn_seq,
        active=True,
    )
    state.delayed_triggers.append(trigger)
    if callable(getattr(sink, "_log", None)):
        sink._log(
            intent.actor,
            "delayed_trigger.created",
            f"{intent.actor} scheduled {REPEATED_REVERBERATION_NAME} ({ref}) until end of turn.",
            {
                "trigger_ref": ref,
                "event_kind": REPEATED_REVERBERATION_DELAYED_EVENT,
                "copy_count": intent.copy_count,
                "expires_turn_sequence": turn_seq,
            },
            importance=2,
        )
    return ref


def _active_repeated_reverberation_triggers(host: Any, controller: str) -> list[DelayedTrigger]:
    state = host.state
    turn_seq = int(getattr(state, "turn_sequence", 0))
    return [
        dt
        for dt in state.delayed_triggers
        if dt.active
        and dt.event_kind == REPEATED_REVERBERATION_DELAYED_EVENT
        and dt.controller == controller
        and (dt.expires_turn_sequence is None or turn_seq <= dt.expires_turn_sequence)
    ]


def _make_repeated_reverberation_trigger_item(
    host: Any,
    delayed: DelayedTrigger,
    target_item: Any,
    *,
    source_program: Any = None,
) -> StackItem:
    delayed.active = False
    snapshot = _capture_stack_copy_snapshot(host, target_item, source_program=source_program)
    copy_count = int(delayed.condition.get("copy_count", REPEATED_REVERBERATION_COPY_COUNT))
    ref = host._next_ref("S")
    return StackItem(
        stack_id=host._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=delayed.controller,
        label=f"{REPEATED_REVERBERATION_NAME} — copy {target_item.label} twice",
        card_object_id=None,
        source_object_id=delayed.source_object_id,
        semantic_key=REPEATED_REVERBERATION_SEMANTIC_KEY,
        visibility=list(host.seats),
        context={
            "event": REPEATED_REVERBERATION_DELAYED_EVENT,
            "source_logical_object_id": delayed.source_logical_object_id,
            "source_stack": str(target_item.ref),
            "copy_count": copy_count,
            "delayed_trigger_ref": delayed.ref,
            REPEATED_REVERBERATION_SNAPSHOT_CONTEXT: snapshot,
            "dynamic_effects": [
                {
                    "op": REPEATED_REVERBERATION_COPY_OP,
                    "p2_b3_10_version": 1,
                    "copy_count": copy_count,
                }
            ],
        },
    )


def repeated_reverberation_cast_trigger_items(
    host: Any,
    cast_event: Any,
    *,
    spell_item: Any,
) -> list[StackItem]:
    """Consume active Repeated Reverberation delayed triggers when controller casts an instant/sorcery.

    Copies of spells (CR 707.10) are not cast and do NOT trigger this ability.
    """
    if spell_item is None or getattr(spell_item, "kind", None) != "spell":
        return []
    controller = str(getattr(cast_event, "controller", "") or spell_item.controller)
    types = {str(t).casefold() for t in getattr(cast_event, "types", ())}
    if not (types & {"instant", "sorcery"}):
        return []
    pending = _active_repeated_reverberation_triggers(host, controller)
    if not pending:
        return []
    return [_make_repeated_reverberation_trigger_item(host, dt, spell_item) for dt in pending]


def repeated_reverberation_loyalty_trigger_items(
    host: Any,
    item: Any,
    ability: Any = None,
) -> list[StackItem]:
    """Consume active Repeated Reverberation delayed triggers when controller activates a loyalty ability."""
    if item is None or getattr(item, "kind", None) != "activated_ability":
        return []
    is_loyalty = bool(
        getattr(ability, "loyalty_ability", False)
        or (getattr(item, "context", None) or {}).get("loyalty_ability") is True
    )
    if not is_loyalty:
        return []
    controller = str(item.controller)
    pending = _active_repeated_reverberation_triggers(host, controller)
    if not pending:
        return []
    return [_make_repeated_reverberation_trigger_item(host, dt, item) for dt in pending]


def _copy_single_from_snapshot(
    sink: Any,
    snap: dict[str, Any],
    *,
    actor: str,
    chosen_targets: list[str],
    reason: str,
) -> str:
    from .. import spell_copy_engine_adapter as copy_events

    orig_targets = [str(t) for t in (snap.get("targets") or ())]
    orig_groups = dict(snap.get("target_groups") or {})
    if orig_groups and len(orig_targets) == 1 and len(chosen_targets) == 1:
        new_groups = {
            k: [chosen_targets[0] if str(v) == orig_targets[0] else str(v) for v in vals]
            for k, vals in orig_groups.items()
        }
    else:
        new_groups = copy.deepcopy(orig_groups)

    source_stack_ref = str(snap.get("stack_ref") or "")
    live_target = next((s for s in sink.state.stack if s.ref == source_stack_ref), None)
    if live_target is not None:
        copied = sink._copy_stack_item(
            controller=actor,
            target=live_target,
            targets=chosen_targets,
            target_groups=new_groups,
            reason=reason,
            copiable_characteristics=snap.get("copiable_characteristics") or None,
        )
        return str(copied.ref)

    # Original left the stack — construct copy from LKI snapshot (CR 707.10).
    orig_kind = str(snap.get("kind") or "")
    copy_kind = "spell_copy" if orig_kind in {"spell", "spell_copy"} else orig_kind
    copiable = dict(snap.get("copiable_characteristics") or {})
    copy_object = None
    if copy_kind == "spell_copy":
        orig_card = sink.state.cards.get(str(snap.get("card_object_id") or ""))
        copy_object = sink._create_copy_object(
            controller=actor,
            source=orig_card,
            characteristics=copiable or {"name": str(snap.get("label") or "Spell"), "type_line": "Instant"},
            object_kind="spell_copy",
            zone="stack",
        )
    ref = sink._next_ref("S")
    new_context = copy.deepcopy(dict(snap.get("context") or {}))
    new_context["target_groups"] = new_groups
    new_context["target_snapshots"] = {
        str(t): sink._target_snapshot(str(t)) for t in chosen_targets
    }
    new_context["copied_from_stack"] = source_stack_ref
    new_context["targets_revalidated"] = False
    copied = StackItem(
        stack_id=sink._stable_runtime_id("stack", ref),
        ref=ref,
        kind=copy_kind,
        controller=actor,
        label=f"{snap.get('label') or 'Spell'} copy",
        card_object_id=copy_object.object_id if copy_object is not None else None,
        source_object_id=snap.get("source_object_id"),
        semantic_key=snap.get("semantic_key"),
        targets=chosen_targets,
        modes=copy.deepcopy(list(snap.get("modes") or ())),
        x_value=snap.get("x_value"),
        chosen_face=snap.get("chosen_face"),
        notes=snap.get("notes"),
        default_destination=snap.get("default_destination"),
        visibility=list(sink.seats),
        referred_object_ids=copy.deepcopy(list(snap.get("referred_object_ids") or ())),
        context=new_context,
    )
    sink.state.stack.append(copied)
    if copy_kind == "spell_copy":
        copy_events.dispatch_normalized_spell_copy_event(sink, copied, source_stack_ref)
    sink._log(
        actor,
        "stack.copy",
        f"{actor} copied {source_stack_ref} as {copied.ref}.",
        {
            "source_stack": source_stack_ref,
            "copy_stack": copied.ref,
            "targets": list(copied.targets),
            "reason": reason,
        },
        importance=2,
    )
    return str(copied.ref)


def execute_repeated_reverberation_copy_intent(
    sink: Any,
    intent: RepeatedReverberationCopyIntent,
) -> tuple[str, ...]:
    """Create ``intent.copy_count`` copies of the spell or loyalty ability on the stack."""
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Repeated Reverberation copy requires its current resolving trigger")

    snap = thaw_value(intent.snapshot)
    orig_targets = [str(t) for t in (snap.get("targets") or ())]
    created_refs: list[str] = []
    legal: set[str] | None = None

    for idx in range(intent.copy_count):
        if idx < len(intent.new_targets_list) and intent.new_targets_list[idx]:
            chosen = list(intent.new_targets_list[idx])
            if len(chosen) != len(orig_targets):
                raise SemanticNodeError("Repeated Reverberation copy must preserve target count")
            if len(orig_targets) == 1:
                if legal is None:
                    legal = set(legal_retarget_candidates_for_snapshot(sink, snap, intent.actor))
                if legal and chosen[0] not in legal:
                    raise SemanticNodeError(f"Illegal new target {chosen[0]!r} for Repeated Reverberation copy")
        else:
            chosen = list(orig_targets)

        ref = _copy_single_from_snapshot(
            sink,
            snap,
            actor=intent.actor,
            chosen_targets=chosen,
            reason=f"{intent.reason} #{idx + 1}",
        )
        created_refs.append(ref)
    return tuple(created_refs)


def bind_repeated_reverberation_schedule_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    return {
        **dict(raw_effect),
        "_actor": str(item.controller),
        "_stack_ref": str(item.ref),
        "_source_object_id": getattr(item, "source_object_id", None),
        "_source_logical_object_id": (getattr(item, "context", None) or {}).get("source_logical_object_id"),
    }


def bind_repeated_reverberation_copy_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    if "_snapshot" in raw_effect and "_chosen_retargets" in raw_effect:
        return dict(raw_effect)
    context = getattr(item, "context", None) or {}
    snap = context.get(REPEATED_REVERBERATION_SNAPSHOT_CONTEXT)
    if not isinstance(snap, Mapping):
        raise SemanticNodeError("Repeated Reverberation trigger is missing its captured snapshot")
    copy_count = int(raw_effect.get("copy_count", context.get("copy_count", REPEATED_REVERBERATION_COPY_COUNT)))
    legal = legal_retarget_candidates_for_snapshot(host, snap, str(item.controller))
    return {
        **dict(raw_effect),
        "_actor": str(item.controller),
        "_stack_ref": str(item.ref),
        "_copy_count": copy_count,
        "_snapshot": freeze_value(dict(snap)),
        "_legal_retargets": list(legal),
        "_chosen_retargets": [],
    }


# ---------------------------------------------------------------------------
# Combined dispatch helpers for minimal hooks
# ---------------------------------------------------------------------------


def bind_p2_b3_10_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op in (HATCHERY_SLIVER_REPLICATE_OP, HATCHERY_SLIVER_GRANT_OP):
        return bind_hatchery_sliver_effect(host, item, raw_effect)
    if op == REPEATED_REVERBERATION_SCHEDULE_OP:
        return bind_repeated_reverberation_schedule_effect(host, item, raw_effect)
    if op == REPEATED_REVERBERATION_COPY_OP:
        return bind_repeated_reverberation_copy_effect(host, item, raw_effect)
    return None


P2_B3_10_INTENT_TYPES: tuple[type, ...] = (
    RepeatedReverberationScheduleIntent,
    RepeatedReverberationCopyIntent,
)


def execute_p2_b3_10_intent(sink: Any, intent: Any) -> Any:
    if isinstance(intent, RepeatedReverberationScheduleIntent):
        return intent.actor, execute_repeated_reverberation_schedule_intent(sink, intent)
    if isinstance(intent, RepeatedReverberationCopyIntent):
        return intent.actor, execute_repeated_reverberation_copy_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b3_10 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Semantic node handlers
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HatcherySliverReplicateHandler:
    operation: str = HATCHERY_SLIVER_REPLICATE_OP
    handler_id: str = HATCHERY_SLIVER_REPLICATE_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.additional_cost"
    event: str = "spell.cast"
    rule_references: tuple[str, ...] = ("702.56a", "707.10f")
    capability_dependencies: tuple[str, ...] = HATCHERY_SLIVER_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        del effect, context
        return IntentPlan(self.operation, self.handler_id, ())


@dataclass(frozen=True, slots=True)
class HatcherySliverGrantHandler:
    operation: str = HATCHERY_SLIVER_GRANT_OP
    handler_id: str = HATCHERY_SLIVER_GRANT_HANDLER_ID
    schema_version: int = 1
    family: str = "continuous.grant"
    event: str = "continuous"
    rule_references: tuple[str, ...] = ("702.56a", "702.56b", "707.10f")
    capability_dependencies: tuple[str, ...] = HATCHERY_SLIVER_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        del effect, context
        return IntentPlan(self.operation, self.handler_id, ())


@dataclass(frozen=True, slots=True)
class RepeatedReverberationScheduleHandler:
    operation: str = REPEATED_REVERBERATION_SCHEDULE_OP
    handler_id: str = REPEATED_REVERBERATION_SCHEDULE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.delayed"
    event: str = "resolve"
    rule_references: tuple[str, ...] = ("115.7d", "603.7", "606", "707.10")
    capability_dependencies: tuple[str, ...] = REPEATED_REVERBERATION_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        actor = str(effect.get("_actor") or context.controller)
        stack_ref = str(effect.get("_stack_ref") or context.stack_ref or "")
        source_obj = effect.get("_source_object_id")
        source_log = effect.get("_source_logical_object_id")
        copy_count = int(effect.get("copy_count", REPEATED_REVERBERATION_COPY_COUNT))
        if not actor or not stack_ref:
            raise SemanticNodeError("Repeated Reverberation requires actor and stack_ref")
        return IntentPlan(
            self.operation,
            self.handler_id,
            (
                RepeatedReverberationScheduleIntent(
                    actor=actor,
                    stack_ref=stack_ref,
                    source_object_id=str(source_obj) if source_obj else None,
                    source_logical_object_id=str(source_log) if source_log else None,
                    copy_count=copy_count,
                ),
            ),
        )


P2_B3_10_HANDLERS: tuple[Any, ...] = (
    HatcherySliverReplicateHandler(),
    HatcherySliverGrantHandler(),
    RepeatedReverberationScheduleHandler(),
)

__all__ = [
    "HATCHERY_SLIVER_GRANT_CAPABILITY",
    "HATCHERY_SLIVER_GRANT_HANDLER_ID",
    "HATCHERY_SLIVER_GRANT_OP",
    "HATCHERY_SLIVER_GRANT_TEMPLATE_ID",
    "HATCHERY_SLIVER_NAME",
    "HATCHERY_SLIVER_ORACLE_ID",
    "HATCHERY_SLIVER_REPLICATE_CAPABILITY",
    "HATCHERY_SLIVER_REPLICATE_HANDLER_ID",
    "HATCHERY_SLIVER_REPLICATE_OP",
    "HATCHERY_SLIVER_REPLICATE_TEMPLATE_ID",
    "HATCHERY_SLIVER_RUNTIME_DEPS",
    "HatcherySliverGrantHandler",
    "HatcherySliverReplicateHandler",
    "P2_B3_10_HANDLERS",
    "P2_B3_10_INTENT_TYPES",
    "P2_B3_10_OPS",
    "P2_B3_10_ORACLE_IDS",
    "REPEATED_REVERBERATION_CAPABILITY",
    "REPEATED_REVERBERATION_COPY_COUNT",
    "REPEATED_REVERBERATION_COPY_HANDLER_ID",
    "REPEATED_REVERBERATION_COPY_OP",
    "REPEATED_REVERBERATION_DELAYED_EVENT",
    "REPEATED_REVERBERATION_NAME",
    "REPEATED_REVERBERATION_ORACLE_ID",
    "REPEATED_REVERBERATION_RUNTIME_DEPS",
    "REPEATED_REVERBERATION_SCHEDULE_HANDLER_ID",
    "REPEATED_REVERBERATION_SCHEDULE_OP",
    "REPEATED_REVERBERATION_SEMANTIC_KEY",
    "REPEATED_REVERBERATION_SNAPSHOT_CONTEXT",
    "REPEATED_REVERBERATION_TEMPLATE_ID",
    "RepeatedReverberationCopyIntent",
    "RepeatedReverberationScheduleHandler",
    "RepeatedReverberationScheduleIntent",
    "bind_hatchery_sliver_effect",
    "bind_p2_b3_10_effect",
    "bind_repeated_reverberation_copy_effect",
    "bind_repeated_reverberation_schedule_effect",
    "execute_p2_b3_10_intent",
    "execute_repeated_reverberation_copy_intent",
    "execute_repeated_reverberation_schedule_intent",
    "hatchery_sliver_granted_replicate_specs",
    "hatchery_sliver_printed_replicate_spec",
    "hatchery_sliver_replicate_specs",
    "repeated_reverberation_cast_trigger_items",
    "repeated_reverberation_loyalty_trigger_items",
]
