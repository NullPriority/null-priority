from __future__ import annotations

"""Closed Oracle grammar for fixed controller spell-cost reductions."""

from . import regex_working_set as re
from .descriptor_template_common import descriptor_envelope
from typing import Any, Mapping

from ..creature_subtypes import canonical_creature_subtype
from ..card_programs.admission import REQUIRES_COMPLETE_CARD_PROGRAM_FIELD
from ..cast_cost_modifiers import (
    SPELL_MANA_FLOOR_CAPABILITY, SPELL_MANA_FLOOR_HANDLER_ID, SPELL_MANA_FLOOR_TEMPLATE, FixedSpellManaFloorSpec,
)
from ..basic_land_types import LAND_SUBTYPES
from ..object_predicate import ObjectQueryError, ObjectQuerySpec
from ..object_predicate import PermanentStatePredicateSpec
from ..self_cast_reductions import (
    CastReductionMetric,
    CastReductionMetricKind,
    CastReductionObjectQuery,
    CastReductionQueryScope,
    CastReductionTurnFact,
    SelfSpellCostReductionSpec,
    SelfSpellCostReductionTerm,
)
from ..rules.self_cost_turn_counts import self_cost_turn_count_dependencies
from ..rules.self_cost_public_counters import self_cost_public_counter_dependencies
from ..rules.self_cost_numeric_counts import self_cost_numeric_count_dependencies
from ..target_numeric import TargetNumericCharacteristic, TargetNumericCharacteristicSpec, TargetNumericComparison
from ..semantic_runtime.cast_costs import (
    FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID,
    FIXED_SPELL_COST_REDUCTION_EVENT,
    FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
    SELF_SPELL_COST_REDUCTION_CAPABILITY_ID,
    SELF_SPELL_COST_REDUCTION_HANDLER_ID,
)


CastCostModifierTemplate = tuple[
    str,
    Mapping[str, Any],
    str | tuple[str, ...],
]


_CARD_TYPES = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "instant",
        "land",
        "planeswalker",
        "sorcery",
    }
)
_COLORS = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}
_SUPERTYPES = frozenset({"legendary", "snow"})
_NONCREATURE_SUBTYPES = frozenset(
    {"arcane", "aura", "cave", "equipment", "lesson", "saga", "vehicle"}
)

_SELF_REDUCTION = re.compile(
    r"^This spell costs (?P<amount>(?:\{(?:[1-9][0-9]*|[WUBRGC])\})+) "
    r"less to cast (?P<metric>.+?)\.?$",
    re.IGNORECASE,
)
_SELF_VARIABLE_REDUCTION = re.compile(
    r"^This spell costs \{X\} less to cast, where X is "
    r"(?P<metric>.+?)\.?$",
    re.IGNORECASE,
)
_OWN_GRAVEYARD_TYPE_REDUCTION = re.compile(
    r"^This spell costs (?P<amount>\{[1-9][0-9]*\}) less to cast "
    r"for each card type among cards in your graveyard\.?$",
    re.IGNORECASE,
)
_DOMAIN_REDUCTION = re.compile(
    r"^Domain — This spell costs (?P<amount>\{[1-9][0-9]*\}) less to cast "
    r"for each basic land type among lands you control\.?$",
    re.IGNORECASE,
)
_DOUBLE_PUBLIC_REDUCTION = re.compile(
    r"^This spell costs (?P<first>\{[1-9][0-9]*\}) less to cast if you "
    r"control an artifact and (?P<second>\{[1-9][0-9]*\}) less to cast if "
    r"you control an enchantment\.?$",
    re.IGNORECASE,
)
_LEADING_SELF_THRESHOLD = re.compile(
    r"^If (?P<condition>.+?), this spell costs "
    r"(?P<amount>\{[1-9][0-9]*\}) less to cast\.?$",
    re.IGNORECASE,
)
_LIFE_DIFFERENCE_REDUCTION = re.compile(
    r"^If your life total is less than your starting life total, this spell "
    r"costs \{X\} less to cast, where X is the difference\.?$",
    re.IGNORECASE,
)
_DISTINCT_LAND_NAME_REDUCTION = re.compile(
    r"^This spell costs \{X\} less to cast, where X is the number of "
    r"differently named lands you control\.?$",
    re.IGNORECASE,
)
_COUNT_WORDS = {
    "one": 1,
    "two": 2,
    "three": 3,
    "four": 4,
    "five": 5,
    "six": 6,
    "seven": 7,
    "eight": 8,
    "nine": 9,
    "ten": 10,
}
_COUNT_PATTERN = r"(?:[1-9][0-9]*|one|two|three|four|five|six|seven|eight|nine|ten)"


def _count_value(value: str) -> int:
    return int(value) if value.isdigit() else _COUNT_WORDS[value.casefold()]


def _reduction_pairs(token: str) -> tuple[tuple[str, int], ...] | None:
    if re.fullmatch(r"(?:\{(?:[1-9][0-9]*|[WUBRGC])\})+",token) is None:
        return None
    amounts: dict[str,int] = {}
    for value in re.findall(r'\{([^{}]+)\}',token):
        key='GENERIC' if value.isdigit() else value
        amounts[key]=amounts.get(key,0)+(int(value) if value.isdigit() else 1)
    return tuple(sorted(amounts.items()))


