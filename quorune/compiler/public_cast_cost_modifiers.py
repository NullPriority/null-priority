from __future__ import annotations

"""Closed grammar for public static spell-cost increases and reductions."""

from . import regex_working_set as re

from ..cast_cost_modifiers import (
    QUALIFIED_PERMANENT_TYPES,
    PermanentSpellQualification,
    CastCostAffectedController,
    CastCostModifierError,
    CastCostOrdinal,
    CastCostTurnRelation,
    PublicCastCostModifierSpec,
    PublicCastCostModifierV2Spec,
)
from ..creature_subtypes import canonical_creature_subtype
from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from ..native_rules import native
from ..public_characteristic_aggregate_model import CONTROLLED_CREATURES_POWER_QUERY, PublicCharacteristicAggregateSpec
from ..self_cast_reductions import (
    CastReductionMetric,
    CastReductionMetricKind,
    CastReductionObjectQuery,
    CastReductionQueryScope,
    CastReductionTurnFact,
)
from .cast_cost_modifier_templates import fixed_spell_predicate


PublicCastCostModifierTemplate = PublicCastCostModifierSpec


_ADJUSTMENT = re.compile(
    r"^(?P<subject>.+?) cost(?:s)? \{(?P<amount>[1-9][0-9]*)\} "
    r"(?P<direction>less|more) to cast\.?$",
    re.IGNORECASE,
)
_COLORED_ADJUSTMENT = re.compile(
    r"^(?P<subject>.+?) cost(?:s)? (?P<amount>(?:\{[WUBRG]\})+) "
    r"(?P<direction>less|more) to cast(?:\. This effect reduces only the "
    r"amount of colored mana you pay(?:\. \(.+\))?)?\.?$",
    re.IGNORECASE,
)
_DYNAMIC_ADJUSTMENT = re.compile(
    r"^(?P<subject>.+?) cost(?:s)? \{(?P<amount>[1-9][0-9]*)\} less "
    r"to cast for each (?P<metric>.+?)\.?$",
    re.IGNORECASE,
)
_OWN_TURN_CREATURE_POWER_REDUCTION = re.compile(
    r"During your turn, spells you cast cost \{(?P<amount>[1-9][0-9]*)\} less to cast "
    r"for each creature you control with power (?P<power>[0-9]+) or greater\.",
    re.IGNORECASE,
)
_AFFINITY_GRANT = re.compile(
    r"^(?:(?P<artifact_subject>Artifact creature spells you cast|Spells you cast) have "
    r"affinity for artifacts\.?(?: \(.+\))?|"
    r"(?P<creature_subject>Instant and sorcery spells you cast) have affinity for creatures\.?|"
    r"(?P<aura_subject>Enchantment spells you cast) have affinity for Auras\.?"
    r"(?: \(They cost \{1\} less to cast for each Aura you control\.\))?)$",
    re.IGNORECASE,
)
_VARIABLE_PUBLIC_ADJUSTMENT = re.compile(
    r"^(?P<subject>.+?) cost(?:s)? \{X\} less to cast, where X is the "
    r"amount of life you gained this turn\.?$",
    re.IGNORECASE,
)
_COLORS = {"white": "W", "blue": "U", "black": "B", "red": "R", "green": "G"}


def _historic_predicates() -> tuple[ObjectQuerySpec, ...]:
    return (
        ObjectQuerySpec(types_all=("artifact",)),
        ObjectQuerySpec(supertypes_all=("legendary",)),
        ObjectQuerySpec(subtypes_all=("saga",)),
    )


