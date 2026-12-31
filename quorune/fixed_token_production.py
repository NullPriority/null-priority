from __future__ import annotations

"""Closed descriptors shared by fixed token-producing Oracle grammar."""

from copy import deepcopy
from dataclasses import dataclass
from enum import Enum
import re
from types import MappingProxyType
from typing import Any, Mapping


FIXED_TOKEN_PRODUCTION_MECHANIC_ID = "fixed-token-production"
FIXED_DISTRIBUTED_TOKEN_CAPABILITY_ID = "token.creation.fixed_distributed"
FIXED_DISTRIBUTED_TOKEN_MECHANIC_ID = "fixed-distributed-token-creation"
FIXED_DISTRIBUTED_TOKEN_OPERATION = "create_distributed_tokens"
INVESTIGATE_CAPABILITY_ID = "keyword_action.investigate.fixed"
INVESTIGATE_MECHANIC_ID = "investigate"
SEQUENTIAL_INVESTIGATE_OPERATION = "investigate_sequential"
AFTERLIFE_CAPABILITY_ID = "trigger.keyword.afterlife.fixed"
AFTERLIFE_MECHANIC_ID = "afterlife"
FIXED_TOKEN_COPY_CAPABILITY_ID = "token.creation.fixed_copy"
FIXED_DELAYED_TOKEN_CAPABILITY_ID = "trigger.delayed.fixed_token_creation"
TYPED_TOKEN_ABILITY_CAPABILITY_ID = "token.creation.typed_ability_definition"
TYPED_TOKEN_ABILITY_MECHANIC_ID = "fixed-token-typed-ability-definition"
TOKEN_LITERAL_NAME_VERSION_FIELD = "literal_token_name_version"
NAMED_THREE_MANA_TOKEN_PROFILE = "tap_sac_three_of_one_color_v1"
NAMED_THREE_MANA_TOKEN_ABILITY = "{T}, Sacrifice this token: Add three mana of any one color."
NAMED_THREE_MANA_TOKEN_CAPABILITY = "token.creation.named_fixed_three_mana"
TOKEN_MANA_LIFE_PROFILE = "tap_sac_red_or_green_gain_two_life_v1"
TOKEN_MANA_LIFE_ABILITY = "{T}, Sacrifice this token: Add {R} or {G}. You gain 2 life."
GOLD_TOKEN_MANA_PROFILE = "sac_any_color_mana_v1"
GOLD_TOKEN_MANA_ABILITY = "Sacrifice this token: Add one mana of any color."
TAP_ANY_COLOR_TOKEN_MANA_PROFILE = "tap_any_color_mana_v1"
TAP_ANY_COLOR_TOKEN_MANA_ABILITY = "{T}: Add one mana of any color."
GOLD_TOKEN_CHARACTERISTICS = MappingProxyType({
    "type_line": "Token Artifact — Gold",
    "display_text": GOLD_TOKEN_MANA_ABILITY,
    "activated_ability_profile": GOLD_TOKEN_MANA_PROFILE,
})
_MANA_LIFE_TOKEN_NAME = r"[A-Za-z][A-Za-z' -]*"
_MANA_LIFE_TOKEN_BODY = re.compile(
    rf'(?:Create|Each player creates) a colorless artifact token named (?P<name>{_MANA_LIFE_TOKEN_NAME})'
    rf' with ["“]{re.escape(TOKEN_MANA_LIFE_ABILITY)}["”]\.?', re.IGNORECASE,
)
TREASURE_TOKEN_CHARACTERISTICS = MappingProxyType({
    "type_line": "Token Artifact — Treasure",
    "display_text": "{T}, Sacrifice this token: Add one mana of any color.",
    "activated_ability_profile": "tap_sac_any_color_mana_v1",
})
FOOD_TOKEN_CHARACTERISTICS = MappingProxyType({
    "type_line": "Token Artifact — Food",
    "display_text": "{2}, {T}, Sacrifice this token: You gain 3 life.",
    "activated_ability_profile": "two_tap_sac_gain_three_life_v1",
})
CLUE_TOKEN_CHARACTERISTICS = MappingProxyType({
    "type_line": "Token Artifact — Clue",
    "display_text": "{2}, Sacrifice this token: Draw a card.",
    "activated_ability_profile": "two_sac_draw_card_v1",
})
BLOOD_TOKEN_CHARACTERISTICS = MappingProxyType({
    "type_line": "Token Artifact — Blood",
    "display_text": "{1}, {T}, Discard a card, Sacrifice this token: Draw a card.",
    "activated_ability_profile": "one_tap_discard_sac_draw_card_v1",
})
SHARD_TOKEN_CHARACTERISTICS = MappingProxyType({
    "type_line": "Token Enchantment — Shard",
    "display_text": "{2}, Sacrifice this token: Scry 1, then draw a card.",
    "activated_ability_profile": "two_sac_scry_one_draw_card_v1",
})
SHARD_RESOLUTION_KEY = "builtin:scry-one-then-draw-one"


