from __future__ import annotations

"""Closed lowering for target-hand inspection and immediate card movement."""

from copy import deepcopy
from dataclasses import dataclass
from . import regex_working_set as re
from typing import Any, Mapping

from ..rules.hand_inspection import (
    DEFENDING_HAND_OBSERVATION_MECHANIC,
    FIXED_HAND_INSPECTION_OPERATION,
    HandCardPredicateSpec,
    HandInspectionAction,
    HandInspectionMode,
    defending_hand_observation_effect,
    selected_hand_reveal_discard_effect,
)
from ..object_predicate import ObjectQuerySpec
from .life_templates import fixed_life_effect_template
from .scry_templates import fixed_scry_effect_template


_SELECTED_REVEAL_DISCARD_TEXT = (
    "target player reveals three cards from their hand and you choose one of them. "
    "that player discards that card."
)
FIXED_HAND_INSPECTION_MECHANIC = "fixed-target-hand-inspection"
FIXED_HAND_INSPECTION_CAPABILITY = "choice.target_hand.fixed_inspection_move"
_CARD_TYPES = frozenset(
    {
        "artifact",
        "battle",
        "creature",
        "enchantment",
        "instant",
        "kindred",
        "land",
        "planeswalker",
        "sorcery",
    }
)
_PERMANENT_TYPES = _CARD_TYPES - {"instant", "kindred", "sorcery"}
_KNOWN_SUBTYPES = frozenset({"arcane", "spirit", "trap"})
_COLORS = {
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
}


def _terms(value: str) -> tuple[str, ...]:
    return tuple(
        term.strip()
        for term in re.split(r",\s*(?:or\s+)?|\s+or\s+", value)
        if term.strip()
    )


def _quality_predicate(value: str) -> HandCardPredicateSpec | None:
    normalized = " ".join(value.casefold().split())
    if any(character in normalized for character in "[]{}\""):
        return None
    mana_value_min = None
    mana_value_max = None
    mana_match = re.fullmatch(
        r"(?P<body>.+?) with mana value (?P<value>\d+) or "
        r"(?P<direction>less|greater)",
        normalized,
    )
    if mana_match is not None:
        normalized = mana_match.group("body")
        value_number = int(mana_match.group("value"))
        if mana_match.group("direction") == "less":
            mana_value_max = value_number
        else:
            mana_value_min = value_number

    fields: dict[str, Any] = {"zones": ("hand",)}
    excluded_supertypes: tuple[str, ...] = ()
    if normalized == "a card":
        pass
    else:
        article_match = re.fullmatch(r"(?:a|an) (?P<body>.+?) card", normalized)
        if article_match is None:
            return None
        quality = article_match.group("body")
        if quality == "nonland":
            fields["excluded_types"] = ("land",)
        elif quality == "noncreature":
            fields["excluded_types"] = ("creature",)
        elif quality == "noncreature, nonland":
            fields["excluded_types"] = ("creature", "land")
        elif quality == "nonlegendary, nonland":
            fields["excluded_types"] = ("land",)
            excluded_supertypes = ("legendary",)
        elif quality == "nonbasic land":
            fields["types_all"] = ("land",)
            excluded_supertypes = ("basic",)
        elif quality == "nonland permanent":
            fields["types_any"] = tuple(sorted(_PERMANENT_TYPES - {"land"}))
            fields["excluded_types"] = ("land",)
        elif quality in _CARD_TYPES:
            fields["types_all"] = (quality,)
        else:
            colored = re.fullmatch(
                r"(?P<colors>white|blue|black|red|green)(?: or "
                r"(?P<second>white|blue|black|red|green))? "
                r"(?P<card_type>artifact|battle|creature|enchantment|instant|"
                r"kindred|land|planeswalker|sorcery)",
                quality,
            )
            if colored is not None:
                colors = tuple(
                    _COLORS[value]
                    for value in (
                        colored.group("colors"),
                        colored.group("second"),
                    )
                    if value
                )
                fields["types_all"] = (colored.group("card_type"),)
                fields["colors_any"] = colors
            else:
                terms = _terms(quality)
                if len(terms) == 1 and terms[0] in _KNOWN_SUBTYPES:
                    fields["subtypes_any"] = terms
                elif len(terms) >= 2 and set(terms).issubset(_CARD_TYPES):
                    fields["types_any"] = terms
                elif len(terms) >= 2 and set(terms).issubset(_KNOWN_SUBTYPES):
                    fields["subtypes_any"] = terms
                else:
                    return None
    return HandCardPredicateSpec(
        query=ObjectQuerySpec(**fields),
        excluded_supertypes=excluded_supertypes,
        mana_value_min=mana_value_min,
        mana_value_max=mana_value_max,
    )


