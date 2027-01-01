from __future__ import annotations

from ..damage_recipient_types import guarantees_damageable
from . import regex_working_set as re
from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping

from ..fixed_damage_set_model import (
    DEALT_LIFE_GAIN_FIELD,
    TARGETED_DEALT_LIFE_GAIN_VERSION,
    FixedDamageSetSpec,
    PermanentControllerRelation,
    PermanentDamageGroup,
    PlayerDamageGroup,
    PlayerDamageRelation,
    TargetPlayerDamageGroup,
    nonwhite_creature_query,
)
from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from ..rules.source_references import SourceReferenceSpec
from .direct_target import (
    DirectPermanentTargetSpec,
    direct_permanent_target_spec,
)
from .fixed_all_damage_prevention import (
    fixed_all_damage_prevention_scope_descriptor,
    fixed_all_damage_prevention_specs,
)
from .effect_template_result import EffectTemplate
from .descriptor_template_common import descriptor_envelope


def off_turn_cast_damage_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    from ..native_rules import native

    if not native.is_off_turn_cast_controller_damage_text(" ".join(material_line.split())):
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.spell_cast_events import (
        OFF_TURN_CAST_DAMAGE_DEPENDENCIES, OFF_TURN_CAST_DAMAGE_TEMPLATE, off_turn_cast_condition, off_turn_cast_damage_effect,
    )
    from .gated_node import build_gated_triggered_node

    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=OFF_TURN_CAST_DAMAGE_DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event="spell.cast",
        reason="Off-turn caster damage needs the committed cast and original source damage",
        template_id=OFF_TURN_CAST_DAMAGE_TEMPLATE,
        event_condition=off_turn_cast_condition(),
        effects=(off_turn_cast_damage_effect(),),
        mechanics=("cr-120-damage", "cr-603-handling-triggered-abilities", "trigger-event-normalized-spell-cast"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"),
    )


def off_turn_cast_draw_node(*, node_id, line, material_line, span, capability_registry, capability_profile, residuals):
    normalized = " ".join(material_line.casefold().replace("’", "'").split())
    if normalized != "whenever a player casts a spell, if it's not their turn, that player draws a card.":
        return None
    from ..ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
    from ..rules.spell_cast_events import (
        OFF_TURN_CAST_DRAW_DEPENDENCIES, OFF_TURN_CAST_DRAW_TEMPLATE, off_turn_cast_condition, off_turn_cast_draw_effect,
    )
    from .gated_node import build_gated_triggered_node

    return build_gated_triggered_node(
        node_id=node_id,
        line=line,
        span=span,
        dependencies=OFF_TURN_CAST_DRAW_DEPENDENCIES,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
        residuals=residuals,
        event="spell.cast",
        reason="Off-turn caster draw needs the committed cast and intervening-if recheck",
        template_id=OFF_TURN_CAST_DRAW_TEMPLATE,
        event_condition=off_turn_cast_condition(),
        effects=(off_turn_cast_draw_effect(),),
        mechanics=("cr-121-drawing-a-card", "cr-603-handling-triggered-abilities", "trigger-event-normalized-spell-cast"),
        runtime_coverage=(CURRENT_ABILITY_FRAGMENT_COVERAGE, "intervening_condition"),
    )


def fixed_damage_dealt_life_template(text, *, source_name, source_is_permanent):
    match = re.fullmatch(
        r"(?P<source>.+?) deals (?P<amount>[1-9][0-9]*) damage to each (?P<recipients>opponent|other player)"
        r"\. You gain life equal to the damage dealt this way[.]?",
        " ".join(text.strip().split()), re.I,
    )
    if match is None:
        return None
    recipients = match["recipients"].casefold()
    if recipients == "opponent":
        if not source_is_permanent or match["source"].casefold() != "this creature":
            return None
    elif source_is_permanent or not SourceReferenceSpec(source_name).matches(match["source"]):
        return None
    # The supported player profiles have no teammates, so both printed
    # player groups use the same existing noncontroller recipient set.
    group = FixedDamageSetSpec((PlayerDamageGroup(PlayerDamageRelation.OPPONENTS),))
    effect = {"op": "damage_fixed_set", "source": "$source", "amount": int(match["amount"]),
              **group.to_dict(), DEALT_LIFE_GAIN_FIELD: 1}
    return "damage-fixed-set-dealt-life-v1", (effect,), None, ("cr-120-damage", "cr-119-life")


def fixed_excess_permanent_treasure_template(text, *, source_name):
    from ..native_rules import native as _native_rules_mod
    DamageEventBindings = _native_rules_mod.DamageEventBindings
    from ..excess_damage import PERMANENT_EXCESS_TREASURE_FIELD, PERMANENT_EXCESS_TREASURE_TEMPLATE

    material = " ".join(text.split())
    printed_source = DamageEventBindings.fixed_permanent_excess_treasure_source(material)
    if printed_source is None or not SourceReferenceSpec(source_name).matches(printed_source):
        return None
    ordinary = fixed_damage_effect_template(f"{printed_source} deals 5 damage to any target.", card_name=source_name)
    if ordinary is None:
        return None
    _, (effect,), schema, mechanics = ordinary.compiled()
    return (PERMANENT_EXCESS_TREASURE_TEMPLATE, ({**effect, PERMANENT_EXCESS_TREASURE_FIELD: 1},),
            schema, (*mechanics, "cr-111-tokens"))


def excess_damage_tapped_treasure_template(text, *, source_name):
    from ..rules.excess_damage_treasure import (
        EXCESS_TREASURE_MECHANIC, excess_treasure_effect, excess_treasure_target_schema,
    )
    from .declared_effect_amounts import DECLARED_EFFECT_AMOUNT_MECHANIC
    from .token_templates import fixed_token_creation_effect_template

    match = re.fullmatch(
        r"(?P<source>.+?) deals X damage to target creature\. Create a number of tapped Treasure tokens "
        r"equal to the amount of excess damage dealt to that creature this way\.",
        " ".join(text.split()), re.I,
    )
    if match is None or not SourceReferenceSpec(source_name).matches(match["source"]):
        return None
    token = fixed_token_creation_effect_template("Create a tapped Treasure token.")
    if token is None:
        return None
    return ("announced-damage-excess-tapped-treasure-v1", (excess_treasure_effect(token.effect),),
            excess_treasure_target_schema(), (
                "cr-120-damage", "cr-115-targets", DECLARED_EFFECT_AMOUNT_MECHANIC, EXCESS_TREASURE_MECHANIC,
            ))


def upkeep_other_controlled_creatures_damage_template(text):
    match = re.fullmatch(
        r"This creature deals (?P<amount>[1-9][0-9]*) damage to each other creature you control\.", text, re.I,
    )
    if match is None:
        return None
    group = _permanent_group(types_all=("creature",), controller_relation=PermanentControllerRelation.ACTOR,
                             exclude_source=True)
    compiled = FixedMassDamageEffectTemplate(int(match["amount"]), FixedDamageSetSpec((group,)),
                                             source_kind="creature").compiled()
    return ("upkeep-fixed-other-controlled-creature-damage-v1", *compiled[1:])


