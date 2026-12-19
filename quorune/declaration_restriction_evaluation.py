from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from .combat_constraints import DeclarationRestriction
from .declaration_fragments import DeclarationObjectPredicate
from .rules.temporary_declaration_restrictions import current_declaration_restrictions


def _apply_variable_declaration_restriction(
    engine: Any,
    kind: str,
    participant_id: str,
    source: Any,
    template: Any,
    variable: str,
    subject: Any,
    original: dict[str, tuple[str, ...]],
    remaining: dict[str, list[str]],
    constraints: list[DeclarationRestriction],
    by_ref: dict[str, Any],
) -> None:
    if template.mode in {
        "minimum_total_selections",
        "maximum_total_selections",
        "minimum_matching_selections",
    } and template.condition is not None:
        condition_option = next(
            iter(remaining.get(variable) or original.get(variable) or ()),
            "",
        )
        condition_holds = engine._declaration_condition_holds(
            template.condition,
            kind=kind,
            source=source,
            variable=variable,
            option=condition_option,
            by_ref=by_ref,
        )
        if condition_holds != template.applies_when_condition:
            return
    if template.mode == "minimum_total_selections":
        constraints.append(
            DeclarationRestriction(
                restriction_id=(
                    f"{kind}:restriction:{participant_id}:"
                    f"{variable}:minimum"
                ),
                kind="minimum_total_selections",
                count=template.count,
                trigger_variable=variable,
                label=(
                    f"{engine.display_name(subject.object_id)} "
                    f"can't {kind} alone."
                ),
            )
        )
        return
    if template.mode == "maximum_total_selections":
        constraints.append(
            DeclarationRestriction(
                restriction_id=(
                    f"{kind}:restriction:{participant_id}:"
                    f"{variable}:maximum"
                ),
                kind="maximum_total_selections",
                count=template.count,
                trigger_variable=variable,
                label=(
                    f"{engine.display_name(subject.object_id)} "
                    f"can only {kind} alone."
                    if template.count == 1
                    else (
                        f"{engine.display_name(subject.object_id)} "
                        f"allows at most {template.count} creature(s) "
                        f"to {kind}."
                    )
                ),
            )
        )
        return
    if template.mode == "minimum_matching_selections":
        matching_variables = tuple(
            candidate
            for candidate in sorted(original)
            if candidate != variable
            and (matching := by_ref.get(candidate)) is not None
            and engine._matches_declaration_predicate(
                matching,
                template.matching,
                source=source,
            )
        )
        constraints.append(
            DeclarationRestriction(
                restriction_id=(
                    f"{kind}:restriction:{participant_id}:"
                    f"{variable}:matching"
                ),
                kind="minimum_variable_selections",
                count=template.count,
                trigger_variable=variable,
                variables=matching_variables,
                label=(
                    f"{engine.display_name(subject.object_id)} "
                    f"requires {template.count} matching "
                    f"creature(s) to also {kind}."
                ),
            )
        )
        return
    legal_options: list[str] = []
    for option in remaining.get(variable, []):
        attached_option = (
            engine.state.cards.get(source.attached_to or "")
            if template.scope == "attached_option"
            else None
        )
        if template.scope == "source_option" and option != source.ref:
            legal_options.append(option)
            continue
        if (
            template.scope == "attached_option"
            and (attached_option is None or option != attached_option.ref)
        ):
            legal_options.append(option)
            continue
        if not engine._declaration_option_matches_relation(
            template,
            kind=kind,
            source=source,
            option=option,
            by_ref=by_ref,
        ):
            legal_options.append(option)
            continue
        if template.condition is not None:
            condition_holds = engine._declaration_condition_holds(
                template.condition,
                kind=kind,
                source=source,
                variable=variable,
                option=option,
                by_ref=by_ref,
            )
            if condition_holds != template.applies_when_condition:
                legal_options.append(option)
                continue
        opposing = by_ref.get(option)
        if (
            opposing is not None
            and not engine._matches_declaration_predicate(
                opposing,
                template.opposing,
                source=source,
            )
        ):
            legal_options.append(option)
            continue
        if (
            opposing is None
            and template.opposing != DeclarationObjectPredicate()
        ):
            legal_options.append(option)
    remaining[variable] = legal_options