def _without_ability_word(text: str) -> str:
    normalized = " ".join(text.strip().split())
    if _DOMAIN_REDUCTION.fullmatch(normalized) is not None:
        return normalized
    return re.sub(
        r"^[A-Za-z][A-Za-z ]+ (?:—|�) ",
        "",
        normalized,
    )


def _singular_quality(value: str) -> str:
    normalized = " ".join(value.casefold().split())
    irregular = {"elves": "elf", "dwarves": "dwarf"}
    if normalized in irregular:
        return irregular[normalized]
    if normalized.endswith("ies"):
        return normalized[:-3] + "y"
    if normalized.endswith("s") and not normalized.endswith("ss"):
        return normalized[:-1]
    return normalized


def _quality_query(value: str, *, zone: str) -> ObjectQuerySpec | None:
    normalized = " ".join(value.casefold().split())
    normalized = re.sub(r"^(?:a|an) ", "", normalized)
    normalized = re.sub(r" cards?$", "", normalized)
    fields: dict[str, Any] = {"zones": (zone,)}
    if zone=='graveyard':fields['token']=False
    if normalized in {"permanent", "permanents"}:
        pass
    elif normalized in {"card", "cards"}:
        pass
    elif normalized in {"nonland permanent", "nonland permanents"}:
        fields["excluded_types"] = ("land",)
    elif normalized in {"creature", "creatures"}:
        fields["types_all"] = ("creature",)
    elif normalized in {"land", "lands"}:
        fields["types_all"] = ("land",)
    elif normalized in {"artifact", "artifacts"}:
        fields["types_all"] = ("artifact",)
    elif normalized in {"enchantment", "enchantments"}:
        fields["types_all"] = ("enchantment",)
    elif normalized in {"artifact creature", "artifact creatures"}:
        fields["types_all"] = ("artifact", "creature")
    elif normalized in {
        "instant and sorcery",
        "instant or sorcery",
        "instant and/or sorcery",
    }:
        fields["types_any"] = ("instant", "sorcery")
    elif normalized in {"artifact and/or creature", "artifact or creature"}:
        fields["types_any"] = ("artifact", "creature")
    elif normalized in {"noncreature artifact", "noncreature artifacts"}:
        fields["types_all"] = ("artifact",)
        fields["excluded_types"] = ("creature",)
    elif normalized in {"noncreature enchantment", "noncreature enchantments"}:
        fields["types_all"] = ("enchantment",)
        fields["excluded_types"] = ("creature",)
    elif normalized=='noncreature, nonland':
        fields['excluded_types']=('creature','land')
    elif normalized in {"legendary creature", "legendary creatures"}:
        fields["types_all"] = ("creature",)
        fields["supertypes_all"] = ("legendary",)
    elif normalized in {"basic land", "basic lands"}:
        fields["types_all"] = ("land",)
        fields["supertypes_all"] = ("basic",)
    elif normalized == "green permanent":
        fields["colors_all"] = ("G",)
    elif normalized in {"green creature", "green creatures"}:
        fields["types_all"] = ("creature",)
        fields["colors_all"] = ("G",)
    elif normalized == "multicolored permanent":
        fields["minimum_color_count"] = 2
    elif normalized == "creature with flying":
        fields["types_all"] = ("creature",)
        fields["keywords_all"] = ("flying",)
    elif normalized == "creature with a +1/+1 counter on it":
        fields["types_all"] = ("creature",)
        fields["state_predicate"] = PermanentStatePredicateSpec(
            counter_name="+1/+1",
            minimum_counter_count=1,
        )
    elif normalized == "permanent with oil counters on it":
        fields["state_predicate"] = PermanentStatePredicateSpec(
            counter_name="oil",
            minimum_counter_count=1,
        )
    elif normalized in {"human creature", "human creatures"}:
        fields["types_all"] = ("creature",)
        fields["subtypes_all"] = ("human",)
    elif normalized in {"non-human creature", "non-human creatures"}:
        fields["types_all"] = ("creature",)
        fields["excluded_subtypes"] = ("human",)
    else:
        subtype = _singular_quality(normalized)
        if subtype in LAND_SUBTYPES:
            return ObjectQuerySpec(**fields,types_all=('land',),subtypes_all=(subtype,))
        subtype = (
            subtype
            if subtype in _NONCREATURE_SUBTYPES
            else canonical_creature_subtype(subtype)
        )
        if subtype is None:
            return None
        fields["subtypes_all"] = (subtype,)
    try:
        return ObjectQuerySpec(**fields)
    except ObjectQueryError:
        return None


def _relative_query(
    scope: CastReductionQueryScope,
    query: ObjectQuerySpec | None,
) -> CastReductionObjectQuery | None:
    if query is None:
        return None
    return CastReductionObjectQuery(scope=scope, query=query)


