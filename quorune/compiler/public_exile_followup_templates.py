"""Bind a following instruction to a committed public graveyard exile."""
from __future__ import annotations

from . import regex_working_set as re

from ..object_predicate import ObjectQuerySpec
from ..public_zone_moves import PublicZoneMoveSetSpec
from ..rules.public_exile_result_model import PUBLIC_EXILE_RESULT_MECHANIC, PublicExileFollowup
from ..rules.opponent_exile_draw_results import OPPONENT_EXILE_DRAW_FIELD
from .per_player_target_sets import per_player_target_set_template
from .closed_effect_programs import CLOSED_EFFECT_PROGRAM_MECHANIC
from .targeted_graveyard_outcome_templates import targeted_graveyard_exile_outcome_template

_TERMINAL_COUNT = re.compile(
    r"(?P<effect>(?:Then )?(?:You gain (?:1|3) life|Put a \+1/\+1 counter on this creature|create a [^.]+? token)) "
    r"for each (?P<subject>creature card|card) exiled this way\.$", re.I,
)
_PLURAL_COUNTER = re.compile(
    r"Put a number of \+1/\+1 counters on this creature equal to the number of creature cards exiled this way\.$",
    re.I,
)
_PREFIXED_TOKEN = re.compile(
    r"For each (?P<subject>creature card|artifact or land card) exiled this way, "
    r"(?P<effect>create a [^.]+? token(?: with flying)?)\.$", re.I,
)


def _literal_followup(text: str):
    if match := _TERMINAL_COUNT.search(text):
        return match, match["effect"] + ".", match["subject"].casefold()
    if match := _PLURAL_COUNTER.search(text):
        return match, "Put a +1/+1 counter on this creature.", "creature card"
    if match := _PREFIXED_TOKEN.search(text):
        body = match["effect"]
        return match, body[0].upper() + body[1:] + ".", match["subject"].casefold()
    return None


_OPPONENT_EXILE_DRAW = re.compile(
    r"(?P<body>For each opponent, exile up to one target permanent that player controls[^.]*\.) "
    r"For each permanent exiled this way, its controller draws a card\.",
    re.IGNORECASE,
)


def _opponent_exile_draw_template(text: str):
    match = _OPPONENT_EXILE_DRAW.fullmatch(" ".join(text.split()))
    if match is None:
        return None
    compiled = per_player_target_set_template(match["body"])
    if compiled is None:
        return None
    template, effects, schema, mechanics = compiled
    effect, = effects
    return (
        template + "-draw-result-v1",
        ({**effect, OPPONENT_EXILE_DRAW_FIELD: 1},),
        schema,
        (*mechanics, "cr-121-drawing-a-card"),
    )


def attacking_creature_exile_search_template(text):
    from ..public_zone_moves import PublicZoneDestination, PublicZoneOrigin, PublicZoneSeatRelation
    from ..rules.public_exile_result_model import ATTACKING_CREATURE_EXILE_QUERY, ATTACKING_EXILE_SEARCH_MECHANIC

    if " ".join(text.split()).casefold() != (
        "exile all attacking creatures target player controls. that player may search their library for that many "
        "basic land cards, put those cards onto the battlefield tapped, then shuffle."
    ):
        return None
    spec = PublicZoneMoveSetSpec(
        query=ATTACKING_CREATURE_EXILE_QUERY, origin=PublicZoneOrigin.BATTLEFIELD,
        destination=PublicZoneDestination.EXILE, seat_relation=PublicZoneSeatRelation.TARGET_PLAYER,
        target_seat="$target.0",
    )
    followup = PublicExileFollowup.attacking_creature_search()
    followup.validate_move(spec)
    effect = {"op": "move_public_zone_set", "source": "$source", "set": spec.to_dict(), "followup": followup.to_dict()}
    target = {"zones": ["player"], "categories": ["player"], "count": 1, "player_relation": "any"}
    return ("attacking-creature-exile-optional-search-v1", (effect,), target,
            ("fixed-public-zone-move", "fixed-public-zone-move-set", "cr-115-targets", ATTACKING_EXILE_SEARCH_MECHANIC))


