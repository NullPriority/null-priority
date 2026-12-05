"""One trigger per actual simultaneous fight or newly blocked declaration group."""
from _quorune_rules_native import native_fight_or_block_draw_text, native_fight_or_block_group_qualifies
from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from ..replacement.immutable import FrozenMap

CAPABILITY='trigger.event.controlled_fight_or_block_group_draw'
EVENT='creature.controlled_fight_or_block_group'
MECHANIC='controlled-fight-or-block-group-draw'
DEPENDENCIES=(CAPABILITY,'trigger.effect.fixed_event','trigger.placement.apnap','zone.draw.library_to_hand')


def condition(): return {'field':'controller','op':'eq','value':'$source.controller'}
def effect(): return {'op':'draw','player':'$controller','count':1,'private':True}


def runtime_dependencies(program):
    if CAPABILITY not in program.capability_dependencies and program.event!=EVENT:return ()
    if ((program.event,program.active_zone)!=(EVENT,'battlefield') or not program.ability_id.startswith('trigger:')
            or FrozenMap(program.event_condition or {})!=FrozenMap(condition()) or len(program.effects)!=1
            or FrozenMap(program.effects[0])!=FrozenMap(effect()) or program.target_schema is not None
            or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
            or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage):
        raise ValueError('Grouped fighting and becoming blocked require one exact public occurrence')
    return DEPENDENCIES


def participants_of(cards):
    return tuple({
        card.logical_object_id: {
            'controller': card.controller, 'logical_object_id': card.logical_object_id,
            'reference': card.reference if hasattr(card, 'reference') else card.ref,
        }
        for card in cards
    }.values())


def observed(host):
    semantics = getattr(host, 'semantics', None)
    return semantics is not None and any(
        CAPABILITY in program.capability_dependencies and host.semantic_program_is_current_trusted(program)
        for program in semantics.programs_for_event(EVENT)
    )


def dispatch(host, *, event_id, origin, participants, trigger_batch=None, sources=None):
    """Emit at most one event per controller, preserving every involved incarnation.

    The caller must invoke this only after the fight has actually occurred, even
    if no damage was dealt, or after a committed block transition. Replacement
    suspension must not publish this event before the original action commits.
    """
    if not participants:
        return []
    if type(event_id) is not str or not event_id or origin not in {'fight','blocked'}:raise ValueError('A group requires its committed occurrence identity')
    rows=tuple(participants)
    identities=[(row['controller'],row['logical_object_id']) for row in rows]
    refs = []
    for player in sorted({controller for controller,_ in identities}):
        if native_fight_or_block_group_qualifies(player,identities) is not True:
            raise ValueError('The committed fight or block group has invalid identities')
        refs.extend(host._dispatch_semantic_event(EVENT,{'event_id':event_id+':'+origin+':'+player,
            'controller':player,'origin':origin,'members':rows},sources=sources,trigger_batch=trigger_batch))
    return refs
