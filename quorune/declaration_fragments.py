from __future__ import annotations

"""Closed domain values for combat declaration static abilities."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Literal, Mapping

from .continuous_conditions import FixedPublicStateConditionKind, FixedPublicStateConditionSpec
from quorune.native_rules import native as _native, translated_wire as _generated_decode


_DECLARATION_DESCRIPTOR_READER = ContextVar("quorune_declaration_descriptor_reader", default=None)


@contextmanager
def declaration_descriptor_read_scope(reader):
    token = _DECLARATION_DESCRIPTOR_READER.set(reader)
    try:
        yield
    finally:
        _DECLARATION_DESCRIPTOR_READER.reset(token)


def read_compiled_descriptor(value, decode, *, can_reuse=None):
    reader = _DECLARATION_DESCRIPTOR_READER.get()
    return decode(value) if reader is None else reader(value, decode, can_reuse=can_reuse)


_STOCK_WIRE_LIST = list
_DECLARATION_PREDICATE_WIRE = getattr(_native, "wire_declaration_predicate", None)
_DECLARATION_RESTRICTION_WIRE = getattr(_native, "wire_declaration_restriction", None)
_STOCK_DECLARATION_WIRE = (_DECLARATION_PREDICATE_WIRE, _DECLARATION_RESTRICTION_WIRE)



def bound_block_requirement_condition_is_closed(condition: FixedPublicStateConditionSpec) -> bool:
    if not isinstance(condition, FixedPublicStateConditionSpec):
        return False
    if condition.kind in {
        FixedPublicStateConditionKind.ATTACHED_MATCHES_QUERY,
        FixedPublicStateConditionKind.CONTROLLER_GRAVEYARD_CARD_COUNT_AT_LEAST,
    }:
        return True
    return bool(
        condition.kind is FixedPublicStateConditionKind.QUERY_COUNT_AT_LEAST
        and condition.quantity is not None
        and condition.quantity.scope.value == 'controller_zone'
        and condition.quantity.query is not None
        and condition.quantity.query.zones == ('graveyard',)
    )


DeclarationKind = Literal["attack", "block"]
DeclarationCostScope = Literal[
    "attached",
    "global",
    "self",
    "source_controller",
    "source_planeswalkers",
]
DeclarationSourceCondition = Literal["source_attacking", "source_untapped"]
DeclarationManaCalculation = Literal["source_controller_enchantment_count"]
DeclarationRestrictionScope = Literal[
    "attached",
    "attached_option",
    "global",
    "self",
    "source_opponents",
    "source_option",
]
DeclarationRestrictionMode = Literal[
    "prohibit",
    "minimum_matching_selections",
    "minimum_total_selections",
    "maximum_total_selections",
    "minimum_option_uses",
    "maximum_option_uses",
]
PowerOperand = Literal["fixed", "source", "source_controller_hand_size"]
PowerOperator = Literal["eq", "lt", "le", "gt", "ge"]
ComparedStat = Literal["power", "toughness"]
DeclarationConditionPlayer = Literal[
    "attacking_player",
    "defending_player",
    "source_controller",
]
DeclarationTurnHistoryFact = Literal[
    "cast_spell",
    "cast_creature_spell",
    "cast_noncreature_spell",
    "creature_died_under_control",
    "opponent_dealt_damage",
    "attacked_player",
]
DeclarationRequirementKind = Literal[
    "attack_each_combat",
    "attack_specific_player",
    "block_each_combat",
    "must_be_blocked",
    "all_able_blockers",
]

DECLARATION_COMPONENT_CAPABILITY_ID = "combat.declaration.typed_components"
SOURCE_CONTROLLER_HAND_SIZE_ATTACK_TEMPLATE = "global-source-controller-hand-size-attack-v1"
PHYREXIAN_DEFENDER_TAX_CAPABILITY = "combat.attack.payment.phyrexian_defender"
PHYREXIAN_DEFENDER_TAX_TEMPLATE = "source-controller-phyrexian-attack-tax-player-planeswalker-v1"


def single_phyrexian_declaration_cost(printed_cost):
    """Reuse the canonical fixed-symbol options for one colored Phyrexian symbol."""
    from .printed_mana_cost_model import phyrexian_mana_choices

    if type(printed_cost) is not str or len(printed_cost) != 5 or not printed_cost.startswith('{') or not printed_cost.endswith('}'):
        return None
    choices = phyrexian_mana_choices(printed_cost[1:-1])
    if len(choices) != 2:
        return None
    (_, color), (_, life) = choices
    return ((color, 1),), life
DEFENDING_PLAYER_RAD_BLOCK_CAPABILITY = "combat.block.defending_player_rad_counter"
DEFENDING_PLAYER_RAD_BLOCK_TEMPLATE = "intrinsic-defending-player-rad-unblockable-v1"
DECLARATION_MANA_KEYS = ("GENERIC", "W", "U", "B", "R", "G", "C")
ENCHANTMENT_COUNT_ATTACK_TAX_ID = "source-controller-enchantment-count-attack-tax-v1"
ATTACHED_GOAD_CAPABILITY = "combat.goad.attached_creature"
ATTACHED_GOAD_HANDLER_ID = "ability.static.attached-goad.v1"


@dataclass(frozen=True, slots=True)
class AttachedGoadSpec:
    """A live goad cause on the attachment source's current ability list."""

    source_subtype: Literal["aura", "equipment"]
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("Unsupported attached goad schema version")
        if type(self.source_subtype) is not str or self.source_subtype not in {"aura", "equipment"}:
            raise ValueError("Attached goad requires an Aura or Equipment source")

    def to_dict(self) -> dict[str, Any]:
        return {"source_subtype": self.source_subtype, "schema_version": self.schema_version}

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "AttachedGoadSpec":
        if cls is AttachedGoadSpec:
            native = _generated_decode("decode_attached_goad_spec", value)
            if native is not None:
                return cls(**native)
        if not isinstance(value, Mapping) or set(value) != {"source_subtype", "schema_version"}:
            raise ValueError("Attached goad has a closed schema")
        return cls(source_subtype=value["source_subtype"], schema_version=value["schema_version"])


