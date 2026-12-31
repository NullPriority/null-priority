from __future__ import annotations

"""Typed public predicates and exact Oracle tails for activated abilities."""

from dataclasses import dataclass
from enum import Enum
import re
from typing import Any, Mapping

from .activation_usage import ActivationLimit
from .creature_subtypes import canonical_creature_subtype
from .object_predicate import ObjectQueryError, ObjectQuerySpec


ACTIVATION_PHASE_CONDITION_CAPABILITY = "activation.condition.phase_window"
END_COMBAT_ACTIVATION_CAPABILITY = "activation.condition.end_combat_step"
ACTIVATION_PUBLIC_QUERY_CAPABILITY = "activation.condition.public_query"
SHARED_LAND_NAME_ACTIVATION_CAPABILITY = "activation.condition.shared_land_name"
ACTIVATION_PUBLIC_STATE_CAPABILITY='activation.condition.fixed_public_state'
CLASS_LEVEL_ACTIVATION_CAPABILITY = "permanent.class.fixed_lifecycle"
PUBLIC_ACTIVATION_CAPABILITY = "activation.permission.public_battlefield"
PUBLIC_TIMED_ACTIVATION_CAPABILITY = "activation.permission.public_step_window"
PUBLIC_ACTIVATION_FIELD = "public_activation"
_BASIC_LAND_SUBTYPES = frozenset(
    {"plains", "island", "swamp", "mountain", "forest"}
)


class PublicActivationTiming(str, Enum):
    PRIORITY = "priority"
    SORCERY = "sorcery"
    ANY_UPKEEP = "any_upkeep"
    ACTIVATORS_DRAW_STEP = "activators_draw_step"
    OPPONENTS_PRIORITY = "opponents_priority"
    OPPONENTS_SORCERY = "opponents_sorcery"

    @property
    def opponents_only(self) -> bool:
        return self in (self.OPPONENTS_PRIORITY, self.OPPONENTS_SORCERY)

    @property
    def is_sorcery(self) -> bool:
        return self in (self.SORCERY, self.OPPONENTS_SORCERY)

    @property
    def has_step_window(self) -> bool:
        return self in (self.ANY_UPKEEP, self.ACTIVATORS_DRAW_STEP)

    def permits_step(self, *, phase: str, step: str, actor_is_active: bool) -> bool:
        if self is self.ANY_UPKEEP:
            return (phase, step) == ("beginning", "upkeep")
        if self is self.ACTIVATORS_DRAW_STEP:
            return actor_is_active and (phase, step) == ("beginning", "draw")
        return True


def public_activation_capabilities(timing: PublicActivationTiming | None) -> tuple[str, ...]:
    if timing is None:
        return ()
    if timing.has_step_window:
        return (PUBLIC_ACTIVATION_CAPABILITY, PUBLIC_TIMED_ACTIVATION_CAPABILITY)
    return (PUBLIC_ACTIVATION_CAPABILITY,)


def public_activation_descriptor(timing: PublicActivationTiming) -> dict[str, Any]:
    if timing.opponents_only:
        version = 3
    elif timing.has_step_window:
        version = 2
    else:
        version = 1
    return {"schema_version": version, "timing": timing.value}


def public_activation_program_timing(program: Any) -> PublicActivationTiming | None:
    cost = getattr(program, "cost_schema", None)
    if not isinstance(cost, Mapping) or PUBLIC_ACTIVATION_FIELD not in cost:
        return None
    descriptor = cost[PUBLIC_ACTIVATION_FIELD]
    targets = getattr(program, "target_schema", None)
    has_result = getattr(program, "effects", ()) or (isinstance(targets, Mapping) and targets.get("modes"))
    if (
        getattr(program, "event", None) != "activate"
        or getattr(program, "active_zone", None) != "battlefield"
        or not has_result
        or not isinstance(descriptor, Mapping)
        or set(descriptor) != {"schema_version", "timing"}
        or type(descriptor["schema_version"]) is not int
        or type(descriptor["timing"]) is not str
    ):
        raise ValueError("Public activation requires a versioned battlefield activation permission")
    timing = PublicActivationTiming(descriptor["timing"])
    if descriptor["schema_version"] != public_activation_descriptor(timing)["schema_version"]:
        raise ValueError("Public activation timing does not match its permission version")
    return timing