def targeted_dealt_life_gain_template(text, *, compile_damage):
    match = re.fullmatch(
        r"(?P<damage>.+\.) You gain life equal to the damage dealt this way[.]?",
        " ".join(text.strip().split()), re.I,
    )
    if match is None:
        return None
    compiled = compile_damage(match["damage"])
    if compiled is None:
        return None
    template, effects, schema, mechanics = compiled
    if template is None or len(effects) != 1:
        return None
    from ..rules.damage_capability_shapes import targeted_dealt_life_gain_amount

    effect = {**effects[0], DEALT_LIFE_GAIN_FIELD: TARGETED_DEALT_LIFE_GAIN_VERSION}
    if targeted_dealt_life_gain_amount(effect, schema) is None:
        return None
    return f"{template}-dealt-life-v2", (effect,), schema, (*mechanics, "cr-119-life")


def targeted_excess_trample_template(text, *, compile_damage):
    from ..excess_damage import EXCESS_TRAMPLE_FIELD, EXCESS_TRAMPLE_MECHANIC, EXCESS_TRAMPLE_TEMPLATE
    from ..rules.damage_capability_shapes import excess_trample_damage_capabilities

    match = re.fullmatch(
        r"(?P<damage>.+\.) Each creature you control gains trample and gets \+X/\+0 until end of turn, "
        r"where X is the amount of excess damage dealt this way\.",
        " ".join(text.split()), re.I,
    )
    if match is None:
        return None
    compiled = compile_damage(match["damage"])
    if compiled is None:
        return None
    template, effects, schema, mechanics = compiled
    if template is None or len(effects) != 1:
        return None
    damage = {**effects[0], EXCESS_TRAMPLE_FIELD: 1}
    if not excess_trample_damage_capabilities(damage, schema):
        return None
    return EXCESS_TRAMPLE_TEMPLATE, (damage,), schema, (*mechanics, EXCESS_TRAMPLE_MECHANIC)


_ABILITY_WORD = re.compile(
    r"^(?P<word>[A-Za-z][A-Za-z ']+)\s+[—-]\s+(?P<body>.+)$"
)
_DAMAGE_QUANTITY_REPLACEMENT = re.compile(
    r"^If (?P<source>.+?) would deal "
    r"(?:(?P<damage_kind>combat|noncombat) )?damage to (?P<target>.+?), "
    r"(?:it|that source) deals (?P<factor>double|triple) that damage"
    r"(?: to (?P<recipient>that permanent or player|that player|that player or permanent))? "
    r"instead\.?$",
    re.IGNORECASE,
)
CONTROLLED_SOURCE_TRIPLE_TEMPLATE = "damage-quantity-controlled-source-triple-static-v1"
CLASS_NONCOMBAT_OPPONENT_DAMAGE_TEMPLATE = "class-controlled-source-noncombat-opponent-damage-static-v1"
_DAMAGE_ADDITIVE_REPLACEMENT = re.compile(
    r"^If (?P<source>.+?) would deal "
    r"(?:(?P<damage_kind>combat|noncombat) )?damage to (?P<target>.+?), "
    r"(?:it|that source) deals that much damage plus "
    r"(?P<additional>[1-9][0-9]*)"
    r"(?: to (?:that permanent or player|that player|that player or permanent))? "
    r"instead\.?$",
    re.IGNORECASE,
)
_FIXED_DAMAGE_PREVENTION = re.compile(
    r"^If (?P<source>.+?) would deal "
    r"(?:(?P<damage_kind>combat|noncombat) )?damage to (?P<target>.+?), "
    r"prevent (?P<amount>[1-9][0-9]*) of that damage\.?$",
    re.IGNORECASE,
)
_UNTAPPED_FIXED_COMBAT_PREVENTION = re.compile(
    r"As long as this artifact is untapped, if a creature would deal combat damage to you, "
    r"prevent (?P<amount>[1-9][0-9]*) of that damage\.?$",
    re.IGNORECASE,
)
_REDIRECT_TO_SOURCE = re.compile(
    r"^All damage that would be dealt to you"
    r"(?P<permanents> and other permanents you control)? is dealt to "
    r"this (?:creature|permanent) instead\.?$",
    re.IGNORECASE,
)
_UNTAPPED_REDIRECT_TO_SOURCE = re.compile(
    r"As long as this creature is untapped, all damage that would be dealt to you "
    r"by (?P<source>artifacts|unblocked creatures) is dealt to this creature instead\.",
    re.IGNORECASE,
)


class FixedDamageRecipient(str, Enum):
    """Closed recipient vocabulary for fixed direct-damage instructions."""

    ANY_TARGET = "any_target"
    CREATURE = "creature"
    CREATURE_OR_PLANESWALKER = "creature_or_planeswalker"
    OPTIONAL_CREATURE = "optional_creature"
    OPTIONAL_CREATURE_OR_PLANESWALKER = "optional_creature_or_planeswalker"
    PLAYER = "player"
    OPPONENT = "opponent"
    PLAYER_OR_PLANESWALKER = "player_or_planeswalker"
    OPPONENT_OR_PLANESWALKER = "opponent_or_planeswalker"
    EACH_OPPONENT = "each_opponent"
    CONTROLLER = 'controller'
    SELF = "self"


_FIXED_DAMAGE_RECIPIENTS: tuple[tuple[str, FixedDamageRecipient], ...] = (
    ('you',FixedDamageRecipient.CONTROLLER),
    ("target creature or planeswalker", FixedDamageRecipient.CREATURE_OR_PLANESWALKER),
    ("target player or planeswalker", FixedDamageRecipient.PLAYER_OR_PLANESWALKER),
    ("target opponent or planeswalker", FixedDamageRecipient.OPPONENT_OR_PLANESWALKER),
    ("target creature", FixedDamageRecipient.CREATURE),
    ("target player", FixedDamageRecipient.PLAYER),
    ("target opponent", FixedDamageRecipient.OPPONENT),
    ("any target", FixedDamageRecipient.ANY_TARGET),
    ("each opponent", FixedDamageRecipient.EACH_OPPONENT),
)
_FIXED_DAMAGE_SOURCE_KINDS = (
    "artifact",
    "aura",
    "battle",
    "class",
    "creature",
    "enchantment",
    "equipment",
    "land",
    "permanent",
    "planeswalker",
    "spell",
)