def _spell_predicates(subject: str) -> tuple[ObjectQuerySpec, ...] | None:
    normalized = " ".join(subject.split())
    relative_types = re.fullmatch(
        r"Each spell you cast that's (?:a|an) ([a-z]+), ([a-z]+), or ([a-z]+)",
        normalized, re.IGNORECASE,
    )
    if relative_types is not None:
        qualities = " or ".join(relative_types.groups())
        predicate = fixed_spell_predicate(qualities + " spells you cast")
        if predicate is None or len(predicate.subtypes_any) != 3:
            return None
        return (predicate,)
    relative_colors = re.fullmatch(
        r"Each spell you cast that's (?P<colors>(?:white|blue|black|red|green)"
        r"(?: or (?:white|blue|black|red|green))+)", normalized, re.IGNORECASE,
    )
    if relative_colors is not None:
        predicate = fixed_spell_predicate(relative_colors['colors'] + ' spells you cast')
        return (predicate,) if predicate is not None else None
    if normalized.casefold() == "historic spells you cast":
        return _historic_predicates()
    if normalized.casefold() == "creature spells with flying you cast":
        return (
            ObjectQuerySpec(types_all=("creature",), keywords_all=("flying",)),
        )
    if normalized.casefold() == "spells with flash you cast":
        return (ObjectQuerySpec(keywords_all=("flash",)),)
    paired = re.fullmatch(
        r"(?P<first>white|blue|black|red|green) "
        r"(?P<kind>creature|enchantment) spells and "
        r"(?P<second>white|blue|black|red|green) (?P=kind) spells"
        r"(?: you cast)?",
        normalized,
        re.IGNORECASE,
    )
    if paired is not None:
        kind = paired.group("kind").casefold()
        return tuple(
            ObjectQuerySpec(
                types_all=(kind,),
                colors_all=(_COLORS[paired.group(name).casefold()],),
            )
            for name in ("first", "second")
        )
    bounded = re.fullmatch(
        r"(?P<base>.+? spells you cast) with mana value "
        r"(?P<minimum>[1-9][0-9]*) or greater",
        normalized,
        re.IGNORECASE,
    )
    if bounded is not None:
        predicate = fixed_spell_predicate(bounded.group("base"))
        return (predicate,) if predicate is not None else None
    predicate = fixed_spell_predicate(normalized)
    return (predicate,) if predicate is not None else None


def _mana_adjustment(token: str, *, direction: str) -> tuple[tuple[str, int], ...]:
    sign = -1 if direction.casefold() == "less" else 1
    amounts: dict[str, int] = {}
    for symbol in re.findall(r"\{([WUBRG])\}", token.upper()):
        amounts[symbol] = amounts.get(symbol, 0) + sign
    return tuple(sorted(amounts.items()))