class ActivationConditionKind(str, Enum):
    FIXED_PUBLIC_STATE='fixed_public_state'
    CONTROLLERS_TURN = "controllers_turn"
    CONTROLLERS_UPKEEP = "controllers_upkeep"
    ANY_UPKEEP = "any_upkeep"
    END_OF_COMBAT_STEP = "end_of_combat_step"
    CONTROLLERS_TURN_BEFORE_ATTACKERS = "controllers_turn_before_attackers"
    NOT_CONTROLLERS_TURN = "not_controllers_turn"
    RED_NONCOMBAT_FOUR = "red_noncombat_damage_four"
    TOKEN_CREATED_THIS_TURN = "token_created_this_turn"
    CONTROLS_TYPE = "controls_type"
    CONTROLS_THREE_SAME_NAMED_LANDS = "controls_three_same_named_lands"
    GRAVEYARD_DISTINCT_TYPES = "graveyard_distinct_types"
    GRAVEYARD_DISTINCT_PERMANENT_TYPES = "graveyard_distinct_permanent_types"
    PUBLIC_QUERY_COUNT = "public_query_count"
    CLASS_LEVEL_EQUALS = "class_level_equals"
    SOURCE_ATTACKED_THIS_TURN = 'source_attacked_this_turn'
    SOURCE_ATTACHED_TO_CREATURE = "source_attached_to_creature"
    SOURCE_NO_CHARGE_COUNTERS = "source_no_charge_counters"
    CONTROLLER_HAS_CITYS_BLESSING = 'controller_has_citys_blessing'
    CONTROLLER_CAST_INSTANT_SORCERY_THIS_TURN='controller_cast_instant_sorcery_this_turn'
    OPPONENT_LOST_LIFE_THIS_TURN='opponent_lost_life_this_turn'
    UNSUPPORTED = "unsupported"


_PUBLIC_ZONES = frozenset({"battlefield", "graveyard", "hand"})


def _closed_public_query(query: ObjectQuerySpec) -> bool:
    if (
        len(query.zones) != 1
        or query.zones[0] not in _PUBLIC_ZONES
        or query.owner is not None
        or query.controller is not None
        or query.excluded_controllers
        or query.excluded_types
        or (
            query.subtypes_any
            and (
                query.types_all != ("land",)
                or not set(query.subtypes_any) <= _BASIC_LAND_SUBTYPES
            )
        )
        or query.excluded_subtypes
        or query.colors_any
        or query.colors_none
        or query.colorless is not None
        or query.minimum_color_count is not None
        or query.token is not None
        or query.tapped is not None
        or query.include_phased_out
        or query.known_to_actor is not None
        or query.exclude_ref is not None
        or query.state_predicate is not None
    ):
        return False
    if query.zones == ("hand",):
        return query == ObjectQuerySpec(zones=("hand",))
    if query.zones == ("graveyard",) and any(
        (
            query.types_any,
            query.supertypes_all,
            query.colors_all,
            query.keywords_all,
        )
    ):
        return False
    return True