@dataclass(frozen=True, slots=True)
class FixedDamageEffectTemplate(EffectTemplate[Mapping[str, Any] | None]):
    """Typed lowering result for one positive fixed-damage instruction."""

    amount: int
    recipient: FixedDamageRecipient
    source_kind: str | None = None
    target_spec: DirectPermanentTargetSpec | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.amount, int) or isinstance(self.amount, bool):
            raise ValueError("Fixed damage amount must be an integer")
        if self.amount <= 0:
            raise ValueError("Fixed damage amount must be positive")
        if not isinstance(self.recipient, FixedDamageRecipient):
            raise ValueError("Fixed damage recipient is unsupported")
        if self.source_kind is not None and self.source_kind not in (
            *_FIXED_DAMAGE_SOURCE_KINDS,
            "named",
        ):
            raise ValueError("Fixed damage source kind is unsupported")
        if self.target_spec is not None and (
            not isinstance(self.target_spec, DirectPermanentTargetSpec)
            or self.recipient is not FixedDamageRecipient.CREATURE
            or not _direct_damage_target_is_damageable(self.target_spec)
        ):
            raise ValueError(
                "Fixed damage direct target requires a damageable permanent"
            )

    @property
    def template_id(self) -> str:
        if self.recipient is FixedDamageRecipient.SELF:
            from ..rules.damage_capability_shapes import SOURCE_SELF_DAMAGE_TEMPLATE

            return SOURCE_SELF_DAMAGE_TEMPLATE
        if self.target_spec is not None:
            return f"damage-{self.target_spec.slug}-v1"
        if self.recipient is FixedDamageRecipient.ANY_TARGET:
            if self.source_kind not in {None, "named", "spell"}:
                return f"damage-any-target-self-{self.source_kind}-v1"
            return "damage-any-target-v1"
        return f"damage-{self.recipient.value.replace('_', '-')}-v1"

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        if self.recipient is FixedDamageRecipient.SELF:
            from ..rules.damage_capability_shapes import source_self_damage_effect

            return (source_self_damage_effect(),)
        if self.recipient is FixedDamageRecipient.EACH_OPPONENT:
            return (
                {
                    "op": "damage_each_opponent",
                    "source": "$source",
                    "amount": self.amount,
                },
            )
        return (
            {
                "op": "damage",
                "source": "$source",
                "target": '$controller' if self.recipient is FixedDamageRecipient.CONTROLLER else "$target.0",
                "amount": self.amount,
            },
        )

    @property
    def target_schema(self) -> Mapping[str, Any] | None:
        if self.target_spec is not None:
            return self.target_spec.to_target_schema()
        if self.recipient in {FixedDamageRecipient.EACH_OPPONENT, FixedDamageRecipient.CONTROLLER, FixedDamageRecipient.SELF}:
            return None
        if self.recipient is FixedDamageRecipient.ANY_TARGET:
            return {
                "zones": ["player", "battlefield"],
                "categories": ["player", "permanent"],
                "predicate": "damageable",
                "count": 1,
            }
        if self.recipient is FixedDamageRecipient.CREATURE:
            return {
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature"],
                "count": 1,
            }
        if self.recipient is FixedDamageRecipient.CREATURE_OR_PLANESWALKER:
            return {
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_any": ["creature", "planeswalker"],
                "count": 1,
            }
        if self.recipient is FixedDamageRecipient.OPTIONAL_CREATURE:
            from ..rules.damage_capability_shapes import optional_creature_damage_schema

            return optional_creature_damage_schema()
        if self.recipient is FixedDamageRecipient.OPTIONAL_CREATURE_OR_PLANESWALKER:
            from ..rules.damage_capability_shapes import optional_creature_or_planeswalker_damage_schema

            return optional_creature_or_planeswalker_damage_schema()
        if self.recipient in {
            FixedDamageRecipient.PLAYER_OR_PLANESWALKER,
            FixedDamageRecipient.OPPONENT_OR_PLANESWALKER,
        }:
            schema: dict[str, Any] = {
                "zones": ["player", "battlefield"],
                "categories": ["player", "permanent"],
                "predicate": "player_or_planeswalker",
                "count": 1,
            }
            if self.recipient is FixedDamageRecipient.OPPONENT_OR_PLANESWALKER:
                schema["player_relation"] = "opponent"
            return schema
        schema = {
            "zones": ["player"],
            "categories": ["player"],
            "count": 1,
        }
        if self.recipient is FixedDamageRecipient.OPPONENT:
            schema["player_relation"] = "opponent"
        return schema

    @property
    def mechanics(self) -> tuple[str, ...]:
        if self.recipient in {FixedDamageRecipient.EACH_OPPONENT, FixedDamageRecipient.CONTROLLER, FixedDamageRecipient.SELF}:
            return ("cr-120-damage",)
        return ("cr-120-damage", "cr-115-targets")


@dataclass(frozen=True, slots=True)
class FixedMassDamageEffectTemplate(EffectTemplate[Mapping[str, Any] | None]):
    """Typed lowering for one fixed simultaneous affected-set instruction."""

    amount: int
    spec: FixedDamageSetSpec
    source_kind: str | None = None
    target_opponent: bool = False
    target_player: bool = False

    def __post_init__(self) -> None:
        if type(self.amount) is not int or self.amount <= 0:
            raise ValueError("Fixed mass damage amount must be positive")
        if not isinstance(self.spec, FixedDamageSetSpec):
            raise ValueError("Fixed mass damage requires a typed recipient set")
        if self.source_kind is not None and self.source_kind not in (
            *_FIXED_DAMAGE_SOURCE_KINDS,
            "named",
        ):
            raise ValueError("Fixed mass damage source kind is unsupported")
        if type(self.target_opponent) is not bool:
            raise ValueError("Fixed mass target marker must be boolean")
        if type(self.target_player) is not bool or (
            self.target_opponent and self.target_player
        ):
            raise ValueError("Fixed mass target-player marker is malformed")

    @property
    def template_id(self) -> str:
        return (
            "damage-fixed-target-opponent-controlled-set-v1"
            if self.target_opponent
            else "damage-fixed-target-player-controlled-set-v1"
            if self.target_player
            else "damage-fixed-simultaneous-set-v1"
        )

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        return (
            {
                "op": "damage_fixed_set",
                "source": "$source",
                "amount": self.amount,
                "groups": self.spec.to_dict()["groups"],
            },
        )

    @property
    def target_schema(self) -> Mapping[str, Any] | None:
        if not (self.target_opponent or self.target_player):
            return None
        schema = {
            "zones": ["player"],
            "categories": ["player"],
            "count": 1,
        }
        if self.target_opponent:
            schema["player_relation"] = "opponent"
        return schema

    @property
    def mechanics(self) -> tuple[str, ...]:
        return (
            ("cr-120-damage", "cr-115-targets")
            if self.target_opponent or self.target_player
            else ("cr-120-damage",)
        )


def _permanent_group(
    *,
    types_all: tuple[str, ...] = (),
    types_any: tuple[str, ...] = (),
    excluded_types: tuple[str, ...] = (),
    subtypes_any: tuple[str, ...] = (),
    supertypes_all: tuple[str, ...] = (),
    colors_any: tuple[str, ...] = (),
    colorless: bool | None = None,
    minimum_color_count: int | None = None,
    keywords_all: tuple[str, ...] = (),
    keywords_none: tuple[str, ...] = (),
    excluded_subtypes: tuple[str, ...] = (),
    token: bool | None = None,
    state_predicate: PermanentStatePredicateSpec | None = None,
    controller_relation: PermanentControllerRelation = (
        PermanentControllerRelation.ANY
    ),
    target_controller: str | None = None,
    exclude_source: bool = False,
) -> PermanentDamageGroup:
    return PermanentDamageGroup(
        query=ObjectQuerySpec(
            zones=("battlefield",),
            types_all=types_all,
            types_any=types_any,
            excluded_types=excluded_types,
            subtypes_any=subtypes_any,
            supertypes_all=supertypes_all,
            colors_any=colors_any,
            colorless=colorless,
            minimum_color_count=minimum_color_count,
            keywords_all=keywords_all,
            keywords_none=keywords_none,
            excluded_subtypes=excluded_subtypes,
            token=token,
            state_predicate=state_predicate,
        ),
        controller_relation=controller_relation,
        target_controller=target_controller,
        exclude_source=exclude_source,
    )


_COLOR_WORDS = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}


def _direct_damage_target_is_damageable(
    spec: DirectPermanentTargetSpec,
) -> bool:
    if spec.combat_state is not None and spec.subtypes_any:
        return True
    # Preserve direct targets' existing preference for types_any when both are set.
    positive = spec.types_any or spec.types_all
    return guarantees_damageable(
        types_all=positive if spec.types_all else (),
        types_any=() if spec.types_all else positive,
    )


