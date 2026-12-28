"""Closed attack trigger subjects and their public characteristic queries."""

from dataclasses import replace
from . import regex_working_set as re

from ..creature_subtypes import canonical_creature_subtype
from ..native_rules import native
from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from ..qualified_attack_model import (
    ATTACK_FACT_EQUAL_POWER_TOUGHNESS, ATTACK_FACT_PREFIX, QUALIFIED_ATTACK_CAPABILITY, QUALIFIED_ATTACK_VARIANT,
    OPPOSING_PLAYER_ATTACK_TRIGGER_TEMPLATE, OPPOSING_PLAYER_ATTACK_VARIANT,
    opposing_player_attack_condition, qualified_player_defense_condition,
)
from .public_event_binding_spec import (
    FixedPublicEventBindingSpec, public_event_all_conditions as _all_conditions, public_event_binding as _spec,
    public_event_source_subject as _source_subject,
)
from .public_event_query_conditions import public_event_query_conditions
from .public_state_queries import fixed_characteristic_battlefield_query_subject
from ..attack_batch_model import validate_attack_characteristic_query
from ..target_numeric import TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison


_PUBLIC_ATTACK_TRIGGER = re.compile(
    r"^Whenever (?P<subject>this creature|this Vehicle|a creature|"
    r"a creature you control|a creature with flying) "
    r"attacks(?P<alone> alone)?(?: (?P<recipient>you(?: or a planeswalker "
    r"you control)?))?, (?P<body>.+)$",
    re.IGNORECASE,
)
_NAMED_SOURCE_ATTACK = re.compile(
    r"^(?:When|Whenever) (?P<source>.+?) attacks, (?P<body>.+)$",
    re.IGNORECASE,
)
_EACH_OPPONENT_TOP_EXILE_ATTACK_BODY = (
    "each opponent exiles the top card of their library."
)

_CONTROLLED_TOKEN_MIN_POWER = re.compile(
    r"(?P<subtype>[A-Z][A-Za-z'-]*) token you control with power (?P<minimum>[1-9][0-9]{0,2}) or greater", re.I,
)
_CONTROLLED_CREATURE_POWER = re.compile(
    r"creature you control with power (?P<power>0|[1-9][0-9]{0,2}) or (?P<comparison>less|greater)", re.I,
)
_DEFENDING_CREATURE_POWER = re.compile(
    r"(?:When|Whenever) a creature with power (?P<power>0|[1-9][0-9]{0,2}) or greater attacks you, (?P<body>.+)", re.I,
)
_OPPOSING_PLAYER_ATTACK = re.compile(
    r"Whenever a creature(?P<counter> with a counter on it)? attacks one of your opponents, (?P<body>.+)",
    re.I,
)
_ENCHANTED_OR_EQUIPPED = re.compile(
    r"(?P<article>a|another) creature you control that(?: is|['’]s) enchanted or equipped", re.I,
)


_EQUAL_POWER_AND_TOUGHNESS = re.compile(
    r"(?P<article>a|another) creature you control with power equal to its toughness", re.I,
)


