"""One versioned instruction sacrifices its original controlled permanent."""
from collections.abc import Mapping
from dataclasses import dataclass

from .replacement.immutable import FrozenMap, freeze_value

SOURCE_SACRIFICE_FIELD = 'fixed_source_sacrifice_version'
SOURCE_SACRIFICE_CAPABILITY = 'permanent.sacrifice.fixed_source'
SOURCE_SACRIFICE_MECHANIC = 'fixed-source-sacrifice'
SELF_MOVE_CAPABILITY = 'zone.self_move.activated'
FORMER_ATTACHMENT_SACRIFICE_VERSION = 2
CAST_PARTICIPANT_SACRIFICE_DRAW_VERSION = 3
REFLEXIVE_SEARCH_SACRIFICE_VERSION = 4
ESCAPE_ENTRY_SACRIFICE_VERSION = 5
PAID_ENTRY_SACRIFICE_VERSION = 6
SACRIFICE_FREE_SUBSET_VERSION = 8
SACRIFICE_TOKEN_VERSION = 7
SACRIFICE_TOKEN_CAPABILITY = "trigger.controlled_death.sacrifice_source_fixed_tokens"
CAST_PARTICIPANT_FIELD = 'cast_participant'
CAST_PARTICIPANT_BINDING = '$context.player'
UNATTACHMENT_EVENT = 'attachment.unattached'
UNATTACHMENT_TRIGGER_CAPABILITY = 'trigger.event.normalized_public_action'
UNATTACHMENT_SNAPSHOT = 'unattachment_snapshot'
SOURCE_UNATTACHMENT_VARIANT = 'source_equipment_unattached'


def fixed_source_sacrifice_effect():
    return {'op': 'self_zone_move', 'origin': 'battlefield',
            'destination': 'graveyard', 'tapped': False, 'source_form': 'permanent',
            SOURCE_SACRIFICE_FIELD: 1}


def sacrifice_for_free_subset_effect():
    return {**fixed_source_sacrifice_effect(), SOURCE_SACRIFICE_FIELD: SACRIFICE_FREE_SUBSET_VERSION}


def sacrifice_for_spirits_effect():
    return {**fixed_source_sacrifice_effect(), SOURCE_SACRIFICE_FIELD: SACRIFICE_TOKEN_VERSION}


def sacrifice_spirit_group():
    """One atomic group, not four separate creation events."""
    return {"op": "create_token", "controller": "$controller", "quantity": 4, "name": "Spirit Token",
            "characteristics": {"type_line": "Token Creature — Spirit", "literal_token_name_version": 1,
                                "colors": [], "power": "1", "toughness": "1"}}


def sacrifice_unless_escaped_effect():
    return {**fixed_source_sacrifice_effect(), SOURCE_SACRIFICE_FIELD: ESCAPE_ENTRY_SACRIFICE_VERSION}


def sacrifice_unless_paid_effect(color):
    from .spell_mana_counts import MANA_TYPES

    if type(color) is not str or len(color) != 1 or color not in MANA_TYPES:
        raise ValueError("A sacrifice exception needs its original paid mana type")
    return {**fixed_source_sacrifice_effect(), SOURCE_SACRIFICE_FIELD: PAID_ENTRY_SACRIFICE_VERSION,
            "unless_paid": color}


def former_attachment_sacrifice_effect():
    return {**fixed_source_sacrifice_effect(), SOURCE_SACRIFICE_FIELD: FORMER_ATTACHMENT_SACRIFICE_VERSION,
        UNATTACHMENT_SNAPSHOT: '$context.' + UNATTACHMENT_SNAPSHOT}


def cast_participant_sacrifice_draw_effect():
    return {**fixed_source_sacrifice_effect(),
        SOURCE_SACRIFICE_FIELD: CAST_PARTICIPANT_SACRIFICE_DRAW_VERSION,
        CAST_PARTICIPANT_FIELD: CAST_PARTICIPANT_BINDING}


