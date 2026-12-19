from __future__ import annotations

"""Closed typed source/event participation catalog; no state access."""

from dataclasses import dataclass
from .creature_subtypes import CREATURE_SUBTYPES
from .dungeon_progress import DUNGEON_ROOM_EVENT
from .object_predicate import ObjectQuerySpec

TRIGGER_PREDICATE_CAPABILITY='trigger.participation.typed_source_event'
TRIGGER_PROHIBITION_CAPABILITY='trigger.participation.prohibition'
DUNGEON_ROOM_MULTIPLIER_CAPABILITY = "trigger.participation.dungeon_room"
DUNGEON_ROOM_MULTIPLIER_HANDLER = "ability.static.trigger-participation-dungeon-room.v2"
DUNGEON_ROOM_MULTIPLIER_RULES = ("309.4c", "603.2d")
DUNGEON_ROOM_MULTIPLIER_COMPONENT = {
    "handler_id": DUNGEON_ROOM_MULTIPLIER_HANDLER,
    "capability_dependencies": (DUNGEON_ROOM_MULTIPLIER_CAPABILITY,),
    "rule_references": DUNGEON_ROOM_MULTIPLIER_RULES,
}
OWNED_DUNGEON_ROOM = "owned_dungeon_room"


@dataclass(frozen=True,slots=True)
class TriggerParticipationRule:
    events: tuple[str,...]=()
    source_queries: tuple[ObjectQuerySpec,...]=()
    event_queries: tuple[ObjectQuerySpec,...]=()
    source_relation: str='you'
    event_relation: str='any'
    exclusion: str='none'
    modifier_condition: str='none'
    outcome: str='additional'
    source_zones: tuple[str,...]=('battlefield',)
    source_kind: str | None = None


def _q(**values):return ObjectQuerySpec(**values)


_DRAW_EVENTS = ("card.drawn", "card.second_draw", "card.draw_except_first_draw_step")
_ENTERING_EVENTS = ("permanent.enter", "artifact.enter", "creature.enter", "land.enter", "enchantment.enter")
_LEAVING_EVENTS = ("permanent.leave", "creature.dies", "artifact.graveyard", "permanent.graveyard")
_PERMANENT_SOURCE = _q(types_any=("artifact", "battle", "creature", "enchantment", "land", "planeswalker"))
_CREATURE = _q(types_any=("creature",))
_PROHIBITION_RULES = {
    "prevent_creature_enters": TriggerParticipationRule(
        _ENTERING_EVENTS, event_queries=(_CREATURE,), source_relation="any", outcome="prevent",
    ),
    "prevent_artifact_creature_enters": TriggerParticipationRule(
        _ENTERING_EVENTS, event_queries=(_q(types_any=("artifact", "creature")),),
        source_relation="any", outcome="prevent",
    ),
    "prevent_creature_enters_dies": TriggerParticipationRule(
        (*_ENTERING_EVENTS, *_LEAVING_EVENTS), event_queries=(_CREATURE,),
        source_relation="any", outcome="prevent",
    ),
    "prevent_opponent_permanent_enters": TriggerParticipationRule(
        _ENTERING_EVENTS, (_PERMANENT_SOURCE,), source_relation="opponent", outcome="prevent",
    ),
}


def trigger_prohibition_can_observe(event: str) -> bool:
    event = event.removesuffix(".self")
    return any(not rule.events or event in rule.events for rule in _PROHIBITION_RULES.values())


