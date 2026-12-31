from __future__ import annotations

"""Closed non-object public facts for conditional static characteristics."""

from . import regex_working_set as re

from ..characteristic_fragments import (
    CharacteristicQuantityScope,
    CharacteristicQuantitySpec,
)
from ..continuous_conditions import (
    FixedPublicStateConditionKind,
    FixedPublicStateConditionSpec,
    FixedPublicStateFact,
)
from ..creature_subtypes import canonical_creature_subtype, canonical_creature_subtype_surface
from ..rules.source_references import SourceReferenceSpec
from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from ..target_numeric import TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison
from .descriptor_template_common import public_fact_condition as _condition
from .fixed_numbers import FIXED_COUNT_PATTERN, fixed_number


_NUMBERS = {
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
}
_COLORS = {"black": "B", "blue": "U", "green": "G", "red": "R", "white": "W"}


def greatest_creature_power_control_condition(text: str) -> FixedPublicStateConditionSpec | None:
    """Read closed current greatest-power clauses used by fixed trigger owners."""

    fact = {
        "you control a creature with the greatest power among creatures on the battlefield":
            FixedPublicStateFact.CONTROLS_A_GREATEST_POWER_CREATURE,
        "you control the creature with the greatest power or tied for the greatest power":
            FixedPublicStateFact.CONTROLS_A_GREATEST_POWER_CREATURE,
        "you control each creature on the battlefield with the greatest power":
            FixedPublicStateFact.CONTROLS_EACH_GREATEST_POWER_CREATURE,
    }.get(" ".join(text.casefold().split()))
    if fact is None:
        return None
    return _condition(fact)


def _amount(value: str) -> int | None:
    normalized = value.casefold()
    return int(normalized) if normalized.isdigit() else _NUMBERS.get(normalized)

def opponent_graveyard_minimum_condition(text: str) -> FixedPublicStateConditionSpec | None:
    match = re.fullmatch(
        rf"an opponent has (?P<count>{FIXED_COUNT_PATTERN}) or more cards in their graveyard",
        text, re.IGNORECASE,
    )
    if match is None:
        return None
    amount = fixed_number(match["count"])
    if amount is None or not 0 < amount <= 2147483647:
        return None
    return _condition(FixedPublicStateFact.OPPONENT_GRAVEYARD_COUNT_AT_LEAST, parameter=str(amount))


def _query_condition(
    *,
    amount: int,
    scope: CharacteristicQuantityScope,
    query: ObjectQuerySpec,
    at_most: bool = False,
) -> FixedPublicStateConditionSpec:
    return FixedPublicStateConditionSpec(
        (
            FixedPublicStateConditionKind.QUERY_COUNT_AT_MOST
            if at_most
            else FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST
        ),
        amount=amount,
        quantity=CharacteristicQuantitySpec(scope=scope, query=query,
            schema_version=2 if query.colors_none or (query.zones == ('graveyard',) and query.token is False) else 1),
        schema_version=2,
    )


def fixed_planeswalker_condition_query(subject: str) -> ObjectQuerySpec | None:
    match = re.fullmatch(
        r"(?P<subtype>[A-Za-z][A-Za-z'-]*) planeswalker",
        " ".join(subject.strip().split()),
        re.IGNORECASE,
    )
    if match is None:
        return None
    return ObjectQuerySpec(
        zones=("battlefield",),
        types_all=("planeswalker",),
        subtypes_all=(match.group("subtype").casefold(),),
    )