def _attack_subject_query(text):
    match = re.fullmatch(r'(?P<article>an?|another) (?P<subject>.+)', text, re.I)
    if match is None: return None
    subject = match['subject']; other = match['article'].casefold() == 'another'
    if subject.casefold() == "vehicle you control":
        return ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), subtypes_all=("vehicle",)), other
    if subject.casefold() == "commander you control":
        return ObjectQuerySpec(zones=("battlefield",), types_all=("creature",), commander=True), other
    token_power = _CONTROLLED_TOKEN_MIN_POWER.fullmatch(subject)
    if token_power is not None:
        subtype = canonical_creature_subtype(token_power['subtype'])
        if subtype is None:
            return None
        query = ObjectQuerySpec(zones=('battlefield',), types_all=('creature',), subtypes_all=(subtype,), token=True,
            numeric_characteristic=TargetNumericCharacteristicSpec(
                TargetNumericCharacteristic.POWER, TargetNumericComparison.AT_LEAST, int(token_power['minimum'])))
        return query, other
    creature_power = _CONTROLLED_CREATURE_POWER.fullmatch(subject)
    if creature_power is not None:
        comparison = (TargetNumericComparison.AT_MOST if creature_power['comparison'].casefold() == 'less'
            else TargetNumericComparison.AT_LEAST)
        query = ObjectQuerySpec(zones=('battlefield',), types_all=('creature',),
            numeric_characteristic=TargetNumericCharacteristicSpec(
                TargetNumericCharacteristic.POWER, comparison, int(creature_power['power'])))
        return query, other
    # The public static query grammar uses plural nouns; attack events supply the creature gate.
    bare = re.fullmatch(r'(?P<types>.+?) you control', subject, re.I)
    if bare:
        terms = tuple(part.strip() for part in re.split(r',?\s+or\s+|,\s*', bare['types'], flags=re.I))
        if all(canonical_creature_subtype(term) is not None for term in terms):
            subject = ' or '.join(canonical_creature_subtype(term) for term in terms) + ' creatures you control'
    subject = re.sub(r'\bcreature\b', 'creatures', subject, flags=re.I)
    counter = re.fullmatch(r'creatures you control with a (?P<name>[A-Za-z0-9+/-]+) counter on (?:it|them)', subject, re.I)
    if counter:
        query = ObjectQuerySpec(zones=('battlefield',), types_all=('creature',),
            state_predicate=PermanentStatePredicateSpec(counter_name=counter['name'], minimum_counter_count=1))
        parsed = ('source_controller', query, other)
    else:
        parsed = fixed_characteristic_battlefield_query_subject(('Other ' if other else '') + subject)
    if parsed is None or parsed[0] != 'source_controller' or parsed[1].any_of:
        return None
    query = parsed[1]
    try:
        query = replace(query, types_all=tuple(sorted(set(query.types_all) | {'creature'})))
        validate_attack_characteristic_query(query)
    except ValueError:
        return None
    return query, parsed[2]