def _term(
    reduction: tuple[tuple[str, int], ...],
    metric: CastReductionMetric,
) -> SelfSpellCostReductionTerm:
    return SelfSpellCostReductionTerm(reduction=reduction, metric=metric)


def _public_condition_metric(condition: str) -> CastReductionMetric | None:
    if " ".join(condition.casefold().split()) == "if a creature is attacking you":
        return CastReductionMetric(
            kind=CastReductionMetricKind.CREATURE_ATTACKING_CONTROLLER,
            schema_version=4,
        )
    legacy=_legacy_public_condition_metric(condition)
    if legacy is not None:return legacy
    legacy=_turn_fact_metric(condition)
    if legacy is not None:return legacy
    from .public_state_queries import fixed_public_state_condition
    public=fixed_public_state_condition(re.sub(r'^if ', '', condition.strip(), flags=re.I),source_name='Source')
    return CastReductionMetric(kind=CastReductionMetricKind.PUBLIC_STATE,public_state=public,schema_version=5) if public is not None else None


def _legacy_public_condition_metric(condition: str) -> CastReductionMetric | None:
    normalized = " ".join(condition.casefold().split())
    normalized = normalized.removeprefix("if ")
    patterns = (
        (
            r"there is (?P<quality>.+?) in your graveyard",
            CastReductionQueryScope.CONTROLLER_ZONE,
            1,
        ),
        (
            rf"you have (?P<count>{_COUNT_PATTERN}) or more (?P<quality>.+?) in your graveyard",
            CastReductionQueryScope.CONTROLLER_ZONE,
            None,
        ),
        (
            rf"you control (?P<count>{_COUNT_PATTERN}) or more (?P<quality>.+)",
            CastReductionQueryScope.CONTROLLER_ZONE,
            None,
        ),
        (
            r"you control (?P<quality>.+)",
            CastReductionQueryScope.CONTROLLER_ZONE,
            1,
        ),
        (
            rf"an opponent controls (?P<count>{_COUNT_PATTERN}) or more (?P<quality>.+)",
            CastReductionQueryScope.ANY_OPPONENT,
            None,
        ),
        (
            r"an opponent controls (?P<quality>.+)",
            CastReductionQueryScope.ANY_OPPONENT,
            1,
        ),
        (
            rf"your opponents control (?P<count>{_COUNT_PATTERN}) or more (?P<quality>.+)",
            CastReductionQueryScope.OPPONENTS_COMBINED,
            None,
        ),
        (
            rf"there are (?P<count>{_COUNT_PATTERN}) or more (?P<quality>.+) on the battlefield",
            CastReductionQueryScope.ALL_ZONES,
            None,
        ),
        (
            rf"an opponent has (?P<count>{_COUNT_PATTERN}) or more (?P<quality>.+) in their graveyard",
            CastReductionQueryScope.ANY_OPPONENT,
            None,
        ),
    )
    if normalized == "an opponent controls no basic lands":
        query = _relative_query(
            CastReductionQueryScope.ANY_OPPONENT,
            _quality_query("basic lands", zone="battlefield"),
        )
        return (
            CastReductionMetric(
                kind=CastReductionMetricKind.FIXED_PUBLIC_THRESHOLD,
                queries=(query,),
                maximum=0,
            )
            if query is not None
            else None
        )
    if normalized == "an opponent has no cards in hand":
        return CastReductionMetric(
            kind=CastReductionMetricKind.OPPONENT_HAND_COUNT,
            maximum=0,
            schema_version=2,
        )
    if normalized == "there are ten or more creature cards total in all graveyards":
        query = _relative_query(
            CastReductionQueryScope.ALL_ZONES,
            _quality_query("creature cards", zone="graveyard"),
        )
        return (
            CastReductionMetric(
                kind=CastReductionMetricKind.FIXED_PUBLIC_THRESHOLD,
                queries=(query,),
                minimum=10,
                schema_version=2,
            )
            if query is not None
            else None
        )
    if normalized == "an opponent controls at least four more creatures than you":
        opponent = _relative_query(
            CastReductionQueryScope.ANY_OPPONENT,
            _quality_query("creatures", zone="battlefield"),
        )
        controller = _relative_query(
            CastReductionQueryScope.CONTROLLER_ZONE,
            _quality_query("creatures", zone="battlefield"),
        )
        return (
            CastReductionMetric(
                kind=CastReductionMetricKind.OPPONENT_COUNT_DIFFERENCE,
                queries=(opponent, controller),
                minimum=4,
                schema_version=2,
            )
            if opponent is not None and controller is not None
            else None
        )
    if normalized == "you control a human creature and a non-human creature":
        queries = tuple(
            value
            for value in (
                _relative_query(
                    CastReductionQueryScope.CONTROLLER_ZONE,
                    _quality_query(quality, zone="battlefield"),
                )
                for quality in ("human creature", "non-human creature")
            )
            if value is not None
        )
        return (
            CastReductionMetric(
                kind=CastReductionMetricKind.FIXED_PUBLIC_THRESHOLD,
                queries=queries,
                minimum=1,
                require_all=True,
            )
            if len(queries) == 2
            else None
        )
    for pattern, scope, default_count in patterns:
        match = re.fullmatch(pattern, normalized)
        if match is None:
            continue
        raw_count = match.groupdict().get("count")
        count = _count_value(raw_count) if raw_count else int(default_count or 0)
        quality = match.group("quality")
        zone = "graveyard" if "graveyard" in pattern else "battlefield"
        query = _relative_query(scope, _quality_query(quality, zone=zone))
        if query is None:
            return None
        return CastReductionMetric(
            kind=CastReductionMetricKind.FIXED_PUBLIC_THRESHOLD,
            queries=(query,),
            minimum=count,
        )
    return None