def _dynamic_metric(text: str) -> CastReductionMetric | None:
    normalized = " ".join(text.casefold().split())
    counter = re.fullmatch(
        r"(?P<name>\+1/\+1|oil) counter on (?:this creature|this artifact|.+)",
        normalized,
    )
    if counter is not None:
        return CastReductionMetric(
            kind=CastReductionMetricKind.SOURCE_COUNTER_COUNT,
            counter_name=counter.group("name"),
            schema_version=2,
        )
    if normalized == "creature token you control":
        query = ObjectQuerySpec(
            zones=("battlefield",),
            types_all=("creature",),
            token=True,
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
    if normalized == "creature you control with a +1/+1 counter on it":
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
    if subtype_match := re.fullmatch(r"(?P<subtype>[A-Za-z][A-Za-z' -]*) you control", normalized):
        if subtype := canonical_creature_subtype(subtype_match.group("subtype")):
            query = ObjectQuerySpec(zones=("battlefield",), subtypes_all=(subtype,))
            return CastReductionMetric(
                kind=CastReductionMetricKind.OBJECT_COUNT,
                queries=(CastReductionObjectQuery(CastReductionQueryScope.CONTROLLER_ZONE, query),),
                schema_version=2,
            )
    fact = {
        "time you've cast a commander from the command zone this game": (
            CastReductionTurnFact.CONTROLLER_COMMANDER_CAST_COUNT
        ),
        "1 life your opponents have lost this turn": (
            CastReductionTurnFact.OPPONENT_LIFE_LOST_AMOUNT
        ),
    }.get(normalized)
    if fact is not None:
        return CastReductionMetric(
            kind=CastReductionMetricKind.TURN_VALUE,
            turn_fact=fact,
            schema_version=2,
        )
    return None


def _subject_spec(
    subject: str,
) -> tuple[
    CastCostAffectedController,
    tuple[ObjectQuerySpec, ...],
    tuple[str, ...],
    tuple[str, ...],
    CastCostTurnRelation,
    CastCostOrdinal,
] | None:
    normalized = " ".join(subject.split())
    turn_relation = CastCostTurnRelation.ANY
    ordinal = CastCostOrdinal.ANY
    origin_zones: tuple[str, ...] = ()
    excluded_origin_zones: tuple[str, ...] = ()

    for prefix, relation in (
        ("During turns other than yours, ", CastCostTurnRelation.NOT_SOURCE_CONTROLLER_TURN),
        ("During your turn, ", CastCostTurnRelation.SOURCE_CONTROLLER_TURN),
    ):
        if normalized.casefold().startswith(prefix.casefold()):
            normalized = normalized[len(prefix) :]
            turn_relation = relation
            break

    ordinal_match = re.fullmatch(
        r"The (?P<ordinal>first|second)(?: (?P<quality>.+?))? spell you cast each turn",
        normalized,
        re.IGNORECASE,
    )
    if ordinal_match is not None:
        ordinal = CastCostOrdinal(ordinal_match.group("ordinal").casefold())
        quality = ordinal_match.group("quality") or ''
        normalized = (
            "Spells you cast"
            if quality.casefold() in {"", "spell"}
            else f"{quality} spells you cast"
        )

    origin_match = re.fullmatch(
        r"Spells you cast from (?P<origin>your graveyard|your graveyard or from exile)",
        normalized,
        re.IGNORECASE,
    )
    if origin_match is not None:
        origin = origin_match.group("origin").casefold()
        normalized = "Spells you cast"
        if origin == "your graveyard":
            origin_zones = ("graveyard",)
        elif origin == "your graveyard or from exile":
            origin_zones = ("graveyard", "exile")
        else:
            origin_zones = ("graveyard", "exile")

    relation = CastCostAffectedController.SOURCE_CONTROLLER
    predicate_subject = normalized
    lowered = normalized.casefold()
    if lowered in {"spell", "spells", "each spell"}:
        relation = CastCostAffectedController.ALL_PLAYERS
        predicate_subject = "Spells you cast"
    elif lowered == "spells your opponents cast":
        relation = CastCostAffectedController.SOURCE_OPPONENTS
        predicate_subject = "Spells you cast"
    elif lowered.endswith(" spells your opponents cast"):
        relation = CastCostAffectedController.SOURCE_OPPONENTS
        quality = normalized[: -len(" spells your opponents cast")]
        predicate_subject = (
            "Spells you cast" if not quality else f"{quality} spells you cast"
        )
    elif lowered.endswith(" spells"):
        relation = CastCostAffectedController.ALL_PLAYERS
        quality = normalized[: -len(" spells")]
        predicate_subject = (
            "Spells you cast" if not quality else f"{quality} spells you cast"
        )
    predicates = _spell_predicates(predicate_subject)
    if predicates is None:
        return None
    return (
        relation,
        predicates,
        origin_zones,
        excluded_origin_zones,
        turn_relation,
        ordinal,
    )


def public_cast_cost_modifier_template(
    text: str,
) -> PublicCastCostModifierTemplate | None:
    """Parse one fixed public total-cost adjustment and reject open predicates."""

    normalized = re.sub(
        r"^[A-Za-z][A-Za-z ]+ (?:—|�) ",
        "",
        " ".join(text.strip().split()),
    )
    match = _ADJUSTMENT.fullmatch(normalized)
    if match is None:
        return None
    subject_text = match.group("subject")
    if (match.group("direction").casefold() == "more"
            and subject_text.casefold() == "spells your opponents cast during your turn"):
        subject_text = "During your turn, spells your opponents cast"
    subject = _subject_spec(subject_text)
    if subject is None:
        return None
    (
        affected_controller,
        predicates,
        origin_zones,
        excluded_origin_zones,
        turn_relation,
        ordinal,
    ) = subject
    amount = int(match.group("amount"))
    adjustment = amount if match.group("direction").casefold() == "more" else -amount
    try:
        return PublicCastCostModifierSpec(
            affected_controller=affected_controller,
            predicates_any=predicates,
            generic_adjustment=adjustment,
            cast_origin_zones=origin_zones,
            excluded_cast_origin_zones=excluded_origin_zones,
            turn_relation=turn_relation,
            ordinal=ordinal,
        )
    except CastCostModifierError:
        return None


def _build_v2_cost_modifier(**kwargs) -> PublicCastCostModifierV2Spec | None:
    try:
        return PublicCastCostModifierV2Spec(**kwargs)
    except CastCostModifierError:
        return None


def _fixed_v2_cost_modifier(normalized: str) -> PublicCastCostModifierV2Spec | None:
    fixed = _ADJUSTMENT.fullmatch(normalized)
    if fixed is None:
        return None
    raw_subject = fixed.group("subject")
    power = re.fullmatch(r"Creature spells you cast with power ([0-9]+) or greater", raw_subject, re.I)
    if power is not None:
        if fixed["direction"].casefold() != "less":
            return None
        return _build_v2_cost_modifier(
            affected_controller=CastCostAffectedController.SOURCE_CONTROLLER,
            predicates_any=(ObjectQuerySpec(types_all=("creature",)),),
            mana_adjustment=(("GENERIC", -int(fixed["amount"])),),
            minimum_spell_power=int(power[1]),
            schema_version=4,
        )
    if raw_subject.casefold() == "spells your opponents cast from graveyards or from exile":
        if fixed.group("direction").casefold() != "more":
            return None
        return _build_v2_cost_modifier(
            affected_controller=CastCostAffectedController.SOURCE_OPPONENTS,
            predicates_any=(ObjectQuerySpec(),),
            mana_adjustment=(("GENERIC", int(fixed.group("amount"))),),
            cast_origin_zones=("graveyard", "exile"),
        )
    minimum_mana_value = None
    bounded = re.fullmatch(
        r"(?P<base>(?:.+? )?spells you cast) with mana value "
        r"(?P<minimum>[1-9][0-9]*) or greater",
        raw_subject,
        re.IGNORECASE,
    )
    if bounded is not None:
        raw_subject = bounded.group("base")
        minimum_mana_value = int(bounded.group("minimum"))
    excluded_origins: tuple[str, ...] = ()
    if raw_subject.casefold() == "spells you cast from anywhere other than your hand":
        raw_subject = "Spells you cast"
        excluded_origins = ("hand",)
    subject = _subject_spec(raw_subject)
    if subject is None:
        return None
    amount = int(fixed.group("amount"))
    sign = 1 if fixed.group("direction").casefold() == "more" else -1
    return _build_v2_cost_modifier(
        affected_controller=subject[0],
        predicates_any=subject[1],
        mana_adjustment=(("GENERIC", sign * amount),),
        cast_origin_zones=subject[2],
        excluded_cast_origin_zones=excluded_origins or subject[3],
        turn_relation=subject[4],
        ordinal=subject[5],
        minimum_mana_value=minimum_mana_value,
    )


_FIRST_X_SPELL_COUNTER_REDUCTION = re.compile(
    r"^The first spell you cast with \{X\} in its mana cost each turn "
    r"costs \{1\} less to cast for each \+1/\+1 counter on (?P<self>this creature|[A-Za-z][A-Za-z0-9,' -]*?)\.?$",
    re.IGNORECASE,
)


def _matches_self_name(token: str, source_name: str) -> bool:
    lowered = " ".join(token.casefold().split())
    if lowered == "this creature":
        return True
    full = " ".join(str(source_name or "").casefold().split())
    if not full or full == "source":
        return False
    short = full.split(",", 1)[0].strip()
    return lowered in {full, short}


def _first_x_spell_counter_reduction(text: str, *, source_name: str) -> PublicCastCostModifierV2Spec | None:
    match = _FIRST_X_SPELL_COUNTER_REDUCTION.fullmatch(text)
    if match is None or not _matches_self_name(match.group("self"), source_name):
        return None
    metric = CastReductionMetric(
        kind=CastReductionMetricKind.SOURCE_COUNTER_COUNT,
        counter_name="+1/+1",
        schema_version=2,
    )
    return _build_v2_cost_modifier(
        affected_controller=CastCostAffectedController.SOURCE_CONTROLLER,
        predicates_any=(ObjectQuerySpec(),),
        mana_adjustment=(("GENERIC", -1),),
        ordinal=CastCostOrdinal.FIRST,
        multiplier=metric.to_dict(),
        schema_version=6,
        requires_x_cost=True,
    )


def _own_turn_creature_power_reduction(text: str) -> PublicCastCostModifierV2Spec | None:
    match = _OWN_TURN_CREATURE_POWER_REDUCTION.fullmatch(text)
    if match is None:
        return None
    aggregate = PublicCharacteristicAggregateSpec(
        "power", "count_at_least", "source_controller", CONTROLLED_CREATURES_POWER_QUERY,
        schema_version=4, minimum_value=int(match["power"]),
    )
    metric = CastReductionMetric(kind=CastReductionMetricKind.PUBLIC_AGGREGATE, schema_version=3, aggregate=aggregate)
    return _build_v2_cost_modifier(
        affected_controller=CastCostAffectedController.SOURCE_CONTROLLER,
        predicates_any=(ObjectQuerySpec(),),
        mana_adjustment=(("GENERIC", -int(match["amount"])),),
        turn_relation=CastCostTurnRelation.SOURCE_CONTROLLER_TURN,
        multiplier=metric.to_dict(),
    )


def public_cast_cost_modifier_v2_template(
    text: str, *, source_name: str = 'source',
) -> PublicCastCostModifierV2Spec | None:
    """Parse the bounded colored and public-value total-cost extension."""

    normalized = re.sub(
        r"^[A-Za-z][A-Za-z ]+ (?:—|�) ",
        "",
        " ".join(text.strip().split()),
    )
    if first_x := _first_x_spell_counter_reduction(normalized, source_name=source_name):
        return first_x
    if power_count := _own_turn_creature_power_reduction(normalized):
        return power_count
    if native.is_prior_spell_cast_surcharge(normalized):
        return _build_v2_cost_modifier(
            affected_controller=CastCostAffectedController.ALL_PLAYERS,
            predicates_any=(ObjectQuerySpec(),),
            mana_adjustment=(("GENERIC", 1),),
            multiplier=CastReductionMetric(
                kind=CastReductionMetricKind.TURN_VALUE,
                turn_fact=CastReductionTurnFact.CONTROLLER_OTHER_SPELL_CAST_COUNT,
                schema_version=2,
            ).to_dict(),
        )
    if normalized.casefold() == (
        "instant and sorcery spells you cast cost {1} less to cast for each experience counter you have."
    ):
        return _build_v2_cost_modifier(
            affected_controller=CastCostAffectedController.SOURCE_CONTROLLER,
            predicates_any=(ObjectQuerySpec(types_any=("instant", "sorcery")),),
            mana_adjustment=(("GENERIC", -1),),
            multiplier=CastReductionMetric(kind=CastReductionMetricKind.CONTROLLER_EXPERIENCE, schema_version=7).to_dict(),
        )
    for qualification in PermanentSpellQualification:
        if normalized.casefold() != (
            f"permanent spells you cast that have an {qualification.noun} cost {{1}} less to cast."
        ):
            continue
        return _build_v2_cost_modifier(
            affected_controller=CastCostAffectedController.SOURCE_CONTROLLER,
            predicates_any=(ObjectQuerySpec(types_any=QUALIFIED_PERMANENT_TYPES),),
            mana_adjustment=(("GENERIC", -1),),
            schema_version=qualification.version,
            spell_qualification=qualification.wire,
        )
    power = re.fullmatch(r'(?P<subject>.+?) costs? \{X\} less to cast, where X is (?P<metric>.+?)\.?', normalized, re.I)
    if power is not None:
        from .public_value_costs import source_power_cost_metric
        metric = source_power_cost_metric(power['metric'], source_name=source_name)
        raw_subject = power['subject']
        bounded = re.fullmatch(r'(?P<base>.+? spells you cast) with mana value (?P<minimum>[1-9][0-9]*) or greater', raw_subject, re.I)
        if bounded is not None:
            raw_subject = bounded['base']
        subject = _subject_spec(raw_subject)
        if metric is not None and subject is not None:
            return _build_v2_cost_modifier(affected_controller=subject[0], predicates_any=subject[1],
                mana_adjustment=(('GENERIC', -1),), multiplier=metric.to_dict(),
                minimum_mana_value=int(bounded['minimum']) if bounded else None,
                cast_origin_zones=subject[2], excluded_cast_origin_zones=subject[3],
                turn_relation=subject[4], ordinal=subject[5])
    affinity = _AFFINITY_GRANT.fullmatch(normalized)
    if affinity is not None:
        artifact_subject = affinity.group("artifact_subject")
        aura_subject = affinity.group("aura_subject")
        subject = _subject_spec(artifact_subject or aura_subject or affinity.group("creature_subject"))
        if subject is None:
            return None
        quality = "artifact" if artifact_subject else "enchantment" if aura_subject else "creature"
        query = CastReductionObjectQuery(
            CastReductionQueryScope.CONTROLLER_ZONE,
            ObjectQuerySpec(zones=("battlefield",), types_all=(quality,),
                            subtypes_all=("aura",) if aura_subject else ()),
        )
        return _build_v2_cost_modifier(
            affected_controller=subject[0],
            predicates_any=subject[1],
            mana_adjustment=(("GENERIC", -1),),
            multiplier=CastReductionMetric(
                kind=CastReductionMetricKind.OBJECT_COUNT,
                queries=(query,),
                schema_version=2,
            ).to_dict(),
        )

    variable = _VARIABLE_PUBLIC_ADJUSTMENT.fullmatch(normalized)
    if variable is not None:
        subject = _subject_spec(variable.group("subject"))
        if subject is None:
            return None
        return _build_v2_cost_modifier(
            affected_controller=subject[0],
            predicates_any=subject[1],
            mana_adjustment=(("GENERIC", -1),),
            multiplier=CastReductionMetric(
                kind=CastReductionMetricKind.TURN_VALUE,
                turn_fact=CastReductionTurnFact.CONTROLLER_LIFE_GAINED_AMOUNT,
                schema_version=2,
            ).to_dict(),
        )

    dynamic = _DYNAMIC_ADJUSTMENT.fullmatch(normalized)
    if dynamic is not None:
        subject = _subject_spec(dynamic.group("subject"))
        metric = _dynamic_metric(dynamic.group("metric"))
        if subject is None or metric is None:
            return None
        return _build_v2_cost_modifier(
            affected_controller=subject[0],
            predicates_any=subject[1],
            mana_adjustment=(("GENERIC", -int(dynamic.group("amount"))),),
            multiplier=metric.to_dict(),
        )

    colored = _COLORED_ADJUSTMENT.fullmatch(normalized)
    if colored is not None:
        subject = _subject_spec(colored.group("subject"))
        adjustment = _mana_adjustment(
            colored.group("amount"),
            direction=colored.group("direction"),
        )
        if subject is None or not adjustment:
            return None
        return _build_v2_cost_modifier(
            affected_controller=subject[0],
            predicates_any=subject[1],
            mana_adjustment=adjustment,
            cast_origin_zones=subject[2],
            excluded_cast_origin_zones=subject[3],
            turn_relation=subject[4],
            ordinal=subject[5],
        )

    defense_grid = re.fullmatch(
        r"Each spell costs \{(?P<amount>[1-9][0-9]*)\} more to cast except "
        r"during its controller's turn\.?",
        normalized,
        re.IGNORECASE,
    )
    if defense_grid is not None:
        return _build_v2_cost_modifier(
            affected_controller=CastCostAffectedController.ALL_PLAYERS,
            predicates_any=(ObjectQuerySpec(),),
            mana_adjustment=(
                ("GENERIC", int(defense_grid.group("amount"))),
            ),
            turn_relation=CastCostTurnRelation.NOT_CASTER_TURN,
        )

    return _fixed_v2_cost_modifier(normalized)


__all__ = [
    "CastCostAffectedController",
    "CastCostOrdinal",
    "CastCostTurnRelation",
    "PublicCastCostModifierTemplate",
    "public_cast_cost_modifier_template",
    "public_cast_cost_modifier_v2_template",
]
