"""Bind the controller and permanent incarnation to a resolving native effect."""

from ..damage import recipient_snapshot
from ..damage_modifier_state import DamageSubject
from ..errors import GameRuleError
from ..rules.controller_damage_redirection import (
    CHOSEN, CHOICE_FIELD, DESTINATION_TYPES, REDIRECTION_FIELD, TARGETED, redirection_program_dependencies,
)
from ..semantic_runtime.context import semantic_source_context
from ..semantic_runtime.values import resolve_semantic_value
from .damage_modifiers import (
    _damage_subject,
    _redirection_instruction_fields,
    _trusted_redirection_program,
    _validated_redirection_stack_item,
)


def controller_damage_redirection_subjects(host, effect, *, actor):
    destination_kind = effect[REDIRECTION_FIELD]
    chosen = destination_kind == CHOSEN
    expected = {"op", REDIRECTION_FIELD, "source", "destination", "consume_on_application"}
    if chosen:
        expected.add("destination_incarnation")
    if (
        not isinstance(destination_kind, str) or destination_kind not in DESTINATION_TYPES
        or set(_redirection_instruction_fields(effect)) != expected
        or effect["consume_on_application"] is not False
    ):
        raise GameRuleError("Controller damage redirection requires its complete bound instruction")
    kinds = {"spell", "spell_copy"} if chosen or destination_kind == TARGETED else {"triggered_ability"}
    source, item = _validated_redirection_stack_item(
        host,
        effect,
        actor=actor,
        allowed_kinds=kinds,
        require_active_seat=True,
        error_message="Controller damage redirection requires its own resolving controller",
    )
    if (
        resolve_semantic_value(host, "$source", item) != effect["source"]
        or semantic_source_context(item, host.state.cards).to_dict() != source.to_dict()
    ):
        raise GameRuleError("Controller damage redirection requires its own resolving controller")
    program = _trusted_redirection_program(
        host,
        item,
        dependency_check=redirection_program_dependencies,
        error_message="Controller damage redirection requires its own trusted effect",
    )
    if (
        (CHOICE_FIELD in program.effects[0]) != chosen
        or not chosen and program.effects[0].get(REDIRECTION_FIELD) != destination_kind
    ):
        raise GameRuleError("Controller damage redirection requires its own trusted effect")
    ref = effect["destination"]
    if not chosen and ref != resolve_semantic_value(host, program.effects[0]["destination"], item):
        raise GameRuleError("Controller damage redirection lost its bound permanent")
    if destination_kind == TARGETED and (
        item.context.get("targets_revalidated") is not True or tuple(item.targets) != (ref,) or ref is None
    ):
        raise GameRuleError("Targeted damage redirection requires the announced and revalidated creature")
    if ref is None and not chosen:
        return None
    if not isinstance(ref, str) or not ref:
        raise GameRuleError("Controller damage redirection requires a permanent reference")
    destination = recipient_snapshot(host, ref, actor=actor)
    if (destination.kind != "permanent" or DESTINATION_TYPES[destination_kind].isdisjoint(destination.types)
            or host.state.cards[destination.object_id].phased_out):
        return None
    if chosen and (
        destination.controller != actor or destination.logical_object_id != effect["destination_incarnation"]
    ):
        raise GameRuleError("The chosen permanent's original controlled incarnation is unavailable")
    if destination_kind == TARGETED and (destination.controller != actor or "creature" not in destination.types):
        raise GameRuleError("Targeted damage redirection requires a current controlled creature")
    return (
        DamageSubject(actor, "any", actor),
        _damage_subject(destination),
        source,
    )