def _turn_fact_metric(condition: str) -> CastReductionMetric | None:
    normalized = " ".join(condition.casefold().split())
    if normalized == "as long as you've drawn two or more cards this turn":
        return CastReductionMetric(
            kind=CastReductionMetricKind.CONTROLLER_DRAW_COUNT,
            minimum=2,
            schema_version=2,
        )
    fact = {
        "if a creature died this turn": CastReductionTurnFact.CREATURE_DIED,
        "if you've cast another spell this turn": (
            CastReductionTurnFact.CONTROLLER_CAST_ANOTHER_SPELL
        ),
        "if an opponent cast two or more spells this turn": (
            CastReductionTurnFact.OPPONENT_CAST_TWO_SPELLS
        ),
        "during your turn": CastReductionTurnFact.CONTROLLER_TURN,
        "if you attacked this turn": CastReductionTurnFact.CONTROLLER_ATTACKED,
        "if you've sacrificed a permanent this turn": (
            CastReductionTurnFact.CONTROLLER_SACRIFICED_PERMANENT
        ),
        "if you've cast an instant or sorcery spell this turn": (
            CastReductionTurnFact.CONTROLLER_CAST_INSTANT_OR_SORCERY
        ),
    }.get(normalized)
    return (
        CastReductionMetric(
            kind=CastReductionMetricKind.TURN_FACT,
            turn_fact=fact,
        )
        if fact is not None
        else None
    )


def _scalar_count_metric(normalized: str) -> CastReductionMetric | None:
    kind = {
        'opponent': CastReductionMetricKind.OPPONENT_COUNT,
        'opponent you have': CastReductionMetricKind.OPPONENT_COUNT,
        'creature in your party': CastReductionMetricKind.PARTY_SIZE,
        'color among permanents you control': CastReductionMetricKind.PERMANENT_COLOR_COUNT,
        'land your opponents control that could produce {c}': CastReductionMetricKind.OPPONENT_COLORLESS_LAND_COUNT,
        'lands your opponents control that could produce {c}': CastReductionMetricKind.OPPONENT_COLORLESS_LAND_COUNT,
    }.get(normalized)
    if kind is None:
        return None
    return CastReductionMetric(kind=kind, schema_version=1 if kind is CastReductionMetricKind.OPPONENT_COUNT else 2)


def _numeric_creature_count_metric(value: str) -> CastReductionMetric | None:
    match = re.fullmatch(r'creature you control with (?P<stat>power|toughness) (?P<amount>[0-9]+) or (?P<bound>greater|less)', value)
    if match is None:
        return None
    predicate = TargetNumericCharacteristicSpec(TargetNumericCharacteristic(match['stat']),
        TargetNumericComparison.AT_LEAST if match['bound'] == 'greater' else TargetNumericComparison.AT_MOST,
        int(match['amount']))
    return CastReductionMetric(kind=CastReductionMetricKind.OBJECT_COUNT,
        queries=(CastReductionObjectQuery(CastReductionQueryScope.CONTROLLER_ZONE,
            ObjectQuerySpec(zones=('battlefield',), types_all=('creature',), numeric_characteristic=predicate)),))