def fixed_graveyard_condition_query(
    normalized: str,
) -> FixedPublicStateConditionSpec | None:
    if re.fullmatch(
        r"there (?:are|is|'s) no cards? in your graveyard",
        normalized,
        re.IGNORECASE,
    ) is not None:
        return _query_condition(
            amount=0,
            scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
            query=ObjectQuerySpec(zones=("graveyard",),token=False),
            at_most=True,
        )
    presence = re.fullmatch(
        r"(?:a|an) (?P<quality>[A-Za-z][A-Za-z'/-]*) card is in "
        r"your graveyard",
        normalized,
        re.IGNORECASE,
    )
    if presence is None:
        return None
    quality = presence.group("quality").casefold()
    fields: dict[str, object] = {"zones": ("graveyard",), "token": False}
    if quality in {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "instant",
        "kindred",
        "land",
        "planeswalker",
        "sorcery",
    }:
        fields["types_all"] = (quality,)
    elif quality in _COLORS:
        fields["colors_all"] = (_COLORS[quality],)
    elif (subtype := canonical_creature_subtype_surface(quality)) is not None:
        fields["subtypes_all"] = (subtype,)
    else:
        return None
    return _query_condition(
        amount=1,
        scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
        query=ObjectQuerySpec(**fields),
    )


def fixed_public_condition_query_extension(
    normalized: str,
) -> FixedPublicStateConditionSpec | None:
    nonowner = re.fullmatch(
        rf"you control (?P<count>{FIXED_COUNT_PATTERN}) or more permanents you don['’]t own",
        normalized,
        re.IGNORECASE,
    )
    if nonowner is not None:
        amount = fixed_number(nonowner["count"])
        if amount > 0:
            return _query_condition(
                amount=amount,
                scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
                query=ObjectQuerySpec(zones=("battlefield",), controlled_by_nonowner=True),
            )
    if normalized.casefold() == "there are three or more basic land types among lands you control":
        from ..resolution_conditions import THREE_BASIC_LAND_TYPES_CONDITION

        return THREE_BASIC_LAND_TYPES_CONDITION
    if normalized.casefold() == "there are five basic land types among lands you control":
        from ..resolution_conditions import FIVE_BASIC_LAND_TYPES_CONDITION

        return FIVE_BASIC_LAND_TYPES_CONDITION
    nonartifact = re.fullmatch(
        r"you control no nonartifact, non(?P<color>white|blue|black|red|green) creatures", normalized, re.I,
    )
    if nonartifact is not None:
        return _query_condition(amount=0, at_most=True,
            scope=CharacteristicQuantityScope.CONTROLLER_ZONE,
            query=ObjectQuerySpec(zones=("battlefield",), types_all=("creature",),
                                  excluded_types=("artifact",), colors_none=(_COLORS[nonartifact["color"].casefold()],)))
    empty = re.fullmatch(
        r"no (?P<subject>creatures|artifacts|enchantments|lands|planeswalkers|battles|permanents) are on the battlefield",
        normalized, re.IGNORECASE,
    )
    if empty is not None:
        subject = empty['subject'].casefold()
        return _query_condition(amount=0, at_most=True,
            scope=CharacteristicQuantityScope.ALL_ZONES,
            query=ObjectQuerySpec(zones=('battlefield',),
                types_all=() if subject == 'permanents' else (subject[:-1],)))
    absent = re.fullmatch(
        r"there are no (?P<subtype>[A-Za-z][A-Za-z' -]*?)(?P<tokens> tokens)? on the battlefield",
        normalized, re.I,
    )
    if absent is not None:
        subject = absent["subtype"].casefold()
        tokens = bool(absent["tokens"])
        subtype = canonical_creature_subtype(subject) if tokens else canonical_creature_subtype_surface(subject)
        if subtype is None or (not tokens and subject == subtype):
            return None
        # A bare creature subtype includes Kindred permanents. Only an
        # explicit token noun limits the same battlefield-wide membership.
        return _query_condition(
            amount=0, at_most=True, scope=CharacteristicQuantityScope.ALL_ZONES,
            query=ObjectQuerySpec(zones=("battlefield",), subtypes_all=(subtype,), token=True if tokens else None),
        )
    from .collection_quantity_templates import fixed_devotion_condition
    devotion = fixed_devotion_condition(normalized)
    if devotion is not None:
        return devotion
    attached = re.fullmatch(
        r"(?P<count>two|three|four|five|[0-9]+) or more Equipment are "
        r"attached to it",
        normalized,
        re.IGNORECASE,
    )
    if attached is not None:
        amount = _amount(attached.group("count"))
        assert amount is not None and amount > 0
        return _query_condition(
            amount=amount,
            scope=CharacteristicQuantityScope.ATTACHED_TO_SOURCE,
            query=ObjectQuerySpec(
                zones=("battlefield",),
                types_all=("artifact",),
                subtypes_all=("equipment",),
            ),
        )
    any_player = re.fullmatch(
        r"any player controls (?:a|an) "
        r"(?P<color>black|blue|green|red|white) permanent",
        normalized,
        re.IGNORECASE,
    )
    if any_player is not None:
        return _query_condition(
            amount=1,
            scope=CharacteristicQuantityScope.ALL_ZONES,
            query=ObjectQuerySpec(
                zones=("battlefield",),
                colors_all=(_COLORS[any_player.group("color").casefold()],),
            ),
        )
    global_counter = re.fullmatch(
        r"a creature has a (?P<counter>[A-Za-z0-9+/-]+) counter on it",
        normalized,
        re.IGNORECASE,
    )
    if global_counter is None:
        return None
    return _query_condition(
        amount=1,
        scope=CharacteristicQuantityScope.ALL_ZONES,
        query=ObjectQuerySpec(
            zones=("battlefield",),
            types_all=("creature",),
            state_predicate=PermanentStatePredicateSpec(
                counter_name=global_counter.group("counter"),
                minimum_counter_count=1,
            ),
        ),
    )