@dataclass(frozen=True, slots=True)
class ActivationCondition:
    """Closed compiler-pinned predicate evaluated before activation."""

    kind: ActivationConditionKind
    minimum: int | None = None
    card_type: str | None = None
    maximum: int | None = None
    query: ObjectQuerySpec | None = None
    public_state: Any = None

    def __post_init__(self) -> None:
        if not isinstance(self.kind, ActivationConditionKind):
            try:
                object.__setattr__(self, "kind", ActivationConditionKind(self.kind))
            except (TypeError, ValueError) as exc:
                raise ValueError("unsupported activation condition kind") from exc
        if self.kind is ActivationConditionKind.FIXED_PUBLIC_STATE:
            from .continuous_conditions import FixedPublicStateConditionSpec
            if not isinstance(self.public_state,FixedPublicStateConditionSpec) or any(v is not None for v in (self.minimum,self.maximum,self.card_type,self.query)):
                raise ValueError('Shared activation conditions require only one typed public-state predicate')
            return
        if self.public_state is not None:raise ValueError('Legacy activation conditions cannot carry a public-state predicate')
        if self.card_type is not None and (
            not isinstance(self.card_type, str) or not self.card_type.strip()
        ):
            raise ValueError("activation condition card_type must be nonempty")
        if self.card_type is not None:
            object.__setattr__(self, "card_type", self.card_type.casefold().strip())
        if self.kind is ActivationConditionKind.PUBLIC_QUERY_COUNT:
            if (
                type(self.minimum) is not int
                or self.minimum < 0
                or (
                    self.maximum is not None
                    and (
                        type(self.maximum) is not int
                        or self.maximum < self.minimum
                    )
                )
                or self.card_type is not None
                or not isinstance(self.query, ObjectQuerySpec)
                or not _closed_public_query(self.query)
            ):
                raise ValueError(
                    "public-query activation conditions require a closed count range"
                )
            return
        if self.minimum is not None and (
            type(self.minimum) is not int or self.minimum < 1
        ):
            raise ValueError("activation condition minimum must be positive")
        if self.maximum is not None or self.query is not None:
            raise ValueError(
                "only public-query activation conditions accept query ranges"
            )
        if self.kind is ActivationConditionKind.CONTROLS_TYPE:
            if self.minimum is None or self.card_type not in {
                "artifact",
                "creature",
                "land",
            }:
                raise ValueError(
                    "controls-type conditions require a supported type and minimum"
                )
        elif self.kind in {
            ActivationConditionKind.GRAVEYARD_DISTINCT_TYPES,
            ActivationConditionKind.GRAVEYARD_DISTINCT_PERMANENT_TYPES,
        }:
            if self.minimum is None or self.card_type is not None:
                raise ValueError(
                    "graveyard-type conditions require only a minimum"
                )
        elif self.kind is ActivationConditionKind.CLASS_LEVEL_EQUALS:
            if self.minimum not in {1, 2} or self.card_type is not None:
                raise ValueError(
                    "Class-level conditions require current level 1 or 2"
                )
        elif self.minimum is not None or self.card_type is not None:
            raise ValueError("this activation condition takes no parameters")

    def to_dict(self) -> dict[str, Any]:
        if self.kind is ActivationConditionKind.FIXED_PUBLIC_STATE:
            return {'schema_version':2,'kind':self.kind.value,'condition':self.public_state.to_dict()}
        value = {
            "kind": self.kind.value,
            "minimum": self.minimum,
            "card_type": self.card_type,
        }
        if self.kind is ActivationConditionKind.PUBLIC_QUERY_COUNT:
            assert self.query is not None
            value.update(
                {
                    "maximum": self.maximum,
                    "query": self.query.to_dict(),
                }
            )
        return value

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "ActivationCondition":
        if isinstance(value,Mapping) and (value.get('kind')=='fixed_public_state' or 'condition' in value):
            from .continuous_conditions import FixedPublicStateConditionSpec
            if set(value)!={'schema_version','kind','condition'} or type(value['schema_version']) is not int or value['schema_version']!=2 or value['kind']!='fixed_public_state':
                raise ValueError('Shared activation conditions use one closed version2 payload')
            return cls(ActivationConditionKind.FIXED_PUBLIC_STATE,public_state=FixedPublicStateConditionSpec.from_dict(value['condition']))
        fields = frozenset(value) if isinstance(value, Mapping) else frozenset()
        if fields not in {
            frozenset({"kind", "minimum", "card_type"}),
            frozenset({"kind", "minimum", "card_type", "maximum", "query"}),
        }:
            raise ValueError("activation conditions use a closed schema")
        try:
            query = (
                ObjectQuerySpec.from_dict(value["query"])
                if "query" in value
                else None
            )
        except (ObjectQueryError, TypeError, ValueError) as exc:
            raise ValueError(str(exc)) from exc
        return cls(
            kind=value["kind"],
            minimum=value["minimum"],
            card_type=value["card_type"],
            maximum=value.get("maximum"),
            query=query,
        )


@dataclass(frozen=True, slots=True)
class ActivationRestrictionSpec:
    """One exact trailing activation restriction and its typed metadata."""

    sorcery_speed: bool = False
    activation_limit: ActivationLimit | None = None
    conditions: tuple[ActivationCondition, ...] = ()


