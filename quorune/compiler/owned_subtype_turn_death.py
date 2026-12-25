"""Source-spanned owned subtype death during the observer's turn."""
from ..native_rules import native
native_owned_subtype_turn_death_draw = native.native_owned_subtype_turn_death_draw
from ..creature_subtypes import canonical_creature_subtype
from .public_event_binding_spec import public_event_binding
from ..rules.owned_subtype_turn_death import CAPABILITY, death_condition


def owned_subtype_turn_death_binding(text):
    subtype = native_owned_subtype_turn_death_draw(' '.join(text.split()))
    if subtype is None or canonical_creature_subtype(subtype) != subtype:
        return None
    condition = death_condition(subtype)
    return public_event_binding('creature.dies', f'subtype_{subtype}_dies',
        'you draw cards equal to its power.', 'fixed-counter-public-zone-trigger-v1',
        'trigger-event-normalized-zone-change', condition=condition, capabilities=(CAPABILITY,))
