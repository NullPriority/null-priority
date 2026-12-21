from __future__ import annotations

"""Immutable, unbound consequence of one CR 603.12 fixed action."""

from dataclasses import dataclass
from typing import Any, Mapping

from .creature_power_damage_model import (
    CREATURE_POWER_DAMAGE_OPERATION, OCCURRENCE_POWER_DAMAGE_LKI,
    OCCURRENCE_POWER_DAMAGE_SOURCE, OCCURRENCE_POWER_DAMAGE_VERSION, occurrence_power_damage_in,
)
from .creature_subtypes import canonical_creature_subtype
from .replacement.immutable import FrozenMap, thaw_value
from .scalar_effect_amount_model import PaidCreatureStatSnapshot, ScalarAmountOrigin, scalar_amount_specs


REFLEXIVE_PROGRAM_KIND = 'reflexive_trigger_program'
REFLEXIVE_PAYMENT_MECHANIC = 'fixed-action-reflexive-trigger'
REFLEXIVE_PAYMENT_CAPABILITY = 'trigger.reflexive.fixed_action_result'
DEPARTURE_X_PAYMENT_OPERATION = 'offer_departure_x_player_damage'
BOUND_REFLEXIVE_PROGRAM_VERSION = 2
SELECTED_SACRIFICE_REFLEXIVE_PROGRAM_VERSION = 3
MODAL_REFLEXIVE_PROGRAM_VERSION = 4
BOUND_REFLEXIVE_PROGRAM_VERSIONS = frozenset({
    BOUND_REFLEXIVE_PROGRAM_VERSION,
    SELECTED_SACRIFICE_REFLEXIVE_PROGRAM_VERSION,
    MODAL_REFLEXIVE_PROGRAM_VERSION,
})
SELECTED_REFLEXIVE_SACRIFICE_CAPABILITY = 'trigger.reflexive.selected_sacrifice'
MODAL_REFLEXIVE_SACRIFICE_CAPABILITY = 'trigger.reflexive.selected_sacrifice_modal'
REFLEXIVE_PAID_CREATURE_CONTEXT = 'reflexive_paid_creature'
TOKEN_CREATION_REFLEXIVE_FIELD = 'token_creation_reflexive'
MILL_LAND_REFLEXIVE_KIND = 'mill_land_return_reflexive'
SOURCE_COUNTER_REFLEXIVE_FIELD = 'source_counter_reflexive'
THIRD_SOURCE_TRIGGER_FIELD = 'third_source_resolution_reflexive'
ENTRANT_X_COUNTER_MARKER = 'reflexive_entrant_paid_x_counter'
DEPARTURE_X_PLAYER_DAMAGE_OPERATION = "offer_departure_x_player_damage"
ROLLED_GRAVEYARD_RETURN_FIELD = "combat_d20_reflexive_reanimation"
ROLLED_COMBAT_COUNTER_FIELD = "combat_d20_reflexive_counters"


def _values(value):
    if isinstance(value, Mapping):
        return (leaf for item in value.values() for leaf in _values(item))
    if isinstance(value, (list, tuple)):
        return (leaf for item in value for leaf in _values(item))
    return (value,)


def uses_die_graveyard_reanimation(value):
    return isinstance(value, Mapping) and ROLLED_GRAVEYARD_RETURN_FIELD in value


def bound_reflexive_has_targets(effects):
    for effect in effects:
        if uses_die_graveyard_reanimation(effect) or ROLLED_COMBAT_COUNTER_FIELD in effect:
            return True
        operation = effect.get('op')
        if operation == 'surveil' and effect.get('surveil_return_version') == 1:
            return True
        if operation == DEPARTURE_X_PAYMENT_OPERATION:
            return True
        if operation == DEPARTURE_X_PLAYER_DAMAGE_OPERATION:
            return True
        if operation == 'offer_optional_effect':
            children = effect.get('effects')
            if (isinstance(children, (list, tuple)) and len(children) == 1
                    and isinstance(children[0], Mapping) and children[0].get('op') == 'create_token'
                    and bound_reflexive_has_targets(children)):
                return True
        if operation == 'create_token':
            child = effect.get(TOKEN_CREATION_REFLEXIVE_FIELD)
        elif operation == 'mill':
            followup = effect.get('followup')
            child = (followup.get('reflexive_program')
                     if isinstance(followup, Mapping) and followup.get('kind') == MILL_LAND_REFLEXIVE_KIND else None)
        elif operation == 'place_counters':
            child = effect.get(SOURCE_COUNTER_REFLEXIVE_FIELD, effect.get(THIRD_SOURCE_TRIGGER_FIELD))
        elif operation == 'offer_optional_mana_payment' and effect.get('schema_version') == 4:
            child = effect.get('reflexive_program')
        else:
            continue
        if (isinstance(child, Mapping) and type(child.get('schema_version')) is int
                and child['schema_version'] in BOUND_REFLEXIVE_PROGRAM_VERSIONS
                and child.get('target_schema') is not None):
            return True
    return False


