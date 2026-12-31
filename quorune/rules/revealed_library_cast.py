"""Exact mana-value-bounded library cast instructions and their input scopes."""

from collections.abc import Mapping
from dataclasses import dataclass

from ..replacement.immutable import FrozenMap
from .spell_cast_events import SpellCastEvent


MANA_VALUE_CAST_FIELD = "revealed_library_cast_by_mana_value"
MANA_VALUE_CAST_CONTEXT = "hand_cast_reveal_snapshot"
CAPABILITY = "library.reveal.cast_one_at_committed_mana_value"
DEPENDENCIES = (CAPABILITY, "trigger.effect.fixed_event",
                "trigger.event.normalized_spell_cast", "trigger.placement.apnap")
HAND_CAST_CONDITION = FrozenMap({"all": [
    {"field": "controller", "op": "eq", "value": "$source.controller"},
    {"field": "from", "op": "eq", "value": "hand"},
]})


@dataclass(frozen=True, slots=True)
class HandCastRevealSnapshot:
    controller: str
    source_spell_ref: str
    logical_object_id: str
    mana_value: int

    def __post_init__(self):
        if (any(type(value) is not str or not value or value.startswith("$") for value in (
                self.controller, self.source_spell_ref, self.logical_object_id))
                or type(self.mana_value) is not int or self.mana_value < 0):
            raise ValueError("The reveal requires the original from-hand cast and its mana value")

    def to_dict(self):
        return {"controller": self.controller, "source_spell_ref": self.source_spell_ref,
                "logical_object_id": self.logical_object_id, "mana_value": self.mana_value}

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, Mapping) or set(value) != {
            "controller", "source_spell_ref", "logical_object_id", "mana_value",
        }:
            raise ValueError("The from-hand cast snapshot has an unsupported shape")
        return cls(**value)


def capture_hand_cast_reveal_snapshot(context, controller):
    cast = SpellCastEvent.from_context(context)
    if (cast.origin != "hand" or cast.controller != controller or cast.mana_value is None
            or not cast.mana_value.is_integer()):
        raise ValueError("The reveal requires an actual spell cast from the source controller's hand")
    return HandCastRevealSnapshot(cast.controller, cast.stack_ref, cast.logical_object_id, int(cast.mana_value))


def mana_value_cast_instruction(*, actor="$controller", snapshot=None):
    return {"op": "choose_objects", "player": actor, MANA_VALUE_CAST_FIELD: 1,
            "cast_snapshot": "$context." + MANA_VALUE_CAST_CONTEXT if snapshot is None else snapshot.to_dict()}


def decode_mana_value_cast_instruction(effect, *, actor, allow_symbolic):
    if (not isinstance(effect, Mapping) or set(effect) != {"op", "player", MANA_VALUE_CAST_FIELD, "cast_snapshot"}
            or type(effect[MANA_VALUE_CAST_FIELD]) is not int or effect[MANA_VALUE_CAST_FIELD] != 1):
        raise ValueError("The revealed cast must use its exact version")
    snapshot = None if allow_symbolic else HandCastRevealSnapshot.from_dict(effect["cast_snapshot"])
    if FrozenMap(effect) != FrozenMap(mana_value_cast_instruction(actor=actor, snapshot=snapshot)):
        raise ValueError("The mana-value reveal changed its original player or cast facts")
    return snapshot


def mana_value_cast_payload_dependencies(effect):
    decode_mana_value_cast_instruction(effect, actor="$controller", allow_symbolic=True)
    return DEPENDENCIES


def mana_value_cast_program_dependencies(program):
    if (len(program.effects) != 1 or program.target_schema is not None or program.cost_schema is not None
            or program.event != "spell.cast" or program.active_zone != "battlefield"
            or HAND_CAST_CONDITION != FrozenMap(program.event_condition or {}) or program.handlers or program.trigger_limit is not None):
        raise ValueError("This reveal cast requires its complete battlefield from-hand trigger")
    return mana_value_cast_payload_dependencies(program.effects[0])


ATTACK_POWER_LOOK_VERSION = 2
ATTACK_POWER_LOOK_CAPABILITY = "library.look.cast_one_at_current_attacking_power"
ATTACK_POWER_LOOK_COUNT = 6
ATTACK_POWER_LOOK_EVENT = "creature.attacks"
ATTACK_POWER_LOOK_VARIANT = "controller_attack_batch"
ATTACK_POWER_LOOK_CONDITION = FrozenMap({"field": "controller", "op": "eq", "value": "$source.controller"})
ATTACK_POWER_LOOK_DEPENDENCIES = (
    ATTACK_POWER_LOOK_CAPABILITY, "trigger.effect.fixed_event",
    "trigger.event.normalized_public_action", "trigger.placement.apnap",
)


@dataclass(frozen=True, slots=True)
class AttackingPowerLibraryLook:
    controller: str


def uses_attacking_power_library_look(effect):
    return isinstance(effect, Mapping) and effect.get(MANA_VALUE_CAST_FIELD) == ATTACK_POWER_LOOK_VERSION


def attacking_power_look_instruction(*, actor="$controller"):
    return {"op": "choose_objects", "player": actor, MANA_VALUE_CAST_FIELD: ATTACK_POWER_LOOK_VERSION}