def _object_count_metric(value: str) -> CastReductionMetric | None:
    normalized = " ".join(value.casefold().split())
    if normalized == 'counter among players and permanents':
        return CastReductionMetric(kind=CastReductionMetricKind.PUBLIC_COUNTER_TOTAL, schema_version=2)
    scalar = _scalar_count_metric(normalized) or _numeric_creature_count_metric(normalized)
    if scalar is not None:
        return scalar
    queries: list[CastReductionObjectQuery] = []
    turn_value = {
        "creature that died this turn": CastReductionTurnFact.CREATURE_DEATH_COUNT,
        "spell your opponents have cast this turn": CastReductionTurnFact.OPPONENT_SPELL_CAST_COUNT,
        "card you've drawn this turn": CastReductionTurnFact.CONTROLLER_CARD_DRAW_COUNT,
        "card you've cycled or discarded this turn": (
            CastReductionTurnFact.CONTROLLER_DISCARDED_COUNT
        ),
        "1 life you gained this turn": (
            CastReductionTurnFact.CONTROLLER_LIFE_GAINED_AMOUNT
        ),
        "creature you attacked with this turn": (
            CastReductionTurnFact.CONTROLLER_ATTACKED_CREATURE_COUNT
        ),
        "opponent you attacked this turn": (
            CastReductionTurnFact.OPPONENTS_ATTACKED_COUNT
        ),
        "creature that attacked this turn": (
            CastReductionTurnFact.CONTROLLER_ATTACKED_CREATURE_COUNT
        ),
        "permanent sacrificed this turn": (
            CastReductionTurnFact.CONTROLLER_SACRIFICED_PERMANENT_COUNT
        ),
        "other spell cast this turn": (
            CastReductionTurnFact.CONTROLLER_OTHER_SPELL_CAST_COUNT
        ),
        "1 life your opponents have lost this turn": (
            CastReductionTurnFact.OPPONENT_LIFE_LOST_AMOUNT
        ),
    }.get(normalized)
    if turn_value is not None:
        return CastReductionMetric(
            kind=CastReductionMetricKind.TURN_VALUE,
            turn_fact=turn_value,
            schema_version=2,
        )
    if normalized in {"attacking creature", "attacking creatures"}:
        parts = (
            (
                CastReductionQueryScope.ALL_ZONES,
                "creature",
                "battlefield",
            ),
        )
    elif normalized in {
        "attacking creature you control",
        "attacking creatures you control",
    }:
        query = ObjectQuerySpec(
            zones=("battlefield",),
            types_all=("creature",),
            state_predicate=PermanentStatePredicateSpec(attacking=True),
        )
        return CastReductionMetric(
            kind=CastReductionMetricKind.OBJECT_COUNT,
            queries=(
                CastReductionObjectQuery(
                    CastReductionQueryScope.CONTROLLER_ZONE,
                    query,
                ),
            ),
            schema_version=2,
        )
    elif normalized == "modified creature you control":
        query = ObjectQuerySpec(
            zones=("battlefield",),
            types_all=("creature",),
            state_predicate=PermanentStatePredicateSpec(modified=True),
        )
        return CastReductionMetric(
            kind=CastReductionMetricKind.OBJECT_COUNT,
            queries=(
                CastReductionObjectQuery(
                    CastReductionQueryScope.CONTROLLER_ZONE,
                    query,
                ),
            ),
            schema_version=2,
        )
    elif normalized == "creature you control with a +1/+1 counter on it":
        query = ObjectQuerySpec(
            zones=("battlefield",),
            types_all=("creature",),
            state_predicate=PermanentStatePredicateSpec(
                counter_name="+1/+1",
                minimum_counter_count=1,
            ),
        )
        return CastReductionMetric(
            kind=CastReductionMetricKind.OBJECT_COUNT,
            queries=(
                CastReductionObjectQuery(
                    CastReductionQueryScope.CONTROLLER_ZONE,
                    query,
                ),
            ),
            schema_version=2,
        )
    elif normalized == "cave you control and each cave card in your graveyard":
        parts = (
            (CastReductionQueryScope.CONTROLLER_ZONE, "Cave", "battlefield"),
            (CastReductionQueryScope.CONTROLLER_ZONE, "Cave card", "graveyard"),
        )
    elif normalized == "permanent you control with oil counters on it":
        parts = ((CastReductionQueryScope.CONTROLLER_ZONE, "permanent with oil counters on it", "battlefield"),)
    elif match := re.fullmatch(
        r"(?P<quality>.+?) you own in exile and in your graveyard",
        normalized,
    ):
        parts = tuple(
            (CastReductionQueryScope.CONTROLLER_ZONE, match.group("quality"), zone)
            for zone in ("exile", "graveyard")
        )
    elif match := re.fullmatch(r"(?P<quality>.+?) in your graveyard", normalized):
        parts = ((CastReductionQueryScope.CONTROLLER_ZONE, match.group("quality"), "graveyard"),)
    elif match := re.fullmatch(r"(?P<quality>.+?) on the battlefield", normalized):
        parts = ((CastReductionQueryScope.ALL_ZONES, match.group("quality"), "battlefield"),)
    elif match := re.fullmatch(r"(?P<quality>.+?) your opponents control", normalized):
        parts = ((CastReductionQueryScope.OPPONENTS_COMBINED, match.group("quality"), "battlefield"),)
    elif match := re.fullmatch(r"(?P<quality>.+?) you control", normalized):
        parts = ((CastReductionQueryScope.CONTROLLER_ZONE, match.group("quality"), "battlefield"),)
    else:
        return None
    for scope, quality, zone in parts:
        query = _relative_query(scope, _quality_query(quality, zone=zone))
        if query is None:
            return None
        if normalized in {"attacking creature", "attacking creatures"}:
            query = CastReductionObjectQuery(
                scope,
                ObjectQuerySpec(
                    zones=("battlefield",),
                    types_all=("creature",),
                    state_predicate=PermanentStatePredicateSpec(attacking=True),
                ),
            )
        queries.append(query)
    return CastReductionMetric(
        kind=CastReductionMetricKind.OBJECT_COUNT,
        queries=tuple(queries),
    )