@dataclass(frozen=True, slots=True)
class PredefinedToken:
    name: str
    characteristics: Mapping[str, Any]

    def definition(self) -> dict[str, Any]:
        return {"name": self.name, **self.characteristics}


POWERSTONE_TOKEN_CHARACTERISTICS = MappingProxyType({
    "type_line": "Token Artifact — Powerstone",
    "display_text": "{T}: Add {C}. This mana can't be spent to cast a nonartifact spell.",
    "activated_ability_profile": "tap_colorless_restricted_v1",
})


PREDEFINED_TOKENS = MappingProxyType({
    token.name.casefold() + " token": token
    for token in (
        PredefinedToken("Walker", MappingProxyType({
            "type_line": "Token Creature — Zombie", "colors": ("B",),
            "power": "2", "toughness": "2", TOKEN_LITERAL_NAME_VERSION_FIELD: 1,
        })),
        PredefinedToken("Food", FOOD_TOKEN_CHARACTERISTICS),
        PredefinedToken("Treasure", TREASURE_TOKEN_CHARACTERISTICS),
        PredefinedToken("Gold", GOLD_TOKEN_CHARACTERISTICS),
        PredefinedToken("Blood", BLOOD_TOKEN_CHARACTERISTICS),
        PredefinedToken("Clue", CLUE_TOKEN_CHARACTERISTICS),
        PredefinedToken("Lander", MappingProxyType({
            "type_line": "Token Artifact — Lander",
            "display_text": "{2}, {T}, Sacrifice this token: Search your library for a basic land card, put it onto the battlefield tapped, then shuffle.",
            "activated_ability_profile": "two_tap_sac_basic_land_search_v1",
        })),
        PredefinedToken("Mutagen", MappingProxyType({
            "type_line": "Token Artifact — Mutagen",
            "display_text": "{1}, {T}, Sacrifice this token: Put a +1/+1 counter on target creature. Activate only as a sorcery.",
            "activated_ability_profile": "one_tap_sac_target_counter_v1",
        })),
        PredefinedToken("Map", MappingProxyType({
            "type_line": "Token Artifact — Map",
            "display_text": (
                "{1}, {T}, Sacrifice this token: Target creature you control "
                "explores. Activate only as a sorcery."
            ),
            "activated_ability_profile": "one_tap_sac_explore_controlled_creature_v1",
        })),
        PredefinedToken("Powerstone", POWERSTONE_TOKEN_CHARACTERISTICS),
        PredefinedToken("Junk", MappingProxyType({
            "type_line": "Token Artifact — Junk",
            "display_text": (
                "{T}, Sacrifice this token: Exile the top card of your library. "
                "You may play that card this turn. Activate only as a sorcery."
            ),
            "activated_ability_profile": "tap_sac_impulse_one_v1",
        })),
        PredefinedToken("Vibranium", MappingProxyType({
            "type_line": "Token Artifact — Vibranium",
            "display_text": (
                "{T}: Add {C}. This mana can't be spent to cast a nonartifact "
                "spell."
            ),
            "keywords": ("Indestructible",),
            "activated_ability_profile": "tap_colorless_restricted_v1",
        })),
        PredefinedToken("Shard", SHARD_TOKEN_CHARACTERISTICS),
    )
})


