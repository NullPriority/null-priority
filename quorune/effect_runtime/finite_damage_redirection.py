"""Bind a one-point replacement to its resolving activation and target."""

from ..damage import recipient_snapshot
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..rules.finite_damage_redirection import (
    finite_damage_redirection_any_creature_target,
    finite_damage_redirection_any_target,
    finite_damage_redirection_instruction,
    finite_damage_redirection_runtime_dependencies,
    finite_damage_redirection_target,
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
    ):
        raise GameRuleError(error)
    program = _trusted_redirection_program(
        host,
        item,
        dependency_check=finite_damage_redirection_runtime_dependencies,
        error_message="One-point redirection requires its own trusted activation",
    )
    program_subject = program.effects[0]["subject"]
    if program_subject == "$attached":
        if effect["subject"] != "$attached":
            raise GameRuleError(error)
    elif source.card_ref != effect["subject"]:
        raise GameRuleError(error)
    card = _battlefield_source_card(host, source)
    if card is None:
        return None
    if card.ref != source.card_ref:
        raise GameRuleError("The one-point redirection source changed")
    if program_subject == "$attached":
        attached_id = getattr(card, "attached_to", None)
        if not attached_id:
            return None
        attached_card = host.state.cards.get(attached_id)
        if attached_card is None or attached_card.zone != "battlefield":
            return None
        subject = _permanent_damage_subject(attached_card)
    else:
        subject = _permanent_damage_subject(card)
    destination = recipient_snapshot(host, item.targets[0], actor=actor)
    schema = thaw_value(program.target_schema)
    if schema == finite_damage_redirection_target():
        valid_destination = destination.controller == actor and "creature" in destination.types
        msg = "One-point redirection requires a creature the activating player controls"
    elif schema == finite_damage_redirection_any_creature_target():
        valid_destination = destination.kind == "permanent" and "creature" in destination.types
        msg = "One-point redirection requires a creature destination"
    elif schema == finite_damage_redirection_any_target():
        valid_destination = destination.kind == "player" or (
            destination.kind == "permanent" and bool({"creature", "planeswalker"} & set(destination.types))
        )
        msg = "One-point redirection requires a creature, planeswalker, or player destination"
    else:
        valid_destination = False
        msg = error
    if not valid_destination:
        raise GameRuleError(msg)
    return subject, _damage_subject(destination)