def _validate_declarations(values: tuple[DeclarationKind, ...]) -> None:
    if not values or any(value not in {"attack", "block"} for value in values):
        raise ValueError("Unknown declaration domain")
    if len(values) != len(set(values)):
        raise ValueError("Declaration domains must be unique")


def _mechanics(values: tuple[DeclarationKind, ...]) -> tuple[str, ...]:
    result: list[str] = []
    if "attack" in values:
        result.append("cr-508-declare-attackers-step")
    if "block" in values:
        result.append("cr-509-declare-blockers-step")
    return tuple(result)


@dataclass(frozen=True, slots=True)
class DeclarationCostTemplate:
    """One typed declaration cost compiled from a complete static ability."""

    template_id: str
    declarations: tuple[DeclarationKind, ...]
    scope: DeclarationCostScope
    mana: tuple[tuple[str, int], ...]
    printed_cost: str
    source_condition: DeclarationSourceCondition | None = None
    includes_planeswalkers: bool = False
    mana_calculation: DeclarationManaCalculation | None = None
    phyrexian_life: int | None = None

    def __post_init__(self) -> None:
        if type(self.template_id) is not str or not self.template_id:
            raise ValueError("Declaration cost requires a template ID")
        _validate_declarations(self.declarations)
        if self.scope not in {
            "attached",
            "global",
            "self",
            "source_controller",
            "source_planeswalkers",
        }:
            raise ValueError("Unknown declaration cost scope")
        self._validate_mana_source()
        seen: set[str] = set()
        for key, amount in self.mana:
            if (
                key not in DECLARATION_MANA_KEYS
                or key in seen
                or type(amount) is not int
                or amount <= 0
            ):
                raise ValueError("Declaration cost mana is malformed")
            seen.add(key)
        if type(self.printed_cost) is not str or not self.printed_cost:
            raise ValueError("Declaration cost requires printed provenance")
        if self.source_condition not in {
            None,
            "source_attacking",
            "source_untapped",
        }:
            raise ValueError("Unknown declaration cost source condition")
        if type(self.includes_planeswalkers) is not bool:
            raise ValueError(
                "Declaration cost planeswalker inclusion must be boolean"
            )
        if self.phyrexian_life is not None or self.template_id == PHYREXIAN_DEFENDER_TAX_TEMPLATE:
            if (self.template_id != PHYREXIAN_DEFENDER_TAX_TEMPLATE or type(self.phyrexian_life) is not int
                    or (self.mana, self.phyrexian_life) != single_phyrexian_declaration_cost(self.printed_cost)
                    or self.scope != 'source_controller' or self.declarations != ('attack',)
                    or self.source_condition is not None or not self.includes_planeswalkers):
                raise ValueError('Phyrexian declaration costs require one fixed attack tax protecting player and planeswalkers')

    @property
    def capability_id(self) -> str | None:
        return PHYREXIAN_DEFENDER_TAX_CAPABILITY if self.phyrexian_life is not None else None

    def _validate_mana_source(self) -> None:
        if self.mana_calculation is None and self.template_id != ENCHANTMENT_COUNT_ATTACK_TAX_ID:
            if not self.mana:
                raise ValueError("Declaration cost requires fixed positive mana")
            return
        expected = (
            ENCHANTMENT_COUNT_ATTACK_TAX_ID, ("attack",), "source_controller",
            (), "{x}", None, True, "source_controller_enchantment_count",
        )
        actual = (
            self.template_id, self.declarations, self.scope, self.mana,
            self.printed_cost, self.source_condition, self.includes_planeswalkers,
            self.mana_calculation,
        )
        if actual != expected:
            raise ValueError("Unsupported declaration mana calculation or defender scope")

    @property
    def mechanics(self) -> tuple[str, ...]:
        return _mechanics(self.declarations)

    def to_dict(self) -> dict[str, object]:
        result = {
            "template_id": self.template_id,
            "declarations": list(self.declarations),
            "scope": self.scope,
            "mana": dict(self.mana),
            "printed_cost": self.printed_cost,
            "source_condition": self.source_condition,
            "includes_planeswalkers": self.includes_planeswalkers,
            **({'phyrexian_life': self.phyrexian_life} if self.phyrexian_life is not None else {}),
        }
        if self.mana_calculation is not None:
            result["mana_calculation"] = self.mana_calculation
        return result

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "DeclarationCostTemplate":
        expected = {
            "template_id",
            "declarations",
            "scope",
            "mana",
            "printed_cost",
            "source_condition",
            "includes_planeswalkers",
        }
        if (not isinstance(value, Mapping)
                or set(value) not in (expected, expected | {"mana_calculation"}, expected | {"phyrexian_life"})
                or ("phyrexian_life" in value and type(value["phyrexian_life"]) is not int)):
            raise ValueError("Declaration cost fragments have a closed schema")
        if "mana_calculation" in value and value["mana_calculation"] != "source_controller_enchantment_count":
            raise ValueError("Unsupported declaration mana calculation")
        declarations = value["declarations"]
        mana = value["mana"]
        if not isinstance(declarations, list) or not isinstance(mana, Mapping):
            raise ValueError(
                "Declaration cost declarations and mana have typed shapes"
            )
        normalized_mana: list[tuple[str, int]] = []
        for raw_key, raw_amount in mana.items():
            key = str(raw_key).upper()
            if (
                key not in DECLARATION_MANA_KEYS
                or type(raw_amount) is not int
                or raw_amount <= 0
            ):
                raise ValueError("Declaration cost mana is malformed")
            normalized_mana.append((key, raw_amount))
        return cls(
            template_id=value["template_id"],
            declarations=tuple(declarations),
            scope=value["scope"],
            mana=tuple(
                (key, amount)
                for key in DECLARATION_MANA_KEYS
                for candidate, amount in normalized_mana
                if candidate == key
            ),
            printed_cost=value["printed_cost"],
            source_condition=value["source_condition"],
            includes_planeswalkers=value["includes_planeswalkers"],
            mana_calculation=value.get("mana_calculation"),
            phyrexian_life=value.get('phyrexian_life'),
        )


