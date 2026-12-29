from __future__ import annotations

"""Closed grammar for fixed public permanent-set tap-state effects."""

from dataclasses import dataclass
from . import regex_working_set as re
from typing import Any, Mapping

from ..affected_permanents import (
    AffectedPermanentSetSpec,
    PermanentControllerRelation,
    TARGET_OPPONENT_NONLAND_UNTAP_SNAPSHOT_FIELD,
    TARGET_PLAYER_CREATURE_UNTAP_SNAPSHOT_FIELD,
    TARGET_UNSPENT_MANA_FIELD,
    UNTARGETED_CONTROLLER_UNTAP_SNAPSHOT_FIELD,
    target_player_creature_snapshot_spec,
    target_opponent_nonland_snapshot_spec,
    target_opponent_nonland_snapshot_target_schema,
    target_player_creature_snapshot_target_schema,
    target_unspent_mana_tap_spec,
    target_unspent_mana_target_schema,
    untargeted_controller_untap_snapshot_noun,
    untargeted_controller_untap_snapshot_spec_valid,
)
from ..object_predicate import ObjectQuerySpec, PermanentStatePredicateSpec
from .descriptor_template_common import player_target_schema
from .destruction_templates import fixed_affected_permanent_query
from .effect_template_result import EffectTemplate


FIXED_PUBLIC_TAP_STATE_SET_CAPABILITY = "permanent.tap_state.fixed_set"
FIXED_PUBLIC_TAP_STATE_SET_MECHANIC = "fixed-public-tap-state-set"

@dataclass(frozen=True, slots=True)
class FixedPublicTapStateSetTemplate(EffectTemplate[Mapping[str, Any] | None]):
    spec: AffectedPermanentSetSpec
    tapped: bool
    target_schema: Mapping[str, Any] | None = None
    lose_unspent_mana: bool = False
    restrain_snapshot_on_player_untap: bool = False
    restrain_snapshot_on_controller_untap: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.spec, AffectedPermanentSetSpec):
            raise ValueError("Public tap-state effects require a typed set")
        if type(self.tapped) is not bool:
            raise ValueError("Public tap-state result must be boolean")
        targeted = (
            self.spec.controller_relation
            is PermanentControllerRelation.TARGET_PLAYER
        )
        if targeted is not (self.target_schema is not None):
            raise ValueError("Public tap-state target shape is inconsistent")
        if type(self.lose_unspent_mana) is not bool or self.lose_unspent_mana and (
            not self.tapped or self.spec != target_unspent_mana_tap_spec("$target.0")
            or self.target_schema != target_unspent_mana_target_schema()
        ):
            raise ValueError("Unspent mana loss requires the closed targeted land tap")
        if type(self.restrain_snapshot_on_player_untap) is not bool or self.restrain_snapshot_on_player_untap and (
            not self.tapped or self.lose_unspent_mana
            or self.spec != target_player_creature_snapshot_spec("$target.0")
            or self.target_schema != target_player_creature_snapshot_target_schema()
        ):
            raise ValueError("Player-bound untap restraint requires the exact original creature set")
        if type(self.restrain_snapshot_on_controller_untap) is not bool or self.restrain_snapshot_on_controller_untap and (
            not self.tapped or self.lose_unspent_mana or self.restrain_snapshot_on_player_untap
            or not (
                (self.spec == target_opponent_nonland_snapshot_spec("$target.0")
                 and self.target_schema == target_opponent_nonland_snapshot_target_schema())
                or (self.target_schema is None and untargeted_controller_untap_snapshot_spec_valid(self.spec))
            )
        ):
            raise ValueError(
                "Controller untap restraint requires the exact original nonland set "
                "or an untargeted typed permanent set"
            )

    @property
    def template_id(self) -> str:
        action = "tap" if self.tapped else "untap"
        if self.restrain_snapshot_on_controller_untap:
            version = 4 if self.target_schema is not None else 5
            return f"{action}-fixed-public-set-{self.spec.fingerprint[:16]}-v{version}"
        version = 3 if self.restrain_snapshot_on_player_untap else 2 if self.lose_unspent_mana else 1
        return f"{action}-fixed-public-set-{self.spec.fingerprint[:16]}-v{version}"

    @property
    def effects(self) -> tuple[Mapping[str, Any], ...]:
        controller_snapshot_field = (
            {TARGET_OPPONENT_NONLAND_UNTAP_SNAPSHOT_FIELD: 1}
            if self.target_schema is not None
            else {UNTARGETED_CONTROLLER_UNTAP_SNAPSHOT_FIELD: 1}
        )
        return (
            {
                "op": "set_public_tap_state",
                "source": "$source",
                "set": self.spec.to_dict(),
                "tapped": self.tapped,
                **({TARGET_UNSPENT_MANA_FIELD: 1} if self.lose_unspent_mana else {}),
                **({TARGET_PLAYER_CREATURE_UNTAP_SNAPSHOT_FIELD: 1} if self.restrain_snapshot_on_player_untap else {}),
                **(controller_snapshot_field if self.restrain_snapshot_on_controller_untap else {}),
            },
        )

    @property
    def mechanics(self) -> tuple[str, ...]:
        return (
            "tap-and-untap",
            FIXED_PUBLIC_TAP_STATE_SET_MECHANIC,
            *(("cr-115-targets",) if self.target_schema is not None else ()),
        )