def _fixed_scalar_fact(
    normalized: str,
) -> FixedPublicStateConditionSpec | None:
    if normalized in {"you've lost life this turn", "you’ve lost life this turn"}:
        normalized = "you lost life this turn"
    facts = {
        "you gained life this turn": (
            FixedPublicStateFact.CONTROLLER_LIFE_GAINED_THIS_TURN,
            1,
        ),
        "you lost life this turn": (
            FixedPublicStateFact.CONTROLLER_LIFE_LOST_THIS_TURN,
            1,
        ),
        "you sacrificed a permanent this turn": (
            FixedPublicStateFact.CONTROLLER_PERMANENTS_SACRIFICED_THIS_TURN,
            1,
        ),
        "another creature entered the battlefield under your control this turn": (
            FixedPublicStateFact.CONTROLLER_OTHER_CREATURES_ENTERED_THIS_TURN,
            1,
        ),
        "an artifact entered the battlefield under your control this turn": (
            FixedPublicStateFact.CONTROLLER_ARTIFACTS_ENTERED_THIS_TURN,
            1,
        ),
        "two or more nonland permanents entered the battlefield under your control this turn": (
            FixedPublicStateFact.CONTROLLER_NONLAND_PERMANENTS_ENTERED_THIS_TURN,
            2,
        ),
        "two or more creatures died under your control this turn": (
            FixedPublicStateFact.CONTROLLER_CREATURES_DIED_THIS_TURN,
            2,
        ),
        "you have more cards in hand than each opponent": (
            FixedPublicStateFact.CONTROLLER_HAND_ADVANTAGE,
            1,
        ),
        "your life total is greater than your starting life total": (
            FixedPublicStateFact.CONTROLLER_LIFE_ABOVE_STARTING,
            1,
        ),
        "your life total is greater than or equal to your starting life total": (
            FixedPublicStateFact.CONTROLLER_AT_OR_ABOVE_STARTING_LIFE,
            1,
        ),
        "your life total is less than your starting life total": (
            FixedPublicStateFact.CONTROLLER_BELOW_STARTING_LIFE,
            1,
        ),
        "your life total is less than or equal to half your starting life total": (
            FixedPublicStateFact.CONTROLLER_AT_OR_BELOW_HALF_STARTING_LIFE,
            1,
        ),
        "an instant card and a sorcery card are in your graveyard": (
            FixedPublicStateFact.CONTROLLER_GRAVEYARD_HAS_INSTANT_AND_SORCERY,
            1,
        ),
    }
    parsed = facts.get(normalized.casefold())
    return _condition(parsed[0], amount=parsed[1]) if parsed is not None else None