@dataclass(frozen=True, slots=True)
class DeclarationRequirementTemplate:
    """One closed source-local requirement consumed by the solver."""

    template_id: str
    declaration: DeclarationKind
    kind: DeclarationRequirementKind
    schema_version: int = 1
    scope: str = 'self'
    condition: FixedPublicStateConditionSpec | None = None
    defender: str | None = None

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version not in {1, 2, 3}:
            raise ValueError('Unsupported declaration requirement version')
        if self.schema_version == 3:
            if (self.kind != "attack_specific_player" or self.scope != "self" or self.condition is not None
                    or type(self.defender) is not str or not self.defender or self.defender.startswith("$")):
                raise ValueError("A specific attack requirement needs its exact resolved defending player")
        elif self.defender is not None or self.kind == "attack_specific_player":
            raise ValueError("A specific attack requirement reserves its own version")
        if type(self.scope) is not str:
            raise ValueError('Declaration requirement scope must be a string')
        if self.schema_version == 1 and (self.scope != 'self' or self.condition is not None):
            raise ValueError('Historical requirements reserve subject and condition fields')
        if self.schema_version == 2 and (
            self.kind != 'all_able_blockers'
            or self.scope not in {'self', 'attached'}
            or self.scope == 'self' and self.condition is None
            or self.condition is not None and (
                not bound_block_requirement_condition_is_closed(self.condition)
            )
        ):
            raise ValueError('Bound requirements need an attached subject or a closed public condition')
        expected_domain = {
            "attack_each_combat": "attack",
            "attack_specific_player": "attack",
            "block_each_combat": "block",
            "must_be_blocked": "block",
            "all_able_blockers": "block",
        }
        if self.kind not in expected_domain:
            raise ValueError("Unknown declaration requirement kind")
        if self.declaration != expected_domain[self.kind]:
            raise ValueError("Declaration requirement kind and domain disagree")
        expected_template = {
            "attack_each_combat": "intrinsic-attack-each-combat-if-able-v1",
            "attack_specific_player": "resolved-attack-specific-player-this-turn-v1",
            "block_each_combat": "intrinsic-block-each-combat-if-able-v1",
            "must_be_blocked": "intrinsic-must-be-blocked-if-able-v1",
            "all_able_blockers": "intrinsic-all-able-blockers-v1",
        }[self.kind]
        if self.template_id != expected_template:
            raise ValueError("Declaration requirement template identity changed")

    @property
    def mechanics(self) -> tuple[str, ...]:
        return _mechanics((self.declaration,))

    @property
    def capability_id(self) -> str | None:
        return 'combat.requirement.bound_static_all_blockers' if self.schema_version == 2 else None

    def to_dict(self) -> dict[str, object]:
        value = {
            "template_id": self.template_id,
            "declaration": self.declaration,
            "kind": self.kind,
        }
        if self.schema_version == 2:
            value.update(schema_version=2, scope=self.scope,
                condition=self.condition.to_dict() if self.condition is not None else None)
        if self.schema_version == 3:
            value.update(schema_version=3, defender=self.defender)
        return value

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "DeclarationRequirementTemplate":
        expected = {
            "template_id",
            "declaration",
            "kind",
        }
        if isinstance(value, Mapping) and value.get('schema_version') == 2:
            expected |= {'schema_version', 'scope', 'condition'}
        if isinstance(value, Mapping) and value.get("schema_version") == 3:
            expected |= {"schema_version", "defender"}
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError(
                "Declaration requirement fragments have a closed schema"
            )
        return cls(
            template_id=value["template_id"],
            declaration=value["declaration"],
            kind=value["kind"],
            schema_version=value.get('schema_version', 1), scope=value.get('scope', 'self'),
            condition=FixedPublicStateConditionSpec.from_dict(value['condition']) if value.get('condition') is not None else None,
            defender=value.get("defender"),
        )