def combat_recipient_land_tap_untap_result(binding, body):
    if (
        (binding.event.value, binding.variant, binding.active_zone)
        != ("damage.dealt", "one_or_more_controlled_creatures_combat_damage_player", "battlefield")
        or body != binding.body
        or body.casefold() != "tap all lands that player controls and untap all lands you control."
    ):
        return None

    from ..affected_permanents import combat_player_land_tap_effect, fixed_controller_land_untap_effect
    from ..rules.fixed_effect_clause_shapes import FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC

    return ("combat-recipient-land-tap-untap-v1",
            (combat_player_land_tap_effect(), fixed_controller_land_untap_effect()),
            None, ("tap-and-untap", FIXED_PUBLIC_TAP_STATE_SET_MECHANIC, FIXED_EFFECT_CLAUSE_SEQUENCE_MECHANIC))


def fixed_public_tap_state_set_effect_template(
    text: str,
) -> FixedPublicTapStateSetTemplate | None:
    normalized = " ".join(text.strip().split())
    if normalized.casefold() == "untap all tokens you control.":
        return FixedPublicTapStateSetTemplate(
            AffectedPermanentSetSpec(
                query=ObjectQuerySpec(zones=("battlefield",), token=True),
                controller_relation=PermanentControllerRelation.ACTOR,
            ),
            False,
        )
    if normalized.casefold() == "target player untaps all basic lands they control.":
        return FixedPublicTapStateSetTemplate(
            AffectedPermanentSetSpec(
                query=ObjectQuerySpec(zones=("battlefield",), types_all=("land",), supertypes_all=("basic",)),
                controller_relation=PermanentControllerRelation.TARGET_PLAYER,
                target_controller="$target.0",
            ),
            False, player_target_schema(),
        )
    if normalized.casefold() == (
        "tap all nonland permanents target opponent controls. they don't untap during their controller's next untap step."
    ):
        return FixedPublicTapStateSetTemplate(
            target_opponent_nonland_snapshot_spec("$target.0"), True,
            target_opponent_nonland_snapshot_target_schema(), restrain_snapshot_on_controller_untap=True,
        )
    if normalized.casefold() == (
        "tap all creatures target player controls. those creatures don't untap during that player's next untap step."
    ):
        return FixedPublicTapStateSetTemplate(
            target_player_creature_snapshot_spec("$target.0"), True,
            target_player_creature_snapshot_target_schema(), restrain_snapshot_on_player_untap=True,
        )
    if normalized.casefold() == "tap all lands target player controls and that player loses all unspent mana.":
        return FixedPublicTapStateSetTemplate(
            target_unspent_mana_tap_spec("$target.0"), True, target_unspent_mana_target_schema(),
            lose_unspent_mana=True,
        )
    restraint_match = re.fullmatch(
        r"Tap all (?P<subject>.+?)\. Those (?P<noun>[a-z]+) don['’]t untap during their controllers['’] next untap steps\.",
        normalized,
        re.IGNORECASE,
    )
    if restraint_match is not None:
        parsed = fixed_affected_permanent_query(restraint_match.group("subject"), singular=False)
        if parsed is None:
            return None
        query, exclude_source = parsed
        noun = untargeted_controller_untap_snapshot_noun(query)
        if exclude_source or noun is None or restraint_match.group("noun").casefold() != noun:
            return None
        spec = AffectedPermanentSetSpec(
            query=query,
            controller_relation=PermanentControllerRelation.ANY,
        )
        if not untargeted_controller_untap_snapshot_spec_valid(spec):
            return None
        return FixedPublicTapStateSetTemplate(
            spec=spec,
            tapped=True,
            target_schema=None,
            restrain_snapshot_on_controller_untap=True,
        )
    from ..native_rules import native

    if scope := native.native_untap_controlled_state(normalized):
        if scope == "enchanted":
            query = ObjectQuerySpec(zones=("battlefield",), state_predicate=PermanentStatePredicateSpec(enchanted=True))
        elif scope == "countered_creature":
            query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",),
                                    state_predicate=PermanentStatePredicateSpec(minimum_total_counter_count=1))
        else:
            return None
        return FixedPublicTapStateSetTemplate(
            AffectedPermanentSetSpec(
                query=query,
                controller_relation=PermanentControllerRelation.ACTOR,
            ),
            False,
        )
    match = re.fullmatch(
        r"(?P<action>Tap|Untap) (?P<quantifier>all|each) (?P<subject>.+?)"
        r"(?P<relation> target opponent controls| target player controls|"
        r" you control| you don't control| your opponents control)?\.?",
        normalized,
        re.IGNORECASE,
    )
    if match is None:
        return None
    parsed = fixed_affected_permanent_query(match.group("subject"),
        singular=match['quantifier'].casefold() == 'each')
    if parsed is None:
        return None
    query, exclude_source = parsed
    relation_text = (match.group("relation") or "").casefold()
    relation = PermanentControllerRelation.ANY
    target_controller = None
    target_schema = None
    if relation_text == " you control":
        relation = PermanentControllerRelation.ACTOR
    elif relation_text in {" your opponents control", " you don't control"}:
        relation = PermanentControllerRelation.OPPONENTS
    elif relation_text in {
        " target player controls",
        " target opponent controls",
    }:
        relation = PermanentControllerRelation.TARGET_PLAYER
        target_controller = "$target.0"
        target_schema = player_target_schema(
            "opponent" if relation_text == " target opponent controls" else "any"
        )
    return FixedPublicTapStateSetTemplate(
        spec=AffectedPermanentSetSpec(
            query=query,
            controller_relation=relation,
            target_controller=target_controller,
            exclude_source=exclude_source,
        ),
        tapped=match.group("action").casefold() == "tap",
        target_schema=target_schema,
    )


__all__ = [
    "FIXED_PUBLIC_TAP_STATE_SET_CAPABILITY",
    "FIXED_PUBLIC_TAP_STATE_SET_MECHANIC",
    "FixedPublicTapStateSetTemplate",
    "fixed_public_tap_state_set_effect_template",
]