def _damage_groups_from_target_spec(
    spec: DirectPermanentTargetSpec,
    *,
    controller_relation: PermanentControllerRelation | None = None,
    target_controller: str | None = None,
) -> tuple[PermanentDamageGroup, ...] | None:
    """Project one closed direct predicate into an affected damage set."""

    if (
        not _direct_damage_target_is_damageable(spec)
        or spec.damage_history is not None
        or spec.numeric_characteristic is not None
        or spec.mana_value_min is not None
        or spec.mana_value_max is not None
        or spec.mana_value_equal is not None
        or spec.commander is not None
        or spec.supertypes_none
        or spec.colors_none
        or spec.color_count_equal is not None
    ):
        return None
    relation = controller_relation or {
        "any": PermanentControllerRelation.ANY,
        "you": PermanentControllerRelation.ACTOR,
        "opponent": PermanentControllerRelation.OPPONENTS,
    }.get(spec.controller_relation)
    if relation is None:
        return None
    states = (spec.combat_state,)
    if spec.combat_state == "attacking_or_blocking":
        states = ("attacking", "blocking")
    if any(value not in {None, "attacking", "blocking"} for value in states):
        return None
    groups: list[PermanentDamageGroup] = []
    for combat_state in states:
        state = spec.state_predicate
        if combat_state is not None:
            state = PermanentStatePredicateSpec(
                attacking=(True if combat_state == "attacking" else None),
                blocking=(True if combat_state == "blocking" else None),
            )
        try:
            groups.append(
                _permanent_group(
                    types_all=spec.types_all,
                    types_any=spec.types_any,
                    excluded_types=spec.types_none,
                    subtypes_any=spec.subtypes_any,
                    supertypes_all=spec.supertypes_any,
                    colors_any=spec.colors_any,
                    colorless=spec.colorless,
                    minimum_color_count=spec.color_count_min,
                    keywords_all=spec.keywords_all,
                    keywords_none=spec.keywords_none,
                    excluded_subtypes=spec.subtypes_none,
                    token=spec.token,
                    state_predicate=state,
                    controller_relation=relation,
                    target_controller=target_controller,
                    exclude_source=spec.source_exclusion,
                )
            )
        except (TypeError, ValueError):
            return None
    return tuple(groups)


def _public_fixed_mass_damage_spec(
    normalized: str,
) -> tuple[FixedDamageSetSpec, bool, bool] | None:
    target_player = re.fullmatch(
        r"each (?P<body>.+) target player controls",
        normalized,
    )
    if target_player is not None:
        spec = direct_permanent_target_spec(
            f"target {target_player.group('body')}"
        )
        groups = (
            _damage_groups_from_target_spec(
                spec,
                controller_relation=PermanentControllerRelation.TARGET_PLAYER,
                target_controller="$target.0",
            )
            if spec is not None
            else None
        )
        if groups is not None:
            return FixedDamageSetSpec(groups), False, True
    generic = re.fullmatch(r"each (?P<body>.+)", normalized)
    if generic is None:
        return None
    body = generic.group("body")
    subject = (
        f"another target {body.removeprefix('other ')}"
        if body.startswith("other ")
        else f"target {body}"
    )
    spec = direct_permanent_target_spec(subject)
    groups = (
        _damage_groups_from_target_spec(spec) if spec is not None else None
    )
    return (
        (FixedDamageSetSpec(groups), False, False)
        if groups is not None
        else None
    )


def _compound_public_mass_damage_spec(
    normalized: str,
) -> tuple[FixedDamageSetSpec, bool, bool] | None:
    """Join one closed public permanent set to one untargeted public set."""

    match = re.fullmatch(
        r"(?P<first>each .+?) and (?P<second>each player|each planeswalker)",
        normalized,
    )
    if match is None or match.group("first") == match.group("second"):
        return None
    first = _public_fixed_mass_damage_spec(match.group("first"))
    if first is None or first[1] or first[2] or len(first[0].groups) != 1:
        return None
    group = first[0].groups[0]
    if not isinstance(group, PermanentDamageGroup):
        return None
    second = (
        PlayerDamageGroup(PlayerDamageRelation.ALL)
        if match.group("second") == "each player"
        else _permanent_group(types_all=("planeswalker",))
    )
    if group == second:
        return None
    return FixedDamageSetSpec((group, second)), False, False


def _exact_mass_damage_groups() -> dict[str, tuple[object, ...]]:
    return {
        "each creature": (_permanent_group(types_all=("creature",)),),
        "each attacking creature and each blocking creature": (
            _permanent_group(types_all=("creature",), state_predicate=PermanentStatePredicateSpec(attacking=True)),
            _permanent_group(types_all=("creature",), state_predicate=PermanentStatePredicateSpec(blocking=True)),
        ),
        "each creature except for tokens you control": (
            _permanent_group(types_all=("creature",), token=False),
            _permanent_group(types_all=("creature",), token=True,
                             controller_relation=PermanentControllerRelation.OPPONENTS),
        ),
        "each creature except for creatures you control with flying": (
            _permanent_group(types_all=("creature",), keywords_none=("flying",)),
            _permanent_group(types_all=("creature",), keywords_all=("flying",),
                             controller_relation=PermanentControllerRelation.OPPONENTS),
        ),
        "each player": (PlayerDamageGroup(PlayerDamageRelation.ALL),),
        "each creature and each player": (
            _permanent_group(types_all=("creature",)),
            PlayerDamageGroup(PlayerDamageRelation.ALL),
        ),
        "each creature and each opponent": (
            _permanent_group(types_all=("creature",)),
            PlayerDamageGroup(PlayerDamageRelation.OPPONENTS),
        ),
        "each opponent and each creature": (
            PlayerDamageGroup(PlayerDamageRelation.OPPONENTS),
            _permanent_group(types_all=("creature",)),
        ),
        "each creature and each planeswalker": (
            _permanent_group(types_any=("creature", "planeswalker")),
        ),
        "each opponent and each creature they control": (
            PlayerDamageGroup(PlayerDamageRelation.OPPONENTS),
            _permanent_group(types_all=("creature",), controller_relation=PermanentControllerRelation.OPPONENTS),
        ),
        "each opponent and each creature your opponents control": (
            PlayerDamageGroup(PlayerDamageRelation.OPPONENTS),
            _permanent_group(types_all=("creature",), controller_relation=PermanentControllerRelation.OPPONENTS),
        ),
        "each opponent and each planeswalker they control": (
            PlayerDamageGroup(PlayerDamageRelation.OPPONENTS),
            _permanent_group(types_all=("planeswalker",), controller_relation=PermanentControllerRelation.OPPONENTS),
        ),
        "each opponent and each creature and planeswalker they control": (
            PlayerDamageGroup(PlayerDamageRelation.OPPONENTS),
            _permanent_group(types_any=("creature", "planeswalker"),
                             controller_relation=PermanentControllerRelation.OPPONENTS),
        ),
        "each opponent and each creature and each planeswalker they control": (
            PlayerDamageGroup(PlayerDamageRelation.OPPONENTS),
            _permanent_group(types_any=("creature", "planeswalker"),
                             controller_relation=PermanentControllerRelation.OPPONENTS),
        ),
        "each creature opponents control": (
            _permanent_group(types_all=("creature",), controller_relation=PermanentControllerRelation.OPPONENTS),
        ),
        "each creature your opponents control": (
            _permanent_group(types_all=("creature",), controller_relation=PermanentControllerRelation.OPPONENTS),
        ),
        "each creature and planeswalker your opponents control": (
            _permanent_group(types_any=("creature", "planeswalker"),
                             controller_relation=PermanentControllerRelation.OPPONENTS),
        ),
        "each creature with flying": (_permanent_group(types_all=("creature",), keywords_all=("flying",)),),
        "each creature without flying": (_permanent_group(types_all=("creature",), keywords_none=("flying",)),),
        "each nonartifact creature": (_permanent_group(types_all=("creature",), excluded_types=("artifact",)),),
        "each nontoken creature": (_permanent_group(types_all=("creature",), token=False),),
        "each creature with shadow": (_permanent_group(types_all=("creature",), keywords_all=("shadow",)),),
    }


