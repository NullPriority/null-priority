"""Assimilate a linked exiled creature using the printed trigger's choice policy."""
from dataclasses import dataclass
from enum import Enum
from hashlib import sha256
from ..replacement.immutable import FrozenMap
from ..rules.event_subscriptions import FixedEventSubscription,fixed_event_subscription_condition
from ..linked_exile_return_model import LINKED_ABILITY_BINDING_PREFIX,validate_linked_ability_binding
from ..continuous_effect_model import ContinuousObjectIdentity
from ..external_entry_state_model import PERMANENT_CARD_TYPES
from .rdup_5_common import is_closed_native_program


class AssimilationSubject(Enum):
    """CR 701.72b and the narrower printed constraint are separate decisions."""

    PERMANENT_CARD = ()
    CUBE_CREATURE = ('creature',)

    @classmethod
    def for_operation(cls, operation):
        # Both printed producers restrict this operation to creature cards.
        if operation != OPERATION:
            raise ValueError("Unknown assimilation operation")
        return CUBE_SUBJECT

    def accepts(self, types):
        return bool(PERMANENT_CARD_TYPES.intersection(types)) and all(t in types for t in self.value)


# The printed constraint is fixed by the compiler, never by a choice payload.
CUBE_SUBJECT = AssimilationSubject.CUBE_CREATURE
_ASSIMILATION_LINK = 'assimilation_link_v1'


def incarnation_counter(object_id, logical_id):
    """Recover the zone-change counter from a canonical CardInstance.logical_object_id."""
    if type(object_id) is not str or not object_id or type(logical_id) is not str:
        raise ValueError('Assimilation requires physical and logical object IDs')
    prefix = object_id + '@'
    suffix = logical_id.removeprefix(prefix)
    if (not logical_id.startswith(prefix) or not suffix.isascii() or not suffix.isdecimal()
            or len(suffix) > 1 and suffix.startswith('0')):
        raise ValueError('Assimilation requires an exact source or exile incarnation')
    return int(suffix)


@dataclass(frozen=True, slots=True)
class AssimilationLink:
    """CR 701.72c. Neither control nor subsequent card type changes break a link."""

    source: ContinuousObjectIdentity
    ability_pair: str

    def __post_init__(self):
        if not isinstance(self.source, ContinuousObjectIdentity):
            raise ValueError('Assimilation needs an original source incarnation')
        validate_linked_ability_binding(self.ability_pair)
        incarnation_counter(self.source.object_id, self.source.logical_object_id)

    def eligible_exile(self, host, subject: AssimilationSubject):
        """Share live eligibility between target binding and the final replacement-aware move."""
        from ..linked_ability_exile_state import current_linked_ability_exile

        if not isinstance(subject, AssimilationSubject):
            raise ValueError('Unknown assimilation subject restriction')
        linked = current_linked_ability_exile(host, source=self.source, ability_pair=self.ability_pair)
        for identity in linked:
            card = host.state.cards[identity.object_id]
            if card.face_down or not card.is_card_object or card.is_token or card.is_spell_copy:
                continue
            types, _, _ = host._type_parts(str(host._effective_card_data(card).get('type_line') or ''))
            if subject.accepts(types):
                yield identity

    def _receipt(self, card):
        return {
            'source': self.source.to_dict(),
            'ability_pair': self.ability_pair,
            'permanent': ContinuousObjectIdentity(card.object_id, card.logical_object_id).to_dict(),
        }

    def current(self, state):
        """The source may have left while its own triggered ability was resolving."""
        matches = (
            card for object_id, card in state.cards.items()
            if card.object_id == object_id and card.zone == 'battlefield' and not card.phased_out
            and _ASSIMILATION_LINK in card.annotations
            and card.annotations[_ASSIMILATION_LINK] == self._receipt(card)
        )
        return tuple(sorted(matches, key=lambda card: (card.ref, card.object_id)))

    def _record(self, moved):
        if moved.zone == 'battlefield':
            moved.annotations[_ASSIMILATION_LINK] = self._receipt(moved)


CAPABILITY='zone.linked_assimilation.creature_entry'
OPERATION='linked_borg_assimilation'
TEMPLATE='linked-borg-assimilation-v1'
DEPENDENCIES=(CAPABILITY,'zone.exile.linked_ability_pair','trigger.subscription.fixed_multi_event',
    'trigger.event.normalized_zone_change','trigger.event.normalized_public_action','trigger.placement.apnap',
    'target.revalidate_resolution','counter.placement.quantity_replacement')