class FixedTokenProductionError(ValueError):
    """A fixed token-production descriptor exceeds its closed grammar."""


def mana_life_token_name(effect_text: str) -> str | None:
    match = _MANA_LIFE_TOKEN_BODY.fullmatch(" ".join(effect_text.split()))
    return match["name"].strip() if match else None


def named_mana_life_token(name: str) -> dict[str, Any]:
    if not isinstance(name, str) or re.fullmatch(_MANA_LIFE_TOKEN_NAME, name) is None or name != name.strip():
        raise FixedTokenProductionError("A named mana token requires its exact printed name")
    return {
        "op": "create_token", "controller": "$controller", "name": name, "quantity": 1,
        "characteristics": {
            "type_line": "Token Artifact", "colors": [], "display_text": TOKEN_MANA_LIFE_ABILITY,
            TOKEN_LITERAL_NAME_VERSION_FIELD: 1, "activated_ability_profile": TOKEN_MANA_LIFE_PROFILE,
        },
    }


def named_three_mana_token_name(effect_text: str) -> str | None:
    from .native_rules import native
    native_named_three_mana_token_name = native.native_named_three_mana_token_name

    return native_named_three_mana_token_name(" ".join(effect_text.split()), re)


def named_three_mana_token(name: str) -> dict[str, Any]:
    if type(name) is not str or len(name) > 100 or re.fullmatch(_MANA_LIFE_TOKEN_NAME, name) is None or name != name.strip():
        raise FixedTokenProductionError("A named mana token requires its exact printed name")
    return {
        "op": "create_token", "controller": "$controller", "name": name, "quantity": 1,
        "characteristics": {
            "type_line": "Token Artifact", "colors": [], "display_text": NAMED_THREE_MANA_TOKEN_ABILITY,
            TOKEN_LITERAL_NAME_VERSION_FIELD: 1, "activated_ability_profile": NAMED_THREE_MANA_TOKEN_PROFILE,
        },
    }


def replicated_ring_token_effect(*, controller: str = "$controller") -> dict[str, Any]:
    return {
        "op": "create_token", "controller": controller, "name": "Replicated Ring", "quantity": 8,
        "characteristics": {
            "type_line": "Token Snow Artifact", "colors": [], "display_text": TAP_ANY_COLOR_TOKEN_MANA_ABILITY,
            TOKEN_LITERAL_NAME_VERSION_FIELD: 1, "activated_ability_profile": TAP_ANY_COLOR_TOKEN_MANA_PROFILE,
        },
    }


class FixedTokenCreatorScope(str, Enum):
    EACH_PLAYER = "each_player"
    EACH_PLAYER_EXCEPT_TARGET = "each_player_except_target"

    @property
    def target_relation(self) -> str | None:
        if self is FixedTokenCreatorScope.EACH_PLAYER_EXCEPT_TARGET:
            return "any"
        if self is FixedTokenCreatorScope.CONTROLLER_AND_TARGET_OPPONENT:
            return "opponent"
        return None

    EACH_OPPONENT = "each_opponent"
    CONTROLLER_AND_TARGET_OPPONENT = "controller_and_target_opponent"
    CONTROLLER_AND_CHOSEN_OPPONENT = "controller_and_chosen_opponent"


def fixed_token_creator_scope(effect: Mapping[str, Any]) -> FixedTokenCreatorScope:
    scope = FixedTokenCreatorScope(effect.get("scope"))
    fields = {"op", "scope", "controller", "token"}
    if scope.target_relation is not None:
        fields.add("target")
    elif scope is FixedTokenCreatorScope.CONTROLLER_AND_CHOSEN_OPPONENT:
        fields.add("opponent")
    if (set(effect) != fields or effect["op"] != FIXED_DISTRIBUTED_TOKEN_OPERATION
            or not isinstance(effect["token"], Mapping)):
        raise FixedTokenProductionError("Distributed token creation has a closed effect shape")
    return scope