@dataclass(frozen=True, slots=True)
class StatComparison:
    stat: ComparedStat
    operator: PowerOperator
    operand: PowerOperand
    value: int | None = None

    def __post_init__(self) -> None:
        if self.stat not in {"power", "toughness"}:
            raise ValueError("Unknown declaration comparison stat")
        if self.operator not in {"eq", "lt", "le", "gt", "ge"}:
            raise ValueError("Unknown declaration comparison operator")
        if self.operand not in {"fixed", "source", "source_controller_hand_size"}:
            raise ValueError("Unknown declaration comparison operand")
        if self.operand == "fixed" and self.value is None:
            raise ValueError("A fixed stat comparison requires a value")
        if self.operand == "source" and self.value is not None:
            raise ValueError("A source stat comparison cannot set a value")
        if self.operand == "source_controller_hand_size" and self.value is not None:
            raise ValueError("A live hand-size comparison cannot set a fixed value")
        if self.operand == "source_controller_hand_size" and (self.stat, self.operator) != ("power", "gt"):
            raise ValueError("Hand size only bounds attacking creatures' power")
        if self.value is not None and type(self.value) is not int:
            raise ValueError("A declaration comparison value must be an integer")

    def matches(self, engine, candidate, source) -> bool:
        return _native.declaration_stat_matches(self, engine, candidate, source)

    def to_dict(self) -> dict[str, object]:
        return {
            "stat": self.stat,
            "operator": self.operator,
            "operand": self.operand,
            "value": self.value,
        }

    @classmethod
    def from_dict(cls, value: Mapping[str, Any]) -> "StatComparison":
        if not isinstance(value, Mapping) or set(value) != {
            "stat",
            "operator",
            "operand",
            "value",
        }:
            raise ValueError("Stat comparisons have a closed schema")
        return cls(
            stat=value["stat"],
            operator=value["operator"],
            operand=value["operand"],
            value=value["value"],
        )


_PREDICATE_SEQUENCES = {
    "types_any", "types_none", "supertypes_any", "supertypes_none", "subtypes_any", "subtypes_none",
    "colors_any", "colors_none", "keywords_any", "keywords_none",
}
_PREDICATE_ARRAYS = _PREDICATE_SEQUENCES | {"additional_stats"}
_PREDICATE_FLAGS = ("token", "goaded", "tapped", "enchanted", "has_any_counter")
_PREDICATE_FIELDS = frozenset({*_PREDICATE_ARRAYS, *_PREDICATE_FLAGS, "stat"})
_PREDICATE_SCHEMAS = {_PREDICATE_FIELDS, _PREDICATE_FIELDS - {"has_any_counter"},
                      _PREDICATE_FIELDS | {"mana_value_even"}}


@dataclass(frozen=True, slots=True)
class DeclarationObjectPredicate:
    """Declarative battlefield-object filter for declaration components."""

    types_any: tuple[str, ...] = ()
    types_none: tuple[str, ...] = ()
    supertypes_any: tuple[str, ...] = ()
    supertypes_none: tuple[str, ...] = ()
    subtypes_any: tuple[str, ...] = ()
    subtypes_none: tuple[str, ...] = ()
    colors_any: tuple[str, ...] = ()
    colors_none: tuple[str, ...] = ()
    keywords_any: tuple[str, ...] = ()
    keywords_none: tuple[str, ...] = ()
    token: bool | None = None
    goaded: bool | None = None
    stat: StatComparison | None = None
    additional_stats: tuple[StatComparison, ...] = ()
    tapped: bool | None = None
    enchanted: bool | None = None
    has_any_counter: bool | None = None
    mana_value_even: bool = False

    def matches_public_state(self, counters: Mapping[str, Any], *, mana_value: int | float | None) -> bool:
        from .battlefield_mana_value_query import is_even_mana_value

        if self.mana_value_even and not is_even_mana_value(mana_value):
            return False
        if self.has_any_counter is None:
            return True
        return (any(int(amount) > 0 for amount in counters.values())) == (
            self.has_any_counter
        )

    def to_dict(self) -> dict[str, object]:
        if (type(self) is DeclarationObjectPredicate and _DECLARATION_PREDICATE_WIRE is not None
                and list is _STOCK_WIRE_LIST):
            return _DECLARATION_PREDICATE_WIRE(self)
        return {
            "types_any": list(self.types_any),
            "types_none": list(self.types_none),
            "supertypes_any": list(self.supertypes_any),
            "supertypes_none": list(self.supertypes_none),
            "subtypes_any": list(self.subtypes_any),
            "subtypes_none": list(self.subtypes_none),
            "colors_any": list(self.colors_any),
            "colors_none": list(self.colors_none),
            "keywords_any": list(self.keywords_any),
            "keywords_none": list(self.keywords_none),
            "token": self.token,
            "goaded": self.goaded,
            "stat": self.stat.to_dict() if self.stat else None,
            "additional_stats": [item.to_dict() for item in self.additional_stats],
            "tapped": self.tapped,
            "enchanted": self.enchanted,
            "has_any_counter": self.has_any_counter,
            **({"mana_value_even": True} if self.mana_value_even else {}),
        }

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "DeclarationObjectPredicate":
        if (not isinstance(value, Mapping) or frozenset(value) not in _PREDICATE_SCHEMAS
                or ("mana_value_even" in value and value["mana_value_even"] is not True)):
            raise ValueError(
                "Declaration object predicates have a closed schema"
            )
        for field in _PREDICATE_ARRAYS:
            if not isinstance(value[field], list):
                raise ValueError("Declaration predicate sequences must be arrays")
        for field in _PREDICATE_SEQUENCES:
            if any(type(item) is not str for item in value[field]):
                raise ValueError("Declaration predicate values must be strings")
        for field in _PREDICATE_FLAGS:
            if value.get(field) is not None and type(value.get(field)) is not bool:
                raise ValueError(
                    "Declaration predicate flags must be booleans or null"
                )
        stat = value["stat"]
        if stat is not None and not isinstance(stat, Mapping):
            raise ValueError("Declaration predicate stat must be an object")
        if any(
            not isinstance(item, Mapping) for item in value["additional_stats"]
        ):
            raise ValueError("Additional declaration stats must be objects")
        return cls(
            **{field: tuple(value[field]) for field in _PREDICATE_SEQUENCES},
            token=value["token"],
            goaded=value["goaded"],
            stat=StatComparison.from_dict(stat) if stat is not None else None,
            additional_stats=tuple(
                StatComparison.from_dict(item)
                for item in value["additional_stats"]
            ),
            tapped=value["tapped"],
            enchanted=value["enchanted"],
            has_any_counter=value.get("has_any_counter"),
            mana_value_even=value.get("mana_value_even", False),
        )