def _exile_land_search_compensation(text):
    from ..public_zone_moves import PublicZoneDestination, PublicZoneOrigin, PublicZoneSeatRelation
    from ..rules.affected_library_search_batch import (
        EXILE_LAND_SEARCH_MECHANIC, EXILE_SEARCH_QUERY, exile_land_target_effect, exile_land_target_schema,
    )

    match = re.fullmatch(
        r"Exile (target|each) creature you don['’]t control\. For each creature exiled this way, its controller "
        r"searches their library for a basic land card\. Those players put those cards onto the battlefield tapped, "
        r"then shuffle(?: their libraries)?\.",
        " ".join(text.split()), re.I,
    )
    if match is None:
        return None
    if match[1].casefold() == "target":
        return ("targeted-exile-controller-land-search-v1", (exile_land_target_effect(),), exile_land_target_schema(),
                ("fixed-homogeneous-target-set", "exile", "cr-115-targets", EXILE_LAND_SEARCH_MECHANIC))
    spec = PublicZoneMoveSetSpec(query=EXILE_SEARCH_QUERY, origin=PublicZoneOrigin.BATTLEFIELD,
        destination=PublicZoneDestination.EXILE, seat_relation=PublicZoneSeatRelation.OPPONENTS)
    effect = {"op": "move_public_zone_set", "source": "$source", "set": spec.to_dict(),
              "followup": PublicExileFollowup.controller_land_search().to_dict()}
    return ("public-exile-controller-land-search-v1", (effect,), None,
            ("fixed-public-zone-move", "fixed-public-zone-move-set", EXILE_LAND_SEARCH_MECHANIC))


_OPPONENT_GY_EXILE_SELF_COPY = re.compile(
    r"(?P<prefix>Exile up to one target creature card from an opponent['’]s graveyard\.) "
    r"If you do, (?P<copy>create a token that['’]s a copy of (?P<subject>[^.,;]+)\.)",
    re.IGNORECASE,
)


def targeted_opponent_gy_exile_self_copy_template(
    text: str,
    *,
    source_name: str | None = None,
    source_is_permanent: bool | None = None,
):
    """Compose an optional opponent-graveyard creature exile with an un-modified self token copy."""
    from ..rules.source_references import SourceReferenceSpec, source_self_permanent_type
    from ..token_copy_recipes import TokenCopyRecipeSpec
    from .fixed_homogeneous_target_sets import fixed_homogeneous_target_set_effect_template
    from .token_copy_templates import token_copy_recipe_template

    if source_is_permanent is False:
        return None
    normalized = " ".join(text.split())
    match = _OPPONENT_GY_EXILE_SELF_COPY.fullmatch(normalized)
    if match is None:
        return None
    subject = " ".join(match["subject"].split())
    self_type = source_self_permanent_type(subject)
    if self_type is not None:
        if self_type != "creature":
            return None
        effective_source_name = source_name if source_name and source_name.strip() else "Generic Creature"
    else:
        if not source_name or not source_name.strip():
            return None
        if not re.fullmatch(SourceReferenceSpec(source_name).regex_pattern, subject, re.IGNORECASE):
            return None
        effective_source_name = source_name
    exile = fixed_homogeneous_target_set_effect_template(match["prefix"].replace("\u2019", "'"))
    if exile is None:
        return None
    _, exile_effects, exile_schema, exile_mechanics = exile.compiled()
    expected_schema = {
        "zones": ["graveyard"],
        "categories": ["card"],
        "owner_relation": "opponent",
        "types_any": ["creature"],
        "up_to": 1,
    }
    if (
        len(exile_effects) != 1
        or exile_effects[0] != {
            "op": "exile_public_graveyard_targets",
            "cards": "$targets",
            "maximum_targets": 1,
        }
        or exile_schema != expected_schema
    ):
        return None
    copy_clause = match["copy"].replace("\u2019", "'")
    copy_clause = copy_clause[0].upper() + copy_clause[1:]
    copy_template = token_copy_recipe_template(
        copy_clause,
        source_name=effective_source_name,
        source_is_permanent=True,
    )
    if copy_template is None or copy_template.target_schema is not None:
        return None
    expected_copy_effect = {
        "op": "create_token",
        "controller": "$controller",
        "quantity": 1,
        "copy_spec": TokenCopyRecipeSpec("source").to_dict(),
    }
    if dict(copy_template.effect) != expected_copy_effect:
        return None
    followup = {
        "schema_version": 1,
        "scope": "up_to_one_opponent_creature",
        "outcome": "create_source_copy",
    }
    return (
        "targeted-graveyard-exile-self-copy-v1",
        ({**dict(exile_effects[0]), "followup": followup},),
        dict(exile_schema),
        tuple(dict.fromkeys((*exile_mechanics, *copy_template.mechanics))),
    )


