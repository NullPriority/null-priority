"""Intrinsic and granted Demonstrate over the canonical cast-copy snapshot."""
from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Any, TYPE_CHECKING

if TYPE_CHECKING:
    from ..ability_fragments import GrantedTriggeredAbilitySpec

from .event_spell_copy_source import EventSpellCopySource

from ..event_spell_copy_model import EVENT_SPELL_COPY_CONTEXT
from ..replacement.immutable import FrozenMap

DEMONSTRATE_CAPABILITY = 'keyword.demonstrate.intrinsic'
DEMONSTRATE_FIELD = 'demonstrate'
DEMONSTRATE_SOURCE = '$context.' + EVENT_SPELL_COPY_CONTEXT
DEMONSTRATE_DEPENDENCIES = (
    DEMONSTRATE_CAPABILITY, 'stack.copy.cast_event_spell',
    'trigger.event.normalized_spell_cast', 'trigger.effect.fixed_event', 'trigger.placement.apnap',
)


class DemonstrateStage(str, Enum):
    SELF_COPY = 'optional_self_copy'
    OPPONENT_COPY = 'required_opponent_copy'


@dataclass(frozen=True, slots=True)
class DemonstrateState:
    actor: str
    trigger_ref: str
    source: EventSpellCopySource
    stage: DemonstrateStage = DemonstrateStage.SELF_COPY
    schema_version: int = 1

    def __post_init__(self):
        if (type(self.schema_version) is not int or self.schema_version != 1
                or any(type(value) is not str or not value for value in (self.actor, self.trigger_ref))
                or not isinstance(self.source, EventSpellCopySource)
                or not isinstance(self.stage, DemonstrateStage)
                or self.source.item().kind != 'spell'
                or self.trigger_ref == self.source.item().ref):
            raise ValueError('Demonstrate requires its current actor, cast-spell snapshot and distinct trigger')
    def after_committed_self_copy(self):
        """Only enqueue this stage after the canonical copy instruction completes."""
        if self.stage is not DemonstrateStage.SELF_COPY:
            raise ValueError('Demonstrate self-copy choice has already completed')
        return type(self)(self.actor, self.trigger_ref, self.source, DemonstrateStage.OPPONENT_COPY)

    def opponents(self, active_seats, team_groups=()):
        from .influence import opponents_for
        return opponents_for(active_seats, self.actor, team_groups)

    def to_dict(self):
        return {'schema_version':1, 'actor':self.actor, 'trigger_ref':self.trigger_ref,
            'source':self.source.to_dict(), 'stage':self.stage.value}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {
                'schema_version','actor','trigger_ref','source','stage'}:
            raise ValueError('Demonstrate state fields are closed')
        return cls(value['actor'], value['trigger_ref'], EventSpellCopySource.from_dict(value['source']),
            DemonstrateStage(value['stage']), value['schema_version'])


def demonstrate_instruction():
    return {'op':'choose_objects','player':'$controller',
        DEMONSTRATE_FIELD:{'schema_version':1},'copy_source':DEMONSTRATE_SOURCE,'stack':'$context.stack'}


def demonstrate_condition():
    return {'all':[{'field':'controller','op':'eq','value':'$source.controller'},
        {'field':'card','op':'eq','value':'$source.ref'}]}


def demonstrate_payload_dependencies(effect):
    if not isinstance(effect,Mapping) or DEMONSTRATE_FIELD not in effect:
        return ()
    marker=effect[DEMONSTRATE_FIELD]
    if (set(effect)!={'op','player',DEMONSTRATE_FIELD,'copy_source','stack'}
            or effect.get('op')!='choose_objects' or effect.get('player')!='$controller'
            or not isinstance(marker,Mapping) or set(marker)!={'schema_version'}
            or type(marker['schema_version']) is not int or marker['schema_version']!=1
            or effect.get('copy_source')!=DEMONSTRATE_SOURCE or effect.get('stack')!='$context.stack'):
        raise ValueError('Demonstrate requires one explicit intrinsic cast-copy instruction')
    return DEMONSTRATE_DEPENDENCIES


def demonstrate_program_dependencies(program):
    if not any(isinstance(effect,Mapping) and DEMONSTRATE_FIELD in effect for effect in program.effects):
        return ()
    if (len(program.effects)!=1 or program.target_schema is not None
            or program.event!='spell.cast' or program.active_zone!='stack'
            or FrozenMap(program.event_condition or {})!=FrozenMap(demonstrate_condition())):
        raise ValueError('Intrinsic Demonstrate requires the actual source spell cast')
    return demonstrate_payload_dependencies(program.effects[0])


def capture_demonstrate_cast_source(host, source, event):
    if (source.zone!='stack' or not isinstance(event,Mapping)
            or event.get('card')!=source.ref or event.get('controller')!=source.controller):
        raise ValueError('Demonstrate source requires its actual source spell cast')
    item=next((item for item in host.state.stack if item.ref==event.get('stack')),None)
    if (item is None or item.kind!='spell' or item.card_object_id!=source.object_id
            or item.controller!=source.controller
            or event.get('logical_object_id')!=source.logical_object_id):
        raise ValueError('Demonstrate cast source changed its stack object or incarnation')
    from .event_spell_copy import capture_event_spell_copy_source
    return capture_event_spell_copy_source(host,item)


def resolve_demonstrate_source(host, state):
    from .event_spell_copy import resolve_event_spell_copy_source
    return resolve_event_spell_copy_source(host,{'stack':state.source.item().ref,
        'copy_source':state.source.to_dict()})