def reflexive_search_sacrifice_effect(child):
    from .rules.source_sacrifice_reflexive_search import FIELD

    return {**fixed_source_sacrifice_effect(),
            SOURCE_SACRIFICE_FIELD: REFLEXIVE_SEARCH_SACRIFICE_VERSION,
            FIELD: child.to_dict()}


def _materialized_identity(value):
    return type(value) is str and bool(value) and value == value.strip() and not value.startswith('$')


def fixed_source_sacrifice_dependencies(effect, *, resolved=False):
    if not isinstance(effect, Mapping):
        return ()
    if SOURCE_SACRIFICE_FIELD not in effect:
        if (effect.get('op'), effect.get('origin'), effect.get('destination')) == (
                'self_zone_move', 'battlefield', 'graveyard'):
            raise ValueError('Battlefield source sacrifice lost its explicit instruction version')
        return ()
    version = effect[SOURCE_SACRIFICE_FIELD]
    from_unattachment = version == FORMER_ATTACHMENT_SACRIFICE_VERSION
    draw_after_cast = version == CAST_PARTICIPANT_SACRIFICE_DRAW_VERSION
    escape_entry_guard = version == ESCAPE_ENTRY_SACRIFICE_VERSION
    expected = fixed_source_sacrifice_effect()
    result_dependencies = ()
    if version == SACRIFICE_FREE_SUBSET_VERSION:
        from .counter_transition_model import COUNTER_TRANSITION_CAPABILITY
        from .fixed_top_exile import FIXED_TOP_EXILE_CAPABILITY

        if not resolved and "_replacement_selections" in effect:
            raise ValueError("The source sacrifice cannot preselect a replacement")
        expected = sacrifice_for_free_subset_effect()
        result_dependencies = (COUNTER_TRANSITION_CAPABILITY, "trigger.placement.apnap",
                               "trigger.effect.fixed_event", FIXED_TOP_EXILE_CAPABILITY,
                               "casting.permission.one_shot_exile_without_mana", "zone.change.destination_replacement")
    elif version == SACRIFICE_TOKEN_VERSION:
        if not resolved and "_replacement_selections" in effect:
            raise ValueError("The source sacrifice cannot preselect a replacement")
        expected = sacrifice_for_spirits_effect()
        result_dependencies = (SACRIFICE_TOKEN_CAPABILITY, "token.creation.fixed_definition", "trigger.effect.fixed_event",
                               "trigger.event.normalized_zone_change", "trigger.placement.apnap",
                               "zone.change.destination_replacement")
    elif escape_entry_guard:
        expected = sacrifice_unless_escaped_effect()
    elif version == PAID_ENTRY_SACRIFICE_VERSION:
        from .spell_mana_counts import MANA_SPENT_COUNTS_CAPABILITY

        expected = sacrifice_unless_paid_effect(effect.get("unless_paid"))
        result_dependencies = (MANA_SPENT_COUNTS_CAPABILITY, "trigger.condition.source_entry_cast")
    elif from_unattachment:
        expected = former_attachment_sacrifice_effect()
    elif draw_after_cast:
        if not resolved and '_replacement_selections' in effect:
            raise ValueError('Source sacrifice draw cannot preselect a replacement')
        expected = cast_participant_sacrifice_draw_effect()
        if resolved:
            participant = effect.get(CAST_PARTICIPANT_FIELD)
            if not _materialized_identity(participant):
                raise ValueError('Source sacrifice draw needs its materialized cast participant')
            expected[CAST_PARTICIPANT_FIELD] = participant
    elif version == REFLEXIVE_SEARCH_SACRIFICE_VERSION:
        from .rules.source_sacrifice_reflexive_search import FIELD, validate_child

        if not resolved and "_replacement_selections" in effect:
            raise ValueError("Source sacrifice cannot preselect a replacement")
        child, result_dependencies = validate_child(effect.get(FIELD))
        expected = reflexive_search_sacrifice_effect(child)
    if from_unattachment and resolved:
        snapshot = effect.get(UNATTACHMENT_SNAPSHOT)
        if not isinstance(snapshot, Mapping):
            raise ValueError('Unattachment sacrifice requires a bound attachment snapshot')
        expected[UNATTACHMENT_SNAPSHOT] = snapshot
    if (set(effect) - {'_replacement_selections'} != set(expected)
            or type(effect[SOURCE_SACRIFICE_FIELD]) is not int
            or type(effect.get('tapped')) is not bool
            or any(effect.get(key) != value for key, value in expected.items())):
        raise ValueError('Source sacrifice requires its closed versioned battlefield instruction')
    selections = effect.get('_replacement_selections', ())
    if not isinstance(selections, (list, tuple)):
        raise ValueError('Source sacrifice replacement selections must be an array')
    from .source_entry_cast_information import SOURCE_ENTRY_ESCAPE_SACRIFICE_CAPABILITY

    return (SOURCE_SACRIFICE_CAPABILITY, SELF_MOVE_CAPABILITY, *result_dependencies,
        *((SOURCE_ENTRY_ESCAPE_SACRIFICE_CAPABILITY,) if escape_entry_guard else ()),
        *((UNATTACHMENT_TRIGGER_CAPABILITY, 'trigger.placement.apnap') if from_unattachment else ()),
        *(('trigger.event.normalized_spell_cast', 'zone.draw.library_to_hand') if draw_after_cast else ()))