def _target_player_and_controlled_mass_damage_spec(
    normalized: str,
) -> tuple[FixedDamageSetSpec, bool, bool] | None:
    target_and_controlled = re.fullmatch(
        r"target (?P<who>player|opponent) and each (?P<body>.+?) (?:they control|that player controls)",
        normalized,
    )
    if target_and_controlled is None:
        return None
    is_opponent = target_and_controlled.group("who") == "opponent"
    body = target_and_controlled.group("body")
    player_group = TargetPlayerDamageGroup(
        target="$target.0",
        allow_controller=not is_opponent,
    )
    if body in {"creature and planeswalker", "creature and each planeswalker"}:
        perm_groups = (
            _permanent_group(
                types_any=("creature", "planeswalker"),
                controller_relation=PermanentControllerRelation.TARGET_PLAYER,
                target_controller="$target.0",
            ),
        )
    else:
        spec = direct_permanent_target_spec(f"target {body}")
        perm_groups = (
            _damage_groups_from_target_spec(
                spec,
                controller_relation=PermanentControllerRelation.TARGET_PLAYER,
                target_controller="$target.0",
            )
            if spec is not None
            else None
        )
    if perm_groups is None:
        return None
    return FixedDamageSetSpec((player_group, *perm_groups)), is_opponent, not is_opponent


def _colored_creature_mass_damage_spec(
    normalized: str,
) -> tuple[FixedDamageSetSpec, bool, bool] | None:
    color_match = re.fullmatch(
        r"each (?P<colors>white|blue|black|red|green)"
        r"(?: and/or (?P<second>white|blue|black|red|green))? creature",
        normalized,
    )
    if color_match is None:
        return None
    colors = tuple(
        _COLOR_WORDS[value]
        for value in (
            color_match.group("colors"),
            color_match.group("second"),
        )
        if value is not None
    )
    if len(colors) != len(set(colors)):
        return None
    return (
        FixedDamageSetSpec((_permanent_group(types_all=("creature",), colors_any=colors),)),
        False,
        False,
    )


def _fixed_mass_damage_spec(
    recipient_text: str,
) -> tuple[FixedDamageSetSpec, bool, bool] | None:
    normalized = " ".join(recipient_text.casefold().split())
    normalized_quote = normalized.replace("’", "'")
    if normalized_quote == "each creature and planeswalker you don't control":
        normalized = "each creature and planeswalker your opponents control"
    elif normalized_quote == "each opponent and each planeswalker you don't control":
        normalized = "each opponent and each planeswalker they control"
    exact = _exact_mass_damage_groups()
    if normalized in exact:
        return FixedDamageSetSpec(exact[normalized]), False, False
    compound = _compound_public_mass_damage_spec(normalized)
    if compound is not None:
        return compound
    target_and_controlled = _target_player_and_controlled_mass_damage_spec(normalized)
    if target_and_controlled is not None:
        return target_and_controlled
    if normalized == "each creature target opponent controls":
        return (
            FixedDamageSetSpec(
                (
                    _permanent_group(
                        types_all=("creature",),
                        controller_relation=PermanentControllerRelation.TARGET_PLAYER,
                        target_controller="$target.0",
                    ),
                )
            ),
            True,
            False,
        )
    colored = _colored_creature_mass_damage_spec(normalized)
    if colored is not None:
        return colored
    return _public_fixed_mass_damage_spec(normalized)


def _fixed_damage_instruction_template(
    *,
    amount: int,
    recipient_text: str,
    source_kind: str | None,
) -> FixedDamageEffectTemplate | FixedMassDamageEffectTemplate | None:
    """Build one fixed-damage instruction from already-bounded grammar."""

    recipient_text = recipient_text.casefold()
    from ..native_rules import native

    if recipient_text.startswith("up to ") and native.DamageEventBindings.optional_creature_recipient(recipient_text):
        return FixedDamageEffectTemplate(
            amount=amount, recipient=FixedDamageRecipient.OPTIONAL_CREATURE, source_kind=source_kind,
        )
    if native.DamageEventBindings.optional_creature_or_planeswalker_recipient(recipient_text):
        return FixedDamageEffectTemplate(
            amount=amount,
            recipient=FixedDamageRecipient.OPTIONAL_CREATURE_OR_PLANESWALKER,
            source_kind=source_kind,
        )
    if recipient_text == "each nonwhite creature":
        if amount != 3:
            return None
        return FixedMassDamageEffectTemplate(
            amount=amount,
            spec=FixedDamageSetSpec((PermanentDamageGroup(nonwhite_creature_query()),)),
            source_kind=source_kind,
        )
    if recipient_text == "each nonlegendary creature":
        creatures = ObjectQuerySpec(
            zones=("battlefield",), types_all=("creature",), excluded_supertypes=("legendary",),
        )
        return FixedMassDamageEffectTemplate(
            amount=amount, spec=FixedDamageSetSpec((PermanentDamageGroup(creatures),)), source_kind=source_kind,
        )
    # One batch has one amount. An unequal second share needs a different contract.
    if recipient_text == f"each opponent and {amount} damage to each creature your opponents control":
        recipient_text = "each opponent and each creature your opponents control"
    fixed_set = _fixed_mass_damage_spec(recipient_text)
    if fixed_set is not None:
        spec, target_opponent, target_player = fixed_set
        return FixedMassDamageEffectTemplate(
            amount=amount,
            spec=spec,
            source_kind=source_kind,
            target_opponent=target_opponent,
            target_player=target_player,
        )
    target_spec = direct_permanent_target_spec(recipient_text)
    if target_spec is not None and _direct_damage_target_is_damageable(
        target_spec
    ):
        return FixedDamageEffectTemplate(
            amount=amount,
            recipient=FixedDamageRecipient.CREATURE,
            source_kind=source_kind,
            target_spec=target_spec,
        )
    recipient = next(
        (
            value
            for phrase, value in _FIXED_DAMAGE_RECIPIENTS
            if recipient_text == phrase
        ),
        None,
    )
    if recipient is None:
        return None
    return FixedDamageEffectTemplate(
        amount=amount,
        recipient=recipient,
        source_kind=source_kind,
    )


