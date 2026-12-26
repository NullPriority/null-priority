"""Bind a one-point replacement to its resolving activation and target."""

from ..damage import recipient_snapshot
from ..errors import GameRuleError
from ..rules.finite_damage_redirection import (
    finite_damage_redirection_instruction,
    finite_damage_redirection_runtime_dependencies,
)
from .damage_modifiers import (
    _battlefield_source_card,
    _damage_subject,
    _permanent_damage_subject,
    _redirection_instruction_fields,
    _trusted_redirection_program,
    _validated_redirection_stack_item,
)


def finite_damage_redirection_subjects(host, effect, *, actor):
    instruction = finite_damage_redirection_instruction()
    if (
        set(_redirection_instruction_fields(effect)) != set(instruction)
        or type(effect["maximum_damage"]) is not int
        or effect["maximum_damage"] != 1
    ):
        raise GameRuleError("One-point redirection requires its complete bound instruction")
    error = "One-point redirection requires its own resolving source and revalidated target"
    source, item = _validated_redirection_stack_item(
        host,
        effect,
        actor=actor,
        allowed_kinds={"activated_ability"},
        require_targets_revalidated=True,
        require_source_identity=True,
        error_message=error,
    )
    if (
        len(item.targets) != 1
        or item.targets[0] != effect["destination"]
        or source.card_ref != effect["source"]
        or source.card_ref != effect["subject"]
    ):
        raise GameRuleError(error)
    _trusted_redirection_program(
        host,
        item,
        dependency_check=finite_damage_redirection_runtime_dependencies,
        error_message="One-point redirection requires its own trusted activation",
    )
    card = _battlefield_source_card(host, source)
    if card is None:
        return None
    if card.ref != source.card_ref:
        raise GameRuleError("The one-point redirection source changed")
    destination = recipient_snapshot(host, item.targets[0], actor=actor)
    if destination.controller != actor or "creature" not in destination.types:
        raise GameRuleError("One-point redirection requires a creature the activating player controls")
    return (
        _permanent_damage_subject(card),
        _damage_subject(destination),
    )