def _validate_condition_player(value: DeclarationConditionPlayer | None) -> None:
    if value not in {
        None,
        "attacking_player",
        "defending_player",
        "source_controller",
    }:
        raise ValueError("Unknown declaration condition player")


@dataclass(frozen=True, slots=True)
class DeclarationBattlefieldCondition:
    player: DeclarationConditionPlayer
    predicates_any: tuple[DeclarationObjectPredicate, ...]
    minimum: int = 1
    maximum: int | None = None
    exclude_source: bool = False
    compare_player: DeclarationConditionPlayer | None = None

    def __post_init__(self) -> None:
        _validate_condition_player(self.player)
        _validate_condition_player(self.compare_player)
        if not self.predicates_any:
            raise ValueError("A battlefield condition requires a predicate")
        if self.minimum < 0:
            raise ValueError("A battlefield condition minimum cannot be negative")
        if self.maximum is not None and self.maximum < self.minimum:
            raise ValueError("A battlefield condition maximum is below its minimum")
        if self.compare_player is not None and (
            self.minimum != 1 or self.maximum is not None
        ):
            raise ValueError("A comparative condition cannot set a count range")

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": "battlefield_count",
            "player": self.player,
            "predicates_any": [item.to_dict() for item in self.predicates_any],
            "minimum": self.minimum,
            "maximum": self.maximum,
            "exclude_source": self.exclude_source,
            "compare_player": self.compare_player,
        }


@dataclass(frozen=True, slots=True)
class DeclarationCombatCondition:
    kind: Literal["attacking_alone"]

    def __post_init__(self) -> None:
        if self.kind != "attacking_alone":
            raise ValueError(f"Unknown declaration combat condition {self.kind!r}")

    def to_dict(self) -> dict[str, object]:
        return {"kind": self.kind}


@dataclass(frozen=True, slots=True)
class DeclarationSharedSubtypeCondition:
    player: DeclarationConditionPlayer
    minimum: int

    def __post_init__(self) -> None:
        _validate_condition_player(self.player)
        if self.minimum < 1:
            raise ValueError(
                "A shared-subtype condition requires a positive minimum"
            )

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": "shared_creature_subtype_count",
            "player": self.player,
            "minimum": self.minimum,
        }


@dataclass(frozen=True, slots=True)
class DeclarationPlayerStateCondition:
    player: DeclarationConditionPlayer
    state: Literal["monarch", "poisoned", "rad_counter", "most_creatures"]

    def __post_init__(self) -> None:
        _validate_condition_player(self.player)
        if self.state == "most_creatures" and self.player != "defending_player":
            raise ValueError("Creature leadership requires the defending player")
        if self.state not in {"monarch", "poisoned", "rad_counter", "most_creatures"}:
            raise ValueError("Unknown declaration player state")
        if self.state == "rad_counter" and self.player != "defending_player":
            raise ValueError("The rad restriction requires the actual defending player")

    def to_dict(self) -> dict[str, object]:
        return {"kind": "player_state", "player": self.player, "state": self.state}


@dataclass(frozen=True, slots=True)
class DeclarationTurnHistoryCondition:
    fact: DeclarationTurnHistoryFact
    player: DeclarationConditionPlayer | None = None

    def __post_init__(self) -> None:
        if self.fact not in {
            "cast_spell",
            "cast_creature_spell",
            "cast_noncreature_spell",
            "creature_died_under_control",
            "opponent_dealt_damage",
            "attacked_player",
        }:
            raise ValueError("Unknown declaration turn-history fact")
        _validate_condition_player(self.player)
        if self.fact == "attacked_player" and self.player is not None:
            raise ValueError("An attacked-player condition is object-scoped")
        if self.fact != "attacked_player" and self.player is None:
            raise ValueError(
                "A player-scoped turn-history condition needs a player"
            )

    def to_dict(self) -> dict[str, object]:
        return {"kind": "turn_history", "fact": self.fact, "player": self.player}