def fixed_damage_effect_template(
    text: str,
    *,
    card_name: str,
) -> FixedDamageEffectTemplate | FixedMassDamageEffectTemplate | None:
    """Recognize one whole fixed-damage clause without interpreting riders."""

    source = re.fullmatch(
        r"(?P<source>.+?) deals "
        r"(?P<amount>[1-9][0-9]*) damage to (?P<recipient>.+?)\.?",
        text.strip(),
        re.IGNORECASE,
    )
    if source is None:
        return None
    from ..native_rules import native as _native_rules_mod
    OutcomeTemplates = _native_rules_mod.OutcomeTemplates
    from ..rules.source_references import source_self_permanent_type

    source_kind = OutcomeTemplates.fixed_damage_source_kind(source.group("source"))
    if source_kind is None and source_self_permanent_type(source.group("source")) is not None:
        candidate = " ".join(source.group("source").casefold().split()).removeprefix("this ")
        if candidate in _FIXED_DAMAGE_SOURCE_KINDS:
            source_kind = candidate
    if source_kind is None and not SourceReferenceSpec(card_name).matches(
        source.group("source")
    ):
        return None
    return _fixed_damage_instruction_template(
        amount=int(source.group("amount")),
        recipient_text=source.group("recipient"),
        source_kind=source_kind if source_kind is not None else "named",
    )


def source_pronoun_damage_effect_template(
    text: str,
) -> FixedDamageEffectTemplate | FixedMassDamageEffectTemplate | None:
    """Recognize a source pronoun only after its identity is established."""

    source = re.fullmatch(
        r"(?:it|he|she) deals (?P<amount>[1-9][0-9]*) damage to "
        r"(?P<recipient>.+?)\.?",
        text.strip(),
        re.IGNORECASE,
    )
    if source is None:
        return None
    return _fixed_damage_instruction_template(
        amount=int(source.group("amount")),
        recipient_text=source.group("recipient"),
        source_kind=None,
    )


def activated_source_damage_effect_template(
    text: str,
) -> FixedDamageEffectTemplate | FixedMassDamageEffectTemplate | None:
    """Compile source-bound activated damage through its ordinary result owner."""

    if re.fullmatch(r"This creature deals 1 damage to itself\.", text.strip(), re.I):
        return FixedDamageEffectTemplate(1, FixedDamageRecipient.SELF, source_kind="creature")
    return source_pronoun_damage_effect_template(text)


def _source_condition(phrase: str) -> tuple[str, list[str]] | None:
    normalized = " ".join(phrase.casefold().split())
    exact = {
        "a source": ("any", []),
        "a source you control": ("source_controller", []),
        "a source an opponent controls": ("opponent", []),
        "a creature": ("any", ["creature"]),
        "an artifact": ("any", ["artifact"]),
    }
    if normalized in exact:
        return exact[normalized]
    controlled = re.fullmatch(
        r"(?:a|an) (?P<kind>[a-z][a-z0-9-]*)(?: source)? you control",
        normalized,
    )
    if controlled:
        return "source_controller", [controlled.group("kind")]
    return None


def _additive_source_condition(
    phrase: str,
) -> tuple[str, list[str], list[str], list[str], bool] | None:
    normalized = " ".join(phrase.casefold().split())
    exact = {
        "a source": ("any", [], [], [], False),
        "a source you control": ("source_controller", [], [], [], False),
        "another source you control": (
            "source_controller",
            [],
            [],
            [],
            True,
        ),
        "a red source": ("any", [], [], ["R"], False),
        "a red source you control": (
            "source_controller",
            [],
            [],
            ["R"],
            False,
        ),
        "another red source you control": (
            "source_controller",
            [],
            [],
            ["R"],
            True,
        ),
        "a spell": ("any", [], ["instant", "sorcery"], [], False),
        "a red spell": ("any", [], ["instant", "sorcery"], ["R"], False),
        "an instant or sorcery source you control": (
            "source_controller",
            [],
            ["instant", "sorcery"],
            [],
            False,
        ),
        "a red instant or sorcery spell you control or a red planeswalker you control": (
            "source_controller",
            [],
            ["instant", "planeswalker", "sorcery"],
            ["R"],
            False,
        ),
        "a lizard, mouse, otter, or raccoon you control": (
            "source_controller",
            [],
            ["lizard", "mouse", "otter", "raccoon"],
            [],
            False,
        ),
    }
    return exact.get(normalized)


def _target_condition(
    phrase: str,
) -> tuple[str, list[str], list[str]] | None:
    normalized = " ".join(phrase.casefold().split())
    exact = {
        "a permanent or player": ("any", [], []),
        "a player or permanent": ("any", [], []),
        "a player": ("any", ["player"], []),
        "an opponent": ("opponent", ["player"], []),
        "you": ("source_controller", ["player"], []),
        "an opponent or a permanent an opponent controls": (
            "opponent",
            [],
            [],
        ),
        "you or a permanent you control": (
            "source_controller",
            [],
            [],
        ),
        "a permanent an opponent controls": (
            "opponent",
            ["permanent"],
            [],
        ),
    }
    if normalized in exact:
        return exact[normalized]
    controlled = re.fullmatch(
        r"(?:a|an) (?:(?P<qualifier>[a-z][a-z0-9-]*) )?"
        r"(?P<kind>creature|planeswalker|battle|permanent) you control",
        normalized,
    )
    if controlled:
        types = [controlled.group("kind")]
        if controlled.group("qualifier"):
            types.append(controlled.group("qualifier"))
        return "source_controller", ["permanent"], types
    ordinary = re.fullmatch(
        r"(?:a|an) (?P<kind>creature|planeswalker|battle|permanent|"
        r"[a-z][a-z0-9-]*)",
        normalized,
    )
    if ordinary:
        kind = ordinary.group("kind")
        return "any", ["permanent"], [kind]
    return None


def _additive_damage_handler(
    text: str,
) -> tuple[str, dict[str, Any], str] | None:
    from ..native_rules import native as _native_rules_mod
    native_source_counter_damage_descriptor = _native_rules_mod.native_source_counter_damage_descriptor
    from ..counter_names import normalized_counter_name

    if counter := native_source_counter_damage_descriptor(text, re, normalized_counter_name):
        return ("damage-quantity-source-counter-bonus-static-v1", counter, "damage.replacement.static_quantity")
    match = _DAMAGE_ADDITIVE_REPLACEMENT.fullmatch(text)
    if match is None:
        return None
    if (
        match["source"].casefold() == "a red or artifact source you control"
        and match["target"].casefold() == "an opponent or a permanent an opponent controls"
        and match["damage_kind"] is None and match["additional"] == "1"
    ):
        from ..semantic_runtime.damage_replacements import red_or_artifact_damage_bonus_descriptor

        return ("damage-quantity-red-or-artifact-bonus-v1", red_or_artifact_damage_bonus_descriptor(),
                "damage.replacement.static_quantity")
    source = _additive_source_condition(match.group("source"))
    target = _target_condition(match.group("target"))
    if source is None or target is None:
        return None
    (
        source_relation,
        source_types_all,
        source_types_any,
        source_colors_all,
        exclude_source_ref,
    ) = source
    target_relation, target_kinds, target_types = target
    damage_kind = match.group("damage_kind")
    return (
        "damage-quantity-additive-static-v2",
        {
            "handler_id": "replacement.damage.quantity.v2",
            "schema_version": 2,
            "event": "damage",
            "condition": {
                "source_controller_relation": source_relation,
                "target_controller_relation": target_relation,
                "target_kinds": target_kinds,
                "source_types_all": source_types_all,
                "source_types_any": source_types_any,
                "source_colors_all": source_colors_all,
                "target_types_all": target_types,
                "combat": (
                    True
                    if damage_kind and damage_kind.casefold() == "combat"
                    else False
                    if damage_kind
                    else None
                ),
                "exclude_source_ref": exclude_source_ref,
            },
            "modification": {
                "multiplier": 1,
                "additional": int(match.group("additional")),
            },
        },
        "damage.replacement.static_quantity",
    )