def distributed_source_counter_token_amount(effect: Mapping[str, Any]):
    """Decode the shared source-counter quantity in the all-player token slot."""
    from .scalar_effect_amount_model import SCALAR_AMOUNT_KIND, ScalarAmountOrigin, ScalarEffectAmountSpec

    token = effect.get("token")
    quantity = token.get("quantity") if isinstance(token, Mapping) else None
    if not isinstance(quantity, Mapping) or quantity.get("kind") != SCALAR_AMOUNT_KIND:
        return None
    spec = ScalarEffectAmountSpec.from_dict(quantity)
    if (fixed_token_creator_scope(effect) is not FixedTokenCreatorScope.EACH_PLAYER
            or spec.origin is not ScalarAmountOrigin.SOURCE or not spec.counter_name
            or not spec.binding_id or spec.coefficient != 1):
        raise FixedTokenProductionError("Distributed scalar tokens require one bound source counter count")
    return spec


CREATED_TOKEN_HASTE_FIELD = "created_token_haste_version"
CREATED_TOKEN_HASTE_CAPABILITY = "token.creation.fixed_temporary_haste"
CREATED_TOKEN_HASTE_LIFELINK_CAPABILITY = "token.creation.fixed_temporary_haste_lifelink"


def temporary_haste_lifelink_goblin_effect():
    return {
        "op": "create_token", "controller": "$controller", "name": "Goblin Token", "quantity": 1,
        "characteristics": {
            "type_line": "Token Creature — Goblin", TOKEN_LITERAL_NAME_VERSION_FIELD: 1,
            "colors": ["R"], "power": "1", "toughness": "1",
        },
        CREATED_TOKEN_HASTE_FIELD: 2,
    }


def created_token_keyword_grant(version):
    if type(version) is not int or version not in {1, 2}:
        raise ValueError("Created-token keywords require a supported version")
    return ("Haste",) if version == 1 else ("Haste", "Lifelink")


# CR 111.11. Data for a closed named-card reference, never a literal token body.
ORACLE_TOKEN_REFERENCE = "oracle_token_reference_v1"

@dataclass(frozen=True, slots=True)
class PrintedTokenReference:
    """CR 111.11. Bind a single-faced, colorless catalog definition to its printed abilities."""

    name: str
    oracle_id: str
    mana_cost: str
    mana_value: float
    type_line: str
    power: str
    toughness: str
    keywords: tuple[str, ...]
    source_oracle_hash: str
    source_rulings_hash: str
    continuous_ability: str
    battlefield_activations: tuple[str, ...]

    def matches(self, name, characteristics):
        return name == self.name and characteristics == {ORACLE_TOKEN_REFERENCE: self.oracle_id}

    def matches_record(self, child):
        return (
            child.oracle_id == self.oracle_id and child.name == self.name
            and child.layout == "normal" and not (child.faces or child.colors or child.color_identity)
            and child.loyalty is None and child.defense is None and not child.produced_mana
            and (child.mana_cost, child.mana_value, child.power, child.toughness)
            == (self.mana_cost, self.mana_value, self.power, self.toughness)
            and child.type_line == self.type_line and tuple(child.keywords) == self.keywords
        )