@dataclass(frozen=True, slots=True)
class DeclarationSourceStatCondition:
    stat: ComparedStat
    operator: PowerOperator
    value: int

    def __post_init__(self) -> None:
        if self.stat not in {"power", "toughness"}:
            raise ValueError("Unknown declaration source stat")
        if self.operator not in {"eq", "lt", "le", "gt", "ge"}:
            raise ValueError("Unknown declaration source-stat operator")
        if type(self.value) is not int:
            raise ValueError("Declaration source-stat values must be integers")

    def to_dict(self) -> dict[str, object]:
        return {
            "kind": "source_stat",
            "stat": self.stat,
            "operator": self.operator,
            "value": self.value,
        }


DeclarationCondition = (
    DeclarationBattlefieldCondition
    | DeclarationCombatCondition
    | DeclarationPlayerStateCondition
    | DeclarationSharedSubtypeCondition
    | DeclarationTurnHistoryCondition
    | DeclarationSourceStatCondition
    | FixedPublicStateConditionSpec
)


def declaration_condition_from_dict(
    value: Mapping[str, Any],
) -> DeclarationCondition:
    if isinstance(value, Mapping) and "schema_version" in value:
        return FixedPublicStateConditionSpec.from_dict(value)
    if not isinstance(value, Mapping) or type(value.get("kind")) is not str:
        raise ValueError("Declaration conditions require a typed kind")
    kind = value["kind"]
    if kind == "battlefield_count":
        expected = {
            "kind",
            "player",
            "predicates_any",
            "minimum",
            "maximum",
            "exclude_source",
            "compare_player",
        }
        if set(value) != expected or not isinstance(value["predicates_any"], list):
            raise ValueError(
                "Battlefield declaration conditions have a closed schema"
            )
        if type(value["minimum"]) is not int or (
            value["maximum"] is not None and type(value["maximum"]) is not int
        ):
            raise ValueError("Battlefield declaration counts must be integers")
        if type(value["exclude_source"]) is not bool:
            raise ValueError("Battlefield source exclusion must be boolean")
        return DeclarationBattlefieldCondition(
            player=value["player"],
            predicates_any=tuple(
                DeclarationObjectPredicate.from_dict(item)
                for item in value["predicates_any"]
            ),
            minimum=value["minimum"],
            maximum=value["maximum"],
            exclude_source=value["exclude_source"],
            compare_player=value["compare_player"],
        )
    if kind == "attacking_alone" and set(value) == {"kind"}:
        return DeclarationCombatCondition(kind="attacking_alone")
    if kind == "source_stat" and set(value) == {
        "kind",
        "stat",
        "operator",
        "value",
    }:
        return DeclarationSourceStatCondition(
            stat=value["stat"],
            operator=value["operator"],
            value=value["value"],
        )
    if kind == "shared_creature_subtype_count" and set(value) == {
        "kind",
        "player",
        "minimum",
    }:
        if type(value["minimum"]) is not int:
            raise ValueError(
                "Shared-subtype declaration counts must be integers"
            )
        return DeclarationSharedSubtypeCondition(
            player=value["player"], minimum=value["minimum"]
        )
    if kind == "player_state" and set(value) == {"kind", "player", "state"}:
        return DeclarationPlayerStateCondition(
            player=value["player"], state=value["state"]
        )
    if kind == "turn_history" and set(value) == {"kind", "fact", "player"}:
        return DeclarationTurnHistoryCondition(
            fact=value["fact"], player=value["player"]
        )
    raise ValueError(f"Unknown or malformed declaration condition {kind!r}")


_RESTRICTION_FIELDS = frozenset({
    "template_id", "declarations", "scope", "mode", "count", "subject", "opposing", "matching",
    "condition", "applies_when_condition", "option_relation", "includes_planeswalkers",
})
_RESTRICTION_FIELD_SETS = (_RESTRICTION_FIELDS, _RESTRICTION_FIELDS | {"cant_transform"})


