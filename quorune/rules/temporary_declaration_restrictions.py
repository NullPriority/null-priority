from __future__ import annotations

"""Typed resolution-created combat declaration rules."""

from dataclasses import dataclass, replace
from typing import Any, Literal, Mapping, Protocol

from ..ability_fragments import (
    StaticAbilityFragment,
    declaration_restriction_specs,
)
from ..continuous_effect_model import (
    ContinuousEffectDuration,
    ContinuousEffectError,
)
from ..continuous_effect_state import (
    active_resolution_declaration_rule_effects,
    ContinuousEffectStateError,
    ResolutionEffectSource,
    create_resolution_declaration_rule_effect,
)
from ..declaration_fragments import DeclarationRequirementTemplate, DeclarationRestrictionTemplate
from ..declaration_rule_effects import (
    ATTACK_BLOCK_PROHIBITION, OPPONENT_BLOCKING_PROHIBITION, OPPONENT_BLOCKING_PROHIBITION_KIND,
    ResolutionDeclarationRuleEffect,
)
from ..object_query import ObjectQueryResult
from ..characteristic_read_frames import characteristic_read_method


TemporaryDeclarationRestrictionKind = Literal[
    "block_this_turn",
    "be_blocked_this_turn",
    "cant_attack",
    "cant_block",
    "cant_attack_or_block",
    "unblockable",
]

LOCKED_BLOCK_REQUIREMENTS = ("block_this_turn", "be_blocked_this_turn")

TEMPORARY_DECLARATION_RESTRICTION_KINDS = frozenset(
    {
        "cant_attack",
        "cant_block",
        "cant_attack_or_block",
        "unblockable",
    }
)


class TemporaryDeclarationRestrictionError(ValueError):
    """A temporary combat declaration restriction was malformed or stale."""


class TemporaryDeclarationRestrictionHost(Protocol):
    state: Any

    def _next_ref(self, prefix: str) -> str: ...

    def _next_zone_timestamp(self) -> int: ...

    def _public_object_query_result(self, card: Any) -> ObjectQueryResult: ...

    def _combat_keywords(self, card: Any) -> frozenset[str]: ...

    def _effective_ability_fragments(
        self,
        card: Any,
        *,
        error_type: type[Exception] | None = None,
    ) -> tuple[StaticAbilityFragment, ...]: ...


@dataclass(frozen=True, slots=True)
class CurrentDeclarationRestriction:
    """One restriction with the battlefield object that anchors its scope."""

    participant_id: str
    source: Any
    template: DeclarationRestrictionTemplate
    giver: Any | None = None
    block_opponents_of: str | None = None


def temporary_declaration_restriction(
    kind: TemporaryDeclarationRestrictionKind | str | Mapping, *, attack_defender: str | None = None,
) -> DeclarationRestrictionTemplate | DeclarationRequirementTemplate:
    """Decode one closed prohibition, blocker predicate or all-blocker requirement."""

    if isinstance(kind, Mapping):
        from ..temporary_attack_requirement_model import TEMPORARY_ATTACK_REQUIREMENT_KIND, TemporaryAttackRequirementSpec
        if kind.get('kind') == TEMPORARY_ATTACK_REQUIREMENT_KIND:
            try:
                return TemporaryAttackRequirementSpec.from_dict(kind).to_requirement(defender=attack_defender)
            except (TypeError, ValueError) as exc:
                raise TemporaryDeclarationRestrictionError(str(exc)) from exc
        from ..temporary_all_blocker_model import TEMPORARY_ALL_BLOCKER_KIND, TemporaryAllBlockerSpec
        if kind.get('kind') == TEMPORARY_ALL_BLOCKER_KIND:
            try:
                return TemporaryAllBlockerSpec.from_dict(kind).to_requirement()
            except (TypeError, ValueError) as exc:
                raise TemporaryDeclarationRestrictionError(str(exc)) from exc
        from ..fixed_blocker_restrictions import FixedBlockerRestrictionSpec
        try:
            return FixedBlockerRestrictionSpec.from_dict(kind).to_restriction()
        except (TypeError, ValueError) as exc:
            raise TemporaryDeclarationRestrictionError(str(exc)) from exc
    if kind == "cant_attack":
        return DeclarationRestrictionTemplate(
            template_id="intrinsic-attack-prohibition-v1",
            declarations=("attack",),
            scope="self",
        )
    if kind == "cant_block":
        return DeclarationRestrictionTemplate(
            template_id="intrinsic-block-prohibition-v1",
            declarations=("block",),
            scope="self",
        )
    if kind == "cant_attack_or_block":
        return ATTACK_BLOCK_PROHIBITION
    from .source_blocked_combat import MUST_BLOCK_SOURCE_RULE

    if kind == "block_this_turn":
        return DeclarationRequirementTemplate("intrinsic-block-each-combat-if-able-v1", "block", "block_each_combat")
    if kind in (MUST_BLOCK_SOURCE_RULE, "be_blocked_this_turn"):
        return DeclarationRequirementTemplate("intrinsic-must-be-blocked-if-able-v1", "block", "must_be_blocked")
    if kind == "unblockable":
        return DeclarationRestrictionTemplate(
            template_id="intrinsic-unblockable-v1",
            declarations=("block",),
            scope="source_option",
        )
    raise TemporaryDeclarationRestrictionError(
        f"Unsupported temporary declaration restriction {kind!r}"
    )


