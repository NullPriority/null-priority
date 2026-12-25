"""Persistent Storied designation and its conditioned subtype participation."""
from dataclasses import dataclass
from typing import Mapping
from ..native_rules import native
native_enduring_story_threshold = native.native_enduring_story_threshold
native_enduring_story_dwarf_multiplier = native.native_enduring_story_dwarf_multiplier
from ..ability_fragments import StaticComponentSpec, canonical_ability_fragments
from ..characteristic_read_frames import invalidate_characteristic_reads
from ..initiative_model import ENDURING_STORY_KEY as KEY, has_story
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.context import SemanticNodeError
from ..trigger_participation import TriggerMultiplierPredicate, TriggerMultiplierSpec, StaticTriggerParticipation

STORIED_HANDLER = 'ability.static.storied.v1'
MULTIPLIER_HANDLER = 'ability.static.story-dwarf-trigger-multiplier.v1'
STORIED_CAPABILITY = 'player.designation.enduring_story'
MULTIPLIER_CAPABILITY = 'trigger.participation.enduring_story_subtype'
STORIED_TEMPLATE = 'storied-permanent-v1'
MULTIPLIER_TEMPLATE = 'enduring-story-dwarf-trigger-multiplier-v1'


def story_descriptor():
    return {'handler_id':STORIED_HANDLER,'schema_version':1,'event':'characteristics.evaluate'}


def multiplier_descriptor():
    return {'handler_id':MULTIPLIER_HANDLER,'schema_version':1,'event':'characteristics.evaluate'}


def story_multiplier_component(text):
    if native_enduring_story_dwarf_multiplier(' '.join(text.split()).replace('’', "'")):
        return MULTIPLIER_TEMPLATE, multiplier_descriptor(), (STORIED_CAPABILITY, MULTIPLIER_CAPABILITY,
            'trigger.participation.typed_source_event')
    return None


@dataclass(frozen=True,slots=True)
class StoriedHandler:
    handler_id: str=STORIED_HANDLER
    schema_version: int=1
    family: str='ability.static.storied'
    event: str='characteristics.evaluate'
    rule_references: tuple[str,...]=('611.3a','613.1','704.3')
    capability_dependencies: tuple[str,...]=(STORIED_CAPABILITY,)
    def validate(self, value):
        if not isinstance(value,Mapping) or type(value.get('schema_version')) is not int or FrozenMap(value)!=FrozenMap(story_descriptor()):
            raise SemanticNodeError('Storied requires its exact current static marker')
        return True
    def lower(self,value,context):self.validate(value);return ()


@dataclass(frozen=True,slots=True)
class StoryDwarfMultiplierHandler(StoriedHandler):
    handler_id: str=MULTIPLIER_HANDLER
    family: str='ability.static.enduring_story_subtype_multiplier'
    rule_references: tuple[str,...]=('603.2d','611.3a','613.1')
    capability_dependencies: tuple[str,...]=(STORIED_CAPABILITY,MULTIPLIER_CAPABILITY,'trigger.participation.typed_source_event')
    def validate(self,value):
        if not isinstance(value,Mapping) or type(value.get('schema_version')) is not int or FrozenMap(value)!=FrozenMap(multiplier_descriptor()):
            raise SemanticNodeError('Story multiplier requires its exact current subtype marker')
        return True


def _source_handler_count(host, card, data, handler_id):
    handler = StoriedHandler() if handler_id == STORIED_HANDLER else StoryDwarfMultiplierHandler()
    count = 0
    seen = set()
    for fragment in canonical_ability_fragments(data.get('ability_fragments',())):
        if not isinstance(fragment, StaticComponentSpec) or fragment.semantic_key in seen:
            continue
        seen.add(fragment.semantic_key)
        program=host.semantics.get(fragment.semantic_key)
        if program is None or not host.semantic_program_is_current_trusted(program):continue
        for value in program.handlers:
            if value.get('handler_id') == handler_id:
                handler.validate(value)
                if set(handler.capability_dependencies) <= set(program.capability_dependencies):count+=1
    return count