def qualified_attack_binding_spec(text):
    opposing = _OPPOSING_PLAYER_ATTACK.fullmatch(text)
    if opposing is not None:
        return _spec(
            'creature.attacks', OPPOSING_PLAYER_ATTACK_VARIANT, opposing['body'],
            OPPOSING_PLAYER_ATTACK_TRIGGER_TEMPLATE, 'trigger-event-normalized-public-action',
            condition=opposing_player_attack_condition(with_counter=opposing['counter'] is not None),
            capabilities=(QUALIFIED_ATTACK_CAPABILITY,),
        )
    defense = _DEFENDING_CREATURE_POWER.fullmatch(text)
    if defense is not None:
        return _spec('creature.attacks', QUALIFIED_ATTACK_VARIANT, defense['body'],
            'fixed-counter-public-attack-trigger-v1', 'trigger-event-normalized-public-action',
            condition=qualified_player_defense_condition(int(defense['power'])), capabilities=(QUALIFIED_ATTACK_CAPABILITY,))
    match = re.fullmatch(r'(?:When|Whenever) (?P<subject>.+?) attacks(?P<alone> alone)?, (?P<body>.+)', text, re.I)
    if match is None: return None
    subject = match['subject']
    any_subtype = re.fullmatch(r"an? ([a-z][a-z'-]*)", subject, re.I)
    if any_subtype is not None and not match['alone'] and re.fullmatch(
        r"You may have its controller create .+ tapped and attacking\.", match["body"], re.I,
    ):
        from ..creature_subtypes import canonical_creature_subtype
        subtype = canonical_creature_subtype(any_subtype[1])
        if subtype is not None:
            condition = _all_conditions(
                {"field": ATTACK_FACT_PREFIX + "version", "op": "eq", "value": 1},
                {"field": ATTACK_FACT_PREFIX + "subtypes", "op": "contains_any", "value": [subtype]},
            )
            return _spec(
                "creature.attacks", QUALIFIED_ATTACK_VARIANT, match["body"],
                "fixed-counter-public-attack-trigger-v1", "trigger-event-normalized-public-action",
                condition=condition, capabilities=(QUALIFIED_ATTACK_CAPABILITY,),
            )
    attachment = _ENCHANTED_OR_EQUIPPED.fullmatch(subject)
    equal_stats = _EQUAL_POWER_AND_TOUGHNESS.fullmatch(subject)
    closed_subject = attachment or equal_stats
    parsed = _attack_subject_query(f"{closed_subject['article']} creature you control" if closed_subject else subject)
    if parsed is None: return None
    query, excluded = parsed
    conditions = [{'field': ATTACK_FACT_PREFIX + 'version', 'op': 'eq', 'value': 1},
        {'field': 'controller', 'op': 'eq', 'value': '$source.controller'},
        *public_event_query_conditions(query, prefix=ATTACK_FACT_PREFIX)]
    if excluded: conditions.append({'field': 'card', 'op': 'ne', 'value': '$source.ref'})
    if match['alone']: conditions.append({'field': 'attacking_alone', 'op': 'truthy', 'value': True})
    if attachment is not None:
        conditions.append({'any': [
            {'field': ATTACK_FACT_PREFIX + name, 'op': 'eq', 'value': True}
            for name in ('enchanted', 'equipped')
        ]})
    if equal_stats is not None:
        conditions.append({'field': ATTACK_FACT_EQUAL_POWER_TOUGHNESS, 'op': 'eq', 'value': True})
    for name in ('token', 'commander'):
        if getattr(query, name) is not None:
            conditions.append({'field': ATTACK_FACT_PREFIX + name, 'op': 'eq', 'value': getattr(query, name)})
    state = query.state_predicate
    if state is not None:
        for name in ('tapped', 'attacking', 'blocking', 'enchanted', 'equipped', 'modified', 'monstrous'):
            if getattr(state, name) is not None:
                conditions.append({'field': ATTACK_FACT_PREFIX + name, 'op': 'eq', 'value': getattr(state, name)})
        if state.entered_this_turn:
            conditions.append({'field': ATTACK_FACT_PREFIX + 'entered_this_turn', 'op': 'eq', 'value': True})
        if state.counter_name is not None:
            if state.minimum_counter_count != 1: return None
            conditions.append({'field': ATTACK_FACT_PREFIX + 'counter_names', 'op': 'contains_any', 'value': [state.counter_name]})
        if state.minimum_total_counter_count is not None:
            conditions.append({'field': ATTACK_FACT_PREFIX + 'total_counters', 'op': 'gte', 'value': state.minimum_total_counter_count})
    if query.numeric_characteristic is not None:
        numeric = query.numeric_characteristic
        if numeric.characteristic.value not in {'power', 'toughness'}: return None
        conditions.append({'field': ATTACK_FACT_PREFIX + numeric.characteristic.value,
            'op': 'gte' if numeric.comparison.value == 'at_least' else 'lte', 'value': numeric.value})
    return _spec('creature.attacks', QUALIFIED_ATTACK_VARIANT, match['body'],
        'fixed-counter-public-attack-trigger-v1', 'trigger-event-normalized-public-action',
        condition=_all_conditions(*conditions), capabilities=(QUALIFIED_ATTACK_CAPABILITY,))


def attack_food_stats_body_matches(body: str) -> bool:
    normalized = " ".join(body.casefold().split()).replace(
        "a food entered the battlefield under your control",
        "a food entered under your control",
    )
    return normalized == (
        "attacking creatures get +1/+1 until end of turn. if a food entered under your control this turn, "
        "untap those creatures and they get an additional +2/+2 until end of turn."
    )


_FIRST_ATTACK_EXTRA_COMBAT = re.compile(
    r"Whenever (?P<source>.+?) attacks for the first time each turn, "
    r"(?P<body>untap (?:all creatures you control|it and all Samurai you control)\. "
    r"After this phase, there is an additional combat phase\.)", re.I,
)