def single_target_schema_from_declaration_group(
    schema: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Validate the represented group bounds and derive its individual target schema."""
    count_fields = set(schema) & {"count", "up_to", "min", "max"}
    if count_fields == {"min", "max"}:
        if any(type(schema[field]) is not int for field in count_fields) or (schema["min"], schema["max"]) != (1, 2):
            return None
    elif count_fields in ({"count"}, {"count", "up_to"}):
        maximum = schema["count"]
        if type(maximum) is not int or not 1 <= maximum <= 6:
            return None
        if "up_to" in schema and (type(schema["up_to"]) is not int or schema["up_to"] != maximum):
            return None
    else:
        return None
    single = {key: value for key, value in schema.items() if key not in count_fields}
    single["count"] = 1
    return single


def commit_temporary_declaration_restriction(
    host: TemporaryDeclarationRestrictionHost,
    *,
    card: Any,
    source: ResolutionEffectSource,
    kind: TemporaryDeclarationRestrictionKind | str | Mapping,
    expires_on_next_turn_of: str | None = None,
    attack_defender: str | None = None,
    block_opponents_of: str | None = None,
) -> ResolutionDeclarationRuleEffect:
    """Create one locked, duration-bound declaration rule."""

    if getattr(card, "zone", None) != "battlefield" or bool(
        getattr(card, "phased_out", False)
    ):
        raise TemporaryDeclarationRestrictionError(
            "Temporary declaration restrictions require a phased-in battlefield permanent"
        )
    if not isinstance(source, ResolutionEffectSource):
        raise TemporaryDeclarationRestrictionError(
            "Temporary declaration restrictions require typed resolution source identity"
        )
    restriction = (OPPONENT_BLOCKING_PROHIBITION if kind == OPPONENT_BLOCKING_PROHIBITION_KIND
                   else temporary_declaration_restriction(kind, attack_defender=attack_defender))
    if (isinstance(restriction, DeclarationRequirementTemplate) and restriction.defender is not None
            and restriction.defender not in host.state.players):
        raise TemporaryDeclarationRestrictionError("A specific attack requirement must bind a represented player")
    try:
        effect = create_resolution_declaration_rule_effect(
            host,
            source=source,
            targets=(card,),
            restriction=restriction,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            expires_on_next_turn_of=expires_on_next_turn_of,
            block_opponents_of=block_opponents_of,
        )
    except (ContinuousEffectError, ContinuousEffectStateError) as exc:
        raise TemporaryDeclarationRestrictionError(str(exc)) from exc
    if effect is None:
        raise TemporaryDeclarationRestrictionError(
            "Temporary declaration restrictions require continuous-effect state"
        )
    return effect


@characteristic_read_method
def current_declaration_restrictions(
    host: TemporaryDeclarationRestrictionHost,
    *,
    error_type: type[Exception] | None = None,
) -> tuple[CurrentDeclarationRestriction, ...]:
    """Compose live static restrictions with resolution-created rules."""

    from ..maximum_hand_size import collect_game_rule_effects

    result: list[CurrentDeclarationRestriction] = []
    live_rules = any(
        entry.kind == "resolution_declaration_rule"
        and isinstance(entry.spec.restriction, DeclarationRestrictionTemplate)
        and entry.spec.live_query is not None
        for entry in collect_game_rule_effects(host.state.continuous_effects or ())
    )
    for source in sorted(
        host.state.cards.values(), key=lambda value: value.ref
    ):
        if source.zone != "battlefield" or source.phased_out:
            continue
        for index, template in enumerate(
            declaration_restriction_specs(
                host._effective_ability_fragments(
                    source,
                    error_type=error_type,
                )
            )
        ):
            result.append(
                CurrentDeclarationRestriction(
                    participant_id=f"{source.ref}:{index}",
                    source=source,
                    template=template,
                )
            )
        resolved = sorted(
            active_resolution_declaration_rule_effects(
                host.state,
                source,
                query_row=(
                    replace(
                        host._public_object_query_result(source),
                        keywords=tuple(sorted(host._combat_keywords(source))),
                    )
                    if live_rules else None
                ),
            ),
            key=lambda effect: (effect.timestamp, effect.effect_id),
        )
        for index, effect in enumerate(resolved):
            if not isinstance(effect.restriction, DeclarationRestrictionTemplate):
                continue
            result.append(
                CurrentDeclarationRestriction(
                    participant_id=f"{source.ref}:resolved:{index}",
                    source=source,
                    template=effect.restriction,
                    block_opponents_of=effect.block_opponents_of,
                )
            )
    from .bound_static_declarations import current_bound_declaration_rules
    for key,giver,anchor,rule in current_bound_declaration_rules(host,error_type=error_type):
        if isinstance(rule,DeclarationRestrictionTemplate):
            result.append(CurrentDeclarationRestriction(key,anchor,rule,giver))
    return tuple(result)


__all__ = [
    "TEMPORARY_DECLARATION_RESTRICTION_KINDS",
    "CurrentDeclarationRestriction",
    "TemporaryDeclarationRestrictionError",
    "TemporaryDeclarationRestrictionKind",
    "commit_temporary_declaration_restriction",
    "current_declaration_restrictions",
    "temporary_declaration_restriction",
]


SOURCE_CONTROLLED_BLOCK_CAPABILITY = "continuous.resolution.declaration_rule_while_source_controlled"
SOURCE_CONTROLLED_BLOCK_MECHANIC = "source-controlled-block-prohibition"


def source_controlled_block_target_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "up_to": 1, "types_any": ["creature"]}


def source_controlled_block_effects():
    from ..declaration_rule_effects import SOURCE_CONTROLLED_BLOCK_FIELD
    from ..ring_model import RING_TEMPTATION_OPERATION

    return (
        {"op": "grant_declaration_restriction_until_end_of_turn", "card": "$target.0",
         "restriction": "cant_block", SOURCE_CONTROLLED_BLOCK_FIELD: 1},
        {"op": RING_TEMPTATION_OPERATION, "player": "$controller"},
    )


def source_controlled_block_node_capabilities(effects, target_schema):
    from ..declaration_rule_effects import SOURCE_CONTROLLED_BLOCK_FIELD
    from ..replacement.immutable import thaw_value
    from ..ring_model import RING_TEMPTATION_CAPABILITY

    if not any(SOURCE_CONTROLLED_BLOCK_FIELD in effect for effect in effects):
        return None
    if (thaw_value(effects) != list(source_controlled_block_effects())
            or type(effects[0].get(SOURCE_CONTROLLED_BLOCK_FIELD)) is not int
            or thaw_value(target_schema) != source_controlled_block_target_schema()):
        return ()
    return (
        SOURCE_CONTROLLED_BLOCK_CAPABILITY, "combat.declaration.typed_components",
        "target.revalidate_resolution", RING_TEMPTATION_CAPABILITY,
    )


def source_controlled_block_program_dependencies(program):
    owners = source_controlled_block_node_capabilities(program.effects, program.target_schema)
    if owners is None:
        return ()
    if (not owners or (program.event, program.active_zone) != ("saga.chapter.1", "battlefield")
            or program.event_condition is not None or program.cost_schema is not None or program.handlers):
        raise ValueError("Source-controlled blocking requires its complete original Saga chapter")
    return owners


def apply_source_controlled_block(host, item, effect, *, actor, reason):
    from ..continuous_effect_model import ContinuousObjectIdentity
    from ..control_effects import source_continuity_snapshot
    from ..declaration_rule_effects import ControlledDeclarationSource, SOURCE_CONTROLLED_BLOCK_FIELD
    from ..errors import GameRuleError

    expected = dict(source_controlled_block_effects()[0])
    expected["card"] = effect.get("card")
    actual = {key: value for key, value in effect.items() if key != "_runtime_source"}
    if type(effect.get(SOURCE_CONTROLLED_BLOCK_FIELD)) is not int or actual != expected:
        raise GameRuleError("Controlled blocking requires the exact original scoped instruction")
    source = ResolutionEffectSource.from_effect(effect)
    program = host.semantics.get(item.semantic_key) if item is not None else None
    owners = source_controlled_block_program_dependencies(program) if program is not None else ()
    if (item is None or item.controller != actor or item.context.get("currently_resolving") is not True
            or not owners or not host.semantic_program_is_current_trusted(program)
            or not set(owners) <= set(program.capability_dependencies)
            or effect["card"] is not None and tuple(item.targets) != (effect["card"],)
            or (item.source_object_id, item.context.get("source_logical_object_id"))
                != (source.object_id, source.logical_object_id)):
        raise GameRuleError("Controlled blocking lost its original resolving chapter and source")
    if effect["card"] is None:
        return []
    card = host.state.cards.get(source.object_id)
    if (card is None or card.zone != "battlefield" or card.phased_out
            or card.logical_object_id != source.logical_object_id or card.controller != actor):
        return []
    target = host._resolve_object(actor, effect["card"], zones={"battlefield"})
    controlled = ControlledDeclarationSource(
        ContinuousObjectIdentity(card.object_id, card.logical_object_id), actor, source_continuity_snapshot(card),
    )
    rule = create_resolution_declaration_rule_effect(
        host, source=source, targets=(target,), restriction=temporary_declaration_restriction("cant_block"),
        duration=ContinuousEffectDuration.UNTIL_SOURCE_CONTROL_CHANGES, controlled_source=controlled,
    )
    if rule is None:
        raise GameRuleError("Controlled blocking requires the canonical declaration journal")
    host._log(actor, "combat.declaration_rule", "The targeted creature cannot block while control of the source lasts.",
              {"object": target.ref, "source": card.ref, "reason": reason}, changed_objects=[target.object_id])
    return target.ref
