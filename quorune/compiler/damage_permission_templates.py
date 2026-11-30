from __future__ import annotations

from . import regex_working_set as re
from ..damage_prevention_permission import (StaticUnpreventableDamageSpec,UNPREVENTABLE_HANDLER,
    UNPREVENTABLE_EVENT)


def static_damage_unpreventability_handler(text):
    frames = ((r"Damage can't be prevented\.?",'global'),
        (r"Combat damage can['’]t be prevented\.?",'all_combat'),
        (r"Damage (?:that would be )?dealt by this creature can't be prevented\.?",'self'),
        (r"Combat damage (?:that would be )?dealt by creatures you control can't be prevented\.?",'controller_creatures_combat'))
    for pattern,scope in frames:
        if re.fullmatch(pattern,text.strip(),re.I):
            spec = StaticUnpreventableDamageSpec(scope)
            return (f'static-unpreventable-damage-{scope}-v1',
                {'handler_id':UNPREVENTABLE_HANDLER,'schema_version':1,'event':UNPREVENTABLE_EVENT,
                 'rule':spec.to_dict()},spec.capability_dependencies)
    return None


def turn_damage_prevention_template(text, *, card_name, source_is_permanent):
    from ..damage_prevention_permission import temporary_damage_prevention_prohibition
    from ..life_gain_permission import temporary_life_gain_effect
    from .damage_templates import FixedDamageRecipient, fixed_damage_effect_template

    if source_is_permanent is not False:
        return None
    normalized = " ".join(text.split())
    if re.fullmatch(
        r"You can['’]t lose the game this turn and your opponents can['’]t win the game this turn\. "
        r"Until end of turn, damage that would reduce your life total to less than 1 reduces it to 1 instead\.?",
        normalized, re.I,
    ):
        from ..rules.turn_match_outcome_protection import TURN_OUTCOME_TEMPLATE, turn_match_outcome_protection

        return TURN_OUTCOME_TEMPLATE, (turn_match_outcome_protection(),), None, ()
    if re.fullmatch(r"Damage can't be prevented this turn\.?", normalized, re.I):
        return (
            "damage-turn-prevention-prohibition-v1",
            (temporary_damage_prevention_prohibition(),), None, (),
        )
    match = re.fullmatch(
        r"Players can't gain life this turn\. Damage can't be prevented this turn\. (?P<damage>.+)",
        normalized, re.I,
    )
    if match is None:
        return None
    damage, removed = re.subn(
        r" \(Shield counters don't prevent this damage as they're removed\.\)$",
        "", match.group("damage"), flags=re.I,
    )
    result = fixed_damage_effect_template(damage, card_name=card_name)
    if (
        result is None or result.target_spec is not None
        or result.recipient not in {FixedDamageRecipient.ANY_TARGET, FixedDamageRecipient.PLAYER_OR_PLANESWALKER}
        or removed and result.recipient is not FixedDamageRecipient.ANY_TARGET
    ):
        return None
    return (
        "damage-turn-life-and-prevention-prohibition-v1",
        (temporary_life_gain_effect("any"), temporary_damage_prevention_prohibition(), *result.effects),
        result.target_schema, (*result.mechanics, "cr-119-life"),
    )


def turn_received_damage_watch_template(text, *, source_is_permanent):
    if source_is_permanent is not False:
        return None
    if not re.fullmatch(
        r"Choose target creature[.] Whenever that creature is dealt damage this turn, "
        r"it deals that much damage to each other creature and each player[.]",
        " ".join(text.split()), re.IGNORECASE,
    ):
        return None
    from ..rules.received_damage_watch import WATCHED_DAMAGE_TEMPLATE, watched_damage_schedule, watched_damage_target_schema

    return WATCHED_DAMAGE_TEMPLATE, (watched_damage_schedule(),), watched_damage_target_schema(), (
        "cr-115-targets", "cr-120-damage", "cr-603-handling-triggered-abilities",
    )
