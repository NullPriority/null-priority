"""Neutral owner for opponent-chooses-one-creature, others-cannot-block rules.

CR 115, 509.1b, 608.2c, 611.2c:
"Target opponent chooses a creature they control. Other creatures they control
can't block this turn."

Semantic contract:
- Targets one opponent (revalidated at resolution via ``target.revalidate_resolution``).
- At resolution, the targeted opponent chooses one phased-in creature they
  control (NOT a targeted choice, so hexproof/shroud/protection do not exclude
  candidates).
- If the opponent controls 0 creatures, no choice is made and no declaration
  restriction is created.
- If the opponent controls 1 creature, that creature is the sole candidate and
  there are no other creatures to restrict.
- If the opponent controls 2 or more creatures, all *other* creatures they
  control at resolution are locked into an ``UNTIL_END_OF_TURN`` ``cant_block``
  ``ResolutionDeclarationRuleEffect`` (CR 611.2c snapshot: creatures entering
  the battlefield under that opponent's control later in the turn can still
  block).
- Reuses existing trusted capabilities only (zero new capabilities).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from ..continuous_effect_model import ContinuousEffectDuration, ContinuousEffectError
from ..continuous_effect_state import (
    ContinuousEffectStateError,
    ResolutionEffectSource,
    create_resolution_declaration_rule_effect,
)
from ..errors import GameRuleError
from ..replacement.immutable import thaw_value
from ..team import TeamLedger
from .effect_shape_walkers import contains_nested_key
from .rdup_5_common import is_closed_native_program
from .temporary_declaration_restrictions import temporary_declaration_restriction


TEMPLATE = "opponent-choose-lone-blocker-eot-v1"
MECHANIC = "opponent-choose-lone-blocker"
OPERATION = "opponent_choose_lone_blocker"
FIELD = "opponent_choose_lone_blocker_version"
RESTRICTION = "cant_block"
DECISION_KIND = "combat.choose_lone_blocker"

DEPENDENCIES: tuple[str, ...] = (
    "continuous.resolution.declaration_rules_until_end_of_turn",
    "combat.declaration.typed_components",
    "target.revalidate_resolution",
)

CORE_MECHANICS: tuple[str, ...] = (
    "cr-115-targets",
    "cr-509-declare-blockers-step",
    MECHANIC,
)

_EXPECTED_EFFECT_KEYS = frozenset({"op", "player", "restriction", FIELD})
_CONTINUATION_KEYS = frozenset(
    {
        "schema_version",
        "actor",
        "opponent",
        "candidates",
        "source",
        "turn_sequence",
        "reason",
    }
)


@dataclass(frozen=True, slots=True)
class LoneBlockerResult:
    """Outcome of resolving an opponent-choose-lone-blocker instruction."""

    opponent: str
    chosen_ref: str | None
    restricted_refs: tuple[str, ...]
    continuous_effect_id: str | None


def opponent_choose_lone_blocker_target_schema() -> dict[str, Any]:
    """Return the closed target schema for a single target opponent."""
    return {
        "zones": ["player"],
        "categories": ["player"],
        "player_relation": "opponent",
        "count": 1,
    }


def opponent_choose_lone_blocker_effect() -> dict[str, Any]:
    """Return the canonical effect dict for this neutral mechanic."""
    return {
        "op": OPERATION,
        "player": "$target.0",
        "restriction": RESTRICTION,
        FIELD: 1,
    }


def _matches_exact_effect(effect: Any) -> bool:
    if not isinstance(effect, Mapping):
        return False
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _EXPECTED_EFFECT_KEYS
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != 1
    ):
        return False
    return raw == opponent_choose_lone_blocker_effect()


def _matches_target_schema(schema: Any) -> bool:
    if not isinstance(schema, Mapping):
        return False
    raw = thaw_value(schema)
    return (
        isinstance(raw, Mapping)
        and raw == opponent_choose_lone_blocker_target_schema()
        and type(raw.get("count")) is int
    )


def opponent_choose_lone_blocker_node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
    cost_schema: Any = None,
) -> tuple[str, ...]:
    """Return reused trusted capabilities iff node shape and mechanics match."""
    if (
        cost_schema is not None
        or not isinstance(effects, (list, tuple))
        or len(effects) != 1
        or not isinstance(effects[0], Mapping)
        or FIELD not in effects[0]
    ):
        return ()
    mechanics = set(mechanic_ids)
    if MECHANIC not in mechanics:
        return ()
    if not _matches_exact_effect(effects[0]) or not _matches_target_schema(target_schema):
        return ()
    if not set(CORE_MECHANICS).issubset(mechanics):
        return ()
    return DEPENDENCIES


def opponent_choose_lone_blocker_program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return capability dependencies for this spell program."""
    if program is None:
        return ()
    effects = getattr(program, "effects", ())
    target_schema = getattr(program, "target_schema", None)
    secondary = (
        target_schema,
        getattr(program, "handlers", ()),
        getattr(program, "cost_schema", None),
        getattr(program, "event_condition", None),
    )
    provenance = getattr(program, "provenance", None) or {}
    claims_owner = (
        provenance.get("template_id") == TEMPLATE
        or contains_nested_key((effects, *secondary), FIELD)
    )
    if not claims_owner:
        return ()
    valid = (
        getattr(program, "cost_schema", None) is None
        and not getattr(program, "handlers", ())
        and getattr(program, "event_condition", None) is None
        and getattr(program, "trigger_limit", None) is None
        and not contains_nested_key(secondary, FIELD)
        and isinstance(effects, (list, tuple))
        and len(effects) == 1
        and _matches_exact_effect(effects[0])
        and _matches_target_schema(target_schema)
    )
    if not valid:
        raise ValueError(
            "Opponent-choose-lone-blocker requires its exact single target "
            "opponent and cant_block declaration effect"
        )
    return DEPENDENCIES


