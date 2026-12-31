"""Neutral CR 603.7 / CR 606 / CR 707.10 runtime for copying the next loyalty ability.

Matches:
    "Whenever this creature deals combat damage to a player or planeswalker,
     copy the next loyalty ability you activate this turn when you activate it.
     You may choose new targets for the copy."

Reuses existing trusted capabilities only (0 new capabilities):
- trigger.event.normalized_damage
- trigger.effect.fixed_event
- trigger.placement.apnap
- target.revalidate_resolution
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import copy
from dataclasses import dataclass
import re
from typing import Any

from ..entity_models import DelayedTrigger, StackItem
from ..replacement.immutable import FrozenMap, freeze_value, thaw_value


FIELD = "next_loyalty_ability_copy_version"
VERSION = 1

SCHEDULE_OPERATION = "schedule_next_loyalty_ability_copy"
RESOLVE_OPERATION = "resolve_next_loyalty_ability_copy"

TEMPLATE_ID = "source-combat-damage-next-loyalty-copy-v1"
MECHANIC = "source-combat-damage-next-loyalty-copy"

DELAYED_EVENT_KIND = "ability.loyalty.next_activated_copy"
SNAPSHOT_CONTEXT = "next_loyalty_ability_copy_snapshot"
LEGAL_RETARGETS_CONTEXT = "next_loyalty_ability_copy_legal_retargets"

RESOLVE_HANDLER_ID = "choice.next-loyalty-ability-copy.v1"

DEPENDENCIES: tuple[str, ...] = (
    "trigger.event.normalized_damage",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "target.revalidate_resolution",
)

_EXPECTED_BODY = (
    "copy the next loyalty ability you activate this turn when you activate it. "
    "you may choose new targets for the copy."
)
_ALLOWED_SCHEDULE_KEYS = frozenset({"op", FIELD, "copy_count"})
_ALLOWED_RESOLVE_KEYS = frozenset({"op", FIELD, "copy_count"})


def source_combat_damage_player_or_planeswalker_condition() -> dict[str, Any]:
    """Return the normalized condition for self combat damage to a player or planeswalker."""
    return {
        "all": [
            {"field": "source", "op": "eq", "value": "$source.ref"},
            {"field": "combat", "op": "truthy", "value": True},
            {
                "any": [
                    {"field": "target_kind", "op": "eq", "value": "player"},
                    {
                        "all": [
                            {"field": "target_kind", "op": "eq", "value": "permanent"},
                            {"field": "target_types", "op": "contains_any", "value": ["planeswalker"]},
                        ]
                    },
                ]
            },
        ]
    }


def _normalize_body(body: str) -> str:
    return re.sub(r"\s+", " ", body.strip()).casefold()


def next_loyalty_ability_copy_result(binding: Any, body: str):
    """Compile the exact combat-damage-triggered delayed loyalty-copy instruction."""
    if (
        (binding.event.value, binding.variant, binding.active_zone)
        != ("damage.dealt", "source_combat_damage_player_or_planeswalker", "battlefield")
        or body != binding.body
        or binding.event_condition != source_combat_damage_player_or_planeswalker_condition()
        or _normalize_body(body) != _EXPECTED_BODY
    ):
        return None
    effect = {
        "op": SCHEDULE_OPERATION,
        FIELD: VERSION,
        "copy_count": 1,
    }
    return TEMPLATE_ID, (effect,), None, (MECHANIC,)


def next_loyalty_ability_copy_node_capabilities(*, effects, target_schema, cost_schema) -> tuple[str, ...]:
    """Validate the closed schedule effect shape and return reused trusted capabilities."""
    if cost_schema is not None or target_schema is not None or len(effects) != 1:
        return ()
    effect = effects[0]
    if not isinstance(effect, Mapping):
        return ()
    if set(effect) != _ALLOWED_SCHEDULE_KEYS:
        return ()
    if (
        effect.get("op") != SCHEDULE_OPERATION
        or type(effect.get(FIELD)) is not int
        or effect.get(FIELD) != VERSION
        or type(effect.get("copy_count")) is not int
        or effect.get("copy_count") != 1
    ):
        return ()
    return DEPENDENCIES


def _require_current_resolving_item(host: Any, stack_ref: str | None, context_label: str) -> StackItem:
    stack = list(getattr(getattr(host, "state", None), "stack", ()))
    matches = [
        item for item in stack
        if item.context.get("currently_resolving") is True
        and (stack_ref is None or item.ref == stack_ref)
    ]
    if len(matches) != 1:
        raise ValueError(f"{context_label} requires its unique currently resolving stack item")
    return matches[0]


def _legal_retarget_candidates(
    host: Any,
    controller: str,
    target_schema: Mapping[str, Any] | None,
    snapshot: Mapping[str, Any],
    *,
    source_object_id: str | None,
) -> tuple[str, ...]:
    orig_targets = [str(t) for t in (snapshot.get("targets") or ())]
    if len(orig_targets) != 1 or not isinstance(target_schema, Mapping):
        return ()
    if callable(getattr(host, "_public_target_schema", None)):
        acting_source = (
            host.state.cards.get(source_object_id)
            if source_object_id
            else None
        )
        source_ref = getattr(acting_source, "ref", None) if acting_source is not None else None
        try:
            public_schema = host._public_target_schema(
                controller,
                copy.deepcopy(dict(target_schema)),
                acting_source=acting_source,
                source_ref=source_ref,
            )
        except (KeyError, TypeError, ValueError):
            public_schema = None
        if isinstance(public_schema, Mapping) and "legal_refs" in public_schema:
            return tuple(sorted({str(ref) for ref in (public_schema.get("legal_refs") or ())}))
    from ..semantic_runtime.mana_casting_07_runtime import legal_retarget_candidates_for_snapshot

    return legal_retarget_candidates_for_snapshot(host, snapshot, controller)


def schedule_next_loyalty_ability_copy(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str = "",
) -> dict[str, Any]:
    """Create a one-shot end-of-turn DelayedTrigger for the next loyalty ability activation."""
    del reason
    if operation != SCHEDULE_OPERATION:
        raise ValueError(f"Unsupported operation {operation!r} for next loyalty ability copy")
    if (
        effect.get(FIELD) != VERSION
        or type(effect.get("copy_count")) is not int
        or effect.get("copy_count") != 1
    ):
        raise ValueError("Malformed next loyalty ability copy schedule effect")

    from ..trigger_processing import DelayedTriggerOrigin

    stack_ref = effect.get("stack_ref") or getattr(effect.get("stack_item"), "ref", None)
    item = _require_current_resolving_item(host, stack_ref, "Next loyalty ability copy schedule")
    if item.controller != actor:
        raise ValueError("Next loyalty ability copy schedule controller mismatch")

    origin = DelayedTriggerOrigin.resolving(item)
    state = host.state
    turn_seq = int(getattr(state, "turn_sequence", 0))
    copy_count = int(effect["copy_count"])
    ref = host._next_ref("DT")
    trigger_id = host._stable_runtime_id("delayed_trigger", ref)
    trigger = DelayedTrigger(
        trigger_id=trigger_id,
        ref=ref,
        controller=origin.controller,
        label="Copy next loyalty ability activated this turn",
        source_object_id=origin.object_id,
        source_logical_object_id=origin.logical_id,
        event_kind=DELAYED_EVENT_KIND,
        condition={
            FIELD: VERSION,
            "copy_count": copy_count,
        },
        stack_template={
            "label": "Copy next loyalty ability",
            "context": {
                "dynamic_effects": [
                    {
                        "op": RESOLVE_OPERATION,
                        FIELD: VERSION,
                        "copy_count": copy_count,
                    }
                ],
            },
        },
        once=True,
        created_turn_sequence=turn_seq,
        expires_turn_sequence=turn_seq,
        active=True,
    )
    state.delayed_triggers.append(trigger)
    from ..semantic_runtime.event_logging import emit_log_event

    emit_log_event(
        host,
        "delayed_trigger.created",
        f"{origin.controller} scheduled a delayed trigger ({ref}) to copy their next loyalty ability this turn.",
        {
            "trigger_ref": ref,
            "event_kind": DELAYED_EVENT_KIND,
            "copy_count": copy_count,
            "expires_turn_sequence": turn_seq,
        },
        actor=origin.controller,
        importance=2,
    )
    return {"delayed_trigger_ref": ref, "copy_count": copy_count}


def _active_next_loyalty_copy_triggers(host: Any, controller: str) -> list[DelayedTrigger]:
    state = host.state
    turn_seq = int(getattr(state, "turn_sequence", 0))
    return [
        dt
        for dt in state.delayed_triggers
        if dt.active
        and dt.event_kind == DELAYED_EVENT_KIND
        and dt.controller == controller
        and (dt.expires_turn_sequence is None or turn_seq <= dt.expires_turn_sequence)
    ]


def enqueue_next_loyalty_copy_triggers(host: Any, item: StackItem, ability: Any) -> list[StackItem]:
    """Consume active one-shot loyalty copy delayed triggers and enqueue trigger items on the stack."""
    if item is None or getattr(item, "kind", None) != "activated_ability":
        return []
    if getattr(ability, "loyalty_delta", None) is None and not getattr(ability, "loyalty_x", False):
        return []
    context = getattr(item, "context", None) or {}
    if context.get("copied_from_stack") or context.get("is_copy") is True:
        return []

    pending = _active_next_loyalty_copy_triggers(host, str(item.controller))
    if not pending:
        return []

    from ..semantic_runtime.mana_casting_07_runtime import _capture_stack_copy_snapshot
    from ..trigger_processing import enqueue_trigger_batch

    snapshot = _capture_stack_copy_snapshot(host, item)
    raw_schema = snapshot.get("target_schema")
    triggers: list[StackItem] = []
    for dt in pending:
        dt.active = False
        copy_count = int(dt.condition.get("copy_count", 1))
        legal_retargets = _legal_retarget_candidates(
            host,
            dt.controller,
            raw_schema if isinstance(raw_schema, Mapping) else None,
            snapshot,
            source_object_id=item.source_object_id,
        )
        trig_ref = host._next_ref("S")
        triggers.append(
            StackItem(
                stack_id=host._stable_runtime_id("stack", trig_ref),
                ref=trig_ref,
                kind="triggered_ability",
                controller=dt.controller,
                label=f"Copy {item.label}",
                card_object_id=None,
                source_object_id=dt.source_object_id,
                semantic_key=None,
                visibility=list(host.seats),
                context={
                    "event": DELAYED_EVENT_KIND,
                    "delayed_trigger_ref": dt.ref,
                    "source_logical_object_id": dt.source_logical_object_id,
                    "source_stack": str(item.ref),
                    SNAPSHOT_CONTEXT: copy.deepcopy(snapshot),
                    LEGAL_RETARGETS_CONTEXT: list(legal_retargets),
                    "dynamic_effects": [
                        {
                            "op": RESOLVE_OPERATION,
                            FIELD: VERSION,
                            "copy_count": copy_count,
                        }
                    ],
                },
            )
        )
    enqueue_trigger_batch(host, triggers)
    return triggers


def bind_resolve_next_loyalty_copy(
    host: Any,
    item: StackItem,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind the captured loyalty-ability snapshot and legal retarget candidates for resolution."""
    if "_snapshot" in raw_effect and "_actor" in raw_effect and "_stack_ref" in raw_effect:
        return dict(raw_effect)
    context = getattr(item, "context", None) or {}
    snap = context.get(SNAPSHOT_CONTEXT)
    if not isinstance(snap, Mapping):
        raise ValueError("Delayed loyalty copy trigger is missing its captured ability snapshot")
    copy_count = int(raw_effect.get("copy_count", 1))
    legal = tuple(str(ref) for ref in (context.get(LEGAL_RETARGETS_CONTEXT) or ()))
    if not legal and len(snap.get("targets") or ()) == 1:
        raw_schema = snap.get("target_schema")
        legal = _legal_retarget_candidates(
            host,
            str(item.controller),
            raw_schema if isinstance(raw_schema, Mapping) else None,
            snap,
            source_object_id=snap.get("source_object_id"),
        )
    return {
        **dict(raw_effect),
        "_actor": str(item.controller),
        "_stack_ref": str(item.ref),
        "_copy_count": copy_count,
        "_snapshot": freeze_value(dict(snap)),
        "_legal_retargets": list(legal),
    }