@dataclass(frozen=True, slots=True)
class DeclarationRestrictionTemplate:
    """One reviewed whole-line declaration restriction."""

    template_id: str
    declarations: tuple[DeclarationKind, ...]
    scope: DeclarationRestrictionScope
    mode: DeclarationRestrictionMode = "prohibit"
    count: int = 0
    subject: DeclarationObjectPredicate = DeclarationObjectPredicate()
    opposing: DeclarationObjectPredicate = DeclarationObjectPredicate()
    matching: DeclarationObjectPredicate = DeclarationObjectPredicate()
    condition: DeclarationCondition | None = None
    applies_when_condition: bool = True
    option_relation: Literal["source_controller"] | None = None
    includes_planeswalkers: bool = False
    cant_transform: bool = False

    def __post_init__(self) -> None:
        if type(self.template_id) is not str or not self.template_id:
            raise ValueError("Declaration restriction needs a template ID")
        _validate_declarations(self.declarations)
        if self.scope not in {
            "attached",
            "attached_option",
            "global",
            "self",
            "source_opponents",
            "source_option",
        }:
            raise ValueError("Unknown declaration restriction scope")
        if self.mode not in {
            "prohibit",
            "minimum_matching_selections",
            "minimum_total_selections",
            "maximum_total_selections",
            "minimum_option_uses",
            "maximum_option_uses",
        }:
            raise ValueError("Unknown declaration restriction mode")
        if type(self.count) is not int or self.count < 0:
            raise ValueError("Declaration restriction count must be nonnegative")
        if self.mode != "prohibit" and self.count < 1:
            raise ValueError(
                "Quantified declaration restrictions need a positive count"
            )
        if type(self.applies_when_condition) is not bool or type(
            self.includes_planeswalkers
        ) is not bool or type(self.cant_transform) is not bool:
            raise ValueError("Declaration restriction flags must be booleans")
        if self.option_relation not in {None, "source_controller"}:
            raise ValueError("Unknown declaration option relation")
        if not all(
            isinstance(predicate, DeclarationObjectPredicate)
            for predicate in (self.subject, self.opposing, self.matching)
        ):
            raise ValueError("Declaration restriction predicates must be typed")
        if self.condition is not None and not isinstance(
            self.condition,
            (
                DeclarationBattlefieldCondition,
                DeclarationCombatCondition,
                DeclarationPlayerStateCondition,
                DeclarationSharedSubtypeCondition,
                DeclarationTurnHistoryCondition,
                DeclarationSourceStatCondition,
                FixedPublicStateConditionSpec,
            ),
        ):
            raise ValueError("Declaration restriction condition must be typed")
        hand_size_operand = any(
            comparison.operand == "source_controller_hand_size"
            for predicate in (self.subject, self.opposing, self.matching)
            for comparison in (predicate.stat, *predicate.additional_stats)
            if comparison is not None
        )
        if hand_size_operand or self.template_id == SOURCE_CONTROLLER_HAND_SIZE_ATTACK_TEMPLATE:
            if (
                self.template_id != SOURCE_CONTROLLER_HAND_SIZE_ATTACK_TEMPLATE
                or (self.declarations, self.scope, self.mode, self.count) != (("attack",), "global", "prohibit", 0)
                or self.subject != DeclarationObjectPredicate(
                    types_any=("creature",),
                    stat=StatComparison("power", "gt", "source_controller_hand_size"),
                )
                or self.opposing != DeclarationObjectPredicate()
                or self.matching != DeclarationObjectPredicate()
                or self.condition is not None
                or not self.applies_when_condition
                or self.option_relation is not None
                or self.includes_planeswalkers
            ):
                raise ValueError("Hand size requires the complete global power restriction")
        most = isinstance(self.condition, DeclarationPlayerStateCondition) and self.condition.state == "most_creatures"
        if most or self.template_id == "intrinsic-defender-most-creatures-v1":
            if (not most or self.template_id != "intrinsic-defender-most-creatures-v1"
                    or (self.declarations, self.scope, self.mode, self.count) != (("block",), "source_option", "prohibit", 0)
                    or not self.applies_when_condition or self.option_relation is not None or self.includes_planeswalkers
                    or any(predicate != DeclarationObjectPredicate() for predicate in (self.subject, self.opposing, self.matching))):
                raise ValueError("Creature leadership requires the complete intrinsic blocker prohibition")
        rad = isinstance(self.condition, DeclarationPlayerStateCondition) and self.condition.state == "rad_counter"
        if rad or self.template_id == DEFENDING_PLAYER_RAD_BLOCK_TEMPLATE:
            if (not rad or self.template_id != DEFENDING_PLAYER_RAD_BLOCK_TEMPLATE
                    or (self.declarations, self.scope, self.mode, self.count) != (("block",), "source_option", "prohibit", 0)
                    or not self.applies_when_condition or self.option_relation is not None or self.includes_planeswalkers
                    or any(predicate != DeclarationObjectPredicate() for predicate in (self.subject, self.opposing, self.matching))):
                raise ValueError("Defending-player rad requires the complete intrinsic blocker prohibition")
        if self.cant_transform or self.template_id == "attached-attack-block-transform-prohibition-v1":
            if (not self.cant_transform or self.template_id != "attached-attack-block-transform-prohibition-v1"
                    or (self.declarations, self.scope, self.mode, self.count) != (("attack", "block"), "attached", "prohibit", 0)
                    or self.condition is not None or not self.applies_when_condition
                    or self.option_relation is not None or self.includes_planeswalkers
                    or any(predicate != DeclarationObjectPredicate() for predicate in (self.subject, self.opposing, self.matching))):
                raise ValueError("Attached transform prohibition requires the complete attack, block, or transform restriction")

    @property
    def mechanics(self) -> tuple[str, ...]:
        return _mechanics(self.declarations)

    def to_dict(self) -> dict[str, object]:
        if (type(self) is DeclarationRestrictionTemplate and _DECLARATION_RESTRICTION_WIRE is not None
                and list is _STOCK_WIRE_LIST):
            return _DECLARATION_RESTRICTION_WIRE(self)
        return {
            "template_id": self.template_id,
            "declarations": list(self.declarations),
            "scope": self.scope,
            "mode": self.mode,
            "count": self.count,
            "subject": self.subject.to_dict(),
            "opposing": self.opposing.to_dict(),
            "matching": self.matching.to_dict(),
            "condition": self.condition.to_dict() if self.condition else None,
            "applies_when_condition": self.applies_when_condition,
            "option_relation": self.option_relation,
            "includes_planeswalkers": self.includes_planeswalkers,
            **({"cant_transform": True} if self.cant_transform else {}),
        }

    @classmethod
    def from_dict(
        cls, value: Mapping[str, Any]
    ) -> "DeclarationRestrictionTemplate":
        if cls is _RESTRICTION_WIRE_MODELS[0][0] and type(value) is dict:
            return read_compiled_descriptor(
                value, cls._from_wire, can_reuse=_stock_unconditioned_restriction_codec,
            )
        return cls._from_wire(value)

    @classmethod
    def _from_wire(cls, value: Mapping[str, Any]) -> "DeclarationRestrictionTemplate":
        if (not isinstance(value, Mapping) or set(value) not in _RESTRICTION_FIELD_SETS
                or ("cant_transform" in value and value["cant_transform"] is not True)):
            raise ValueError(
                "Declaration restriction fragments have a closed schema"
            )
        declarations = value["declarations"]
        if not isinstance(declarations, list):
            raise ValueError("Declaration restriction domains must be an array")
        if type(value["count"]) is not int:
            raise ValueError("Declaration restriction count must be an integer")
        if type(value["applies_when_condition"]) is not bool or type(
            value["includes_planeswalkers"]
        ) is not bool:
            raise ValueError("Declaration restriction flags must be booleans")
        for field in ("subject", "opposing", "matching"):
            if not isinstance(value[field], Mapping):
                raise ValueError(
                    "Declaration restriction predicates must be objects"
                )
        condition = value["condition"]
        if condition is not None and not isinstance(condition, Mapping):
            raise ValueError(
                "Declaration restriction condition must be an object"
            )
        return cls(
            template_id=value["template_id"],
            declarations=tuple(declarations),
            scope=value["scope"],
            mode=value["mode"],
            count=value["count"],
            subject=DeclarationObjectPredicate.from_dict(value["subject"]),
            opposing=DeclarationObjectPredicate.from_dict(value["opposing"]),
            matching=DeclarationObjectPredicate.from_dict(value["matching"]),
            condition=(
                declaration_condition_from_dict(condition)
                if condition is not None
                else None
            ),
            applies_when_condition=value["applies_when_condition"],
            option_relation=value["option_relation"],
            includes_planeswalkers=value["includes_planeswalkers"],
            cant_transform=value.get("cant_transform", False),
        )