def public_exile_followup_template(
    text: str,
    *,
    compile_literal,
    source_name: str | None = None,
    source_is_permanent: bool | None = None,
):
    from ..native_rules import native
    DestructionCompiler = native.DestructionCompiler

    if self_copy := targeted_opponent_gy_exile_self_copy_template(
        text,
        source_name=source_name,
        source_is_permanent=source_is_permanent,
    ):
        return self_copy

    if DestructionCompiler.committed_creature_exile_incubate_text(text):
        from ..public_zone_moves import PublicZoneDestination, PublicZoneOrigin
        from ..rules.public_exile_result_model import CREATURE_EXILE_INCUBATE_MECHANIC, CREATURE_EXILE_INCUBATE_QUERY

        spec = PublicZoneMoveSetSpec(
            query=CREATURE_EXILE_INCUBATE_QUERY, origin=PublicZoneOrigin.BATTLEFIELD,
            destination=PublicZoneDestination.EXILE,
        )
        followup = PublicExileFollowup.creature_exile_incubate()
        followup.validate_move(spec)
        effect = {"op": "move_public_zone_set", "source": "$source", "set": spec.to_dict(),
                  "followup": followup.to_dict()}
        return ("public-creature-exile-incubate-v1", (effect,), None,
                ("fixed-public-zone-move", "fixed-public-zone-move-set", CREATURE_EXILE_INCUBATE_MECHANIC))
    if compensation := _exile_land_search_compensation(text):
        return compensation
    if attacking_search := attacking_creature_exile_search_template(text):
        return attacking_search
    if opponent_draw := _opponent_exile_draw_template(text):
        return opponent_draw
    normalized = text.strip()
    if not normalized.casefold().startswith("exile "):
        return None
    targeted = targeted_graveyard_exile_outcome_template(normalized)
    if targeted is not None:
        return targeted
    literal = _literal_followup(normalized)
    if literal is None:
        return None
    match, replacement, subject = literal
    preceding = normalized[:match.start()].rstrip()
    if preceding.endswith(","):
        preceding = preceding[:-1] + "."
    _, effects, target_schema, mechanics = compile_literal(f"{preceding} {replacement}")
    if len(effects) != 2 or effects[0].get("op") != "move_public_zone_set":
        return None
    scope = ObjectQuerySpec(
        zones=("graveyard",), token=False,
        types_all=("creature",) if subject == "creature card" else (),
        types_any=("artifact", "land") if subject == "artifact or land card" else (),
    )
    try:
        followup = PublicExileFollowup(scope, effects[1])
        followup.validate_move(PublicZoneMoveSetSpec.from_dict(effects[0]["set"]))
    except (TypeError, ValueError, KeyError):
        return None
    markers = tuple(
        mechanic for mechanic in mechanics
        if mechanic not in {"fixed-effect-clause-sequence", CLOSED_EFFECT_PROGRAM_MECHANIC, "bound-effect-program"}
    )
    return (
        "fixed-graveyard-exile-result-v1",
        ({**effects[0], "followup": followup.to_dict()},),
        target_schema,
        (*markers, PUBLIC_EXILE_RESULT_MECHANIC),
    )