def synchronize_enduring_story(host, *, reason='public state changed'):
    semantics = getattr(host, 'semantics', None)
    if (semantics is None or not callable(getattr(host,'_semantic_event_sources',None))
            or not callable(getattr(host,'_effective_ability_fragments',None))
            or not callable(getattr(host,'_effective_card_data',None))):return False
    handlers = getattr(semantics, 'programs_for_handler', None)
    if callable(handlers) and not handlers(STORIED_HANDLER):
        return False
    active = set(host.active_seats)
    eligible = {seat: [] for seat in host.state.turn_order if seat in active and not has_story(host.state.players[seat])}
    if not eligible:
        return False
    for card in host._semantic_event_sources(zones={'battlefield'}):
        if card.controller in eligible and card.zone == 'battlefield' and not card.phased_out:
            eligible[card.controller].append(card)
    changed=False
    for seat, controlled in eligible.items():
        if len(controlled) < 3:
            continue
        data=[host._effective_card_data(card) for card in controlled]
        flags=[]
        for value in data:
            types, subtypes, supertypes=host._type_parts(str(value.get('type_line') or ''))
            flags.append(('artifact' in types, 'legendary' in supertypes, 'saga' in subtypes))
        if not native_enduring_story_threshold(flags):continue
        if not any(_source_handler_count(host,card,value,STORIED_HANDLER) for card,value in zip(controlled,data)):
            continue
        invalidate_characteristic_reads(host)
        host.state.players[seat].stats[KEY]=True
        host._log(seat,'player.enduring_story','Player gained an enduring story.',
                  {'player':seat,'reason':reason},importance=2,changed_players=[seat])
        changed=True
    return changed


def story_trigger_participations(host, *, source, controller, candidates, source_characteristics,
                                 ability_characteristics, active_zone, prevention_only):
    if prevention_only or active_zone != "battlefield" or source.controller != controller:
        return ()
    if controller not in getattr(host, "active_seats", ()):
        return ()
    if not has_story(host.state.players[controller]):
        return ()
    data=ability_characteristics if ability_characteristics is not None else host._effective_card_data(source)
    _types,subtypes,_supertypes=host._type_parts(str(data.get('type_line') or ''))
    if 'dwarf' not in subtypes:return ()
    result=[]
    spec=TriggerMultiplierSpec(TriggerMultiplierPredicate.TYPED_SOURCE_EVENT,schema_version=2,rule='source_subtype',subtype='dwarf')
    for modifier in candidates:
        if modifier.zone!='battlefield' or modifier.phased_out or modifier.controller!=controller:continue
        view=(source_characteristics or {}).get(modifier.object_id)
        if view is None:view=host._effective_card_data(modifier)
        count=_source_handler_count(host,modifier,view,MULTIPLIER_HANDLER)
        result.extend(StaticTriggerParticipation(modifier.object_id,modifier.logical_object_id,controller,'battlefield',spec)
                      for _ in range(count))
    return tuple(result)


def runtime_dependencies(program):
    ids={value.get('handler_id') for value in program.handlers}
    template = getattr(program,'provenance',{}).get('template_id')
    if (not ids.intersection({STORIED_HANDLER,MULTIPLIER_HANDLER}) and MULTIPLIER_CAPABILITY not in getattr(program,'capability_dependencies',())
            and template not in {STORIED_TEMPLATE,MULTIPLIER_TEMPLATE}):
        return ()
    if ((program.event,program.active_zone)!=('characteristics.evaluate','battlefield') or len(program.handlers)!=1
            or program.effects or program.target_schema is not None or program.cost_schema is not None):
        raise ValueError('Story components require one original battlefield static descriptor')
    handler=StoriedHandler() if STORIED_HANDLER in ids else StoryDwarfMultiplierHandler()
    handler.validate(program.handlers[0])
    return handler.capability_dependencies