@dataclass(frozen=True, slots=True)
class ReflexiveTriggerProgram:
    effects: tuple[FrozenMap, ...]
    target_schema: FrozenMap | None
    mechanic_ids: tuple[str, ...]
    schema_version: int = 1

    def __post_init__(self):
        if type(self.schema_version) is not int or self.schema_version not in {1, *BOUND_REFLEXIVE_PROGRAM_VERSIONS}:
            raise ValueError('Reflexive trigger programs use a closed versioned schema')
        if self.schema_version == MODAL_REFLEXIVE_PROGRAM_VERSION:
            if (not isinstance(self.effects, (list, tuple)) or self.effects
                    or not isinstance(self.target_schema, Mapping) or 'modes' not in self.target_schema
                    or 'fixed-nonrepeating-modal' not in (self.mechanic_ids or ())):
                raise ValueError('Modal reflexive programs require empty effects, a modal target_schema, and fixed-nonrepeating-modal')
            object.__setattr__(self, 'effects', ())
        elif (not isinstance(self.effects, (list, tuple)) or not 1 <= len(self.effects) <= 4
                or any(not isinstance(effect, Mapping) for effect in self.effects)):
            raise ValueError('Reflexive consequences require one complete typed body')
        else:
            object.__setattr__(self, 'effects', tuple(FrozenMap(effect) for effect in self.effects))
        if self.target_schema is not None:
            if not isinstance(self.target_schema, Mapping) or not self.target_schema:
                raise ValueError('Reflexive targets require a typed schema')
            object.__setattr__(self, 'target_schema', FrozenMap(self.target_schema))
        if (not isinstance(self.mechanic_ids, (list, tuple)) or not self.mechanic_ids
                or any(type(value) is not str or not value for value in self.mechanic_ids)
                or len(set(self.mechanic_ids)) != len(self.mechanic_ids)):
            raise ValueError('Reflexive consequence mechanics are malformed')
        object.__setattr__(self, 'mechanic_ids', tuple(self.mechanic_ids))
        if self.uses_paid_creature and self.schema_version != SELECTED_SACRIFICE_REFLEXIVE_PROGRAM_VERSION:
            raise ValueError('Reflexive paid power requires a selected sacrifice program')
        checked_effects = self.effects
        if self.schema_version == BOUND_REFLEXIVE_PROGRAM_VERSION and any(occurrence_power_damage_in(self.effects)):
            leaf = self.effects[0]
            if (len(self.effects) != 1 or leaf.get('op') != CREATURE_POWER_DAMAGE_OPERATION
                    or type(leaf.get('schema_version')) is not int
                    or leaf.get('schema_version') != OCCURRENCE_POWER_DAMAGE_VERSION
                    or leaf.get('source') != OCCURRENCE_POWER_DAMAGE_SOURCE
                    or leaf.get('source_lki') != OCCURRENCE_POWER_DAMAGE_LKI):
                raise ValueError('Reflexive occurrence programs require one sealed power damage result')
            checked_effects = ({key: value for key, value in leaf.items() if key not in {'source', 'source_lki'}},)
        if (any(effect.get('op') in {'offer_optional_effect', 'offer_optional_mana_payment'} for effect in self.effects)
                or any(isinstance(value, str) and value.startswith(('$context', '$event'))
                       for value in _values(checked_effects))):
            raise ValueError('Reflexive consequences cannot nest payments or borrow an unrepresented antecedent')

    @property
    def uses_paid_creature(self) -> bool:
        return any(spec.origin is ScalarAmountOrigin.REFLEXIVE_PAID_CREATURE
                   for spec in scalar_amount_specs(self.effects))

    def to_dict(self):
        return {'kind': REFLEXIVE_PROGRAM_KIND, 'schema_version': self.schema_version,
            'effects': [thaw_value(effect) for effect in self.effects],
            'target_schema': thaw_value(self.target_schema) if self.target_schema is not None else None,
            'mechanic_ids': list(self.mechanic_ids)}

    @classmethod
    def from_dict(cls, value):
        if (not isinstance(value, Mapping) or set(value) != {'kind', 'schema_version', 'effects', 'target_schema', 'mechanic_ids'}
                or value['kind'] != REFLEXIVE_PROGRAM_KIND):
            raise ValueError('Reflexive trigger programs use a closed versioned schema')
        return cls(effects=value['effects'], target_schema=value['target_schema'],
                   mechanic_ids=value['mechanic_ids'], schema_version=value['schema_version'])