def _aggregate_reduction_metric(value: str, *, distinct_only: bool = False) -> CastReductionMetric | None:
    from .public_characteristic_aggregates import public_characteristic_aggregate

    amount = public_characteristic_aggregate(value)
    if amount is None or distinct_only and amount.aggregate.schema_version != 2:
        return None
    return CastReductionMetric(kind=CastReductionMetricKind.PUBLIC_AGGREGATE,
                               aggregate=amount.aggregate, schema_version=3)


def _variable_reduction_metric(value: str) -> CastReductionMetric | None:
    if value.casefold() == "the greatest number of artifacts an opponent controls":
        from ..self_cast_reductions import OPPONENT_ARTIFACT_COUNT_QUERY

        return CastReductionMetric(
            kind=CastReductionMetricKind.OPPONENT_MAXIMUM_ARTIFACT_COUNT,
            queries=(OPPONENT_ARTIFACT_COUNT_QUERY,), schema_version=6,
        )
    aggregate = _aggregate_reduction_metric(value)
    if aggregate is not None:
        return aggregate
    devotion = re.fullmatch(
        r'your devotion to (?P<color>white|blue|black|red|green)(?:\. \(.+\))?', value, re.I,
    )
    if devotion is not None:
        return CastReductionMetric(kind=CastReductionMetricKind.DEVOTION,
                                   color=_COLORS[devotion['color'].casefold()])
    total = re.fullmatch(r'the total mana value of (?P<quality>.+?) you control', value, re.I)
    if total is None:
        return None
    if " ".join(total["quality"].casefold().split()) == "historic permanents":
        from ..object_query_union import historic_permanent_receiver_query

        predicate = historic_permanent_receiver_query()
    else:
        predicate = _quality_query(total["quality"], zone="battlefield")
    query = _relative_query(CastReductionQueryScope.CONTROLLER_ZONE, predicate)
    if query is None:
        return None
    return CastReductionMetric(kind=CastReductionMetricKind.TOTAL_MANA_VALUE, queries=(query,))


def self_spell_cost_reduction_handler(
    text: str,
) -> CastCostModifierTemplate | None:
    """Lower one source-pinned reduction for the spell carrying this line."""

    from ..native_rules import native
    native_graveyard_type_cost_clause = native.native_graveyard_type_cost_clause

    normalized = _without_ability_word(text)
    normalized = native_graveyard_type_cost_clause(normalized) or normalized
    pair=re.fullmatch(r'This spell costs (?P<first>\{[1-9][0-9]*\}) less to cast if (?P<condition>.+?)\. '
        r'It also costs (?P<second>\{[1-9][0-9]*\}) less to cast if (?P<other>.+?)\.',normalized,re.I)
    if pair is not None:
        parts=[self_spell_cost_reduction_handler(f"This spell costs {pair[amount]} less to cast if {pair[condition]}.")
            for amount,condition in (('first','condition'),('second','other'))]
        if any(part is None for part in parts):return None
        specifications=[SelfSpellCostReductionSpec.from_dict(part[1]['reduction']) for part in parts]
        descriptor={**parts[0][1],'reduction':SelfSpellCostReductionSpec(tuple(term for spec in specifications for term in spec.terms)).to_dict()}
        dependencies={cap for part in parts for cap in ((part[2],) if isinstance(part[2],str) else part[2])}
        return parts[0][0],descriptor,tuple(sorted(dependencies))
    leading = _LEADING_SELF_THRESHOLD.fullmatch(normalized)
    if _LIFE_DIFFERENCE_REDUCTION.fullmatch(normalized):
        specification = SelfSpellCostReductionSpec(
            (
                _term(
                    (("GENERIC", 1),),
                    CastReductionMetric(
                        kind=CastReductionMetricKind.LIFE_DIFFERENCE,
                        schema_version=2,
                    ),
                ),
            )
        )
    elif _DISTINCT_LAND_NAME_REDUCTION.fullmatch(normalized):
        query = _relative_query(
            CastReductionQueryScope.CONTROLLER_ZONE,
            _quality_query("lands", zone="battlefield"),
        )
        if query is None:
            return None
        specification = SelfSpellCostReductionSpec(
            (
                _term(
                    (("GENERIC", 1),),
                    CastReductionMetric(
                        kind=CastReductionMetricKind.DISTINCT_NAME_COUNT,
                        queries=(query,),
                        schema_version=2,
                    ),
                ),
            )
        )
    elif leading is not None:
        reduction = _reduction_pairs(leading.group("amount"))
        metric = _public_condition_metric(leading.group("condition"))
        if reduction is None or metric is None:
            return None
        specification = SelfSpellCostReductionSpec((_term(reduction, metric),))
    else:
        double = _DOUBLE_PUBLIC_REDUCTION.fullmatch(normalized)
        if double is not None:
            terms: list[SelfSpellCostReductionTerm] = []
            for token, quality in (
                (double.group("first"), "artifact"),
                (double.group("second"), "enchantment"),
            ):
                reduction = _reduction_pairs(token)
                metric = _public_condition_metric(f"you control an {quality}")
                if reduction is None or metric is None:
                    return None
                terms.append(_term(reduction, metric))
            specification = SelfSpellCostReductionSpec(tuple(terms))
        elif graveyard := _OWN_GRAVEYARD_TYPE_REDUCTION.fullmatch(normalized):
            specification = SelfSpellCostReductionSpec((
                _term(_reduction_pairs(graveyard["amount"]),
                      CastReductionMetric(kind=CastReductionMetricKind.OWN_GRAVEYARD_DISTINCT_CARD_TYPES)),
            ))
        elif domain := _DOMAIN_REDUCTION.fullmatch(normalized):
            reduction = _reduction_pairs(domain.group("amount"))
            if reduction is None:
                return None
            specification = SelfSpellCostReductionSpec(
                (_term(reduction, CastReductionMetric(kind=CastReductionMetricKind.DOMAIN)),)
            )
        elif variable := _SELF_VARIABLE_REDUCTION.fullmatch(normalized):
            metric = _variable_reduction_metric(variable['metric'])
            if metric is None:
                return None
            specification = SelfSpellCostReductionSpec(
                (_term((("GENERIC", 1),), metric),)
            )
        else:
            match = _SELF_REDUCTION.fullmatch(normalized)
            if match is None:
                return None
            reduction = _reduction_pairs(match.group("amount"))
            if reduction is None:
                return None
            metric_text = match.group("metric")
            if metric_text.casefold().startswith("for each "):
                distinct = (_aggregate_reduction_metric(metric_text[9:], distinct_only=True)
                            if len(reduction) == 1 and reduction[0][0] == 'GENERIC' else None)
                metric = distinct or _object_count_metric(metric_text[9:])
            else:
                metric = _public_condition_metric(metric_text) or _turn_fact_metric(
                    metric_text
                )
            if metric is None:
                return None
            specification = SelfSpellCostReductionSpec((_term(reduction, metric),))
    counted_dependencies = (*self_cost_turn_count_dependencies(specification.to_dict()),
                            *self_cost_public_counter_dependencies(specification.to_dict()),
                            *self_cost_numeric_count_dependencies(specification.to_dict()))
    from ..rules.casting.public_conditions import self_public_condition_dependencies
    counted_dependencies=(*counted_dependencies,*self_public_condition_dependencies(specification.to_dict()))
    if any(query.query.any_of for term in specification.terms for query in term.metric.queries):
        from ..object_query_union import RECEIVER_UNION_CAPABILITY

        counted_dependencies = (*counted_dependencies, RECEIVER_UNION_CAPABILITY)
    return (
        "self-spell-cost-public-reduction-v1",
        descriptor_envelope(
            SELF_SPELL_COST_REDUCTION_HANDLER_ID,
            FIXED_SPELL_COST_REDUCTION_EVENT,
            reduction=specification.to_dict(),
        ),
        ((SELF_SPELL_COST_REDUCTION_CAPABILITY_ID, *counted_dependencies)
         if counted_dependencies else SELF_SPELL_COST_REDUCTION_CAPABILITY_ID),
    )