def _tail_effect(
    value: str,
) -> tuple[Mapping[str, Any], tuple[str, ...]] | None:
    normalized = value.strip()
    if not normalized:
        return None
    scry = fixed_scry_effect_template(normalized)
    if scry is not None:
        _template, effects, target, mechanics = scry.compiled()
        if target is None and len(effects) == 1:
            return effects[0], mechanics
    life = fixed_life_effect_template(normalized)
    if life is not None:
        _template, effects, target, mechanics = life.compiled()
        if target is None and len(effects) == 1:
            return effects[0], mechanics
    return None


@dataclass(frozen=True, slots=True)
class FixedHandInspectionTemplate:
    relation: str
    mode: HandInspectionMode
    action: HandInspectionAction
    predicate: HandCardPredicateSpec | None = None
    trailing_effect: Mapping[str, Any] | None = None
    trailing_mechanics: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if self.relation not in {"any", "opponent"}:
            raise ValueError("Hand inspection target relation is unsupported")
        if not isinstance(self.mode, HandInspectionMode) or not isinstance(
            self.action, HandInspectionAction
        ):
            raise ValueError("Hand inspection mode or action is malformed")
        selection_action = self.action in {
            HandInspectionAction.DISCARD,
            HandInspectionAction.EXILE,
            HandInspectionAction.DISCARD_ALL,
        }
        if selection_action != (self.predicate is not None):
            raise ValueError(
                "Hand inspection predicate does not match its action"
            )
        if self.mode is HandInspectionMode.REVEAL_SELECTED_THREE and (
            self.relation != "any" or self.action is not HandInspectionAction.DISCARD
            or self.predicate != HandCardPredicateSpec(ObjectQuerySpec(zones=("hand",)))
            or self.trailing_effect is not None or self.trailing_mechanics
        ):
            raise ValueError("Selected reveal requires the exact target hand and one ordinary discard")
        if self.trailing_effect is not None and self.action not in {
            HandInspectionAction.DISCARD,
            HandInspectionAction.EXILE,
        }:
            raise ValueError("Only one-card hand movement may have a fixed tail")
        object.__setattr__(
            self,
            "trailing_effect",
            deepcopy(self.trailing_effect),
        )

    @property
    def template_id(self) -> str:
        if self.mode is HandInspectionMode.REVEAL_SELECTED_THREE:
            return "fixed-target-hand-selected-reveal-discard-v1"
        return "fixed-target-hand-inspection-program-v1"

    def compiled(
        self,
    ) -> tuple[
        str,
        tuple[Mapping[str, Any], ...],
        Mapping[str, Any],
        tuple[str, ...],
    ]:
        effect = {
            "op": FIXED_HAND_INSPECTION_OPERATION,
            "player": "$controller",
            "target": "$target.0",
            "inspection": self.mode.value,
            "action": self.action.value,
            "predicate": (
                self.predicate.to_dict() if self.predicate is not None else None
            ),
        }
        if self.mode is HandInspectionMode.REVEAL_SELECTED_THREE:
            effect = selected_hand_reveal_discard_effect()
        effects = (effect,) + (
            (deepcopy(self.trailing_effect),)
            if self.trailing_effect is not None
            else ()
        )
        return (
            self.template_id,
            effects,
            {
                "zones": ["player"],
                "categories": ["player"],
                "player_relation": self.relation,
                "count": 1,
            },
            tuple(
                dict.fromkeys(
                    (
                        FIXED_HAND_INSPECTION_MECHANIC,
                        "cr-402-hand",
                        "cr-115-targets",
                        *self.trailing_mechanics,
                    )
                )
            ),
        )


def _choice_template(
    normalized: str,
) -> FixedHandInspectionTemplate | None:
    patterns = (
        (
            HandInspectionMode.REVEAL,
            HandInspectionAction.DISCARD,
            re.compile(
                r"^Target (?P<subject>opponent|player) reveals their hand\. "
                r"You choose (?P<quality>(?:a|an) (?:.+? )?card) from it"
                r"(?P<mana> with mana value \d+ or (?:less|greater))?\. "
                r"That player discards that card\.(?P<tail>.*)$",
                re.IGNORECASE,
            ),
        ),
        (
            HandInspectionMode.REVEAL,
            HandInspectionAction.EXILE,
            re.compile(
                r"^Target (?P<subject>opponent|player) reveals their hand\. "
                r"You choose (?P<quality>(?:a|an) (?:.+? )?card) from it"
                r"(?P<mana> with mana value \d+ or (?:less|greater))?"
                r"(?: and exile that card|\. "
                r"Exile that card)\.(?P<tail>.*)$",
                re.IGNORECASE,
            ),
        ),
        (
            HandInspectionMode.LOOK,
            HandInspectionAction.DISCARD,
            re.compile(
                r"^Look at target (?P<subject>opponent|player)'s hand and "
                r"choose (?P<quality>(?:a|an) (?:.+? )?card) from it"
                r"(?P<mana> with mana value \d+ or (?:less|greater))?\. "
                r"That player discards that card\.(?P<tail>.*)$",
                re.IGNORECASE,
            ),
        ),
    )
    for mode, action, pattern in patterns:
        match = pattern.fullmatch(normalized)
        if match is None:
            continue
        predicate = _quality_predicate(
            match.group("quality") + (match.group("mana") or "")
        )
        if predicate is None:
            return None
        raw_tail = match.group("tail").strip()
        compiled_tail = _tail_effect(raw_tail)
        if raw_tail and compiled_tail is None:
            return None
        return FixedHandInspectionTemplate(
            relation=(
                "opponent"
                if match.group("subject").casefold() == "opponent"
                else "any"
            ),
            mode=mode,
            action=action,
            predicate=predicate,
            trailing_effect=(compiled_tail[0] if compiled_tail else None),
            trailing_mechanics=(compiled_tail[1] if compiled_tail else ()),
        )
    return None