ATTACK_CAPABILITY = "trigger.attack.assimilate_linked_exiled_creature"
ATTACK_VERSION = 2
EXILE_TEMPLATE = "linked-opponent-graveyard-exile-v20"
ATTACK_TEMPLATE = "linked-creature-attack-assimilation-v2"
ATTACK_DEPENDENCIES = (
    ATTACK_CAPABILITY, "zone.exile.linked_ability_pair", "trigger.effect.fixed_event",
    "trigger.event.normalized_self_attack", "trigger.event.normalized_public_action",
    "trigger.placement.apnap", "zone.change.destination_replacement",
    "counter.producer.effect_entry", "counter.placement.quantity_replacement",
)


def graveyard_pair(face, entry_line, attack_line):
    """The link key is scoped again by physical source and logical incarnation."""
    if (type(face) is not str or not face or type(entry_line) is not int or type(attack_line) is not int
            or not 0 < entry_line < attack_line):
        raise ValueError("Linked assimilation requires ordered source lines on one face")
    return pair(EXILE_TEMPLATE, face, f"{entry_line}:{attack_line}")


def attack_condition():
    return {"field": "card", "op": "eq", "value": "$source.ref"}


def attack_effect(binding):
    validate_linked_ability_binding(binding)
    return {"op": OPERATION, "schema_version": ATTACK_VERSION, "binding_id": binding, "player": "$controller"}


def _attack_dependencies(program):
    from .dependency_validators import require_exact_trigger_effects

    if len(program.effects) != 1 or program.provenance.get("template_id") != ATTACK_TEMPLATE:
        raise ValueError("Linked attack assimilation needs one original instruction")
    result, = program.effects
    if type(result.get("schema_version")) is not int:
        raise ValueError("Linked attack assimilation needs an integer version")
    require_exact_trigger_effects(
        program, "creature.attacks", attack_condition(), (attack_effect(result.get("binding_id")),),
        "Linked attack assimilation requires its untargeted source attack",
    )
    return ATTACK_DEPENDENCIES


def pair(oracle_id,face_id,line):
    raw=f'{oracle_id}:{face_id}:{line}'.encode('utf8')
    return LINKED_ABILITY_BINDING_PREFIX+sha256(raw).hexdigest()[:24]
def condition():
    cond={'field':'card','op':'eq','value':'$source.ref'}
    return fixed_event_subscription_condition((FixedEventSubscription('permanent.enter',cond),FixedEventSubscription('creature.attacks',cond)))
def target_schema():return {'zones':['battlefield'],'categories':['permanent'],'types_any':['creature'],'up_to':1}
def effect(binding):
    validate_linked_ability_binding(binding)
    return {'op':OPERATION,'schema_version':1,'binding_id':binding,'cards':'$targets','player':'$controller'}

def runtime_dependencies(program):
    template = getattr(program, "provenance", {}).get("template_id")
    if (template == ATTACK_TEMPLATE
            or ATTACK_CAPABILITY in getattr(program, "capability_dependencies", ()) and template != EXILE_TEMPLATE
            or any(row.get("op") == OPERATION and row.get("schema_version") == ATTACK_VERSION
                   for row in program.effects)):
        return _attack_dependencies(program)
    if not any(row.get('op')==OPERATION for row in program.effects):return ()
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    if (len(program.effects)!=1 or program.event!='permanent.enter' or program.active_zone!='battlefield'
        or FrozenMap(program.event_condition or {})!=FrozenMap(condition()) or FrozenMap(program.target_schema or {})!=FrozenMap(target_schema())
        or program.cost_schema is not None or program.handlers or program.trigger_limit is not None
        or CURRENT_ABILITY_FRAGMENT_COVERAGE not in program.coverage or program.provenance.get('template_id')!=TEMPLATE):
        raise ValueError('Assimilation requires its one original entry-or-attack triggered ability')
    instruction = program.effects[0]
    if (type(instruction.get('schema_version')) is not int
            or FrozenMap(instruction) != FrozenMap(effect(instruction.get('binding_id')))):
        raise ValueError('Assimilation pair or schema changed')
    return DEPENDENCIES

def bind(host,item,raw):
    program=host.semantics.get(item.semantic_key) if item.semantic_key else None
    attack = raw.get('schema_version') == ATTACK_VERSION
    copied = item.kind == "triggered_ability_copy" and type(item.context.get("copied_from_stack")) is str
    if (item.kind != 'triggered_ability' and not (attack and copied and item.context["copied_from_stack"])
        or item.context.get('currently_resolving') is not True or program is None
        or not host.semantic_program_is_current_trusted(program) or not runtime_dependencies(program)
        or FrozenMap(raw)!=FrozenMap(program.effects[0]) or item.context.get('targets_revalidated') is not True):
        raise ValueError('Assimilation lost its original resolving ability')
    if attack and (item.targets or item.context.get("event") != "creature.attacks"):
        raise ValueError("Linked attack assimilation cannot carry targets or another occurrence")
    source=ContinuousObjectIdentity(item.source_object_id,item.context.get('source_logical_object_id'))
    link = AssimilationLink(source, raw['binding_id'])
    if type(raw.get('schema_version')) is not int:
        raise ValueError('Assimilation requires an integer instruction version')
    subject = AssimilationSubject.for_operation(raw['op'])
    eligible = [identity.to_dict() for identity in link.eligible_exile(host, subject)]
    return {**raw,'player':item.controller,'cards':[ref for ref in item.targets if ref is not None],
            '_source':source.to_dict(),'_eligible':eligible,'_parent':item.ref}