def _printed_token_reference() -> PrintedTokenReference:
    import hashlib
    import json
    from pathlib import Path
    from uuid import UUID

    path = Path(__file__).with_name("compiler") / "specs" / "oracle_token_reference.json"
    fields = json.loads(path.read_bytes())
    # V1 references persist in replay. Any change to the complete source and ability
    # contract needs explicit review even when a replacement catalog agrees with it.
    canonical = json.dumps(fields, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(canonical).hexdigest() != "8d6654e31c5364b83c9110b7827f21b5045db81acb95166024b0bcd94feb3600":
        raise FixedTokenProductionError("Changed printed token reference contract")
    for key in ("keywords", "battlefield_activations"):
        values = fields[key]
        if not isinstance(values, list) or not values or any(type(v) is not str or not v for v in values):
            raise FixedTokenProductionError("Invalid printed token ability list")
        fields[key] = tuple(values)
    pin = PrintedTokenReference(**fields)
    if (str(UUID(pin.oracle_id)) != pin.oracle_id or not pin.name.strip()
            or any(not re.fullmatch(r"[a-f0-9]{64}", h) for h in (pin.source_oracle_hash, pin.source_rulings_hash))
            or len(set(pin.battlefield_activations)) != len(pin.battlefield_activations)
            or pin.continuous_ability in pin.battlefield_activations):
        raise FixedTokenProductionError("Invalid printed token binding")
    return pin


PRINTED_TOKEN_REFERENCE = _printed_token_reference()


def oracle_reference_token_effect():
    return {
        "op": "create_token", "controller": "$controller", "quantity": 1,
        "name": PRINTED_TOKEN_REFERENCE.name,
        "characteristics": {ORACLE_TOKEN_REFERENCE: PRINTED_TOKEN_REFERENCE.oracle_id},
    }


def is_oracle_reference_token(effect):
    return (isinstance(effect, Mapping) and type(effect.get("quantity")) is int
            and effect == oracle_reference_token_effect())


def require_oracle_token_activations(programs, is_current):
    """Do not infer executable abilities from the name or the number of rows alone."""
    reference = PRINTED_TOKEN_REFERENCE
    rows = tuple(programs)
    activations = {p.ability_id for p in rows if p.event == "activate" and p.active_zone == "battlefield"}
    if (len(rows) != len(reference.battlefield_activations) + 1
            or not any(p.ability_id == reference.continuous_ability and p.event == "continuous" for p in rows)
            or activations != set(reference.battlefield_activations)
            or any(p.oracle_id != reference.oracle_id or not is_current(p) for p in rows)):
        raise FixedTokenProductionError("The named token requires all current battlefield activations")


def fixed_token_effect_shape_is_closed(
    effect: Mapping[str, Any],
) -> bool:
    expected_fields = {
        "op",
        "controller",
        "name",
        "quantity",
        "characteristics",
    }
    if "tapped" in effect:
        expected_fields.add("tapped")
    if set(effect) != expected_fields:
        return False
    if (
        effect.get("op") != "create_token"
        or effect.get("controller") != "$controller"
    ):
        return False
    if type(effect["name"]) is not str or not effect["name"] or not isinstance(effect["characteristics"], Mapping):
        return False
    quantity = effect.get("quantity")
    if type(quantity) is not int or quantity <= 0:
        return False
    return "tapped" not in effect or effect.get("tapped") is True


@dataclass(frozen=True, slots=True)
class FixedTokenCreationTemplate:
    """One compiler-closed token instruction and its typed dependencies."""

    template_id: str
    effect: Mapping[str, Any]
    mechanics: tuple[str, ...]
    target_schema: Mapping[str, Any] | None = None

    def compiled(
        self,
    ) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        Mapping[str, Any] | None,
        tuple[str, ...],
    ]:
        return (
            self.template_id,
            (self.effect,),
            self.target_schema,
            self.mechanics,
        )


def fixed_token_player_target_schema(relation: str) -> dict[str, Any]:
    """Describe the single player who creates an ordinary fixed token."""
    if relation not in ("any", "opponent"):
        raise FixedTokenProductionError("Unsupported token creator target relation")
    return {
        "zones": ["player"],
        "categories": ["player"],
        "player_relation": relation,
        "count": 1,
    }


def literal_token_name_version(values: Mapping[str, Any]) -> int | None:
    """Validate the name authority carried by a fixed token definition."""
    if TOKEN_LITERAL_NAME_VERSION_FIELD not in values:
        return None
    version = values[TOKEN_LITERAL_NAME_VERSION_FIELD]
    if type(version) is not int or version != 1:
        raise FixedTokenProductionError("Unsupported literal token name version")
    return version