def _fixed_history_fact(normalized: str) -> FixedPublicStateConditionSpec | None:
    facts = {
        "a creature died this turn": FixedPublicStateFact.ANY_CREATURE_DIED_THIS_TURN,
        "you attacked this turn": FixedPublicStateFact.CONTROLLER_ATTACKED_THIS_TURN,
        "a permanent left the battlefield under your control this turn": FixedPublicStateFact.CONTROLLER_PERMANENT_LEFT_THIS_TURN,
        "a permanent you controlled left the battlefield this turn": FixedPublicStateFact.CONTROLLER_PERMANENT_LEFT_THIS_TURN,
        "an opponent lost life this turn": FixedPublicStateFact.OPPONENT_LOST_LIFE_THIS_TURN,
    }
    fact = facts.get(normalized.casefold())
    if fact is not None:
        return _condition(fact)
    life = re.fullmatch(
        rf"you (?P<verb>gained|lost) (?P<amount>{FIXED_COUNT_PATTERN}|[0-9]+) or more life this turn",
        normalized, re.IGNORECASE,
    )
    if life is None:
        return None
    amount = fixed_number(life.group("amount"))
    if amount is None or amount <= 0:
        return None
    return _condition(
        FixedPublicStateFact.CONTROLLER_LIFE_GAINED_THIS_TURN
        if life.group("verb").casefold() == "gained"
        else FixedPublicStateFact.CONTROLLER_LIFE_LOST_THIS_TURN,
        amount=amount,
    )


def fixed_source_numeric_condition(normalized: str, *, source_pattern: str | None):
    subject = source_pattern or SourceReferenceSpec('This source').regex_pattern
    numeric = re.fullmatch(
        rf"(?:its|{subject}['’]s) (?P<stat>power|toughness) is "
        r"(?P<amount>[0-9]+) or (?P<bound>greater|less)", normalized, re.I)
    if numeric is None:
        return None
    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY,
        predicate=ObjectQuerySpec(zones=('battlefield',), types_all=('creature',), numeric_characteristic=TargetNumericCharacteristicSpec(
            TargetNumericCharacteristic(numeric['stat'].casefold()),
            TargetNumericComparison.AT_LEAST if numeric['bound'].casefold() == 'greater' else TargetNumericComparison.AT_MOST,
            int(numeric['amount']))), schema_version=2)