def is_class_noncombat_opponent_damage(compiled) -> bool:
    template, descriptor, _ = compiled
    return (
        template == "damage-quantity-additive-static-v2"
        and descriptor["condition"] == {
            "source_controller_relation": "source_controller",
            "target_controller_relation": "opponent",
            "target_kinds": [],
            "source_types_all": [],
            "source_types_any": [],
            "source_colors_all": [],
            "target_types_all": [],
            "combat": False,
            "exclude_source_ref": False,
        }
        and descriptor["modification"] == {"multiplier": 1, "additional": 2}
    )


def _colored_fixed_prevention_handler(text):
    match=_FIXED_DAMAGE_PREVENTION.fullmatch(text)
    if match is None:return None
    color=re.fullmatch(r'a (?P<color>white|blue|black|red|green) source(?: (?P<control>you control|an opponent controls))?',match['source'],re.I)
    target=_target_condition(match['target'])
    if color is None or target is None:return None
    symbols={'white':'W','blue':'U','black':'B','red':'R','green':'G'}
    control=(color['control'] or '').casefold()
    relation='source_controller' if control=='you control' else 'opponent' if control else 'any'
    kind=match['damage_kind'];combat=None if not kind else kind.casefold()=='combat'
    return ('damage-prevention-fixed-colored-static-v2',{
        'handler_id':'prevention.damage.fixed.v2','schema_version':2,'event':'damage',
        'condition':{'source_controller_relation':relation,'target_controller_relation':target[0],
            'target_kinds':target[1],'source_types_all':[],'source_types_any':[],
            'source_colors_all':[symbols[color['color'].casefold()]],'target_types_all':target[2],
            'combat':combat,'exclude_source_ref':False},
        'modification':{'amount':int(match['amount'])}},'damage.prevention.static_fixed')


def _noncombat_prevention_life_gain_template(text: str):
    if re.fullmatch(
        r"If noncombat damage would be dealt to you, prevent that damage\. "
        r"You gain life equal to the damage prevented this way\.",
        text, re.I,
    ):
        from ..rules.damage_capability_shapes import (
            NONCOMBAT_PREVENTION_LIFE_GAIN_CAPABILITY, NONCOMBAT_PREVENTION_LIFE_GAIN_TEMPLATE, noncombat_prevention_life_gain_descriptor,
        )

        return (NONCOMBAT_PREVENTION_LIFE_GAIN_TEMPLATE,
                noncombat_prevention_life_gain_descriptor(), NONCOMBAT_PREVENTION_LIFE_GAIN_CAPABILITY)
    return None


def controller_damage_result_life_floor_template(text):
    if re.fullmatch(r"Damage that would reduce your life total to less than 1 reduces it to 1 instead\.", text, re.I) is None:
        return None
    from ..rules.damage_capability_shapes import (
        CONTROLLER_DAMAGE_LIFE_FLOOR_TEMPLATE, DAMAGE_RESULT_REPLACEMENT_CAPABILITY,
        controller_damage_result_life_floor_descriptor,
    )
    return (CONTROLLER_DAMAGE_LIFE_FLOOR_TEMPLATE, controller_damage_result_life_floor_descriptor(),
            DAMAGE_RESULT_REPLACEMENT_CAPABILITY)


def linked_player_damage_quantity_template(text):
    if re.fullmatch(
        r"If a source would deal damage to the chosen player or a permanent they control, it deals double that damage instead\.",
        text, re.I,
    ) is None:
        return None
    from ..entry_designations import LINKED_PLAYER_DAMAGE_CAPABILITIES, LINKED_PLAYER_DAMAGE_TEMPLATE, linked_player_damage_descriptor

    return LINKED_PLAYER_DAMAGE_TEMPLATE, linked_player_damage_descriptor(), LINKED_PLAYER_DAMAGE_CAPABILITIES


def _static_redirect_to_source_handler(normalized):
    redirection = _REDIRECT_TO_SOURCE.fullmatch(normalized)
    target_kinds = ["player"]
    template = "damage-redirection-static-to-source-v1"
    source_types = []
    if redirection is None:
        untapped = _UNTAPPED_REDIRECT_TO_SOURCE.fullmatch(normalized)
        if untapped is None:
            return None
        template = "damage-redirection-static-untapped-source-v1"
        source_types = ["artifact"] if untapped["source"].casefold() == "artifacts" else ["creature", "unblocked"]
    elif redirection.group("permanents"):
        target_kinds.append("permanent")
    return (
        template,
        descriptor_envelope(
            "replacement.damage.redirect-to-source.v1",
            "damage",
            condition={
                "source_controller_relation": "any",
                "target_controller_relation": "source_controller",
                "target_kinds": target_kinds,
                "source_types_all": source_types,
                "target_types_all": [],
                "combat": None,
                **({"redirector_untapped": True} if source_types else {}),
            },
            modification={"destination": "source"},
        ),
        "damage.redirection.static_to_source",
    )


def fixed_recipient_prevention_template(text, *, card_types, subtypes):
    """Bind equipped and self prevention only to the corresponding printed permanent."""
    if (not text.casefold().startswith("if a source would deal ") or "class" in subtypes
            or "instant" in card_types or "sorcery" in card_types):
        return None
    recipient = re.fullmatch(
        r"If a source would deal (?:damage to equipped creature, prevent (?P<fixed>[1-9][0-9]*) of that damage|"
        r"(?P<threshold>[1-9][0-9]*) or less damage to this creature, prevent that damage)\.",
        text, re.I,
    )
    if recipient is None:
        return None
    from ..semantic_runtime.damage_replacements import (
        EQUIPPED_PREVENTION_DEPENDENCIES, EQUIPPED_PREVENTION_HANDLER, SELF_THRESHOLD_PREVENTION_HANDLER,
        fixed_recipient_prevention_descriptor,
    )

    if recipient["fixed"]:
        if "artifact" not in card_types or "equipment" not in subtypes:
            return None
        return ("fixed-prevention-equipped-creature-v4",
                fixed_recipient_prevention_descriptor(EQUIPPED_PREVENTION_HANDLER, int(recipient["fixed"])),
                EQUIPPED_PREVENTION_DEPENDENCIES)
    if "creature" not in card_types:
        return None
    return ("fixed-prevention-self-threshold-v4",
            fixed_recipient_prevention_descriptor(SELF_THRESHOLD_PREVENTION_HANDLER, int(recipient["threshold"])),
            "damage.prevention.static_fixed")