def _option_uses_constraint(
    engine: Any,
    kind: str,
    participant_id: str,
    source: Any,
    template: Any,
) -> DeclarationRestriction | None:
    label_object_id = source.object_id
    if kind == "block" and template.scope == "attached_option":
        attached = engine.state.cards.get(source.attached_to or "")
        if attached is None:
            return None
        constrained_option = attached.ref
        label_object_id = attached.object_id
    else:
        constrained_option = (
            source.controller
            if kind == "attack" and template.option_relation == "source_controller"
            else source.ref
        )
    if kind == "attack":
        constraint_label = (
            f"{engine.display_name(label_object_id)} allows at "
            f"most {template.count} creature(s) to attack "
            + ("it." if template.scope == "source_option" else "its controller.")
        )
    elif template.mode == "minimum_option_uses":
        constraint_label = (
            f"{engine.display_name(label_object_id)} requires "
            f"{template.count} blocker(s) when blocked."
        )
    else:
        constraint_label = (
            f"{engine.display_name(label_object_id)} allows at "
            f"most {template.count} blocker(s)."
        )
    return DeclarationRestriction(
        restriction_id=f"{kind}:restriction:{participant_id}:option-uses",
        kind=template.mode,
        option=constrained_option,
        count=template.count,
        when_used=(template.mode == "minimum_option_uses"),
        label=constraint_label,
    )


def evaluate_declaration_restrictions(
    engine: Any,
    kind: str,
    domains: Mapping[str, Sequence[str]],
) -> tuple[
    dict[str, tuple[str, ...]],
    tuple[DeclarationRestriction, ...],
    tuple[tuple[Any, str], ...],
]:
    """Apply represented static CR 508.1c/509.1b restrictions."""
    from .errors import GameRuleError

    original = {
        str(variable): tuple(str(option) for option in options)
        for variable, options in domains.items()
    }
    remaining = {variable: list(options) for variable, options in original.items()}
    constraints: list[DeclarationRestriction] = []
    by_ref = {card.ref: card for card in engine.state.cards.values()}
    for participant in current_declaration_restrictions(
        engine,
        error_type=GameRuleError,
    ):
        source = participant.source
        participant_id = participant.participant_id
        for template in (participant.template,):
            if kind not in template.declarations:
                continue
            if not engine._restriction_is_relevant(template.scope, source, original):
                continue
            variables = engine._restriction_variables(template, source, original)
            if template.mode == "maximum_total_selections" and template.scope == "global":
                constraints.append(
                    DeclarationRestriction(
                        restriction_id=f"{kind}:restriction:{participant_id}:maximum",
                        kind="maximum_total_selections",
                        count=template.count,
                        label=(
                            f"{engine.display_name(source.object_id)} "
                            f"allows at most {template.count} creature(s) "
                            f"to {kind}."
                        ),
                    )
                )
                continue
            if template.mode in {"minimum_option_uses", "maximum_option_uses"}:
                constraint = _option_uses_constraint(
                    engine, kind, participant_id, source, template,
                )
                if constraint is not None:
                    constraints.append(constraint)
                continue
            for variable in variables:
                subject = by_ref.get(variable)
                if subject is None:
                    continue
                if (
                    kind == "block"
                    and participant.block_opponents_of is not None
                    and subject.controller == participant.block_opponents_of
                ):
                    continue
                if not engine._matches_declaration_predicate(
                    subject, template.subject, source=source,
                ):
                    continue
                _apply_variable_declaration_restriction(
                    engine, kind, participant_id, source, template,
                    variable, subject, original, remaining, constraints, by_ref,
                )
    return (
        {variable: tuple(options) for variable, options in remaining.items() if options},
        tuple(constraints),
        (),
    )