def trigger_participation_rule(name,subtype=None):
    if type(name) is not str:raise ValueError('Trigger participation rule must be represented')
    subtype_rules={'source_subtype','another_source_subtype','entering_subtype','controlled_entering_land_or_subtype'}
    if name in subtype_rules:
        if type(subtype) is not str or subtype not in CREATURE_SUBTYPES:
            raise ValueError('Trigger participation requires a canonical creature subtype')
    elif subtype is not None:raise ValueError('Unexpected trigger participation subtype')
    if name == OWNED_DUNGEON_ROOM:
        return TriggerParticipationRule(
            events=(DUNGEON_ROOM_EVENT,), source_relation="owned",
            source_zones=("command",), source_kind="dungeon",
        )
    entering, leaving = _ENTERING_EVENTS, _LEAVING_EVENTS
    permanent, creature = _PERMANENT_SOURCE, _CREATURE
    if name == "controlled_permanent_source":
        return TriggerParticipationRule(source_queries=(permanent,))
    if name == "borrowed_permanent_source":
        return TriggerParticipationRule(source_queries=(permanent,), source_relation="controlled_not_owned")
    if name=='permanent_enters':return TriggerParticipationRule(entering,(permanent,))
    if name=='land_enters':return TriggerParticipationRule(entering,(permanent,),(_q(types_any=('land',)),))
    if name=='entering_subtype':return TriggerParticipationRule(entering,(permanent,),(_q(types_any=('creature',),subtypes_any=(subtype,)),),event_relation='you')
    if name=='controlled_entering_land_or_subtype':return TriggerParticipationRule(entering,(permanent,),(_q(types_any=('land',)),_q(types_any=('creature',),subtypes_any=(subtype,))),event_relation='you')
    if name=='legendary_or_artifact_enters_leaves':return TriggerParticipationRule((*entering,*leaving),(permanent,),(_q(supertypes_all=('legendary',)),_q(types_any=('artifact',))))
    if name=='creature_dies':return TriggerParticipationRule(leaving,(permanent,),(creature,))
    if name=='creature_attacks':return TriggerParticipationRule(('creature.attacks',),(permanent,))
    if name=='player_draws_card':return TriggerParticipationRule(_DRAW_EVENTS,(permanent,))
    if name=='controlled_creature_attacks':return TriggerParticipationRule(('creature.attacks',),(permanent,),event_relation='you')
    if name=='controlled_combat_damage_player':return TriggerParticipationRule(('damage.dealt',),(permanent,),event_relation='you')
    if name=='cast_or_copy_instant_sorcery':return TriggerParticipationRule(('spell.cast','spell.cast_or_copy'),(permanent,),(_q(types_any=('instant','sorcery')),),event_relation='you')
    if name=='source_subtype':return TriggerParticipationRule(source_queries=(_q(subtypes_any=(subtype,)),))
    if name=='another_source_subtype':return TriggerParticipationRule(source_queries=(_q(subtypes_any=(subtype,)),),exclusion='modifier')
    if name=='ninja_creature_source':return TriggerParticipationRule(source_queries=(_q(types_all=('creature',),subtypes_any=('ninja',)),))
    if name=='legendary_creature_source':return TriggerParticipationRule(source_queries=(_q(types_all=('creature',),supertypes_all=('legendary',)),))
    if name == "power_at_most_two_creature_source":
        from .target_numeric import TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison

        return TriggerParticipationRule(source_queries=(_q(
            zones=("battlefield",), types_all=("creature",),
            numeric_characteristic=TargetNumericCharacteristicSpec(
                TargetNumericCharacteristic.POWER, TargetNumericComparison.AT_MOST, 2,
            ),
        ),))
    if name=='shaman_or_another_wizard':return TriggerParticipationRule(source_queries=(_q(subtypes_any=('shaman',)),_q(subtypes_any=('wizard',))),exclusion='wizard_only')
    if name=='colorless_spell_or_another_permanent':return TriggerParticipationRule(source_queries=(_q(colorless=True),),exclusion='permanent_modifier',source_zones=('battlefield','stack'))
    if name == "equipped_creature_source":
        return TriggerParticipationRule(source_queries=(creature,), source_relation="any",
                                        modifier_condition="equipment_on_source")
    if name=='equipped_source_or_attached_equipment':return TriggerParticipationRule(modifier_condition='equipped',exclusion='attached_source')
    if name in _PROHIBITION_RULES:
        return _PROHIBITION_RULES[name]
    raise ValueError('Trigger participation rule is not represented')