def public_attack_binding_spec(material_line: str, *, card_name: str | None = None) -> FixedPublicEventBindingSpec | None:
    from ..rules.event_damage_sources import GOADED_ATTACK_VARIANT, goaded_attack_condition

    from ..rules.qualified_attacks import (
        SOURCE_ATTACK_POWER_STATS_DEPENDENCIES, SOURCE_ATTACK_POWER_STATS_TEMPLATE,
        source_attack_power_stats_condition,
    )

    # The power qualifier is checked at declaration. Keep the keyword on the
    # same resolving source effect as the fixed stat change.
    menace_suffix = " and gains menace until end of turn."
    menace = material_line.endswith(menace_suffix)
    stats_line = material_line.removesuffix(menace_suffix) + " until end of turn." if menace else material_line
    parsed = native.parse_source_attack_power_stats(stats_line)
    if parsed is not None:
        source, result_source, minimum, power, toughness = parsed
        if (_source_subject(source, card_name=card_name)
                and (_source_subject(result_source, card_name=card_name) or result_source.casefold() == "it")):
            suffix = menace_suffix if menace else " until end of turn."
            return _spec(
                "creature.attacks", "source_attacks", f"This creature gets {power:+d}/{toughness:+d}{suffix}",
                SOURCE_ATTACK_POWER_STATS_TEMPLATE, "trigger-event-normalized-public-action",
                condition=source_attack_power_stats_condition(minimum), capabilities=SOURCE_ATTACK_POWER_STATS_DEPENDENCIES,
            )

    if material_line.casefold() == "whenever a goaded creature attacks, it deals 1 damage to its controller.":
        return _spec(
            "creature.attacks", GOADED_ATTACK_VARIANT, "it deals 1 damage to its controller.",
            "fixed-counter-goaded-attacker-damage-trigger-v1", "trigger-event-normalized-public-action",
            condition=goaded_attack_condition(),
        )
    first_attack = _FIRST_ATTACK_EXTRA_COMBAT.fullmatch(material_line)
    if first_attack is not None and _source_subject(first_attack["source"], card_name=card_name):
        from ..rules.qualified_attacks import (
            FIRST_SOURCE_ATTACK_BINDING_TEMPLATE, FIRST_SOURCE_ATTACK_HISTORY_CAPABILITY,
            FIRST_SOURCE_ATTACK_VARIANT, first_source_attack_condition,
        )

        return _spec("creature.attacks", FIRST_SOURCE_ATTACK_VARIANT, first_attack["body"],
                     FIRST_SOURCE_ATTACK_BINDING_TEMPLATE, "trigger-event-normalized-public-action",
                     condition=first_source_attack_condition(), capabilities=(FIRST_SOURCE_ATTACK_HISTORY_CAPABILITY,))
    from .affected_player_sacrifice_templates import attack_sacrifice_stat_binding_spec

    if sacrifice := attack_sacrifice_stat_binding_spec(material_line, card_name=card_name):
        return sacrifice
    from ..qualified_attack_model import (
        QUALIFIED_ATTACK_CAPABILITY, QUALIFIED_ATTACK_VARIANT,
        defended_player_condition, defended_player_or_planeswalker_condition, source_attacks_battle_condition,
    )

    battle = re.fullmatch(r"(?:When|Whenever) this creature attacks a battle, (?P<body>.+)", material_line, re.I)
    if battle is not None:
        return _spec("creature.attacks", QUALIFIED_ATTACK_VARIANT, battle["body"],
            "fixed-counter-public-attack-trigger-v1", "trigger-event-normalized-public-action",
            condition=source_attacks_battle_condition(), capabilities=(QUALIFIED_ATTACK_CAPABILITY,))
    if material_line.replace("\u2019", "'").casefold() == (
        "whenever this creature attacks while you don't control another dinosaur, put a stun counter on it."
    ):
        from ..rules.qualified_attacks import NO_OTHER_DINOSAUR_CAPABILITY, no_other_dinosaur_attack_condition

        return _spec(
            "creature.attacks", "source_attacks", "Put a stun counter on this creature.",
            "fixed-counter-public-attack-trigger-v1", "trigger-event-normalized-public-action",
            condition=no_other_dinosaur_attack_condition(), capabilities=(NO_OTHER_DINOSAUR_CAPABILITY,),
        )
    saddled = re.fullmatch(r"(?:When|Whenever) (?P<source>.+?) attacks while saddled, (?P<body>.+)",
        material_line, re.I)
    if saddled is not None and _source_subject(saddled["source"], card_name=card_name):
        from ..saddle import SADDLED_ATTACK_CAPABILITY, saddled_attack_condition
        return _spec("creature.attacks", "source_attacks", saddled["body"],
            "fixed-counter-public-attack-trigger-v1", "trigger-event-normalized-public-action",
            condition=saddled_attack_condition(), capabilities=(SADDLED_ATTACK_CAPABILITY,))
    named_source_attack = _NAMED_SOURCE_ATTACK.fullmatch(material_line)
    from .discard_result_templates import opponent_discard_shortfall_matches
    from ..rules.saga_lore_reward import saga_lore_reward_capabilities, source_attack_condition
    from .saga_lore_reward import source_attack_lore_reward_matches

    if (named_source_attack is not None and _source_subject(named_source_attack["source"], card_name=card_name)
            and source_attack_lore_reward_matches(named_source_attack["body"], card_name)):
        return _spec(
            "creature.attacks", "source_attacks", named_source_attack["body"],
            "fixed-counter-public-attack-trigger-v1", "trigger-event-normalized-public-action",
            condition=source_attack_condition(), capabilities=saga_lore_reward_capabilities(),
        )

    if (
        named_source_attack is not None
        and _source_subject(named_source_attack["source"], card_name=card_name)
        and (
            " ".join(named_source_attack["body"].casefold().split()) == _EACH_OPPONENT_TOP_EXILE_ATTACK_BODY
            or attack_food_stats_body_matches(named_source_attack["body"])
            or opponent_discard_shortfall_matches(named_source_attack["body"])
        )
    ):
        return _spec(
            "creature.attacks",
            "source_attacks",
            named_source_attack["body"],
            "fixed-counter-public-attack-trigger-v1",
            "trigger-event-normalized-public-action",
            condition={"field": "card", "op": "eq", "value": "$source.ref"},
        )
    match = _PUBLIC_ATTACK_TRIGGER.fullmatch(material_line)
    if match is None:
        return qualified_attack_binding_spec(material_line)
    subject = " ".join(match.group("subject").casefold().split())
    recipient = match["recipient"]
    if subject == "this creature" and (match["alone"] is None or recipient is not None):
        return None
    if recipient and recipient.casefold() == "you":
        if subject != "a creature" or match["alone"] is not None:
            return None
        scope = defended_player_condition()
    else:
        scope = defended_player_or_planeswalker_condition() if recipient else None
    return _spec(
        "creature.attacks",
        "source_attacks" if subject == "this creature" else "public_attack_" + subject.replace(" ", "_"),
        match.group("body"),
        "fixed-counter-public-attack-trigger-v1",
        "trigger-event-normalized-public-action",
        condition=_all_conditions(
            {"field": "card", "op": "eq", "value": "$source.ref"}
            if subject in {"this creature", "this vehicle"}
            else None,
            {"field": "controller", "op": "eq", "value": "$source.controller"}
            if subject == "a creature you control"
            else None,
            {"field": "keywords", "op": "contains_any", "value": ["flying"]}
            if subject == "a creature with flying"
            else None,
            {"field": "attacking_alone", "op": "truthy", "value": True}
            if match.group("alone") is not None
            else None,
            scope,
        ),
        capabilities=(QUALIFIED_ATTACK_CAPABILITY,) if scope is not None else (),
    )