def blocked_defender_hand_observation_result(body):
    """Lower the optional private look in the source's own blocked trigger."""
    if not re.fullmatch(r"You may look at defending player['’]s hand\.", body, re.I):
        return None
    from .optional_effect_templates import FIXED_OPTIONAL_EFFECT_MECHANIC, FixedOptionalEffectTemplate

    return FixedOptionalEffectTemplate(
        "defending-hand-observation-v1", (defending_hand_observation_effect(),), None,
        (FIXED_OPTIONAL_EFFECT_MECHANIC, DEFENDING_HAND_OBSERVATION_MECHANIC, "cr-402-hand"),
    ).compiled()


def fixed_hand_inspection_effect_template(
    text: str,
) -> FixedHandInspectionTemplate | None:
    """Lower one closed target-hand observation or immediate movement."""

    normalized = " ".join(text.strip().replace("’", "'").split())
    if normalized and not normalized.endswith("."):
        normalized += "."
    if normalized.casefold() == _SELECTED_REVEAL_DISCARD_TEXT:
        return FixedHandInspectionTemplate(
            "any", HandInspectionMode.REVEAL_SELECTED_THREE, HandInspectionAction.DISCARD,
            HandCardPredicateSpec(ObjectQuerySpec(zones=("hand",))),
        )
    look = re.fullmatch(
        r"Look at target (?P<subject>opponent|player)'s hand\.",
        normalized,
        re.IGNORECASE,
    )
    if look is not None:
        return FixedHandInspectionTemplate(
            relation=(
                "opponent"
                if look.group("subject").casefold() == "opponent"
                else "any"
            ),
            mode=HandInspectionMode.LOOK,
            action=HandInspectionAction.OBSERVE,
        )
    bulk = re.fullmatch(
        r"Target (?P<subject>opponent|player) reveals their hand and "
        r"discards all (?P<quality>nonland|Trap) cards\.",
        normalized,
        re.IGNORECASE,
    )
    if bulk is not None:
        predicate = _quality_predicate(f"a {bulk.group('quality')} card")
        if predicate is None:
            return None
        return FixedHandInspectionTemplate(
            relation=(
                "opponent"
                if bulk.group("subject").casefold() == "opponent"
                else "any"
            ),
            mode=HandInspectionMode.REVEAL,
            action=HandInspectionAction.DISCARD_ALL,
            predicate=predicate,
        )
    return _choice_template(normalized)


__all__ = [
    "FIXED_HAND_INSPECTION_CAPABILITY",
    "FIXED_HAND_INSPECTION_MECHANIC",
    "FIXED_HAND_INSPECTION_OPERATION",
    "FixedHandInspectionTemplate",
    "HandInspectionAction",
    "HandInspectionMode",
    "fixed_hand_inspection_effect_template",
]


_TARGET_RANDOM_LOOK = re.compile(
    r"Look at (?:a card at random in|one random card from) target player['’]s hand[.] (?P<after>.+)",
    re.IGNORECASE,
)


def random_target_hand_then_draw_activation(ability, text, *, public_timing):
    from .activated_costs import activated_ability_cost
    from .delayed_draw_templates import fixed_next_turn_upkeep_draw_effect_template
    from ..rules import target_random_hand_observation as observation

    candidate = _TARGET_RANDOM_LOOK.fullmatch(" ".join(text.strip().split()))
    if (candidate is None or public_timing is not None or ability.mana_ability or ability.sorcery_speed
            or ability.activation_conditions or ability.activation_limit is not None
            or ability.zones != ("battlefield",) or not observation.closed_price(activated_ability_cost(ability))):
        return None
    followup = re.sub(r"^you ", "", candidate["after"].replace("’", "'"), flags=re.IGNORECASE)
    if fixed_next_turn_upkeep_draw_effect_template(followup) is None:
        return None
    return (
        "random-target-hand-then-next-turn-draw-v1", observation.composition(),
        observation.player_target_schema(), observation.mechanics(),
    )