def is_closed(program):
    return is_closed_native_program(runtime_dependencies, program)

def commit_assimilation_return(host, card, intent, replacement_selections):
    from ..errors import GameRuleError
    from ..semantic_runtime.zone_replacements import prepare_zone_change_replacement
    from ..rules.borg_entry_setting import BorgEntrySetting
    from ..zone_transition_model import prepare_move_entry_characteristics
    from ..zone_transitions import ZoneTransitionOwner

    link_version = getattr(host.state, 'assimilation_link_version', 1)
    if link_version is not None and (type(link_version) is not int or link_version != 1):
        raise GameRuleError('Unknown assimilation link version')
    link = intent.link
    if (card.ref != intent.object_ref or card.zone_change_counter != intent.expected_zone_change_counter
            or not any(identity.matches_exiled_card(card) for identity in link.eligible_exile(host, intent.subject))):
        return ""
    setting = BorgEntrySetting(intent.entry_source_ref)
    characteristics, _ = prepare_move_entry_characteristics(
        host, card, None, False, "battlefield", cloaked=False, meld_entry=None, type_setting=setting,
    )
    prepared = prepare_zone_change_replacement(
        host, card, "battlefield", destination_controller=intent.new_controller,
        entry_characteristics=characteristics, effect_entry_counters=intent.effect_entry_counters,
        transition_kind=intent.transition_kind, selections=replacement_selections, error_type=GameRuleError,
    )
    moved = ZoneTransitionOwner(host).move_card(
        card.object_id, "battlefield", controller=intent.new_controller,
        reason=intent.reason, semantic_events=True, putting_player=intent.actor,
        transition_kind=intent.transition_kind, prepared_replacement=prepared, resolution_entry_enchantment=setting,
    )
    if link_version == 1:
        link._record(moved)
    return moved.ref if moved.zone == "battlefield" else ""


def assimilate_permanent(
    host,
    actor,
    target_ref,
    *,
    source_ref,
    link=None,
    replacement_selections=(),
    reason="Assimilate permanent",
):
    """CR 701.72a: gain control, put a +1/+1 counter on it, and make it a Borg artifact creature."""
    from ..continuous_effect_model import ContinuousEffectDuration
    from ..continuous_effect_state import ResolutionEffectSource
    from ..control_effects import gain_control_of_refs
    from ..counter_placement import CounterPlacementRequest, place_counters
    from ..errors import GameRuleError
    from .borg_entry_setting import BorgEntrySetting, commit_permanent_type_change

    if actor not in host.active_seats:
        raise GameRuleError("Assimilation requires an active controlling player")
    BorgEntrySetting(source_ref)
    if link is not None and not isinstance(link, AssimilationLink):
        raise ValueError("Assimilation link must be an AssimilationLink")
    link_version = getattr(host.state, "assimilation_link_version", 1)
    if link_version is not None and (type(link_version) is not int or link_version != 1):
        raise GameRuleError("Unknown assimilation link version")
    card = host._resolve_object(actor, target_ref, zones={"battlefield"})
    if card.phased_out:
        raise GameRuleError("Cannot assimilate a phased-out permanent")
    object_id = card.object_id
    expected_logical = card.logical_object_id
    gain_control_of_refs(
        host,
        actor=actor,
        object_refs=(card.ref,),
        controller=actor,
        duration=ContinuousEffectDuration.ZONE_OBJECT,
        source=ResolutionEffectSource(stack_ref=source_ref),
        reason=reason,
    )
    current = host.state.cards.get(object_id)
    if (
        current is None
        or current.zone != "battlefield"
        or current.phased_out
        or current.logical_object_id != expected_logical
    ):
        return ""
    place_counters(
        host,
        (
            CounterPlacementRequest(
                subject_kind="permanent",
                subject_id=object_id,
                counter_name="+1/+1",
                amount=1,
                placing_player=actor,
                source_ref=source_ref,
                effect_generated=True,
            ),
        ),
        selections=replacement_selections,
        reason=reason,
    )
    current = host.state.cards.get(object_id)
    if (
        current is None
        or current.zone != "battlefield"
        or current.phased_out
        or current.logical_object_id != expected_logical
    ):
        return ""
    commit_permanent_type_change(host, current, source_ref)
    if link is not None and link_version == 1:
        link._record(current)
    return current.ref