def demonstrate_node_capabilities(*, effects, target_schema, mechanic_ids=(), cost_schema=None):
    if target_schema is not None or len(effects) != 1:
        return ()
    try:
        return demonstrate_payload_dependencies(effects[0])
    except (TypeError, ValueError, KeyError):
        return ()


DEMONSTRATE_GRANT_CAPABILITY = "static.spell_grant.controlled_creatures_demonstrate"
DEMONSTRATE_GRANT_EVENT = "spell.cast.demonstrate.grant"


@dataclass(frozen=True, slots=True)
class BattlefieldDemonstrateGrantSpec:
    fragment: "GrantedTriggeredAbilitySpec"

    def __post_init__(self):
        from ..ability_fragments import GrantedTriggeredAbilitySpec

        if (not isinstance(self.fragment, GrantedTriggeredAbilitySpec)
                or self.fragment != GrantedTriggeredAbilitySpec(
                    self.fragment.ability_id, self.fragment.semantic_key, "spell.cast", "Demonstrate")):
            raise ValueError("Expected a single unbound Demonstrate cast trigger")

    def to_dict(self):
        return {"fragment": self.fragment.to_dict()}

    @classmethod
    def from_dict(cls, value):
        from ..ability_fragments import GrantedTriggeredAbilitySpec

        if not isinstance(value, Mapping) or set(value) != {"fragment"}:
            raise ValueError("Demonstrate grant fields are closed")
        return cls(GrantedTriggeredAbilitySpec.from_dict(value["fragment"]))


@dataclass(frozen=True, slots=True)
class BattlefieldDemonstrateGrantHandler:
    handler_id: str = "rule.spell.demonstrate.battlefield-grant.v1"
    schema_version: int = 1
    family: str = DEMONSTRATE_GRANT_CAPABILITY
    event: str = DEMONSTRATE_GRANT_EVENT
    rule_references: tuple[str, ...] = ("601.2i", "611.3a", "611.3b", "613.1f", "702.144a", "707.10")
    capability_dependencies: tuple[str, ...] = (DEMONSTRATE_GRANT_CAPABILITY, *DEMONSTRATE_DEPENDENCIES)

    def validate(self, descriptor: Mapping[str, Any]) -> BattlefieldDemonstrateGrantSpec:
        from ..semantic_runtime.component_registry import exact_fields
        from ..semantic_runtime.context import SemanticNodeError

        exact_fields(descriptor, {"handler_id", "schema_version", "event", "requires_complete_card_program", "grant"},
                     field="battlefield Demonstrate grant")
        if (descriptor["handler_id"] != self.handler_id or type(descriptor["schema_version"]) is not int
                or descriptor["schema_version"] != self.schema_version or descriptor["event"] != self.event
                or descriptor["requires_complete_card_program"] is not True):
            raise SemanticNodeError("Demonstrate grants require the exact handler and complete source")
        try:
            return BattlefieldDemonstrateGrantSpec.from_dict(descriptor["grant"])
        except (TypeError, ValueError, KeyError) as exc:
            raise SemanticNodeError(str(exc)) from exc

    def lower(self, descriptor: Mapping[str, Any], context: Any) -> tuple[BattlefieldDemonstrateGrantSpec, ...]:
        return (self.validate(descriptor),)


def _linked_demonstrate_body(host, owner_key, spec):
    fragment = spec.fragment
    oracle_id = owner_key.split(":", 1)[0]
    if fragment.semantic_key != f"{oracle_id}:{fragment.ability_id}":
        return False
    program = host.semantics.get(fragment.semantic_key)
    return bool(
        program is not None
        and program.provenance.get("granted_only") is True
        and host.semantic_program_is_current_trusted(program)
        and demonstrate_program_dependencies(program)
    )


def _caster(host, spell, card):
    """Use the sealed caster after control changes; announcement precedes the journal write."""
    return next(
        (event.actor for event in reversed(host._current_turn_history("spell_cast"))
         if event.object_incarnation == card.logical_object_id and event.actor is not None),
        spell.controller,
    )


def stack_demonstrate_grant_effects(host, card):
    """Materialize one layer-six granted ability per live casting-controller source."""
    if card.zone != "stack" or not host.semantics.programs_for_event(DEMONSTRATE_GRANT_EVENT):
        return ()
    spell = next((item for item in host.state.stack if item.kind == "spell"
                  and item.card_object_id == card.object_id), None)
    if spell is None or not spell.context.get("cast_origin"):
        return ()
    from ..ability_fragments import ability_fragment_to_dict
    from ..continuous_effect_model import ContinuousEffect, ContinuousEffectOrigin, ContinuousOperation, Layer
    from ..object_predicate import ObjectQuerySpec
    from ..semantic_runtime.battlefield_cascade_grants import current_battlefield_keyword_grants

    effects = []
    handler = BattlefieldDemonstrateGrantHandler()
    for source, component, spec in current_battlefield_keyword_grants(
        host, _caster(host, spell, card), handler, include_copies=True,
    ):
        if not _linked_demonstrate_body(host, component, spec):
            continue
        effects.append(ContinuousEffect(
            effect_id=f"{source.object_id}:{component}:6",
            source_id=source.object_id,
            layer=Layer.ABILITY,
            sublayer="6",
            timestamp=source.zone_timestamp,
            operations=(
                ContinuousOperation("add_ability", "Demonstrate"),
                ContinuousOperation("add_ability_fragment", ability_fragment_to_dict(spec.fragment)),
            ),
            origin=ContinuousEffectOrigin.STATIC_ABILITY,
            applies=ObjectQuerySpec(zones=("stack",), types_all=("creature",)),
        ))
    return tuple(effects)