def _copy_ability_from_snapshot(
    host: Any,
    snap: Mapping[str, Any],
    *,
    actor: str,
    chosen_targets: list[str],
    reason: str,
) -> StackItem:
    from ..selection import copy_targets as copy_target_selection

    orig_targets = [str(t) for t in (snap.get("targets") or ())]
    orig_groups = {
        str(k): [str(v) for v in vals]
        for k, vals in dict(snap.get("target_groups") or {}).items()
    }
    if orig_groups and len(orig_targets) == 1 and len(chosen_targets) == 1:
        new_groups = {
            k: [chosen_targets[0] if v == orig_targets[0] else v for v in vals]
            for k, vals in orig_groups.items()
        }
    else:
        new_groups = copy.deepcopy(orig_groups)

    source_stack_ref = str(snap.get("stack_ref") or "")
    live_target = next((s for s in host.state.stack if s.ref == source_stack_ref), None)
    if live_target is not None:
        return host._copy_stack_item(
            controller=actor,
            target=live_target,
            targets=chosen_targets,
            target_groups=new_groups,
            reason=reason,
        )

    # Original left the stack (e.g. countered): build the copy from the LKI snapshot (CR 707.10).
    orig_context = copy.deepcopy(dict(snap.get("context") or {}))
    orig_item = StackItem(
        stack_id=host._stable_runtime_id("stack", source_stack_ref or "lki"),
        ref=source_stack_ref,
        kind=str(snap.get("kind") or "activated_ability"),
        controller=str(snap.get("controller") or actor),
        label=str(snap.get("label") or "Loyalty ability"),
        card_object_id=None,
        source_object_id=snap.get("source_object_id"),
        semantic_key=snap.get("semantic_key"),
        targets=list(orig_targets),
        modes=copy.deepcopy(list(snap.get("modes") or ())),
        x_value=snap.get("x_value"),
        chosen_face=snap.get("chosen_face"),
        notes=snap.get("notes"),
        default_destination=snap.get("default_destination"),
        visibility=list(host.seats),
        referred_object_ids=copy.deepcopy(list(snap.get("referred_object_ids") or ())),
        context=orig_context,
    )
    ref = host._next_ref("S")
    target_snapshots = {
        str(t): host._target_snapshot(str(t)) for t in chosen_targets
    }
    copy_context = copy_target_selection.stack_copy_context(
        orig_item,
        new_groups,
        target_snapshots,
        permanent_spell=False,
        characteristics={},
    )
    copy_context["is_copy"] = True
    copy_context["was_cast"] = False
    copied = StackItem(
        stack_id=host._stable_runtime_id("stack", ref),
        ref=ref,
        kind="activated_ability",
        controller=actor,
        label=f"{orig_item.label} copy",
        card_object_id=None,
        source_object_id=orig_item.source_object_id,
        semantic_key=orig_item.semantic_key,
        targets=list(chosen_targets),
        modes=list(orig_item.modes),
        x_value=orig_item.x_value,
        chosen_face=orig_item.chosen_face,
        notes=orig_item.notes,
        default_destination=orig_item.default_destination,
        visibility=list(host.seats),
        referred_object_ids=list(orig_item.referred_object_ids),
        context=copy_context,
    )
    host.state.stack.append(copied)
    host._log(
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
    return copied


def resolve_next_loyalty_ability_copy(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str = "",
) -> dict[str, Any]:
    """Create the loyalty-ability copy on top of the stack, preserving X and optional retarget."""
    if operation != RESOLVE_OPERATION:
        raise ValueError(f"Unsupported operation {operation!r} for loyalty ability copy resolution")
    if effect.get(FIELD) != VERSION:
        raise ValueError("Malformed loyalty ability copy resolution effect")
    copy_count = int(effect.get("_copy_count", effect.get("copy_count", 1)))
    if copy_count != 1:
        raise ValueError("Unsupported loyalty ability copy count")
    stack_ref = effect.get("_stack_ref")
    item = _require_current_resolving_item(host, stack_ref, "Next loyalty ability copy")
    if item.controller != actor:
        raise ValueError("Next loyalty ability copy controller mismatch")

    raw_snap = effect.get("_snapshot")
    if not isinstance(raw_snap, Mapping):
        raise ValueError("Next loyalty ability copy is missing its captured snapshot")
    snap = thaw_value(raw_snap)
    orig_targets = [str(t) for t in (snap.get("targets") or ())]
    chosen_raw = effect.get("_chosen_target")

    if len(orig_targets) == 1 and chosen_raw is not None:
        chosen_target = str(chosen_raw)
        if chosen_target != orig_targets[0]:
            raw_schema = snap.get("target_schema")
            live_legal = _legal_retarget_candidates(
                host,
                actor,
                raw_schema if isinstance(raw_schema, Mapping) else None,
                snap,
                source_object_id=snap.get("source_object_id"),
            )
            if chosen_target not in set(live_legal):
                raise ValueError(
                    f"Illegal new target {chosen_target!r} for loyalty ability copy"
                )
        chosen_targets = [chosen_target]
    else:
        chosen_targets = list(orig_targets)

    copied = _copy_ability_from_snapshot(
        host,
        snap,
        actor=actor,
        chosen_targets=chosen_targets,
        reason=reason or "Copied next loyalty ability",
    )
    return {"copy_stack_ref": copied.ref, "targets": list(copied.targets), "x_value": copied.x_value}


def _unpack_choice_state(
    effect: Mapping[str, Any],
) -> tuple[str, str, dict[str, Any], tuple[str, ...]]:
    from ..semantic_choices.model import SemanticChoiceError

    if effect.get(FIELD) != VERSION:
        raise SemanticChoiceError("Next loyalty ability copy effect version is invalid")
    actor = effect.get("_actor")
    stack_ref = effect.get("_stack_ref")
    raw_snap = effect.get("_snapshot")
    if (
        type(actor) is not str
        or not actor
        or type(stack_ref) is not str
        or not stack_ref
        or not isinstance(raw_snap, Mapping)
    ):
        raise SemanticChoiceError("Next loyalty ability copy effect is malformed")
    snap = thaw_value(raw_snap)
    legal = tuple(str(ref) for ref in (effect.get("_legal_retargets") or ()))
    return actor, stack_ref, snap, legal


@dataclass(frozen=True, slots=True)
class ResolveNextLoyaltyCopyChoiceHandler:
    operation: str = RESOLVE_OPERATION
    handler_id: str = RESOLVE_HANDLER_ID
    schema_version: int = 1
    family: str = "stack.copy"
    event: str = "resolve"
    rule_references: tuple[str, ...] = ("603.7", "606", "707.10", "707.10c")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    requires_round_responder: bool = False

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ):
        from ..semantic_choices.model import (
            AutoContinue,
            ScalarChoice,
            SemanticChoicePreparation,
            SemanticChoiceRequest,
        )

        del context
        actor, stack_ref, snap, legal = _unpack_choice_state(effect)
        continuation = FrozenMap(dict(effect))
        orig_targets = tuple(str(t) for t in (snap.get("targets") or ()))
        if len(orig_targets) != 1 or not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                auto_continue=AutoContinue(reason="no_retarget_choice_needed"),
            )
        orig_target = orig_targets[0]
        alternates = [cand for cand in legal if cand != orig_target]
        if not alternates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                auto_continue=AutoContinue(reason="no_alternate_retarget_available"),
            )
        options = (orig_target, *alternates)
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"Choose a new target for the copy of {snap.get('label') or 'loyalty ability'} "
                    f"(or keep {orig_target})."
                ),
                choice=ScalarChoice(
                    field_name="target",
                    legal_values=options,
                    optional=True,
                ),
                public_context=FrozenMap({
                    "stack_ref": stack_ref,
                    "original_target": orig_target,
                    "actor": actor,
                }),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any] | None,
        query: Any,
    ):
        from ..semantic_choices.model import SemanticChoiceError, intent_completion
        from ..semantic_runtime.domain_intent import DomainEffectIntent

        del query
        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        actor, stack_ref, snap, legal = _unpack_choice_state(effect)
        orig_targets = tuple(str(t) for t in (snap.get("targets") or ()))
        chosen_target: str | None = None
        if len(orig_targets) == 1:
            orig_target = orig_targets[0]
            allowed = {orig_target, *legal}
            raw_choice = (response or {}).get("target", orig_target)
            chosen_target = str(raw_choice) if raw_choice is not None else orig_target
            if chosen_target not in allowed:
                raise SemanticChoiceError(
                    f"Illegal target {chosen_target!r} selected for loyalty ability copy"
                )
        payload: dict[str, Any] = {
            "op": RESOLVE_OPERATION,
            FIELD: VERSION,
            "copy_count": int(effect.get("_copy_count", 1)),
            "_actor": actor,
            "_stack_ref": stack_ref,
            "_copy_count": int(effect.get("_copy_count", 1)),
            "_snapshot": effect["_snapshot"],
        }
        if chosen_target is not None:
            payload["_chosen_target"] = chosen_target
        return intent_completion(
            intent=DomainEffectIntent(
                actor=actor,
                operation=RESOLVE_OPERATION,
                effect=FrozenMap(payload),
                reason="Copied next loyalty ability",
            ),
        )


__all__ = [
    "DELAYED_EVENT_KIND",
    "DEPENDENCIES",
    "FIELD",
    "MECHANIC",
    "RESOLVE_HANDLER_ID",
    "RESOLVE_OPERATION",
    "ResolveNextLoyaltyCopyChoiceHandler",
    "SCHEDULE_OPERATION",
    "SNAPSHOT_CONTEXT",
    "TEMPLATE_ID",
    "VERSION",
    "bind_resolve_next_loyalty_copy",
    "enqueue_next_loyalty_copy_triggers",
    "next_loyalty_ability_copy_node_capabilities",
    "next_loyalty_ability_copy_result",
    "resolve_next_loyalty_ability_copy",
    "schedule_next_loyalty_ability_copy",
    "source_combat_damage_player_or_planeswalker_condition",
]