_RESTRICTION_WIRE_MODELS = (
    (DeclarationRestrictionTemplate, ("_from_wire", "__init__", "__post_init__")),
    (DeclarationObjectPredicate, ("from_dict", "__init__")),
    (StatComparison, ("from_dict", "__init__", "__post_init__")),
)
_MISSING_CODEC_MEMBER = object()
_RESTRICTION_WIRE_MEMBERS = tuple(
    (model, name, member, function, getattr(function, "__code__", None))
    for model, methods in _RESTRICTION_WIRE_MODELS
    for name in (*methods, "__new__", "__getattribute__")
    for member in (vars(model).get(name, _MISSING_CODEC_MEMBER),)
    for function in (member.__func__ if type(member) is classmethod else member,)
)
_STOCK_DECLARATIONS_VALIDATOR = _validate_declarations
_STOCK_DECLARATIONS_VALIDATOR_CODE = _validate_declarations.__code__


def _stock_unconditioned_restriction_codec(value: dict) -> bool:
    return (all(type(key) is str for key in value) and value.get("condition") is None
            and DeclarationObjectPredicate is _RESTRICTION_WIRE_MODELS[1][0]
            and StatComparison is _RESTRICTION_WIRE_MODELS[2][0]
            and _validate_declarations is _STOCK_DECLARATIONS_VALIDATOR
            and _validate_declarations.__code__ is _STOCK_DECLARATIONS_VALIDATOR_CODE
            and all(vars(model).get(name, _MISSING_CODEC_MEMBER) is member and getattr(function, "__code__", None) is code
                    for model, name, member, function, code in _RESTRICTION_WIRE_MEMBERS))


def _declaration_wire_reuse_is_stock() -> bool:
    return (list is _STOCK_WIRE_LIST
            and _DECLARATION_PREDICATE_WIRE is not None
            and _DECLARATION_PREDICATE_WIRE is _STOCK_DECLARATION_WIRE[0]
            and _DECLARATION_RESTRICTION_WIRE is not None
            and _DECLARATION_RESTRICTION_WIRE is _STOCK_DECLARATION_WIRE[1])


_DECLARATION_WIRE_REUSE = (
    DeclarationRestrictionTemplate, DeclarationObjectPredicate, _declaration_wire_reuse_is_stock,
) if _declaration_wire_reuse_is_stock() else None


__all__ = [
    "ComparedStat",
    "DECLARATION_COMPONENT_CAPABILITY_ID",
    "DECLARATION_MANA_KEYS",
    "DeclarationBattlefieldCondition",
    "DeclarationCombatCondition",
    "DeclarationCondition",
    "DeclarationConditionPlayer",
    "DeclarationCostScope",
    "DeclarationCostTemplate",
    "DeclarationKind",
    "DeclarationObjectPredicate",
    "DeclarationPlayerStateCondition",
    "DeclarationRequirementKind",
    "DeclarationRequirementTemplate",
    "DeclarationRestrictionMode",
    "DeclarationRestrictionScope",
    "DeclarationRestrictionTemplate",
    "DeclarationSharedSubtypeCondition",
    "DeclarationSourceStatCondition",
    "DeclarationSourceCondition",
    "DeclarationTurnHistoryCondition",
    "DeclarationTurnHistoryFact",
    "PowerOperand",
    "PowerOperator",
    "StatComparison",
    "declaration_condition_from_dict",
]
