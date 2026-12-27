"""Commit a direction change only on the trusted resolving original or a real copy."""
from collections.abc import Mapping
from dataclasses import dataclass

from ..compiler.extra_turn_templates import (
    TURN_REVERSAL_CAPABILITY, TURN_REVERSAL_OPERATION, turn_reversal_instruction,
)
from ..errors import GameRuleError
from ..turn_direction import ReverseTurnOrderIntent, checked_count
from .context import SemanticNodeError, semantic_source_context
from .intents import IntentPlan


@dataclass(frozen=True, slots=True)
class ReverseTurnOrderHandler:
    operation: str = TURN_REVERSAL_OPERATION
    handler_id: str = "generic.reverse-turn-order.v1"
    schema_version: int = 1
    family: str = TURN_REVERSAL_CAPABILITY
    rule_references: tuple[str, ...] = ("101.4", "117.3", "500.7", "602.2", "608.2")
    capability_dependencies: tuple[str, ...] = (TURN_REVERSAL_CAPABILITY,)

    def lower(self, effect, context):
        source = context.source
        if (not isinstance(effect, Mapping) or source is None or source.instruction_pointer != 0
                or type(source.stack_ref) is not str or not source.stack_ref
                or type(effect.get("version")) is not int or dict(effect) != turn_reversal_instruction()):
            raise SemanticNodeError("Expected one resolving turn reversal")
        intent = ReverseTurnOrderIntent(
            context.query.require_active_seat(context.actor), source.stack_ref,
            source.object_id, source.logical_object_id,
        )
        return IntentPlan(operation=self.operation, handler_id=self.handler_id, intents=(intent,))


def _paid_origin(state, item, card_ref, ability_id):
    """Require an earlier activation, even for a copy whose parent was removed."""
    ref = item.ref
    seen = {ref}
    for event in reversed(state.events):
        if event.turn_sequence != state.turn_sequence:
            break
        row = event.details
        if event.code == "turn.direction" and row.get("stack") == item.ref:
            return False
        if event.code == "stack.copy" and row.get("copy_stack") == ref:
            parent = row.get("source_stack")
            if type(parent) is not str or not parent or parent in seen or row.get("targets"):
                return False
            if ref == item.ref and (
                event.actor != item.controller or item.context.get("copied_from_stack") != parent
            ):
                return False
            seen.add(parent)
            ref = parent
        elif event.code == "stack.activate" and row.get("stack") == ref:
            original = ref == item.ref
            return (
                (not original or (
                    item.kind == "activated_ability" and event.actor == item.controller
                    and "copied_from_stack" not in item.context
                ))
                and row.get("from") == "battlefield"
                and type(ability_id) is str and bool(ability_id)
                and row.get("ability") == ability_id
                and tuple(event.changed_objects[:1]) == (item.source_object_id,)
                and type(row.get("source")) is str and bool(row["source"])
                # Tokens may have ceased to exist after payment. The activation
                # journal still names the exact paid object, even for a copy.
                and (card_ref is None or card_ref == row["source"])
                and not row.get("targets") and not row.get("modes")
            )
    return False


def commit_turn_reversal(host, intent):
    from ..rules.extra_turn_shapes import turn_reversal_runtime_dependencies
    from ..stack_resolution import shared_find_resolving_item

    if type(intent) is not ReverseTurnOrderIntent:
        raise GameRuleError("Unrecognized turn transition")
    state = host.state
    item = shared_find_resolving_item(
        host, intent.stack_ref, intent.actor, error_cls=GameRuleError, top_only=True,
        allowed_kinds=frozenset(("activated_ability", "activated_ability_copy")),
    )
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    source = semantic_source_context(item, state.cards)
    if (program is None or program.key != item.semantic_key
            or program.trust_level != "trusted" or not host.semantic_program_is_current_trusted(program)
            or not turn_reversal_runtime_dependencies(program)
            or item.stack_id != host._stable_runtime_id("stack", item.ref)
            or item.controller not in host.active_seats or item.targets or item.modes or item.x_value is not None
            or not item.source_object_id or item.context.get("targets_revalidated") is not True
            or (source.object_id, source.logical_object_id) != (intent.source_id, intent.source_logical_id)
            or "turn_reversal_committed" in item.context
            or not _paid_origin(state, item, source.card_ref, program.handlers[0]["ability"].get("ability_id"))):
        raise GameRuleError("Turn direction requires an unconsumed paid stack occurrence")

    # The outer stack transaction owns rollback including the event and receipt.
    count = checked_count(checked_count(state.turn_reversal_count) + 1)
    item.context["turn_reversal_committed"] = item.stack_id
    state.turn_reversal_count = count
    host._log(intent.actor, "turn.direction", "Turn order reversed.",
              {"stack": item.ref, "reversals": count}, importance=2)