def _single_spell_quality(
    text: str,
) -> tuple[str, dict[str, Any]] | None:
    words = text.casefold().split()
    if len(words) == 1:
        word = words[0]
        if word in _CARD_TYPES:
            return "type", {"types_all": (word,)}
        if word in _COLORS:
            return "color", {"colors_all": (_COLORS[word],)}
        if word == "colorless":
            return "colorless", {"colorless": True}
        if word in _SUPERTYPES:
            return "supertype", {"supertypes_all": (word,)}
        if word == "noncreature":
            return "excluded_type", {"excluded_types": ("creature",)}
        if word == "nonartifact":
            return "excluded_type", {"excluded_types": ("artifact",)}
        if word == "multicolored":
            return "color_count", {"minimum_color_count": 2}
        subtype = (
            word
            if word in _NONCREATURE_SUBTYPES
            else canonical_creature_subtype(word)
        )
        if subtype is not None:
            return "subtype", {"subtypes_all": (subtype,)}
        return None
    if len(words) != 2:
        return None
    qualifier, subject = words
    if subject in _CARD_TYPES:
        if qualifier in _CARD_TYPES:
            return "type_conjunction", {
                "types_all": tuple(sorted({qualifier, subject}))
            }
        if qualifier in _COLORS:
            return "conjunction", {
                "types_all": (subject,),
                "colors_all": (_COLORS[qualifier],),
            }
        if qualifier == "colorless":
            return "conjunction", {
                "types_all": (subject,),
                "colorless": True,
            }
        if qualifier in _SUPERTYPES:
            return "conjunction", {
                "types_all": (subject,),
                "supertypes_all": (qualifier,),
            }
        return None
    subtype = canonical_creature_subtype(subject)
    if subtype is None or qualifier not in {*_COLORS, "colorless"}:
        return None
    fields: dict[str, Any] = {"subtypes_all": (subtype,)}
    if qualifier == "colorless":
        fields["colorless"] = True
    else:
        fields["colors_all"] = (_COLORS[qualifier],)
    return "conjunction", fields