@dataclass(frozen=True, slots=True)
class FixedSourceSacrificeIntent:
    actor: str
    source_stack_ref: str
    object_id: str
    logical_object_id: str
    card_ref: str
    reason: str
    replacement_selections: tuple[str | FrozenMap, ...] = ()
    cast_participant: str | None = None
    reflexive_child: FrozenMap | None = None
    escape_entry_guard: bool = False
    unless_paid: str | None = None
    create_spirits: bool = False
    free_subset: bool = False

    def __post_init__(self):
        if not all(map(_materialized_identity, (self.actor, self.source_stack_ref,
                self.object_id, self.logical_object_id, self.card_ref, self.reason))):
            raise ValueError('Source sacrifice requires complete materialized source identities')
        if type(self.free_subset) is not bool or (self.free_subset and (
                self.create_spirits or self.cast_participant is not None or self.reflexive_child is not None
                or self.unless_paid is not None or self.escape_entry_guard)):
            raise ValueError("A source sacrifice exile cannot carry a second consequence")
        if type(self.create_spirits) is not bool or (self.create_spirits and (
                self.cast_participant is not None or self.reflexive_child is not None
                or self.unless_paid is not None or self.escape_entry_guard)):
            raise ValueError("A source sacrifice token result cannot carry a second consequence")
        if self.unless_paid is not None:
            sacrifice_unless_paid_effect(self.unless_paid)
            if self.escape_entry_guard or self.cast_participant is not None or self.reflexive_child is not None:
                raise ValueError("A paid entry cannot share a different sacrifice exception")
        if type(self.escape_entry_guard) is not bool or (
                self.escape_entry_guard and (self.cast_participant is not None or self.reflexive_child is not None)):
            raise ValueError("Entry Escape sacrifice requires its sole original result")
        if self.cast_participant is not None and not _materialized_identity(self.cast_participant):
            raise ValueError('Source sacrifice draw needs its materialized cast participant')
        if self.reflexive_child is not None and (
            not isinstance(self.reflexive_child, FrozenMap) or self.cast_participant is not None
        ):
            raise ValueError("Reflexive sacrifice requires its one immutable consequence")
        if not isinstance(self.replacement_selections, (list, tuple)):
            raise ValueError('Source sacrifice replacement selections must be an array')
        frozen = tuple(freeze_value(value) for value in self.replacement_selections)
        if any(not isinstance(value, (str, FrozenMap)) or isinstance(value, str) and not value
               for value in frozen):
            raise ValueError('Source sacrifice replacement selections must be named or structured')
        object.__setattr__(self, 'replacement_selections', frozen)