def fixed_ordinary_token_name(subtypes: str) -> str:
    """Derive a name from the printed subtype list when no name was given."""
    return f"{subtypes} Token" if subtypes else "Token"


def fixed_creature_token_characteristics(
    card_types: tuple[str, ...], subtypes: str, colors: list[str], power: str, toughness: str,
) -> dict[str, Any]:
    """Serialize the base characteristics of a fixed creature token."""
    return {
        "type_line": f"Token {' '.join(card_types)} — {subtypes}",
        TOKEN_LITERAL_NAME_VERSION_FIELD: 1,
        "colors": list(colors),
        "power": power,
        "toughness": toughness,
    }


def predefined_token_identity(
    subtype: str, characteristics: Mapping[str, Any], *, legacy_name: bool = False,
    indestructible: bool = False,
) -> tuple[str, dict[str, Any]]:
    """Isolate each creation and preserve explicitly authored names."""
    values = deepcopy(dict(characteristics))
    for key in ("colors", "keywords"):
        if isinstance(values.get(key), tuple):
            values[key] = list(values[key])
    if indestructible:
        keywords = values.setdefault("keywords", [])
        if not any(keyword.casefold() == "indestructible" for keyword in keywords):
            keywords.append("Indestructible")
    if legacy_name or literal_token_name_version(values) == 1:
        return subtype, values
    values[TOKEN_LITERAL_NAME_VERSION_FIELD] = 1
    return fixed_ordinary_token_name(subtype), values


def treasure_token_identity(*, legacy_name: bool = False) -> tuple[str, dict[str, Any]]:
    values = dict(TREASURE_TOKEN_CHARACTERISTICS)
    values["oracle_text"] = values.pop("display_text")
    return predefined_token_identity("Treasure", values, legacy_name=legacy_name)


def historical_unnamed_token_view(
    name: object, definition: Mapping[str, Any],
) -> tuple[str, dict[str, Any]] | None:
    """Compare a corrected definition to its former default-name spelling."""
    try:
        version = literal_token_name_version(definition)
    except FixedTokenProductionError:
        return None
    type_line = definition.get("type_line")
    if version is None or not isinstance(type_line, str):
        return None
    _, separator, subtypes = type_line.partition(" — ")
    if not separator or not subtypes or name != fixed_ordinary_token_name(subtypes):
        return None
    former = dict(definition)
    del former[TOKEN_LITERAL_NAME_VERSION_FIELD]
    return subtypes, former


def _fixed_count(value: object, *, label: str) -> int:
    if type(value) is not int or not 1 <= value <= 20:
        raise FixedTokenProductionError(
            f"{label} count must be an integer from one to twenty"
        )
    return value


def clue_token_effect(quantity: int, *, legacy_name: bool = False) -> dict[str, Any]:
    """Return the canonical fixed Clue definition for Investigate."""

    name, characteristics = predefined_token_identity("Clue", CLUE_TOKEN_CHARACTERISTICS, legacy_name=legacy_name)
    return {
        "op": "create_token",
        "controller": "$controller",
        "name": name,
        "quantity": _fixed_count(quantity, label="Investigate"),
        "characteristics": characteristics,
    }


def food_token_effect(quantity: int) -> dict[str, Any]:
    """Use the same predefined Food definition as the ordinary token compiler."""
    name, characteristics = predefined_token_identity("Food", FOOD_TOKEN_CHARACTERISTICS)
    return {
        "op": "create_token",
        "controller": "$controller",
        "name": name,
        "quantity": _fixed_count(quantity, label="Food"),
        "characteristics": characteristics,
    }


def treasure_token_effect(quantity: int) -> dict[str, Any]:
    name, characteristics = predefined_token_identity("Treasure", TREASURE_TOKEN_CHARACTERISTICS)
    return {"op":"create_token", "controller":"$controller", "name":name,
            "quantity":_fixed_count(quantity, label="Treasure"), "characteristics":characteristics}


def gold_token_effect() -> dict[str, Any]:
    name, characteristics = predefined_token_identity("Gold", GOLD_TOKEN_CHARACTERISTICS)
    return {
        "op": "create_token",
        "controller": "$controller",
        "name": name,
        "quantity": 1,
        "characteristics": characteristics,
    }