def fixed_spell_predicate(subject: str) -> ObjectQuerySpec | None:
    normalized = subject.strip()
    if normalized.casefold() == "spells you cast":
        return ObjectQuerySpec()
    suffix = " spells you cast"
    if not normalized.casefold().endswith(suffix):
        return None
    qualities = normalized[: -len(suffix)].strip()
    # Oracle repeats "spells" in lists such as "White spells and black
    # spells". It is only a grammatical carrier inside this closed subject.
    qualities = re.sub(r"\bspells\b", "", qualities, flags=re.IGNORECASE)
    parts = tuple(
        part.strip()
        for part in re.split(
            r"\s*(?:,|\band\b|\bor\b)\s*",
            qualities,
            flags=re.IGNORECASE,
        )
        if part.strip()
    )
    parsed = tuple(_single_spell_quality(part) for part in parts)
    if not parsed or any(value is None for value in parsed):
        return None
    typed = tuple(value for value in parsed if value is not None)
    if len(typed) == 1:
        return ObjectQuerySpec(**typed[0][1])
    kinds = {kind for kind, _fields in typed}
    if len(kinds) != 1:
        return None
    kind = next(iter(kinds))
    values = tuple(
        next(iter(fields.values()))[0]
        for _kind, fields in typed
    )
    if kind == "type":
        return ObjectQuerySpec(types_any=values)
    if kind == "color":
        return ObjectQuerySpec(colors_any=values)
    if kind == "subtype":
        return ObjectQuerySpec(subtypes_any=values)
    return None


def static_fixed_spell_cost_reduction_handler(
    text: str,
    *, source_name: str = 'source',
) -> CastCostModifierTemplate | None:
    """Lower one printed static modifier through the shared cost owner."""

    if " ".join(text.casefold().split()) == (
        "as long as this artifact is untapped, each spell that would cost less than "
        "three mana to cast costs three mana to cast."
    ):
        return (
            SPELL_MANA_FLOOR_TEMPLATE,
            {"handler_id": SPELL_MANA_FLOOR_HANDLER_ID, "schema_version": 1,
             "event": FIXED_SPELL_COST_REDUCTION_EVENT, "floor": FixedSpellManaFloorSpec().to_dict(),
             REQUIRES_COMPLETE_CARD_PROGRAM_FIELD: True},
            SPELL_MANA_FLOOR_CAPABILITY,
        )
    from .optional_life_costs import optional_life_color_reduction_template
    unconditional = optional_life_color_reduction_template(text) or _unconditional_spell_cost_reduction_handler(text, source_name=source_name)
    if unconditional is not None:
        return unconditional
    from .public_state_queries import fixed_public_state_parts
    parts = fixed_public_state_parts(text, source_name=source_name)
    if parts is not None:
        condition, body = parts
        compiled = _unconditional_spell_cost_reduction_handler(body, source_name=source_name)
        if compiled is None:
            return None
        descriptor = {**compiled[1], 'handler_id':'modification.cast-cost.public-state.v1',
            'schema_version':4, 'source_condition':condition.to_dict()}
        child_dependencies = (compiled[2],) if isinstance(compiled[2], str) else compiled[2]
        capabilities = {FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID, 'continuous.characteristics.fixed_public_state', *child_dependencies}
        if condition.kind.value == 'controller_is_monarch':
            capabilities.add('variant.monarch.designate')
        elif condition.kind.value == 'controller_max_speed':
            capabilities.add('variant.speed.player')
        return 'public-conditional-spell-cost-modifier-v1', descriptor, tuple(sorted(capabilities))
    return None


def _unconditional_spell_cost_reduction_handler(text: str, *, source_name: str = 'source') -> CastCostModifierTemplate | None:
    # Import lazily because the public grammar reuses fixed_spell_predicate.
    from .public_cast_cost_modifiers import (
        public_cast_cost_modifier_template,
        public_cast_cost_modifier_v2_template,
    )
    modifier = public_cast_cost_modifier_template(text)
    if modifier is not None:
        from ..cast_cost_modifiers import PublicCastCostModifierV2Spec
        modifier = PublicCastCostModifierV2Spec.from_fixed_modifier(modifier)
        descriptor_version = 3
    else:
        modifier = public_cast_cost_modifier_v2_template(text, source_name=source_name)
        descriptor_version = 3
        if modifier is None:
            return None
    from ..rules.public_value_costs import public_value_cost_dependencies
    dependencies = public_value_cost_dependencies(modifier.to_dict())
    return (
        "public-fixed-spell-cost-modifier-v1",
        {
            "handler_id": FIXED_SPELL_COST_REDUCTION_HANDLER_ID,
            "schema_version": descriptor_version,
            "event": FIXED_SPELL_COST_REDUCTION_EVENT,
            "modifier": modifier.to_dict(),
        },
        ((FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID, *dependencies) if dependencies else FIXED_SPELL_COST_REDUCTION_CAPABILITY_ID),
    )


__all__ = [
    "CastCostModifierTemplate",
    "fixed_spell_predicate",
    "self_spell_cost_reduction_handler",
    "static_fixed_spell_cost_reduction_handler",
]
