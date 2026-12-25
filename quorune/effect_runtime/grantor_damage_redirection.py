"""Use the committed grantor activation to bind one finite recipient and destination."""

from ..damage import recipient_snapshot
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..rules.grantor_damage_redirection import (
    FIELD, grantor_redirect_activation_dependencies, grantor_redirect_effect,
    grantor_redirect_grant, validate_grantor_redirect_grant_child,
)
from .damage_modifiers import (
    _battlefield_source_card,
    _damage_subject,
    _permanent_damage_subject,
    _redirection_instruction_fields,
    _stack_item_by_ref,
    _trusted_redirection_program,
    _validated_redirection_stack_item,
)


def verify_resolving_grantor_redirect(host, fragment, bound):
    if bound is None:
        raise GameRuleError("A grantor-only ability requires its resolving spell")
    actor, source, target, instruction = bound
    item = _stack_item_by_ref(host, source.stack_ref)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    value = fragment["value"]
    if (
        item is None or item.kind not in {"spell", "spell_copy"} or item.controller != actor
        or item.context.get("currently_resolving") is not True
        or item.context.get("targets_revalidated") is not True or tuple(item.targets) != (target.ref,)
        or target.controller != actor or actor not in host.active_seats
        or program is None or not host.semantic_program_is_current_trusted(program)
        or value["activation_grantor"] != actor
        or thaw_value(instruction) != grantor_redirect_grant(value["ability_id"], value["semantic_key"],
                                                            activator=actor, target=target.ref)
        or thaw_value(program.effects) != [grantor_redirect_grant(value["ability_id"], value["semantic_key"])]
    ):
        raise GameRuleError("The original resolving grant must retain its controller and target")
    validate_grantor_redirect_grant_child(program, host.semantics.get)


def grantor_damage_redirection_subjects(host, effect, *, actor):
    error = "One-point redirection requires the original resolved grantor activation"
    source, item = _validated_redirection_stack_item(
        host,
        effect,
        actor=actor,
        allowed_kinds={"activated_ability"},
        require_active_seat=True,
        require_targets_revalidated=True,
        require_source_identity=True,
        required_grantor=actor,
        error_message=error,
    )
    actual = _redirection_instruction_fields(effect)
    if (len(item.targets) != 1 or item.targets[0] is None
            or actual != {**grantor_redirect_effect(), "subject": item.targets[0],
                          "source": source.card_ref, "destination": source.card_ref}
            or type(actual[FIELD]) is not int or type(actual["maximum_damage"]) is not int):
        raise GameRuleError(error)
    _trusted_redirection_program(
        host,
        item,
        dependency_check=grantor_redirect_activation_dependencies,
        error_message="One-point redirection requires its independent trusted child",
    )
    destination = _battlefield_source_card(host, source)
    if destination is None:
        return None
    subject = recipient_snapshot(host, item.targets[0], actor=actor)
    if subject.kind != "player" and {"creature", "planeswalker"}.isdisjoint(subject.types):
        raise GameRuleError("The revalidated recipient must be a creature, planeswalker or player")
    return (
        _damage_subject(subject),
        _permanent_damage_subject(destination),
    )