def _special_static_prevention_handler(normalized):
    """Lower static prevention with an independent remainder or result."""
    if re.fullmatch(
        r"If a source would deal damage to you or a permanent you control, prevent half that damage, rounded up\.",
        normalized, re.I,
    ):
        from ..rules.damage_capability_shapes import (
            HALF_DAMAGE_PREVENTION_CAPABILITY, HALF_DAMAGE_PREVENTION_TEMPLATE, half_damage_prevention_descriptor,
        )

        return HALF_DAMAGE_PREVENTION_TEMPLATE, half_damage_prevention_descriptor(), HALF_DAMAGE_PREVENTION_CAPABILITY
    if re.fullmatch(
        r"If damage would be dealt to this creature, prevent that damage\. "
        r"When damage is prevented this way, this creature deals that much damage to any other target\.",
        normalized, re.I,
    ):
        from ..rules.static_prevention_trigger import DEPENDENCIES, static_prevention_trigger_descriptor

        return ("damage-prevention-static-reflexive-other-target-v1",
                static_prevention_trigger_descriptor(), DEPENDENCIES)
    if re.fullmatch(
        r"If damage would be dealt to another creature you control, prevent that damage\. "
        r"Put a \+1/\+1 counter on that creature for each 1 damage prevented this way\.",
        normalized, re.I,
    ):
        from ..rules.prevention_component_shapes import (
            OTHER_CREATURE_COUNTER_PREVENTION_DEPENDENCIES, OTHER_CREATURE_COUNTER_PREVENTION_TEMPLATE,
            other_creature_counter_prevention_descriptor,
        )

        return (OTHER_CREATURE_COUNTER_PREVENTION_TEMPLATE, other_creature_counter_prevention_descriptor(),
                OTHER_CREATURE_COUNTER_PREVENTION_DEPENDENCIES)
    from .fixed_remainder_prevention import fixed_remainder_prevention_template
    return (
        _noncombat_prevention_life_gain_template(normalized)
        or controller_damage_result_life_floor_template(normalized)
        or linked_player_damage_quantity_template(normalized)
        or fixed_remainder_prevention_template(normalized)
    )


def _red_power_floor(normalized: str, card_name: str):
    if normalized.casefold().startswith("if a red source you control would deal an amount of noncombat damage less than "):
        from ..rules.source_references import SourceReferenceSpec
        from ..rules.source_power_damage_floor import DEPENDENCIES, descriptor

        reference = SourceReferenceSpec(card_name).regex_pattern
        if re.fullmatch(rf"If a red source you control would deal an amount of noncombat damage less than "
                        rf"(?:{reference})'s power to an opponent, that source deals damage equal to "
                        rf"(?:{reference})'s power instead\.?", normalized, re.I):
            return "red-noncombat-source-power-floor-v1", descriptor(), DEPENDENCIES
    return None


def static_damage_handler(
    text: str,
    *,
    card_name: str = "",
) -> tuple[str, dict[str, Any], str | tuple[str, ...]] | None:
    """Lower a closed static damage/prevention wording family."""

    ability_word = _ABILITY_WORD.match(text)
    if text.casefold().startswith('max speed'):return None
    normalized = ability_word.group("body") if ability_word else text
    from ..rules.source_qualified_damage_double import source_qualified_double_template

    if qualified := _red_power_floor(normalized, card_name) or source_qualified_double_template(normalized):
        return qualified
    from ..native_rules import native as _native_rules_mod
    SourceQualifiedDamageDouble = _native_rules_mod.SourceQualifiedDamageDouble

    if SourceQualifiedDamageDouble.attached_combat_match(normalized):
        from ..semantic_runtime.damage_replacements import (
            ATTACHED_COMBAT_DOUBLE_DEPENDENCIES, attached_combat_double_descriptor,
        )

        return ("attached-creature-combat-damage-double-v1", attached_combat_double_descriptor(),
                ATTACHED_COMBAT_DOUBLE_DEPENDENCIES)
    direction = SourceQualifiedDamageDouble.equipped_combat_match(normalized)
    if direction is not None:
        from ..semantic_runtime.damage_replacements import (
            EQUIPPED_COMBAT_DOUBLE_DEPENDENCIES, EQUIPPED_COMBAT_DOUBLE_HANDLERS, attached_combat_double_descriptor,
        )

        return (f"equipped-creature-combat-damage-double-{direction}-v1",
                attached_combat_double_descriptor(EQUIPPED_COMBAT_DOUBLE_HANDLERS[direction]),
                EQUIPPED_COMBAT_DOUBLE_DEPENDENCIES)
    special_prevention = _special_static_prevention_handler(normalized)
    if special_prevention is not None:
        return special_prevention
    untapped = _UNTAPPED_FIXED_COMBAT_PREVENTION.fullmatch(normalized)
    if untapped is not None:
        return (
            "damage-prevention-fixed-while-untapped-v3",
            {
                "handler_id": "prevention.damage.fixed.untapped.v3",
                "schema_version": 3,
                "event": "damage",
                "condition": {
                    "source_controller_relation": "any",
                    "target_controller_relation": "source_controller",
                    "target_kinds": ["player"],
                    "source_types_all": ["creature"],
                    "target_types_all": [],
                    "combat": True,
                },
                "modification": {"amount": int(untapped["amount"])},
            },
            "damage.prevention.static_fixed",
        )
    if redirected := _static_redirect_to_source_handler(normalized):
        return redirected
    all_prevention = fixed_all_damage_prevention_specs(
        normalized,
        card_name=card_name,
    )
    if all_prevention is not None and all(
        spec.duration == "static"
        and spec.source.selected_target is None
        and spec.recipient.selected_target is None
        for spec in all_prevention
    ):
        return (
            "damage-prevention-fixed-all-scopes-static-v1",
            descriptor_envelope(
                "prevention.damage.all.v1",
                "damage",
                condition={
                    "scopes": [
                        {
                            "damage_kind": spec.damage_kind,
                            "source_controller_turn_only": (
                                spec.source_controller_turn_only
                            ),
                            "scope": (
                                fixed_all_damage_prevention_scope_descriptor(
                                    spec
                                )
                            ),
                            **(
                                {"application_group": spec.application_group}
                                if spec.application_group is not None
                                else {}
                            ),
                        }
                        for spec in all_prevention
                    ]
                },
                modification={"amount": "all"},
            ),
            "damage.prevention.persistent_amount",
        )
    match = _DAMAGE_QUANTITY_REPLACEMENT.fullmatch(normalized)
    handler_id = "replacement.damage.quantity.v1"
    capability = "damage.replacement.static_quantity"
    modification: dict[str, int] = {"multiplier": 2, "additional": 0}
    template_id = "damage-quantity-double-static-v1"
    if match is not None and match["factor"].casefold() == "triple":
        if (
            match["source"].casefold() != "a source you control"
            or match["target"].casefold() != "a permanent or player"
            or match["damage_kind"] is not None
            or (match["recipient"] or "").casefold() not in {"", "that permanent or player"}
        ):
            return None
        modification["multiplier"] = 3
        template_id = CONTROLLED_SOURCE_TRIPLE_TEMPLATE
    if match is None:
        additive = _additive_damage_handler(normalized)
        if additive is not None:
            return additive
        match = _FIXED_DAMAGE_PREVENTION.fullmatch(normalized)
        handler_id = "prevention.damage.fixed.v1"
        capability = "damage.prevention.static_fixed"
        template_id = "damage-prevention-fixed-static-v1"
        if match is None:
            return _colored_fixed_prevention_handler(normalized)
        modification = {"amount": int(match.group("amount"))}
    source = _source_condition(match.group("source"))
    target = _target_condition(match.group("target"))
    if source is None or target is None:
        return _colored_fixed_prevention_handler(normalized)
    source_relation, source_types = source
    target_relation, target_kinds, target_types = target
    damage_kind = match.group("damage_kind")
    return (
        template_id,
        descriptor_envelope(
            handler_id,
            "damage",
            condition={
                "source_controller_relation": source_relation,
                "target_controller_relation": target_relation,
                "target_kinds": target_kinds,
                "source_types_all": source_types,
                "target_types_all": target_types,
                "combat": (
                    True
                    if damage_kind and damage_kind.casefold() == "combat"
                    else False
                    if damage_kind
                    else None
                ),
            },
            modification=modification,
        ),
        capability,
    )