def afterlife_token_effect(quantity: int, *, legacy_name: bool = False) -> dict[str, Any]:
    """Return the canonical Spirit definition for one Afterlife instance."""

    return {
        "op": "create_token",
        "controller": "$controller",
        "name": "Spirit" if legacy_name else fixed_ordinary_token_name("Spirit"),
        "quantity": _fixed_count(quantity, label="Afterlife"),
        "characteristics": {
            "type_line": "Token Creature — Spirit",
            **({} if legacy_name else {TOKEN_LITERAL_NAME_VERSION_FIELD: 1}),
            "colors": ["W", "B"],
            "power": "1",
            "toughness": "1",
            "keywords": ["Flying"],
        },
    }


@dataclass(frozen=True, slots=True)
class FixedInvestigateSpec:
    count: int
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise FixedTokenProductionError(
                "Unsupported Investigate descriptor version"
            )
        _fixed_count(self.count, label="Investigate")

    def effect(self) -> dict[str, Any]:
        if self.count == 1:
            return clue_token_effect(1)
        return {
            "op": SEQUENTIAL_INVESTIGATE_OPERATION,
            "schema_version": self.schema_version,
            "controller": "$controller",
            "count": self.count,
        }


ANNOUNCED_POPULATE_CAPABILITY = "token.creation.populate_announced_x"
ANNOUNCED_POPULATE_VERSION = 2
SOURCE_BOUND_POPULATE_VERSION = 3


def source_bound_populate_effect():
    return {"op": "populate", "schema_version": SOURCE_BOUND_POPULATE_VERSION}


def uses_source_bound_populate(effect):
    return (isinstance(effect, Mapping) and effect.get("op") == "populate"
            and effect.get("schema_version") == SOURCE_BOUND_POPULATE_VERSION)


def announced_populate_effect():
    from .query_effect_amount_model import CastXAmountSpec

    return {"op": "populate", "schema_version": ANNOUNCED_POPULATE_VERSION,
            "count": CastXAmountSpec().to_dict()}


def announced_populate_count(effect, *, materialized=False):
    from .query_effect_amount_model import CastXAmountSpec

    if (set(effect) != {"op", "schema_version", "count"} or effect["op"] != "populate"
            or type(effect["schema_version"]) is not int or effect["schema_version"] != ANNOUNCED_POPULATE_VERSION):
        raise ValueError("Repeated Populate requires its exact versioned instruction")
    count = effect["count"]
    if not materialized:
        if CastXAmountSpec.from_dict(count) != CastXAmountSpec():
            raise ValueError("Repeated Populate requires the spell's announced X")
        return None
    if type(count) is not int or count < 0:
        raise ValueError("Repeated Populate requires a bound nonnegative announced count")
    return count


def announced_populate_runtime_dependencies(program):
    if not any(effect.get("op") == "populate" and ("schema_version" in effect or "count" in effect)
               and not uses_source_bound_populate(effect) for effect in program.effects):
        return ()
    from .query_effect_amount_model import DECLARED_AMOUNT_CAPABILITY

    if (len(program.effects) != 1 or program.target_schema is not None or program.cost_schema is not None
            or program.handlers or program.event_condition is not None
            or (program.event, program.active_zone) != ("resolve", "stack")
            or not program.ability_id.startswith("spell:")):
        raise ValueError("Repeated Populate requires its original complete untargeted spell")
    announced_populate_count(program.effects[0])
    return ("token.creation.fixed_copy", ANNOUNCED_POPULATE_CAPABILITY, DECLARED_AMOUNT_CAPABILITY)