def decode_attacking_power_look(effect, *, actor):
    if (type(effect.get(MANA_VALUE_CAST_FIELD)) is not int
            or FrozenMap(effect) != FrozenMap(attacking_power_look_instruction(actor=actor))
            or type(actor) is not str or not actor):
        raise ValueError("The attacking-power look requires its complete resolving-controller instruction")
    return AttackingPowerLibraryLook(actor)


def attacking_power_look_program_dependencies(program):
    if (len(program.effects) != 1 or program.target_schema is not None or program.cost_schema is not None
            or program.event != ATTACK_POWER_LOOK_EVENT or program.active_zone != "battlefield"
            or FrozenMap(program.event_condition or {}) != ATTACK_POWER_LOOK_CONDITION
            or program.handlers or program.trigger_limit is not None):
        raise ValueError("The attacking-power look requires one untargeted controlled attack-declaration trigger")
    decode_attacking_power_look(program.effects[0], actor="$controller")
    return ATTACK_POWER_LOOK_DEPENDENCIES


ENERGY_LOOK_VERSION = 3
ENERGY_LOOK_CAPABILITY = "library.look.energy_activation_cast_one"
ENERGY_LOOK_TEMPLATE = "energy-activation-private-top-six-cast-v1"
ENERGY_LOOK_DEPENDENCIES = (ENERGY_LOOK_CAPABILITY, "activation.energy.fixed_payment")


@dataclass(frozen=True, slots=True)
class EnergyActivationLibraryLook:
    controller: str


def uses_energy_library_look(effect):
    return isinstance(effect, Mapping) and effect.get(MANA_VALUE_CAST_FIELD) == ENERGY_LOOK_VERSION


def energy_library_look_instruction(*, actor="$controller"):
    return {"op": "choose_objects", "player": actor, MANA_VALUE_CAST_FIELD: ENERGY_LOOK_VERSION}


def decode_energy_library_look(effect, *, actor):
    if (type(effect.get(MANA_VALUE_CAST_FIELD)) is not int
            or FrozenMap(effect) != FrozenMap(energy_library_look_instruction(actor=actor))
            or type(actor) is not str or not actor):
        raise ValueError("The energy activation look requires its original resolving-controller instruction")
    return EnergyActivationLibraryLook(actor)


def energy_library_look_program_dependencies(program):
    from ..compiler.activated_costs import activated_ability_cost
    from ..semantic_runtime.activated_abilities import ActivatedAbilityCatalogHandler
    from ..replacement.immutable import thaw_value

    if ((program.event, program.active_zone) != ("activate", "battlefield")
            or len(program.effects) != 1 or program.target_schema is not None or not program.cost_schema
            or program.event_condition is not None or len(program.handlers) != 1 or program.trigger_limit is not None):
        raise ValueError("The energy look requires its original battlefield activation")
    decode_energy_library_look(program.effects[0], actor="$controller")
    ability = ActivatedAbilityCatalogHandler().validate(program.handlers[0])
    if (ability.builtin_semantic_key != program.key or ability.zones != ("battlefield",)
            or ability.energy_payment != 6 or not ability.tap_source or any(ability.mana.values())
            or ability.choices or ability.complex_symbols or ability.untap_source or ability.exile_source
            or ability.sacrifice_source or ability.discard_source or ability.life_payment or ability.mana_ability
            or ability.sorcery_speed or ability.activation_conditions or ability.loyalty_delta is not None
            or activated_ability_cost(ability) != thaw_value(program.cost_schema)):
        raise ValueError("The private top six cast requires the exact tap and six-energy price")
    return ENERGY_LOOK_DEPENDENCIES


ODD_CAST_VERSION = 4
ODD_CAST_CAPABILITY = "library.reveal.cast_odd_or_draw"
ODD_CAST_CONDITION = FrozenMap({"field": "card", "op": "eq", "value": "$source.ref"})
ODD_CAST_DEPENDENCIES = (
    ODD_CAST_CAPABILITY, "trigger.effect.fixed_event", "trigger.event.normalized_public_action",
    "trigger.placement.apnap", "zone.draw.library_to_hand",
)
# No event-time card facts. The resolving controller and stack reference live
# on RippleResolutionState, so the saved source needs only a closed discriminator.
ODD_CAST_SOURCE = "source_attack_odd_or_draw"


def uses_odd_library_cast(effect):
    return isinstance(effect, Mapping) and effect.get(MANA_VALUE_CAST_FIELD) == ODD_CAST_VERSION


def odd_library_cast_instruction(*, actor="$controller"):
    return {"op": "choose_objects", "player": actor, MANA_VALUE_CAST_FIELD: ODD_CAST_VERSION}


def decode_odd_library_cast(effect, *, actor):
    if (type(actor) is not str or not actor or not isinstance(effect, Mapping)
            or type(effect.get(MANA_VALUE_CAST_FIELD)) is not int
            or FrozenMap(effect) != FrozenMap(odd_library_cast_instruction(actor=actor))):
        raise ValueError("The odd reveal requires its exact resolving-controller instruction")
    return ODD_CAST_SOURCE


def odd_library_cast_program_dependencies(program):
    if (len(program.effects) != 1 or program.target_schema is not None or program.cost_schema is not None
            or program.event != "creature.attacks" or program.active_zone != "battlefield"
            or FrozenMap(program.event_condition or {}) != ODD_CAST_CONDITION
            or program.handlers or program.trigger_limit is not None):
        raise ValueError("The odd reveal requires one untargeted source attack trigger")
    decode_odd_library_cast(program.effects[0], actor="$controller")
    return ODD_CAST_DEPENDENCIES