def is_opponent_choose_lone_blocker_program(program: Any) -> bool:
    """True iff ``program`` is a valid opponent-choose-lone-blocker program."""
    try:
        return bool(opponent_choose_lone_blocker_program_dependencies(program))
    except ValueError:
        return False


def is_closed_opponent_choose_lone_blocker_program(program: Any) -> bool:
    """True iff ``program`` carries every required trusted capability."""
    return is_closed_native_program(
        opponent_choose_lone_blocker_program_dependencies,
        program,
    )


def opponent_controlled_creatures(host: Any, opponent: str) -> tuple[Any, ...]:
    """Return phased-in battlefield creatures currently controlled by ``opponent``.

    Ordered deterministically by ``card.ref``. Uses effective card types so
    animated noncreatures are included and creatures that lost the creature type
    are excluded.
    """
    creatures = []
    for card in sorted(host.state.cards.values(), key=lambda value: value.ref):
        if (
            getattr(card, "zone", None) != "battlefield"
            or bool(getattr(card, "phased_out", False))
            or getattr(card, "controller", None) != opponent
        ):
            continue
        type_parts = host._effective_type_parts(card)
        if "creature" in type_parts[0]:
            creatures.append(card)
    return tuple(creatures)


def _validate_participants(host: Any, actor: str, opponent: str) -> None:
    if (
        type(actor) is not str
        or actor not in host.active_seats
        or type(opponent) is not str
        or opponent not in host.active_seats
    ):
        raise GameRuleError(
            "Opponent-choose-lone-blocker requires active actor and opponent seats"
        )
    if not TeamLedger.read(host.state).are_opponents(actor, opponent):
        raise GameRuleError(
            "Opponent-choose-lone-blocker target must be an opponent of the controller"
        )


