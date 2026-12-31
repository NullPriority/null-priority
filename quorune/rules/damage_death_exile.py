from __future__ import annotations

"""Seal damage-followup subjects and expose their existing zone replacement."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from ..continuous_effect_model import ContinuousObjectIdentity
from ..continuous_effect_state import commit_continuous_effect
from ..damage_death_exile_model import DamageDeathExileScope, ResolvedDamageDeathExile
from ..errors import GameRuleError
from ..replacement_effects import ReplacementClass, ReplacementEffect, SetField
from ..turn_history import current_turn_history_events


STATIC_SOURCE_DAMAGE_DEATH_EXILE_CAPABILITY = "zone.change.static_source_damage_death_exile"
STATIC_SOURCE_DAMAGE_DEATH_EXILE_HANDLER = "replacement.zone.static-source-damage-death-exile.v1"
STATIC_SOURCE_DAMAGE_DEATH_EXILE_TEMPLATE = "static-source-damage-death-exile-v1"
STATIC_SOURCE_DAMAGE_DEATH_EXILE_DEPENDENCIES = (
    STATIC_SOURCE_DAMAGE_DEATH_EXILE_CAPABILITY,
    "zone.change.destination_replacement",
    "trigger.event.source_damage_death_history",
)
_PERMANENT_DEALER_CARD_TYPES = frozenset({"artifact", "battle", "creature", "enchantment", "land", "planeswalker"})


class StaticDamageDealerScope(StrEnum):
    SELF = "self"
    ENCHANTED_CREATURE = "enchanted_creature"


def static_source_damage_death_exile_descriptor(scope: StaticDamageDealerScope | str) -> dict[str, object]:
    dealer_scope = scope if isinstance(scope, StaticDamageDealerScope) else StaticDamageDealerScope(scope)
    return {
        "handler_id": STATIC_SOURCE_DAMAGE_DEATH_EXILE_HANDLER,
        "schema_version": 1,
        "event": "zone.change",
        "dealer_scope": dealer_scope.value,
        "destination": "exile",
    }


def validate_static_source_damage_death_exile_descriptor(descriptor: object) -> StaticDamageDealerScope:
    from ..replacement.immutable import thaw_value
    from ..semantic_runtime.component_registry import exact_fields
    from ..semantic_runtime.context import SemanticNodeError

    if not isinstance(descriptor, Mapping):
        raise SemanticNodeError("Static source-damage death exile requires a mapping descriptor")
    exact_fields(
        descriptor,
        {"handler_id", "schema_version", "event", "dealer_scope", "destination"},
        field="static source-damage death exile replacement",
    )
    raw_scope = descriptor["dealer_scope"]
    if (
        descriptor["handler_id"] != STATIC_SOURCE_DAMAGE_DEATH_EXILE_HANDLER
        or type(descriptor["schema_version"]) is not int
        or descriptor["schema_version"] != 1
        or descriptor["event"] != "zone.change"
        or descriptor["destination"] != "exile"
        or type(raw_scope) is not str
    ):
        raise SemanticNodeError("Static source-damage death exile replacement descriptor changed")
    try:
        scope = StaticDamageDealerScope(raw_scope)
    except ValueError as exc:
        raise SemanticNodeError("Static source-damage death exile dealer_scope is closed") from exc
    if thaw_value(descriptor) != static_source_damage_death_exile_descriptor(scope):
        raise SemanticNodeError("Static source-damage death exile replacement identity changed")
    return scope


def match_static_source_damage_death_exile(
    material_line: str,
    *,
    source_name: str | None,
    type_line: str,
) -> StaticDamageDealerScope | None:
    """Match the closed static source-damage death exile sentence without card IDs."""
    from ..characteristic_evaluation import type_parts
    from ..compiler import regex_working_set as re
    from .source_references import SourceReferenceError, SourceReferenceSpec

    normalized = " ".join(material_line.split())
    match = re.fullmatch(
        r"If a creature dealt damage by (?P<dealer>[^.;:]+?) this turn would die, exile it instead\.",
        normalized,
        re.I,
    )
    if match is None:
        return None
    dealer = " ".join(match["dealer"].split())
    card_types, subtypes, _supertypes = type_parts(type_line)
    if dealer.casefold() == "enchanted creature":
        if "enchantment" in card_types and "aura" in subtypes:
            return StaticDamageDealerScope.ENCHANTED_CREATURE
        return None
    if dealer.casefold() == "this creature":
        return StaticDamageDealerScope.SELF if "creature" in card_types else None
    if not source_name or type(source_name) is not str or not source_name.strip():
        return None
    if not _PERMANENT_DEALER_CARD_TYPES.intersection(card_types):
        return None
    try:
        if SourceReferenceSpec(source_name).matches(dealer):
            return StaticDamageDealerScope.SELF
    except SourceReferenceError:
        return None
    return None


@dataclass(frozen=True, slots=True)
class StaticDamageDeathExileSourceContext:
    """Live damage-dealer incarnation and victims dealt positive damage this turn."""

    dealer_logical_object_id: str | None
    damaged_victim_incarnations: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.dealer_logical_object_id is not None and (
            type(self.dealer_logical_object_id) is not str or not self.dealer_logical_object_id
        ):
            raise ValueError("Static source-damage death exile requires a valid dealer incarnation")
        if (
            type(self.damaged_victim_incarnations) is not tuple
            or any(type(item) is not str or not item for item in self.damaged_victim_incarnations)
            or (self.dealer_logical_object_id is None and self.damaged_victim_incarnations)
        ):
            raise ValueError("Static source-damage death exile victims must be exact incarnation strings")


def snapshot_static_source_damage_death_exile_context(
    host,
    source,
    descriptor: Mapping[str, object],
) -> StaticDamageDeathExileSourceContext:
    """Resolve the live dealer incarnation and its current-turn damaged victims."""
    scope = validate_static_source_damage_death_exile_descriptor(descriptor)
    if scope is StaticDamageDealerScope.SELF:
        dealer_logical_id = source.logical_object_id
    else:
        from ..attachments import attached_object_identity

        attached = attached_object_identity(host.state.cards, source, players=host.state.players)
        dealer_logical_id = attached.logical_object_id if attached is not None else None
    if dealer_logical_id is None:
        return StaticDamageDeathExileSourceContext(None, ())
    history = host.state.turn_history
    if history is None or history.schema_version != 1 or history.turn_sequence != host.state.turn_sequence:
        raise GameRuleError("Static source-damage death exile requires current typed damage history")
    victims = tuple(sorted({
        event.target_object_incarnation
        for event in current_turn_history_events(
            history,
            turn_sequence=host.state.turn_sequence,
            kind="permanent_damaged",
        )
        if event.object_incarnation == dealer_logical_id
        and type(event.target_object_incarnation) is str
        and event.target_object_incarnation
        and event.amount > 0
    }))
    return StaticDamageDeathExileSourceContext(dealer_logical_id, victims)


@dataclass(frozen=True, slots=True)
class StaticSourceDamageDeathExileHandler:
    handler_id: str = STATIC_SOURCE_DAMAGE_DEATH_EXILE_HANDLER
    schema_version: int = 1
    family: str = "replacement.zone.static_source_damage_death_exile"
    event: str = "zone.change"
    rule_references: tuple[str, ...] = ("201.5", "201.5c", "400.7", "614.1a", "614.4", "614.6", "616.1", "700.4")
    capability_dependencies: tuple[str, ...] = STATIC_SOURCE_DAMAGE_DEATH_EXILE_DEPENDENCIES

    def validate(self, descriptor) -> StaticDamageDealerScope:
        return validate_static_source_damage_death_exile_descriptor(descriptor)

    def lower(self, descriptor, context):
        self.validate(descriptor)
        return ()

    def subject_replacement_effects(self, descriptor, *, subject, component_id):
        self.validate(descriptor)
        return ()

    def source_replacement_effects(
        self,
        descriptor,
        *,
        source_ref: str,
        source_controller: str,
        component_id: str,
        source_context=None,
    ) -> tuple[ReplacementEffect, ...]:
        from ..semantic_runtime.context import SemanticNodeError

        self.validate(descriptor)
        if any(type(value) is not str or not value for value in (source_ref, source_controller, component_id)):
            raise SemanticNodeError("Static source-damage death exile requires stable source identity")
        if not isinstance(source_context, StaticDamageDeathExileSourceContext):
            raise SemanticNodeError("Static source-damage death exile requires a typed source damage snapshot")
        if source_context.dealer_logical_object_id is None or not source_context.damaged_victim_incarnations:
            return ()
        return tuple(
            ReplacementEffect(
                effect_id=f"{self.handler_id}:{source_ref}:{component_id}:{victim_id}",
                source_id=source_ref,
                event_kind=self.event,
                replacement_class=ReplacementClass.OTHER,
                conditions={
                    "origin": {"eq": "battlefield"},
                    "destination": {"eq": "graveyard"},
                    "object_types": {"contains": "creature"},
                    "logical_object_id": {"eq": victim_id},
                },
                operations=(SetField("destination", "exile"),),
                label="Exile creature dealt damage by source this turn instead of it dying",
            )
            for victim_id in source_context.damaged_victim_incarnations
        )


def damage_death_exile_subjects(scope, events, original_target=None):
    target_types = scope.original_target_types if isinstance(scope, DamageDeathExileScope) else ()
    if target_types:
        if (original_target is None or original_target.kind != 'permanent'
                or not set(target_types).intersection(original_target.types)):
            raise GameRuleError('Targeted death exile requires an original incarnation in its represented type set')
        return (ContinuousObjectIdentity(original_target.object_id, original_target.logical_object_id),)
    if scope in {DamageDeathExileScope.DEALT_CREATURES, DamageDeathExileScope.DEALT_PERMANENTS}:
        return tuple(dict.fromkeys(
            ContinuousObjectIdentity(event.target_object_id, event.target_logical_object_id)
            for event in events if event.was_dealt and event.target_kind == 'permanent'
            and (scope is DamageDeathExileScope.DEALT_PERMANENTS or 'creature' in event.target_types)
        ))
    raise GameRuleError('Damage death exile recipient scope changed')


def commit_damage_death_exile(host, *, scope, source_ref, events, original_target=None):
    subjects = damage_death_exile_subjects(scope, events, original_target)
    if subjects:
        commit_continuous_effect(host.state, ResolvedDamageDeathExile(
            host._next_ref('DX'), source_ref, host._next_zone_timestamp(), subjects,
        ))


def damage_death_exile_replacements(state):
    for effect in state.continuous_effects or ():
        if isinstance(effect, ResolvedDamageDeathExile):
            for subject in effect.locked_objects:
                yield ReplacementEffect(effect_id=f'{effect.effect_id}:{subject.logical_object_id}',
                    source_id=effect.source_id, event_kind='zone.change', replacement_class=ReplacementClass.OTHER,
                    conditions={'origin': {'eq': 'battlefield'}, 'destination': {'eq': 'graveyard'},
                                'logical_object_id': {'eq': subject.logical_object_id}},
                    operations=(SetField('destination', 'exile'),), label='Exile this permanent instead of it dying')