def sequential_investigate_count(
    effect: Mapping[str, Any], *, resolved_controller: str | None = None,
) -> int | Mapping[str, Any]:
    """Validate a fixed or typed count before, and again after, amount resolution."""
    controller = "$controller" if resolved_controller is None else resolved_controller
    if (
        not isinstance(effect, Mapping)
        or set(effect) != {"op", "schema_version", "controller", "count"}
        or effect["op"] != SEQUENTIAL_INVESTIGATE_OPERATION
        or effect["controller"] != controller
        or type(effect["schema_version"]) is not int
        or effect["schema_version"] != 1
    ):
        raise FixedTokenProductionError("Sequential Investigate requires a closed controller and count")
    count = effect["count"]
    if resolved_controller is not None:
        if type(count) is not int or count < 0:
            raise FixedTokenProductionError("Resolved Investigate requires a nonnegative count")
        return count
    if type(count) is int and _fixed_count(count, label="Investigate") >= 2:
        return count
    if isinstance(count, Mapping) and _known_investigate_amount(count):
        return count
    raise FixedTokenProductionError("Sequential Investigate requires a fixed or represented count")


LARGER_HAND_INVESTIGATE_CAPABILITY = "trigger.upkeep.investigate_per_opponent_larger_hand"


def larger_hand_investigate_amount(count):
    return (isinstance(count, Mapping) and type(count.get("schema_version")) is int
            and dict(count) == {"kind": "opponents_with_larger_hands", "schema_version": 1})


def _known_investigate_amount(count: Mapping[str, Any]) -> bool:
    if larger_hand_investigate_amount(count):
        return True
    from .query_effect_amount_model import CAST_X_AMOUNT_KIND, CastXAmountSpec
    from .characteristic_fragments import CharacteristicQuantityScope, CharacteristicQuantitySpec
    from .query_effect_amount_model import PUBLIC_QUERY_AMOUNT_KIND, PublicQueryAmountSpec
    from .scalar_effect_amount_model import SCALAR_AMOUNT_KIND, ScalarAmountOrigin, ScalarEffectAmountSpec

    try:
        if count.get("kind") == CAST_X_AMOUNT_KIND:
            return CastXAmountSpec.from_dict(count) == CastXAmountSpec()
        if count.get("kind") == SCALAR_AMOUNT_KIND:
            return ScalarEffectAmountSpec.from_dict(count) == ScalarEffectAmountSpec(ScalarAmountOrigin.EVENT_AMOUNT)
        if count.get("kind") == PUBLIC_QUERY_AMOUNT_KIND:
            amount = PublicQueryAmountSpec.from_dict(count)
            opponents = CharacteristicQuantitySpec(
                scope=CharacteristicQuantityScope.CONTROLLER_OPPONENT_COUNT,
                schema_version=2,
            )
            return amount.schema_version == 2 and amount.coefficient == 1 and amount.quantity == opponents
    except (TypeError, ValueError):
        return False
    return False


@dataclass(frozen=True, slots=True)
class FixedAfterlifeSpec:
    count: int
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise FixedTokenProductionError(
                "Unsupported Afterlife descriptor version"
            )
        _fixed_count(self.count, label="Afterlife")

    def effect(self) -> dict[str, Any]:
        return afterlife_token_effect(self.count)


__all__ = [
    "AFTERLIFE_CAPABILITY_ID",
    "AFTERLIFE_MECHANIC_ID",
    "FIXED_DELAYED_TOKEN_CAPABILITY_ID",
    "FIXED_TOKEN_COPY_CAPABILITY_ID",
    "FIXED_TOKEN_PRODUCTION_MECHANIC_ID",
    "FixedAfterlifeSpec",
    "FixedTokenCreationTemplate",
    "FixedInvestigateSpec",
    "FixedTokenProductionError",
    "INVESTIGATE_CAPABILITY_ID",
    "INVESTIGATE_MECHANIC_ID",
    "SEQUENTIAL_INVESTIGATE_OPERATION",
    "sequential_investigate_count",
    "TYPED_TOKEN_ABILITY_CAPABILITY_ID",
    "TYPED_TOKEN_ABILITY_MECHANIC_ID",
    "afterlife_token_effect",
    "clue_token_effect",
    "FOOD_TOKEN_CHARACTERISTICS",
    "food_token_effect",
]