def apply_opponent_choose_lone_blocker(
    host: Any,
    *,
    actor: str,
    opponent: str,
    source: ResolutionEffectSource,
    chosen_ref: str | None = None,
    reason: str = "opponent_choose_lone_blocker",
) -> LoneBlockerResult:
    """Commit the lone-blocker snapshot: only ``chosen_ref`` is excluded.

    All other phased-in creatures controlled by ``opponent`` right now receive
    an ``UNTIL_END_OF_TURN`` ``cant_block`` ``ResolutionDeclarationRuleEffect``.
    Creatures entering the battlefield later in the turn are unaffected.
    """
    _validate_participants(host, actor, opponent)
    if not isinstance(source, ResolutionEffectSource):
        raise GameRuleError(
            "Opponent-choose-lone-blocker requires typed resolution source identity"
        )
    creatures = opponent_controlled_creatures(host, opponent)
    if not creatures:
        if chosen_ref is not None:
            raise GameRuleError(
                "Cannot choose a creature when the target opponent controls none"
            )
        return LoneBlockerResult(
            opponent=opponent,
            chosen_ref=None,
            restricted_refs=(),
            continuous_effect_id=None,
        )
    candidate_refs = {card.ref for card in creatures}
    if len(creatures) == 1:
        sole_ref = creatures[0].ref
        if chosen_ref is not None and chosen_ref != sole_ref:
            raise GameRuleError(
                f"Chosen creature {chosen_ref!r} is not controlled by {opponent!r}"
            )
        return LoneBlockerResult(
            opponent=opponent,
            chosen_ref=sole_ref,
            restricted_refs=(),
            continuous_effect_id=None,
        )
    if type(chosen_ref) is not str or chosen_ref not in candidate_refs:
        raise GameRuleError(
            f"Opponent {opponent!r} must choose one creature they currently control"
        )
    others = tuple(card for card in creatures if card.ref != chosen_ref)
    try:
        committed = create_resolution_declaration_rule_effect(
            host,
            source=source,
            targets=others,
            restriction=temporary_declaration_restriction(RESTRICTION),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
    except (ContinuousEffectError, ContinuousEffectStateError) as exc:
        raise GameRuleError(str(exc)) from exc
    if committed is None:
        raise GameRuleError(
            "Opponent-choose-lone-blocker requires continuous-effect state"
        )
    restricted_refs = tuple(card.ref for card in others)
    host._log(
        actor,
        "combat.declaration_restriction",
        f"{opponent} chose {chosen_ref}; other creatures they control can't block this turn.",
        {
            "opponent": opponent,
            "chosen": chosen_ref,
            "objects": list(restricted_refs),
            "restriction": RESTRICTION,
            "continuous_effect": committed.effect_id,
            "reason": reason,
        },
        importance=1,
        changed_objects=[card.object_id for card in others],
    )
    return LoneBlockerResult(
        opponent=opponent,
        chosen_ref=chosen_ref,
        restricted_refs=restricted_refs,
        continuous_effect_id=committed.effect_id,
    )


def issue_opponent_choose_lone_blocker(
    host: Any,
    *,
    actor: str,
    opponent: str,
    source: ResolutionEffectSource,
    reason: str = "opponent_choose_lone_blocker",
) -> LoneBlockerResult | None:
    """Resolve immediately for 0-1 creatures, or issue a choice to ``opponent``.

    Returns a ``LoneBlockerResult`` when no choice is required, or ``None``
    after issuing the ``DECISION_KIND`` permission strictly to ``opponent``
    with public battlefield creature refs only.
    """
    _validate_participants(host, actor, opponent)
    if not isinstance(source, ResolutionEffectSource):
        raise GameRuleError(
            "Opponent-choose-lone-blocker requires typed resolution source identity"
        )
    creatures = opponent_controlled_creatures(host, opponent)
    if len(creatures) <= 1:
        return apply_opponent_choose_lone_blocker(
            host,
            actor=actor,
            opponent=opponent,
            source=source,
            chosen_ref=creatures[0].ref if creatures else None,
            reason=reason,
        )
    candidate_refs = [card.ref for card in creatures]
    host.permissions.issue(
        kind=DECISION_KIND,
        role="pilot",
        actors=[opponent],
        allowed_actions=["choose"],
        payload_by_actor={
            opponent: {
                "opponent": opponent,
                "candidates": list(candidate_refs),
                "reason": reason,
            }
        },
        continuation={
            "schema_version": 1,
            "actor": actor,
            "opponent": opponent,
            "candidates": list(candidate_refs),
            "source": source.to_dict(),
            "turn_sequence": host.state.turn_sequence,
            "reason": reason,
        },
    )
    return None


def complete_opponent_choose_lone_blocker(
    host: Any,
    decision: Any,
) -> LoneBlockerResult:
    """Validate and apply the targeted opponent's lone-blocker selection."""
    frame = getattr(decision, "continuation", None)
    if (
        not isinstance(frame, Mapping)
        or set(frame) != _CONTINUATION_KEYS
        or type(frame["schema_version"]) is not int
        or frame["schema_version"] != 1
        or type(frame["turn_sequence"]) is not int
        or frame["turn_sequence"] != host.state.turn_sequence
        or type(frame["actor"]) is not str
        or type(frame["opponent"]) is not str
        or not isinstance(frame["candidates"], (list, tuple))
        or len(frame["candidates"]) < 2
        or any(type(ref) is not str or not ref for ref in frame["candidates"])
        or type(frame["reason"]) is not str
        or list(getattr(decision, "actors", ())) != [frame["opponent"]]
    ):
        raise GameRuleError(
            "Opponent-choose-lone-blocker continuation lost its exact decision frame"
        )
    opponent = frame["opponent"]
    responses = getattr(decision, "responses", None)
    if not isinstance(responses, Mapping) or opponent not in responses:
        raise GameRuleError("Missing response from targeted opponent")
    response = responses[opponent]
    if not isinstance(response, Mapping):
        raise GameRuleError("Malformed response from targeted opponent")
    chosen_ref = response.get("chosen_ref")
    if type(chosen_ref) is not str or chosen_ref not in set(frame["candidates"]):
        raise GameRuleError(
            f"Opponent {opponent!r} selected an invalid creature reference"
        )
    raw_source = frame["source"]
    if not isinstance(raw_source, Mapping) or set(raw_source) != {
        "stack_ref",
        "object_id",
        "logical_object_id",
        "card_ref",
    }:
        raise GameRuleError(
            "Opponent-choose-lone-blocker continuation lost its source identity"
        )
    try:
        source = ResolutionEffectSource(
            stack_ref=raw_source["stack_ref"],
            object_id=raw_source["object_id"],
            logical_object_id=raw_source["logical_object_id"],
            card_ref=raw_source["card_ref"],
        )
    except (TypeError, ValueError, ContinuousEffectStateError) as exc:
        raise GameRuleError(
            "Opponent-choose-lone-blocker continuation lost its source identity"
        ) from exc
    return apply_opponent_choose_lone_blocker(
        host,
        actor=frame["actor"],
        opponent=opponent,
        source=source,
        chosen_ref=chosen_ref,
        reason=frame["reason"],
    )


__all__ = [
    "CORE_MECHANICS",
    "DECISION_KIND",
    "DEPENDENCIES",
    "FIELD",
    "LoneBlockerResult",
    "MECHANIC",
    "OPERATION",
    "RESTRICTION",
    "TEMPLATE",
    "apply_opponent_choose_lone_blocker",
    "complete_opponent_choose_lone_blocker",
    "is_closed_opponent_choose_lone_blocker_program",
    "is_opponent_choose_lone_blocker_program",
    "issue_opponent_choose_lone_blocker",
    "opponent_choose_lone_blocker_effect",
    "opponent_choose_lone_blocker_node_capabilities",
    "opponent_choose_lone_blocker_program_dependencies",
    "opponent_choose_lone_blocker_target_schema",
    "opponent_controlled_creatures",
]