_NUMBER_WORDS = {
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
_NUMBER = r"(?:one|two|three|four|five|six|seven|eight|nine|ten|[1-9][0-9]*)"
_PERMANENT_TYPES = (
    "artifact",
    "battle",
    "creature",
    "enchantment",
    "land",
    "planeswalker",
)
_COLOR_SYMBOLS = {
    "black": "B",
    "blue": "U",
    "green": "G",
    "red": "R",
    "white": "W",
}
_CONTROL_QUERY = re.compile(
    rf"^if you control (?:(?P<count>{_NUMBER}) or more |"
    r"(?P<article>a|an) |(?P<none>no) )(?P<object>[a-z][a-z' -]+)$",
    re.IGNORECASE,
)
_GRAVEYARD_QUERY = re.compile(
    rf"^if there (?:are|is) (?:(?P<count>{_NUMBER}) or more |an? )"
    r"(?P<object>(?:[a-z][a-z' -]* )?cards?) in your graveyard$",
    re.IGNORECASE,
)
_HAND_QUERY = re.compile(
    rf"^if you have (?:(?P<none>no)|exactly (?P<exact>{_NUMBER})|"
    rf"(?P<count>{_NUMBER}) or (?P<bound>more|fewer)) cards? in "
    r"(?:your )?hand$",
    re.IGNORECASE,
)


def _number(value: str) -> int:
    normalized = value.casefold()
    return int(normalized) if normalized.isdigit() else _NUMBER_WORDS[normalized]


def _permanent_query(descriptor: str) -> ObjectQuerySpec | None:
    normalized = " ".join(descriptor.casefold().split())
    normalized = re.sub(r"\b(?:a|an)\s+", "", normalized)
    singular = {
        "artifacts": "artifact",
        "battles": "battle",
        "creatures": "creature",
        "enchantments": "enchantment",
        "lands": "land",
        "permanents": "permanent",
        "planeswalkers": "planeswalker",
    }.get(normalized, normalized)
    if singular.endswith(" permanents"):
        singular = singular.removesuffix("s")
    fields: dict[str, Any] = {"zones": ("battlefield",)}
    land_subtypes = tuple(
        part.strip()
        for part in re.split(r"\s+or\s+", singular)
        if part.strip()
    )
    if land_subtypes and all(
        value in _BASIC_LAND_SUBTYPES for value in land_subtypes
    ):
        fields["types_all"] = ("land",)
        fields["subtypes_any"] = tuple(sorted(land_subtypes))
    elif singular in _PERMANENT_TYPES:
        fields["types_all"] = (singular,)
    elif singular == "permanent":
        fields["types_any"] = _PERMANENT_TYPES
    elif singular == "legendary creature":
        fields["types_all"] = ("creature",)
        fields["supertypes_all"] = ("legendary",)
    elif singular == "creature with flying":
        fields["types_all"] = ("creature",)
        fields["keywords_all"] = ("flying",)
    elif singular == "snow permanent":
        fields["types_any"] = _PERMANENT_TYPES
        fields["supertypes_all"] = ("snow",)
    elif singular.endswith(" permanent"):
        color = singular.removesuffix(" permanent")
        if color not in _COLOR_SYMBOLS:
            return None
        fields["types_any"] = _PERMANENT_TYPES
        fields["colors_all"] = (_COLOR_SYMBOLS[color],)
    elif singular.endswith(" planeswalker"):
        subtype = singular.removesuffix(" planeswalker")
        if re.fullmatch(r"[a-z][a-z'-]*", subtype) is None:
            return None
        fields["types_all"] = ("planeswalker",)
        fields["subtypes_all"] = (subtype,)
    else:
        subtype = canonical_creature_subtype(singular)
        if subtype is None:
            return None
        fields["types_all"] = ("creature",)
        fields["subtypes_all"] = (subtype,)
    return ObjectQuerySpec(**fields)


def _public_query_condition(text: str) -> ActivationCondition | None:
    hand = _HAND_QUERY.fullmatch(text)
    if hand is not None:
        if hand.group("none") is not None:
            minimum = maximum = 0
        elif hand.group("exact") is not None:
            minimum = maximum = _number(hand.group("exact"))
        else:
            amount = _number(hand.group("count"))
            at_most = hand.group("bound").casefold() == "fewer"
            minimum = 0 if at_most else amount
            maximum = amount if at_most else None
        return ActivationCondition(
            ActivationConditionKind.PUBLIC_QUERY_COUNT,
            minimum=minimum,
            maximum=maximum,
            query=ObjectQuerySpec(zones=("hand",)),
        )
    graveyard = _GRAVEYARD_QUERY.fullmatch(text)
    if graveyard is not None:
        raw_object = " ".join(graveyard.group("object").casefold().split())
        descriptor = (
            ""
            if raw_object in {"card", "cards"}
            else re.sub(r"\s+cards?$", "", raw_object).strip()
        )
        fields: dict[str, Any] = {"zones": ("graveyard",)}
        if descriptor:
            card_type = descriptor.removesuffix("s")
            if card_type in _PERMANENT_TYPES or card_type in {"instant", "sorcery"}:
                fields["types_all"] = (card_type,)
            else:
                subtype = canonical_creature_subtype(card_type)
                if subtype is None:
                    return None
                fields["types_all"] = ("creature",)
                fields["subtypes_all"] = (subtype,)
        return ActivationCondition(
            ActivationConditionKind.PUBLIC_QUERY_COUNT,
            minimum=(
                _number(graveyard.group("count"))
                if graveyard.group("count") is not None
                else 1
            ),
            query=ObjectQuerySpec(**fields),
        )
    controlled = _CONTROL_QUERY.fullmatch(text)
    if controlled is None:
        return None
    query = _permanent_query(controlled.group("object"))
    if query is None:
        return None
    if controlled.group("none") is not None:
        minimum = maximum = 0
    else:
        minimum = (
            _number(controlled.group("count"))
            if controlled.group("count") is not None
            else 1
        )
        maximum = None
    if (
        maximum is None
        and query.types_all in {("artifact",), ("creature",), ("land",)}
        and not any(
            (
                query.subtypes_all,
                query.subtypes_any,
                query.supertypes_all,
                query.colors_all,
                query.keywords_all,
            )
        )
    ):
        return ActivationCondition(
            ActivationConditionKind.CONTROLS_TYPE,
            minimum=minimum,
            card_type=query.types_all[0],
        )
    return ActivationCondition(
        ActivationConditionKind.PUBLIC_QUERY_COUNT,
        minimum=minimum,
        maximum=maximum,
        query=query,
    )


def _controlled_subtype_entry_alternatives(text: str):
    """Require one qualifying permanent entry, using its recorded controller and subtypes."""

    match = re.fullmatch(
        r"(?:you had an? ([a-z]+) or ([a-z]+) enter|"
        r"an? ([a-z]+), ([a-z]+), ([a-z]+), or ([a-z]+) entered)"
        r" the battlefield under your control this turn",
        text,
    )
    if match is None:
        return None
    subtypes = tuple(canonical_creature_subtype(word) for word in match.groups() if word)
    if None in subtypes or len(set(subtypes)) != len(subtypes):
        return None

    from .compiler.descriptor_template_common import history_count_condition
    from .continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec
    from .public_history_query_model import controlled_subtype_entry_query

    return FixedPublicStateConditionSpec(
        FixedPublicStateConditionKind.ANY, schema_version=6,
        terms=tuple(history_count_condition(controlled_subtype_entry_query(subtype)) for subtype in subtypes),
    )


def _battlefield_activation_condition(text: str) -> ActivationCondition | None:
    """Read live combat and ability-layer facts at activation, before paying costs."""
    from .continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec

    if text == "if this creature is attacking or blocking":
        from .object_predicate import PermanentStatePredicateSpec

        state = FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.SOURCE_MATCHES_QUERY,
            predicate=ObjectQuerySpec(
                zones=("battlefield",),
                state_predicate=PermanentStatePredicateSpec(attacking_or_blocking=True),
            ),
            schema_version=2,
        )
    elif text == "if an opponent controls a creature with flying":
        from .characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec

        query = _permanent_query("creature with flying")
        if query is None:
            return None
        state = FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST, amount=1,
            quantity=CharacteristicQuantitySpec(
                scope=CharacteristicQuantityScope.OPPONENT_ZONES, query=query, schema_version=6,
            ),
            schema_version=2,
        )
    else:
        return None
    return ActivationCondition(ActivationConditionKind.FIXED_PUBLIC_STATE, public_state=state)


