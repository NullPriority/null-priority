"""CR 506.3d and 509.3g. Current attacker status and unblocked occurrences."""
from dataclasses import dataclass
from typing import Any, Protocol

UNBLOCKED_ATTACKER_EVENT='creature.unblocked'
UNBLOCKED_ATTACKER_CAPABILITY='trigger.event.unblocked_attacker'
UNBLOCKED_ATTACKER_VARIANT='source_attacks_unblocked'
CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION = 2
UNBLOCKED_PLAYER_ATTACK_EVENT = "combat.player_attacked_unblocked"
UNBLOCKED_PLAYER_ATTACK_VARIANT = "opponent_attacks_controller_unblocked"
UNBLOCKED_ATTACKER_PLAYER = "$context.attacking_player"


class _CombatRelations(Protocol):
    attackers: dict[str, str]
    blockers: dict[str, list[str]]
    blockers_declared: bool


def current_attacker(combat: _CombatRelations | None, card: Any) -> bool:
    """An attack survives loss of its recipient while the attack edge remains."""
    return (
        combat is not None and card is not None and card.zone == "battlefield"
        and not card.phased_out and isinstance(card.attacking, str) and bool(card.attacking)
        and combat.attackers.get(card.object_id) == card.attacking
    )


def is_unblocked_attacker_after_declaration(
    combat: _CombatRelations, card: Any, *, step: str | None = None,
) -> bool:
    # With no attackers at declaration, blockers may have been skipped.
    # A new attacker in end combat still enters unblocked (CR 506.3d).
    return (
        current_attacker(combat, card)
        and (combat.blockers_declared or step in {"combat_damage", "end_combat"})
        and card.object_id not in combat.blockers
    )


def unblocked_player_attack_condition():
    return {"field": "defender", "op": "eq", "value": "$source.controller"}


def unblocked_source_control_effects(count):
    from .recipient_control_model import recipient_control_effect

    return (
        {"op": "draw", "player": UNBLOCKED_ATTACKER_PLAYER, "count": count, "private": True},
        recipient_control_effect(card="$source.zone_object", controller=UNBLOCKED_ATTACKER_PLAYER),
        {"op": "untap", "card": "$source.zone_object"},
    )


def unblocked_attacker_event_version(value):
    if value is not None and (type(value) is not int or value not in (1, CURRENT_UNBLOCKED_ATTACKER_EVENT_VERSION)):
        raise ValueError('Unsupported unblocked-attacker event version')
    return value


@dataclass(frozen=True,slots=True)
class UnblockedAttackerOccurrence:
    reference:str
    object_id:str
    logical_object_id:str
    controller:str
    defending_player:str
    target_is_player: bool = True

    def __post_init__(self):
        if any(type(v)is not str or not v for v in (self.reference,self.object_id,self.logical_object_id,self.controller,self.defending_player)):
            raise ValueError('Unblocked occurrence requires exact attacker, controller and defending-player identities')
        if type(self.target_is_player) is not bool:
            raise ValueError('Unblocked occurrence target_is_player must be a boolean')

    def semantic_context(self):
        return {'card':self.reference,'card_object_id':self.object_id,'card_object_identity':self.logical_object_id,
            'controller':self.controller,'defending_player':self.defending_player,'types':['creature'],
            'attack_target_is_player':self.target_is_player}



UNBLOCKED_DEFENDER_POISON_CAPABILITY = "counter.producer.fixed_unblocked_defender_poison"
UNBLOCKED_DEFENDER_POISON_MECHANIC = "fixed-unblocked-defender-poison"


def intrinsic_unblocked_condition():
    return {"all": [
        {"field":"card","op":"eq","value":"$source.ref"},
        {"field":"card_object_identity","op":"eq","value":"$source.logical_object_id"},
    ]}


def unblocked_defender_poison_effect():
    return {"op":"place_player_counters","subjects":"target","counter":"poison",
            "amount":1,"source":"$source","target":"$context.defending_player"}


def intrinsic_unblocked_player_condition():
    return {"all": [
        {"field": "card", "op": "eq", "value": "$source.ref"},
        {"field": "card_object_identity", "op": "eq", "value": "$source.logical_object_id"},
        {"field": "attack_target_is_player", "op": "truthy", "value": True},
    ]}


UNBLOCKED_LIFE_ONE_NO_DAMAGE_MECHANIC = "fixed-unblocked-life-one-no-combat-damage"
UNBLOCKED_LIFE_ONE_NO_DAMAGE_CAPABILITIES = (
    "combat.damage.participation.strike_steps",
    "life.change.effect",
    "life.change.set_total",
    "trigger.effect.fixed_event",
    "trigger.event.unblocked_attacker",
    "trigger.placement.apnap",
)


def unblocked_defender_life_one_no_damage_effects():
    return (
        {
            "op": "set_life_total",
            "schema_version": 1,
            "player": "$context.defending_player",
            "value": {"schema_version": 1, "kind": "fixed", "total": 1},
        },
        {"op": "suppress_source_combat_damage", "schema_version": 1},
    )