@dataclass(frozen=True, slots=True)
class ReflexivePaidCreatureSnapshot:
    stats: PaidCreatureStatSnapshot
    subtypes: tuple[str, ...]

    def __post_init__(self):
        if (not isinstance(self.stats, PaidCreatureStatSnapshot)
                or not isinstance(self.subtypes, (list, tuple))
                or any(canonical_creature_subtype(value) != value or type(value) is not str
                       for value in self.subtypes)
                or tuple(self.subtypes) != tuple(sorted(set(self.subtypes)))):
            raise ValueError('Reflexive payment requires sealed creature stats and canonical subtypes')
        object.__setattr__(self, 'subtypes', tuple(self.subtypes))

    def to_dict(self):
        return {'stats': self.stats.to_dict(), 'subtypes': list(self.subtypes)}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {'stats', 'subtypes'}:
            raise ValueError('Reflexive paid creature characteristics are unavailable or malformed')
        return cls(PaidCreatureStatSnapshot.from_dict(value['stats']), value['subtypes'])


@dataclass(frozen=True, slots=True)
class CollectEvidenceIntent:
    actor: str
    parent: str
    defender: str
    cards: tuple[tuple[str, str], ...]


@dataclass(frozen=True, slots=True)
class QueueReflexiveTriggerIntent:
    controller: str
    parent_stack_ref: str
    program: FrozenMap
    paid_creature: ReflexivePaidCreatureSnapshot | None = None
    paid_energy: int | None = None
    paid_mana: int | None = None
    payment_receipts: tuple[str, ...] | None = None

    @staticmethod
    def entrant_receipts(stack_ref):
        # The admitted entrant program offers exactly one payment per frame.
        return (f"{stack_ref}/entrant-x",)

    def __post_init__(self):
        if any(type(value) is not str or not value for value in (self.controller, self.parent_stack_ref)):
            raise ValueError('Reflexive trigger creation requires its locked controller and parent frame')
        object.__setattr__(self, 'program', FrozenMap(self.program))
        program = ReflexiveTriggerProgram.from_dict(self.program)
        if (self.paid_creature is not None and not isinstance(self.paid_creature, ReflexivePaidCreatureSnapshot)
                or program.uses_paid_creature != (self.paid_creature is not None)):
            raise ValueError('Reflexive consequence and paid creature receipt do not agree')
        if self.paid_energy is not None:
            if (type(self.paid_energy) is not int or self.paid_energy <= 0
                    or self.paid_mana is not None or self.paid_creature is not None):
                raise ValueError("Malformed reflexive energy receipt")
        entrant = any(ENTRANT_X_COUNTER_MARKER in effect for effect in program.effects)
        if (entrant != (self.paid_mana is not None)
                or entrant and (self.paid_creature is not None or type(self.paid_mana) is not int or self.paid_mana < 0)):
            raise ValueError('Reflexive entrant consequence requires its paid mana value')
        if self.payment_receipts is not None and (
            not entrant or type(self.payment_receipts) is not tuple
            or self.payment_receipts != self.entrant_receipts(self.parent_stack_ref)
        ):
            raise ValueError("Reflexive receipts disagree with the payment frame")


@dataclass(frozen=True, slots=True)
class QueueRevealUntilReflexiveIntent:
    controller: str
    parent_stack_ref: str
    revealed_logical_object_id: str

    def __post_init__(self):
        if any(type(value) is not str or not value for value in (
            self.controller, self.parent_stack_ref, self.revealed_logical_object_id,
        )):
            raise ValueError('A reveal reflexive trigger requires the original frame and revealed incarnation')