def activation_restriction_spec(text: str, *, source_name: str | None = None) -> ActivationRestrictionSpec | None:
    """Parse one complete activation restriction without interpreting an effect."""

    normalized = " ".join(text.casefold().rstrip(".").split())
    from .native_rules import native

    if turn_kind := native.activation_turn_condition(normalized):
        return ActivationRestrictionSpec(conditions=(ActivationCondition(ActivationConditionKind(turn_kind)),))
    if normalized == "during combat":
        from .continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec, FixedPublicStateFact
        return ActivationRestrictionSpec(conditions=(ActivationCondition(
            ActivationConditionKind.FIXED_PUBLIC_STATE,
            public_state=FixedPublicStateConditionSpec(
                FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST, amount=1,
                fact=FixedPublicStateFact.CURRENT_COMBAT, schema_version=4,
            ),
        ),))
    from .rules.combat_window import combat_condition

    if (window := combat_condition(normalized)) is not None:
        return ActivationRestrictionSpec(conditions=(ActivationCondition(
            ActivationConditionKind.FIXED_PUBLIC_STATE, public_state=window,
        ),))
    fixed = {
        "once": ActivationRestrictionSpec(activation_limit=ActivationLimit.ONCE_PER_OBJECT),
        "if an opponent lost life this turn": ActivationRestrictionSpec(conditions=(ActivationCondition(ActivationConditionKind.OPPONENT_LOST_LIFE_THIS_TURN),)),
        "if you've cast an instant or sorcery spell this turn": ActivationRestrictionSpec(conditions=(ActivationCondition(ActivationConditionKind.CONTROLLER_CAST_INSTANT_SORCERY_THIS_TURN),)),
        "if you’ve cast an instant or sorcery spell this turn": ActivationRestrictionSpec(conditions=(ActivationCondition(ActivationConditionKind.CONTROLLER_CAST_INSTANT_SORCERY_THIS_TURN),)),
        "if you have the city's blessing": ActivationRestrictionSpec(conditions=(ActivationCondition(ActivationConditionKind.CONTROLLER_HAS_CITYS_BLESSING),)),
        "if you have the city’s blessing": ActivationRestrictionSpec(conditions=(ActivationCondition(ActivationConditionKind.CONTROLLER_HAS_CITYS_BLESSING),)),
        "if red sources you controlled dealt 4 or more noncombat damage this turn": ActivationRestrictionSpec(
            conditions=(ActivationCondition(ActivationConditionKind.RED_NONCOMBAT_FOUR),),
        ),
        "as a sorcery": ActivationRestrictionSpec(sorcery_speed=True),
        "as a sorcery and only once each turn": ActivationRestrictionSpec(
            sorcery_speed=True,
            activation_limit=ActivationLimit.ONCE_PER_TURN,
        ),
        "if there are no charge counters on this artifact": ActivationRestrictionSpec(
            conditions=(ActivationCondition(ActivationConditionKind.SOURCE_NO_CHARGE_COUNTERS),),
        ),
        "during your turn and only once each turn": ActivationRestrictionSpec(
            activation_limit=ActivationLimit.ONCE_PER_TURN,
            conditions=(ActivationCondition(ActivationConditionKind.CONTROLLERS_TURN),),
        ),
        "during the end of combat step": ActivationRestrictionSpec(
            conditions=(ActivationCondition(ActivationConditionKind.END_OF_COMBAT_STEP),),
        ),
        "during your upkeep and only once each turn": ActivationRestrictionSpec(
            activation_limit=ActivationLimit.ONCE_PER_TURN,
            conditions=(
                ActivationCondition(ActivationConditionKind.CONTROLLERS_UPKEEP),
            ),
        ),
        "during your turn, before attackers are declared": ActivationRestrictionSpec(
            conditions=(
                ActivationCondition(
                    ActivationConditionKind.CONTROLLERS_TURN_BEFORE_ATTACKERS
                ),
            )
        ),
        "once each turn": ActivationRestrictionSpec(
            activation_limit=ActivationLimit.ONCE_PER_TURN,
        ),
        "if you created a token this turn": ActivationRestrictionSpec(
            conditions=(
                ActivationCondition(ActivationConditionKind.TOKEN_CREATED_THIS_TURN),
            )
        ),
        "if you control three or more lands with the same name": ActivationRestrictionSpec(
            conditions=(ActivationCondition(ActivationConditionKind.CONTROLS_THREE_SAME_NAMED_LANDS),),
        ),
        (
            "if there are four or more card types among cards in your graveyard"
        ): ActivationRestrictionSpec(
            conditions=(
                ActivationCondition(
                    ActivationConditionKind.GRAVEYARD_DISTINCT_TYPES,
                    minimum=4,
                ),
            )
        ),
    }
    if normalized == "if there are four or more permanent types among cards in your graveyard":
        return ActivationRestrictionSpec(conditions=(ActivationCondition(
            ActivationConditionKind.GRAVEYARD_DISTINCT_PERMANENT_TYPES, minimum=4,
        ),))
    if normalized in fixed:
        return fixed[normalized]
    opponent_lands = re.fullmatch(
        rf"if an opponent controls (?P<count>{_NUMBER}) or more lands",
        normalized,
    )
    if opponent_lands is not None:
        from .continuous_conditions import (
            FixedPublicStateConditionKind,
            FixedPublicStateConditionSpec,
            FixedPublicStateFact,
        )

        count = _number(opponent_lands.group("count"))
        if 1 <= count <= 10:
            return ActivationRestrictionSpec(conditions=(ActivationCondition(
                ActivationConditionKind.FIXED_PUBLIC_STATE,
                public_state=FixedPublicStateConditionSpec(
                    FixedPublicStateConditionKind.PUBLIC_FACT_AT_LEAST,
                    amount=count,
                    fact=FixedPublicStateFact.OPPONENT_LAND_COUNT_MAXIMUM,
                    schema_version=4,
                ),
            ),))
    if ' and only ' in normalized:
        from .activation_restriction_composition import compound_activation_restriction
        from .compiler.public_state_fact_queries import opponent_graveyard_minimum_condition

        sorcery_gate = "as a sorcery and only if "
        if normalized.startswith(sorcery_gate):
            graveyard = opponent_graveyard_minimum_condition(normalized.removeprefix(sorcery_gate))
            if graveyard is not None:
                return ActivationRestrictionSpec(sorcery_speed=True, conditions=(
                    ActivationCondition(ActivationConditionKind.FIXED_PUBLIC_STATE, public_state=graveyard),
                ))
        return compound_activation_restriction(normalized,source_name=source_name)
    query = _battlefield_activation_condition(normalized) or _public_query_condition(normalized)
    if query is None and normalized.startswith('if '):
        from .compiler.public_state_queries import fixed_public_state_condition
        clauses = native.activation_history_material(normalized[3:]).replace(" or if ", " or ")
        shared = _controlled_subtype_entry_alternatives(normalized[3:]) or fixed_public_state_condition(
            clauses, source_name=source_name or "Source",
        )
        if shared is not None:return ActivationRestrictionSpec(conditions=(ActivationCondition(ActivationConditionKind.FIXED_PUBLIC_STATE,public_state=shared),))
    return (
        ActivationRestrictionSpec(conditions=(query,))
        if query is not None
        else None
    )


__all__ = [
    "ACTIVATION_PHASE_CONDITION_CAPABILITY",
    "END_COMBAT_ACTIVATION_CAPABILITY",
    "ACTIVATION_PUBLIC_QUERY_CAPABILITY",
    "SHARED_LAND_NAME_ACTIVATION_CAPABILITY",
    "CLASS_LEVEL_ACTIVATION_CAPABILITY",
    "ActivationCondition",
    "ActivationConditionKind",
    "ActivationRestrictionSpec",
    "activation_restriction_spec",
]