def fixed_public_fact_condition(
    text: str,
    *,
    source_name: str, source_pattern: str | None = None,
) -> FixedPublicStateConditionSpec | None:
    """Parse one closed current public-fact threshold."""

    normalized = " ".join(text.strip().rstrip(".").split())
    if normalized.casefold() in {"you've committed a crime this turn",'you have committed a crime this turn'}:
        return _condition(FixedPublicStateFact.CONTROLLER_COMMITTED_CRIME_THIS_TURN)
    shared = re.fullmatch(
        r"you control (?:at least )?(?P<n>two|three|four|five|[1-9][0-9]*)(?: or more)? creatures that share a creature type",
        normalized, re.IGNORECASE,
    )
    if shared and ("at least " in normalized.casefold()) != (" or more " in normalized.casefold()):
        return _condition(FixedPublicStateFact.CONTROLLER_LARGEST_CREATURE_TYPE_GROUP,
                          amount=_amount(shared["n"]))
    common = re.fullmatch(r'(?P<color>white|blue|black|red|green) is the most common color among all permanents or is tied for most common', normalized, re.I)
    if common is not None:
        return _condition(
            FixedPublicStateFact.PERMANENT_COLOR_IS_MOST_COMMON,
            parameter={'white':'W','blue':'U','black':'B','red':'R','green':'G'}[common['color'].casefold()],
            schema_version=7,
        )
    numeric = fixed_source_numeric_condition(normalized, source_pattern=source_pattern)
    if numeric is not None:
        return numeric
    door_count = re.fullmatch(
        r"there are (?P<count>two|[1-9][0-9]*) or more unlocked doors among Rooms you control",
        normalized, re.IGNORECASE,
    )
    if door_count is not None:
        return _condition(FixedPublicStateFact.CONTROLLER_UNLOCKED_ROOM_DOORS, amount=_amount(door_count["count"]))
    distinct = re.fullmatch(
        r"there are (?P<count>four|five|[0-9]+) or more "
        r"(?P<field>card types|mana values) among cards in your graveyard",
        normalized,
        re.IGNORECASE,
    )
    if distinct is not None:
        amount = _amount(distinct.group("count"))
        assert amount is not None and amount > 0
        return _condition(
            (
                FixedPublicStateFact.CONTROLLER_GRAVEYARD_DISTINCT_CARD_TYPES
                if distinct.group("field").casefold() == "card types"
                else FixedPublicStateFact.CONTROLLER_GRAVEYARD_DISTINCT_MANA_VALUES
            ),
            amount=amount,
        )
    scalar = _fixed_scalar_fact(normalized)
    if scalar is not None:
        return scalar
    history = _fixed_history_fact(normalized)
    if history is not None:
        return history
    above_start = re.fullmatch(
        r"(?:you have at least (?P<life_more>[0-9]+) life more"
        r"|your life total is at least (?P<greater>[0-9]+) greater)"
        r" than your starting life total",
        normalized,
        re.IGNORECASE,
    )
    if above_start is not None:
        minimum = int(above_start["life_more"] or above_start["greater"])
        if minimum == 0:
            return _condition(FixedPublicStateFact.CONTROLLER_AT_OR_ABOVE_STARTING_LIFE)
        return _condition(
            FixedPublicStateFact.CONTROLLER_LIFE_ABOVE_STARTING,
            amount=minimum,
        )
    source = SourceReferenceSpec(source_name).regex_pattern
    attacked = re.fullmatch(
        rf"(?:it|This creature|This permanent|{source}) attacked"
        rf"(?P<battle> a battle)? this turn",
        normalized,
        re.IGNORECASE,
    )
    if attacked is not None:
        return _condition(
            (
                FixedPublicStateFact.SOURCE_ATTACKED_BATTLE_THIS_TURN
                if attacked.group("battle")
                else FixedPublicStateFact.SOURCE_ATTACKED_THIS_TURN
            )
        )
    distinct = re.fullmatch(
        r"you attacked with (?P<count>two|three|four|five|[1-9][0-9]*) or more creatures this turn",
        normalized, re.IGNORECASE,
    )
    if distinct is not None:
        amount = _amount(distinct["count"])
        assert amount is not None and amount > 0
        return _condition(FixedPublicStateFact.CONTROLLER_DISTINCT_CREATURES_ATTACKED_THIS_TURN, amount=amount)
    subtype_attack = re.fullmatch(
        r"you attacked with (?P<count>two|three|four|five|[0-9]+) or more "
        r"(?P<subtype>[A-Za-z][A-Za-z'-]*) this turn",
        normalized,
        re.IGNORECASE,
    )
    if subtype_attack is None:
        return None
    amount = _amount(subtype_attack.group("count"))
    assert amount is not None and amount > 0
    subtype = canonical_creature_subtype_surface(
        subtype_attack.group("subtype")
    )
    if subtype is None:
        return None
    return _condition(
        FixedPublicStateFact.CONTROLLER_ATTACKED_WITH_SUBTYPE_THIS_TURN,
        amount=amount,
        parameter=subtype,
    )


__all__ = [
    "fixed_graveyard_condition_query",
    "fixed_planeswalker_condition_query",
    "fixed_public_condition_query_extension",
    "fixed_public_fact_condition",
]
