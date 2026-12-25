"""Next-end-step reveal bound to actual simultaneous exiles."""
from ..native_rules import native
native_reveal_until_count = native.native_reveal_until_count
from ..affected_permanents import AffectedPermanentSetSpec, PermanentControllerRelation, select_affected_permanents
from ..object_predicate import ObjectQuerySpec
from ..object_query import object_matches_query
from ..errors import GameRuleError
from ..semantic_runtime.intents import RevealLibraryCardsIntent

FIELD = 'exile_count_reveal_v1'
TEMPLATE = 'controlled-exile-delayed-creature-reveal-v1'
TEXT = ('Exile all creatures you control. At the beginning of the next end step, reveal cards from the top '
        'of your library until you reveal that many creature cards, put all creature cards revealed this way '
        'onto the battlefield, then shuffle the rest of the revealed cards into your library.')
DEPS = ('permanent.exile.effect', 'trigger.placement.apnap', 'library.select.reveal_until_controller',
        'library.shuffle.fixed_controller', 'zone.change.destination_replacement', 'zone.single_owner_move.fixed_destination')
EFFECT = {'op':'delayed_trigger', FIELD:'schedule'}
LABEL = 'Reveal creatures for the exiled creatures'
CONTROLLED = AffectedPermanentSetSpec(ObjectQuerySpec(zones=('battlefield',), types_all=('creature',)),
                                      controller_relation=PermanentControllerRelation.ACTOR)
CREATURE = ObjectQuerySpec(zones=('library',), types_any=('creature',))


def closed(program):
    return (tuple(program.effects) == (EFFECT,) and program.provenance.get('template_id') == TEMPLATE
            and (program.event, program.active_zone) == ('resolve','stack')
            and program.target_schema is None and program.cost_schema is None
            and program.event_condition is None and program.trigger_limit is None
            and set(DEPS) <= set(program.capability_dependencies))


def apply(host, effect, actor, reason):
    from ..trigger_processing import schedule_delayed_trigger
    payload = {k:v for k,v in effect.items() if k not in ('_runtime_source','reason')}
    if payload == EFFECT:
        rows = select_affected_permanents(host.affected_permanent_object_rows(actor), CONTROLLED, actor=actor,
            active_seats=host.affected_permanent_active_seats(), apnap_order=host.affected_permanent_apnap_order())
        changes = [(row.object_id,'exile') for row in rows]
        moved = host._move_cards_simultaneously(changes, reason=reason, log=True) if changes else ()
        count = sum(card.zone == 'exile' for card in moved)
        result = {'op':'delayed_trigger', FIELD:'resolve', 'count':count}
        return schedule_delayed_trigger(host, controller=actor, label=LABEL, event_kind='step.begin',
            condition={'phase':'ending','step':'end_step'}, once=True,
            stack_template={'label':LABEL,'context':{'dynamic_effects':[result]}}).ref
    count = payload.get('count')
    if type(count) is not int or count < 0 or payload != {'op':'delayed_trigger', FIELD:'resolve','count':count}:
        raise GameRuleError('Invalid delayed exile count')
    from ..semantic_choices.cast_x_reveal_creatures import _snapshot
    rows = _snapshot(host._semantic_choice_query(actor, effect=effect), actor)
    matches, rest = native_reveal_until_count([object_matches_query(row, CREATURE) for row in rows], count)
    prefix = tuple(row.ref for row in rows[:len(matches)+len(rest)])
    if prefix:
        host.reveal_library_cards_intent(RevealLibraryCardsIntent(actor,actor,actor,prefix,reason,
            public=True,announce_public_prefix=True))
    if matches:
        changes = [(rows[i].object_id,'battlefield') for i in matches]
        controllers = {oid:actor for oid,_ in changes}
        host._move_cards_simultaneously(changes,reason=reason,log=True,
            destination_controllers=controllers,putting_players=controllers)
    host.shuffle_library(actor,reason=reason,actor=actor)
