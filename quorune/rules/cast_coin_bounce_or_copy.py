"""Neutral owner for coin-flip cast triggers: lose bounces spell to owner's hand, win copies it.

CR 115.7, 400.7, 603.2, 608.2, 705.1, 707.10:
  "Whenever you cast an instant or sorcery spell, flip a coin. If you lose the
   flip, return that spell to its owner's hand. If you win the flip, copy that
   spell, and you may choose new targets for the copy."

Reuses strictly existing canonical owners and trusted capabilities (0 new
capability IDs):
- Coin flip: ``quorune.rules.random_selection.bind_coin_receipt`` / ``flip_fixed_coin``
- Spell copy LKI & retargeting: ``quorune.rules.event_spell_copy`` +
  ``quorune.selection.copy_targets`` + ``CopyStackItemIntent``
- Return spell to owner's hand: ``dispatch_remove_and_move_stack_item`` +
  ``pin_event_spell_copy_departure``

No card names, sets, collector numbers, or Oracle IDs appear in this module.
No ``oracle_text`` reads and no direct zone-field writes occur here.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError
from ..event_spell_copy_model import EVENT_SPELL_COPY_CONTEXT
from ..replacement.immutable import FrozenMap, thaw_value
from .announced_ability_copies import copy_prohibited
from .event_spell_copy import (
    capture_event_spell_copy_source,
    pin_event_spell_copy_departure,
    resolve_event_spell_copy_source,
)
from .random_selection import CoinDecision, bind_coin_receipt, flip_fixed_coin


OPERATION = "cast_coin_bounce_or_copy"
MECHANIC = "cast-coin-bounce-or-copy"
TEMPLATE = "cast-coin-bounce-or-copy-v1"
VERSION = 1

EVENT = "spell.cast"
ACTIVE_ZONE = "battlefield"
OUTCOME_FIELD = "cast_coin_bounce_or_copy_outcome"
EVENT_CODE = "spell.coin_bounce_or_copy"

CORE_MECHANICS: tuple[str, ...] = (
    MECHANIC,
    "cr-603-handling-triggered-abilities",
    "cr-115-targets",
)

# Strictly existing trusted capabilities across all profiles (0 new).
DEPENDENCIES: tuple[str, ...] = (
    "random.coin.target_spell_control_or_counter",
    "stack.copy.cast_event_spell",
    "target.revalidate_resolution",
    "trigger.effect.fixed_event",
    "trigger.event.normalized_spell_cast",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
    "zone.move.stack_spell_owner_hand",
    "zone.single_owner_move.fixed_destination",
)

_ALLOWED_EFFECT_KEYS = frozenset({
    "op",
    "schema_version",
    "stack",
    "controller",
    "retarget",
})


def expected_event_condition() -> dict[str, Any]:
    """Return the exact normalized spell-cast condition for instant/sorcery casts."""
    return {
        "all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "types", "op": "contains_any", "value": ["instant", "sorcery"]},
        ]
    }


def cast_coin_bounce_or_copy_effect() -> dict[str, Any]:
    """Build the closed unbound ``cast_coin_bounce_or_copy`` effect payload."""
    return {
        "op": OPERATION,
        "schema_version": VERSION,
        "stack": "$context.stack",
        "controller": "$controller",
        "retarget": True,
    }


def decode_cast_coin_bounce_or_copy_effect(effect: Mapping[str, Any]) -> dict[str, Any]:
    """Strictly validate an unbound ``cast_coin_bounce_or_copy`` instruction."""
    if not isinstance(effect, Mapping):
        raise ValueError("cast_coin_bounce_or_copy effect must be a mapping")
    if set(effect) != _ALLOWED_EFFECT_KEYS:
        raise ValueError("cast_coin_bounce_or_copy effect fields are malformed")
    if (
        effect.get("op") != OPERATION
        or type(effect.get("schema_version")) is not int
        or effect.get("schema_version") != VERSION
        or effect.get("stack") != "$context.stack"
        or effect.get("controller") != "$controller"
        or effect.get("retarget") is not True
    ):
        raise ValueError("cast_coin_bounce_or_copy requires its closed canonical fields")
    return dict(effect)


def cast_coin_bounce_or_copy_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return reused trusted capabilities iff node shape and mechanics match."""
    if cost_schema is not None or target_schema is not None:
        return ()
    if (
        not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or effects[0].get("op") != OPERATION
    ):
        return ()
    mechanics = set(mechanic_ids)
    if not set(CORE_MECHANICS).issubset(mechanics):
        return ()
    try:
        decode_cast_coin_bounce_or_copy_effect(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def cast_coin_bounce_or_copy_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return reused trusted capabilities for a compiled trigger program."""
    if program is None:
        return ()
    effects = getattr(program, "effects", ()) or ()
    if not any(isinstance(e, Mapping) and e.get("op") == OPERATION for e in effects):
        return ()
    if (
        getattr(program, "handlers", ())
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "target_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "event", None) != EVENT
        or getattr(program, "active_zone", None) != ACTIVE_ZONE
    ):
        raise ValueError("cast_coin_bounce_or_copy requires its closed spell.cast trigger")
    actual_cond = thaw_value(getattr(program, "event_condition", None))
    if FrozenMap(actual_cond or {}) != FrozenMap(expected_event_condition()):
        raise ValueError("cast_coin_bounce_or_copy event_condition mismatch")
    coverage = tuple(getattr(program, "coverage", ()) or ())
    required = cast_coin_bounce_or_copy_node_capabilities(
        effects=effects,
        target_schema=None,
        mechanic_ids=tuple(dict.fromkeys((*CORE_MECHANICS, *coverage))),
    )
    if not required:
        raise ValueError("cast_coin_bounce_or_copy program has an invalid shape")
    return required


def cast_coin_bounce_or_copy_program_dependencies(program: Any) -> tuple[str, ...]:
    """Alias matching ``zone_result_runtime_requirements`` conventions."""
    return cast_coin_bounce_or_copy_runtime_dependencies(program)


def capture_cast_coin_copy_context(
    host: Any,
    program: Any,
    event: str,
    context: Mapping[str, Any],
) -> dict[str, Any]:
    """Capture the cast spell's LKI snapshot at trigger time for departed-spell copies."""
    if event != EVENT or not context:
        return {}
    try:
        if not cast_coin_bounce_or_copy_runtime_dependencies(program):
            return {}
    except (TypeError, ValueError):
        return {}
    stack_ref = context.get("stack")
    target = next((item for item in host.state.stack if item.ref == stack_ref), None)
    if target is None or target.kind not in {"spell", "spell_copy"}:
        return {}
    source = capture_event_spell_copy_source(host, target)
    expected_incarnation = context.get("logical_object_id")
    if expected_incarnation is not None and source.logical_object_id != expected_incarnation:
        return {}
    return {EVENT_SPELL_COPY_CONTEXT: source.to_dict()}


def _find_stack_item(host: Any, stack_ref: Any) -> Any | None:
    if type(stack_ref) is not str or not stack_ref:
        return None
    return next((item for item in host.state.stack if item.ref == stack_ref), None)


def _resolve_copy_source(
    host: Any,
    *,
    stack_item: Any,
    target_stack_ref: str | None,
    expected_logical_object_id: str | None,
    raw_copy_source: Any,
) -> Any | None:
    if type(target_stack_ref) is not str or not target_stack_ref:
        return None
    if raw_copy_source is None and stack_item is not None:
        raw_copy_source = (getattr(stack_item, "context", None) or {}).get(EVENT_SPELL_COPY_CONTEXT)
    if raw_copy_source is not None:
        try:
            source = resolve_event_spell_copy_source(
                host,
                {"stack": target_stack_ref, "copy_source": thaw_value(raw_copy_source)},
            )
        except (TypeError, ValueError):
            source = None
        if source is not None:
            if (
                expected_logical_object_id is not None
                and source.logical_object_id != expected_logical_object_id
            ):
                return None
            return source
    live = _find_stack_item(host, target_stack_ref)
    if live is None or live.kind not in {"spell", "spell_copy"}:
        return None
    card = host.state.cards.get(live.card_object_id or "")
    if card is None or card.zone != "stack":
        return None
    if expected_logical_object_id is not None and card.logical_object_id != expected_logical_object_id:
        return None
    return capture_event_spell_copy_source(host, live)


def _extract_target_metadata(source_item: Any) -> tuple[dict[str, Any], dict[str, Any]]:
    item_ctx = getattr(source_item, "context", None) or {}
    raw_groups = item_ctx.get("target_groups")
    raw_snapshots = item_ctx.get("target_snapshots")
    groups = thaw_value(raw_groups) if isinstance(raw_groups, Mapping) else {}
    snapshots = thaw_value(raw_snapshots) if isinstance(raw_snapshots, Mapping) else {}
    return groups if isinstance(groups, dict) else {}, snapshots if isinstance(snapshots, dict) else {}


def _bounce_spell_to_owner_hand(
    host: Any,
    *,
    actor: str,
    target_stack_ref: str | None,
    expected_logical_object_id: str | None,
    reason: str,
    replacement_selections: Sequence[Any] = (),
) -> dict[str, Any]:
    target = _find_stack_item(host, target_stack_ref)
    if target is None or target.kind not in {"spell", "spell_copy"}:
        return {"branch": "bounce", "bounced": False, "reason": "spell_unavailable"}
    if target.kind == "spell_copy":
        # Copies cannot be returned to hand as cards; leave unaffected.
        return {"branch": "bounce", "bounced": False, "reason": "spell_is_copy"}
    card = host.state.cards.get(target.card_object_id or "")
    if card is None or card.zone != "stack" or card.object_kind != "card":
        return {"branch": "bounce", "bounced": False, "reason": "card_unavailable"}
    if expected_logical_object_id is not None and card.logical_object_id != expected_logical_object_id:
        return {"branch": "bounce", "bounced": False, "reason": "incarnation_mismatch"}
    # Preserve LKI for any other pending copy triggers before removing from stack.
    from .casting.beam_me_up import dispatch_remove_and_move_stack_item

    pin_event_spell_copy_departure(host, target)
    destination, moved = dispatch_remove_and_move_stack_item(
        host,
        target,
        "hand",
        reason=reason,
        semantic_events=True,
        replacement_selections=tuple(replacement_selections),
    )
    out = {
        "branch": "bounce",
        "bounced": True,
        "spell": target.ref,
        "card": moved.ref,
        "owner": moved.owner,
        "destination": destination,
    }
    host._log(
        actor,
        EVENT_CODE,
        f"{actor} lost the coin flip and returned {moved.ref} to {moved.owner}'s hand.",
        out,
        importance=2,
        changed_objects=[moved.object_id],
        changed_players=[actor, moved.owner],
    )
    return out


def resolve_cast_coin_bounce_or_copy(
    host: Any,
    *,
    actor: str,
    stack_item: Any | None = None,
    target_stack_ref: str | None = None,
    expected_logical_object_id: str | None = None,
    raw_copy_source: Any = None,
    branch: str | None = None,
    reason: str = OPERATION,
    replacement_selections: Sequence[Any] = (),
    coin: CoinDecision | None = None,
) -> dict[str, Any]:
    """Resolve the coin-flip bounce-or-copy outcome on the live host."""
    if type(actor) is not str or actor not in host.active_seats:
        raise GameRuleError(f"Actor {actor!r} is not an active seat")
    if branch is None:
        if stack_item is None:
            raise GameRuleError("cast_coin_bounce_or_copy requires its resolving trigger stack item")
        outcome = bind_coin_receipt(
            host,
            stack_item,
            OUTCOME_FIELD,
            sampler=flip_fixed_coin,
            decision=coin,
            scored=True,
            first_step=True,
        )
        if outcome.flipper_won is False:
            branch = "bounce"
        elif outcome.flipper_won is True:
            branch = "copy"
        else:
            return {"branch": "none", "bounced": False, "copied": False}
    elif stack_item is not None and OUTCOME_FIELD not in getattr(stack_item, "context", {}):
        raise GameRuleError("cast_coin_bounce_or_copy lost its committed coin-flip receipt")
    if branch == "bounce":
        return _bounce_spell_to_owner_hand(
            host,
            actor=actor,
            target_stack_ref=target_stack_ref,
            expected_logical_object_id=expected_logical_object_id,
            reason=reason,
            replacement_selections=replacement_selections,
        )
    if branch == "none":
        return {"branch": "none", "bounced": False, "copied": False}
    if branch != "copy":
        raise GameRuleError(f"Unsupported cast_coin_bounce_or_copy branch: {branch!r}")
    source = _resolve_copy_source(
        host,
        stack_item=stack_item,
        target_stack_ref=target_stack_ref,
        expected_logical_object_id=expected_logical_object_id,
        raw_copy_source=raw_copy_source,
    )
    if source is None:
        return {"branch": "copy", "copied": False, "reason": "source_unavailable"}
    source_item = source.item()
    if copy_prohibited(host, source_item):
        return {"branch": "copy", "copied": False, "reason": "copy_prohibited"}
    groups, snapshots = _extract_target_metadata(source_item)
    copied = host._copy_stack_item(
        controller=actor,
        target=source_item,
        targets=list(source_item.targets),
        target_groups=groups,
        reason=reason,
        target_snapshots=snapshots if snapshots else None,
        copiable_characteristics=thaw_value(source.characteristics),
    )
    out = {
        "branch": "copy",
        "copied": True,
        "source_spell": source_item.ref,
        "copy_spell": copied.ref,
    }
    host._log(
        actor,
        EVENT_CODE,
        f"{actor} won the coin flip and copied {source_item.ref} as {copied.ref}.",
        out,
        importance=2,
        changed_objects=[copied.card_object_id] if copied.card_object_id else [],
        changed_players=[actor],
    )
    return out


def execute_cast_coin_bounce_or_copy_effect(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    operation: str,
    reason: str,
) -> dict[str, Any]:
    """Runtime dispatch wrapper for ``damage_life_and_turns`` effect routing."""
    if operation != OPERATION:
        raise GameRuleError(f"Unsupported operation: {operation!r}")
    if not isinstance(effect, Mapping):
        raise GameRuleError("cast_coin_bounce_or_copy effect must be a mapping")
    stack_item = effect.get("stack_item")
    if stack_item is None and isinstance(effect.get("_trigger_stack_ref"), str):
        stack_item = _find_stack_item(host, effect["_trigger_stack_ref"])
    target_stack_ref = effect.get("target_stack_ref")
    if target_stack_ref is None and isinstance(effect.get("stack"), str) and not effect["stack"].startswith("$"):
        target_stack_ref = effect["stack"]
    replacement_selections = (
        effect.get("_replacement_selections")
        or effect.get("replacement_selections")
        or ()
    )
    return resolve_cast_coin_bounce_or_copy(
        host,
        actor=actor,
        stack_item=stack_item,
        target_stack_ref=target_stack_ref,
        expected_logical_object_id=effect.get("expected_logical_object_id"),
        raw_copy_source=effect.get("copy_source"),
        branch=effect.get("branch"),
        reason=reason,
        replacement_selections=replacement_selections,
    )


def bind_cast_coin_bounce_or_copy_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Adapter matching ``semantic_runtime.dispatch_extensions._BINDERS``."""
    if not isinstance(raw_effect, Mapping) or raw_effect.get("op") != OPERATION:
        return None
    bound = dict(raw_effect)
    ctx = getattr(item, "context", None) or {}
    target_stack_ref = ctx.get("stack")
    if isinstance(target_stack_ref, str) and target_stack_ref:
        bound["target_stack_ref"] = target_stack_ref
    logical_id = ctx.get("logical_object_id")
    if isinstance(logical_id, str) and logical_id:
        bound["expected_logical_object_id"] = logical_id
    raw_copy_source = ctx.get(EVENT_SPELL_COPY_CONTEXT)
    if isinstance(raw_copy_source, Mapping):
        bound["copy_source"] = thaw_value(raw_copy_source)
    elif isinstance(target_stack_ref, str) and target_stack_ref:
        live = _find_stack_item(host, target_stack_ref)
        if live is not None and live.kind in {"spell", "spell_copy"}:
            card = host.state.cards.get(live.card_object_id or "")
            if (
                card is not None
                and card.zone == "stack"
                and (not isinstance(logical_id, str) or card.logical_object_id == logical_id)
            ):
                bound["copy_source"] = capture_event_spell_copy_source(host, live).to_dict()
    bound["_trigger_stack_ref"] = getattr(item, "ref", "")
    return bound


def prepare_cast_coin_bounce_or_copy_choice(
    host: Any,
    effect: Mapping[str, Any],
    context: Any,
) -> Any:
    """Flip the coin on resolution; bounce automatically on loss, copy/retarget on win."""
    from ..selection.copy_targets import copy_target_public_schema
    from ..semantic_choices.model import (
        SemanticChoiceError,
        TargetAssignmentChoice,
        automatic_preparation,
        requested_preparation,
    )
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    if not isinstance(effect, Mapping) or effect.get("op") != OPERATION:
        raise SemanticChoiceError("cast_coin_bounce_or_copy effect must be a mapping")
    controller = (
        getattr(context, "stack_controller", None)
        or getattr(context, "controller", None)
        or getattr(context, "actor", None)
    )
    if type(controller) is not str or not controller:
        raise SemanticChoiceError("cast_coin_bounce_or_copy requires a stack_controller actor")
    trigger_stack_ref = str(
        getattr(context, "stack_ref", None) or effect.get("_trigger_stack_ref") or ""
    )
    trigger_item = _find_stack_item(host, trigger_stack_ref)
    if trigger_item is None:
        raise SemanticChoiceError("cast_coin_bounce_or_copy lost its resolving trigger on the stack")
    reason = str(getattr(context, "reason", None) or getattr(context, "stack_label", None) or OPERATION)
    target_stack_ref = effect.get("target_stack_ref")
    if target_stack_ref is None and isinstance(effect.get("stack"), str) and not effect["stack"].startswith("$"):
        target_stack_ref = effect["stack"]
    expected_logical_object_id = effect.get("expected_logical_object_id")
    raw_copy_source = effect.get("copy_source")

    outcome = bind_coin_receipt(
        host,
        trigger_item,
        OUTCOME_FIELD,
        sampler=flip_fixed_coin,
        decision=None,
        scored=True,
        first_step=True,
    )
    if outcome.flipper_won is None:
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            reason="coin flip had no winning or losing outcome",
        )
    if outcome.flipper_won is False:
        payload: dict[str, Any] = {
            "op": OPERATION,
            "branch": "bounce",
            "target_stack_ref": target_stack_ref,
            "expected_logical_object_id": expected_logical_object_id,
            "_trigger_stack_ref": trigger_stack_ref,
        }
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intents=(
                DomainEffectIntent(
                    actor=controller,
                    operation=OPERATION,
                    effect=FrozenMap(payload),
                    reason=reason,
                ),
            ),
            reason="coin flip lost; returning spell to owner's hand",
        )

    source = _resolve_copy_source(
        host,
        stack_item=trigger_item,
        target_stack_ref=target_stack_ref,
        expected_logical_object_id=expected_logical_object_id,
        raw_copy_source=raw_copy_source,
    )
    if source is None:
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            reason="coin flip won but spell copy source is unavailable",
        )
    source_item = source.item()
    if copy_prohibited(host, source_item):
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            reason="coin flip won but spell cannot be copied",
        )
    groups, snapshots = _extract_target_metadata(source_item)
    schema = thaw_value(source.target_schema) if source.target_schema is not None else None
    if not source_item.targets or not isinstance(schema, Mapping):
        from ..semantic_runtime.intents import CopyStackItemIntent

        intent = CopyStackItemIntent(
            actor=controller,
            controller=controller,
            target_stack_ref=source_item.ref,
            targets=tuple(str(t) for t in source_item.targets if t is not None),
            target_groups=FrozenMap(groups),
            reason=reason,
            target_snapshots=FrozenMap(snapshots) if snapshots else None,
            copy_source=FrozenMap(source.to_dict()),
        )
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intents=(intent,),
            reason="coin flip won; copying untargeted spell",
        )

    try:
        public_schema = copy_target_public_schema(
            host,
            controller,
            schema,
            source_item.modes,
            source_item.targets,
            groups,
            source_item.ref,
            original_snapshots=snapshots if snapshots else None,
        )
    except (GameRuleError, TypeError, ValueError):
        # Original targets may have become illegal/departed; copy with retained targets.
        from ..semantic_runtime.intents import CopyStackItemIntent

        intent = CopyStackItemIntent(
            actor=controller,
            controller=controller,
            target_stack_ref=source_item.ref,
            targets=tuple(str(t) for t in source_item.targets if t is not None),
            target_groups=FrozenMap(groups),
            reason=reason,
            target_snapshots=FrozenMap(snapshots) if snapshots else None,
            copy_source=FrozenMap(source.to_dict()),
        )
        return automatic_preparation(
            continuation_effect=FrozenMap(effect),
            intents=(intent,),
            reason="coin flip won; copying spell with retained original targets",
        )

    defaults = tuple(str(t) for t in source_item.targets if t is not None)
    continuation_effect = FrozenMap({
        **dict(effect),
        "copy_source": source.to_dict(),
        "target_stack_ref": source_item.ref,
        "expected_logical_object_id": source.logical_object_id,
        "_target_schema": schema,
        "_default_targets": defaults,
        "_default_target_groups": groups,
        "_default_target_snapshots": snapshots,
        "_choice_actor": controller,
        "_reason": reason,
        "_trigger_stack_ref": trigger_stack_ref,
    })
    return requested_preparation(
        prompt="Coin flip won! Choose new targets for the copy, or keep the original targets.",
        choice=TargetAssignmentChoice(
            target_schema=FrozenMap(public_schema),
            default_targets=defaults,
            optional=True,
            may_retain_each_default=True,
        ),
        public_context=FrozenMap({
            "stack": trigger_stack_ref,
            "operation": OPERATION,
            "target_stack": source_item.ref,
            "default_targets": defaults,
            "target_schema": public_schema,
            "default_target_groups": groups,
        }),
        continuation_effect=continuation_effect,
    )


def complete_cast_coin_bounce_or_copy_choice(
    host: Any,
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate optional new targets for the winning-flip spell copy."""
    from ..selection.copy_targets import prepare_copy_targets
    from ..semantic_choices.model import SemanticChoiceError, intent_completion
    from ..semantic_runtime.intents import CopyStackItemIntent

    if not isinstance(response, Mapping):
        raise SemanticChoiceError("Response must be a mapping")
    if set(response) - {"action", "action_id", "choice_schema", "targets"}:
        raise SemanticChoiceError("Only targets may be submitted for this spell copy")
    effect = continuation.effect
    actor = effect.get("_choice_actor")
    if type(actor) is not str or actor not in host.active_seats:
        raise SemanticChoiceError("Invalid spell copy controller")
    target_stack_ref = effect.get("target_stack_ref")
    raw_copy_source = effect.get("copy_source")
    if raw_copy_source is None:
        raise SemanticChoiceError("Missing bound spell copy source")
    source = resolve_event_spell_copy_source(
        host,
        {"stack": target_stack_ref, "copy_source": thaw_value(raw_copy_source)},
    )
    if source is None:
        raise SemanticChoiceError("Bound spell copy source is unavailable")
    source_item = source.item()
    schema = thaw_value(effect.get("_target_schema"))
    defaults = tuple(str(t) for t in effect.get("_default_targets", ()))
    orig_groups = thaw_value(effect.get("_default_target_groups") or {})
    orig_snapshots = thaw_value(effect.get("_default_target_snapshots") or {})
    submitted = response.get("targets")
    try:
        prepared = prepare_copy_targets(
            host,
            actor=actor,
            schema=schema,
            modes=source_item.modes,
            source_ref=source_item.ref,
            original_targets=defaults,
            original_groups=orig_groups,
            original_snapshots=orig_snapshots,
            submitted=submitted,
            record_optimization=False,
        )
    except (GameRuleError, TypeError, ValueError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    intent = CopyStackItemIntent(
        actor=actor,
        controller=actor,
        target_stack_ref=source_item.ref,
        targets=prepared.targets,
        target_groups=prepared.groups,
        reason=str(effect.get("_reason") or OPERATION),
        target_snapshots=prepared.snapshots if prepared.snapshots else None,
        copy_source=FrozenMap(source.to_dict()),
    )
    return intent_completion(intent=intent)


@dataclass(frozen=True, slots=True)
class CastCoinBounceOrCopyChoiceHandler:
    operation: str = OPERATION
    handler_id: str = "choice.cast_coin_bounce_or_copy.v1"
    schema_version: int = VERSION
    rule_references: tuple[str, ...] = ("CR 115.7", "CR 400.7", "CR 603.2", "CR 608.2", "CR 705.1", "CR 707.10")
    capability_dependencies: tuple[str, ...] = DEPENDENCIES
    continuation_fields: tuple[str, ...] = (
        "op",
        "schema_version",
        "stack",
        "controller",
        "retarget",
        "copy_source",
        "target_stack_ref",
        "expected_logical_object_id",
        "_target_schema",
        "_default_targets",
        "_default_target_groups",
        "_default_target_snapshots",
        "_choice_actor",
        "_reason",
        "_trigger_stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "stack",
        "operation",
        "target_stack",
        "default_targets",
        "target_schema",
        "default_target_groups",
    )
    mutation_path: tuple[str, ...] = (
        "bind_coin_receipt",
        "DomainEffectIntent",
        "CopyStackItemIntent",
        "dispatch_remove_and_move_stack_item",
    )
    replay_fixture: str = "cast-coin-bounce-or-copy"
    test_modules: tuple[str, ...] = ("tests.test_cast_coin_bounce_or_copy_e2e",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> Any:
        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        return prepare_cast_coin_bounce_or_copy_choice(host, clean, context)

    def complete_with_host(
        self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any
    ) -> Any:
        return complete_cast_coin_bounce_or_copy_choice(host, continuation, response, query)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..semantic_choices.context import shared_host_from_context_29cd3880
        from ..semantic_choices.model import SemanticChoiceError

        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError("cast_coin_bounce_or_copy choice requires a live host context")
        return self.prepare_with_host(host, effect, context)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        from ..semantic_choices.model import SemanticChoiceError

        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError("cast_coin_bounce_or_copy choice requires a live host context")
        return self.complete_with_host(host, continuation, response, query)


OPS: frozenset[str] = frozenset({OPERATION})
INTENT_TYPES: tuple[type, ...] = ()
CHOICE_HANDLERS: tuple[Any, ...] = (CastCoinBounceOrCopyChoiceHandler(),)


def execute_cast_coin_bounce_or_copy_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    """Unused placeholder: handler emits canonical ``DomainEffectIntent`` / ``CopyStackItemIntent``."""
    raise TypeError(f"Unexpected extension intent for {OPERATION!r}: {type(intent).__name__}")


__all__ = [
    "ACTIVE_ZONE",
    "CHOICE_HANDLERS",
    "CORE_MECHANICS",
    "CastCoinBounceOrCopyChoiceHandler",
    "DEPENDENCIES",
    "EVENT",
    "EVENT_CODE",
    "INTENT_TYPES",
    "MECHANIC",
    "OPERATION",
    "OPS",
    "OUTCOME_FIELD",
    "TEMPLATE",
    "VERSION",
    "bind_cast_coin_bounce_or_copy_effect",
    "capture_cast_coin_copy_context",
    "cast_coin_bounce_or_copy_effect",
    "cast_coin_bounce_or_copy_node_capabilities",
    "cast_coin_bounce_or_copy_program_dependencies",
    "cast_coin_bounce_or_copy_runtime_dependencies",
    "complete_cast_coin_bounce_or_copy_choice",
    "decode_cast_coin_bounce_or_copy_effect",
    "execute_cast_coin_bounce_or_copy_effect",
    "execute_cast_coin_bounce_or_copy_intent",
    "expected_event_condition",
    "prepare_cast_coin_bounce_or_copy_choice",
    "resolve_cast_coin_bounce_or_copy",
]
