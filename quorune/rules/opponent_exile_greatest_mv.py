"""Neutral owner for targeted-opponent greatest-mana-value permanent exile.

CR 115.1a, 202.3, 406.1, 608.2c, 608.2h, 614.1, 702.11, 702.12:
"Target opponent exiles a creature or planeswalker they control with the
greatest mana value among creatures and planeswalkers they control."

Semantic contract:
- Targets one opponent (``zones: ["player"]``, ``categories: ["player"]``,
  ``player_relation: "opponent"``, ``count: 1``). The permanent itself is
  never targeted, so hexproof, shroud, protection, and indestructible on a
  permanent do not prevent it from being chosen and exiled.
- Ranks eligible permanents currently controlled by the targeted opponent
  using ``public_mana_value(effective)`` (CR 202.3).
- If multiple eligible permanents share the greatest mana value, the targeted
  opponent chooses which one to exile.
- If the targeted opponent controls zero eligible permanents, resolution
  completes cleanly without exiling anything.
- Routes the move through ``host.move_card(..., "exile", ...)`` so canonical
  zone transitions and destination replacements apply unchanged. Because this
  is exile rather than sacrifice, sacrifice prohibitions do not apply.
- Reuses existing trusted capabilities with zero new capability entries.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..errors import GameRuleError
from ..object_predicate import ObjectQuerySpec
from ..object_query import object_matches_query, object_query_result
from ..public_quantity_reductions import public_mana_value
from ..replacement.immutable import thaw_value
from ..team import TeamLedger
from .effect_shape_walkers import contains_nested_key
from .rdup_5_common import is_closed_native_program


TEMPLATE = "opponent-exile-greatest-mv-v1"
MECHANIC = "opponent-exile-greatest-mv"
FIELD = "opponent_exile_greatest_mv"
SCHEMA_VERSION = 1

SUPPORTED_TYPES: tuple[str, ...] = ("creature", "planeswalker")

# Reuses existing trusted capabilities only (0 new capabilities).
CAPABILITY = "choice.affected_player.target_opponent_greatest_mana_sacrifice"
QUANTITY_CAPABILITY = "quantity_expression.public_query_effect_amount"
REVALIDATE_CAPABILITY = "target.revalidate_resolution"
REPLACEMENT_CAPABILITY = "zone.change.destination_replacement"

DEPENDENCIES: tuple[str, ...] = (
    CAPABILITY,
    QUANTITY_CAPABILITY,
    REVALIDATE_CAPABILITY,
    REPLACEMENT_CAPABILITY,
)

CORE_MECHANICS: tuple[str, ...] = (
    "cr-115-targets",
    MECHANIC,
)

_EXPECTED_EFFECT_KEYS = frozenset(
    {
        "op",
        "actor",
        "players",
        "target",
        "zone",
        "predicate",
        "count",
        "then",
        "prompt",
        FIELD,
    }
)

_DEFAULT_PROMPT = (
    "Choose a creature or planeswalker you control with the greatest mana value to exile."
)


def _canonical_types_any(types_any: Iterable[str]) -> tuple[str, ...]:
    if isinstance(types_any, (str, bytes)) or not isinstance(types_any, Iterable):
        raise ValueError("types_any must be a closed tuple of permanent type names")
    canonical = tuple(sorted({str(value).strip().casefold() for value in types_any}))
    if canonical != SUPPORTED_TYPES:
        raise ValueError(
            f"Unsupported permanent type set for greatest-mana-value exile: {canonical!r}"
        )
    return canonical


@dataclass(frozen=True, slots=True)
class OpponentExileGreatestMvSpec:
    """Closed specification for a targeted-opponent greatest-MV permanent exile."""

    target_player: str = "$target.0"
    types_any: tuple[str, ...] = SUPPORTED_TYPES
    opponent_only: bool = True

    def __post_init__(self) -> None:
        if type(self.target_player) is not str or not self.target_player.strip():
            raise ValueError("Target player reference must be a nonempty string")
        if type(self.opponent_only) is not bool or not self.opponent_only:
            raise ValueError("Greatest-mana-value exile requires an opponent target")
        canonical = _canonical_types_any(self.types_any)
        object.__setattr__(self, "types_any", canonical)

    @property
    def predicate(self) -> ObjectQuerySpec:
        return ObjectQuerySpec(zones=("battlefield",), types_any=self.types_any)

    @property
    def target_schema(self) -> dict[str, Any]:
        return opponent_exile_greatest_mv_target_schema(opponent_only=self.opponent_only)

    def effect(self, *, actor: str = "$controller") -> dict[str, Any]:
        return opponent_exile_greatest_mv_effect(
            actor=actor,
            target=self.target_player,
            types_any=self.types_any,
        )


@dataclass(frozen=True, slots=True)
class OpponentExileGreatestMvResult:
    """Committed outcome of resolving one greatest-mana-value permanent exile."""

    target_opponent: str
    exiled_ref: str | None
    mana_value: int | None
    destination: str | None
    candidates: tuple[str, ...]
    replaced: bool = False


def opponent_exile_greatest_mv_target_schema(*, opponent_only: bool = True) -> dict[str, Any]:
    """Return the closed player-targeting schema."""
    if type(opponent_only) is not bool or not opponent_only:
        raise ValueError("Greatest-mana-value exile requires an opponent target schema")
    return {
        "zones": ["player"],
        "categories": ["player"],
        "player_relation": "opponent",
        "count": 1,
    }


def opponent_exile_greatest_mv_effect(
    *,
    actor: str = "$controller",
    target: str = "$target.0",
    types_any: Iterable[str] = SUPPORTED_TYPES,
) -> dict[str, Any]:
    """Return the canonical APNAP choice effect dict for greatest-MV exile."""
    if type(actor) is not str or not actor.strip():
        raise ValueError("Effect actor must be a nonempty string")
    if type(target) is not str or not target.strip():
        raise ValueError("Effect target must be a nonempty string")
    canonical = _canonical_types_any(types_any)
    predicate = ObjectQuerySpec(zones=("battlefield",), types_any=canonical)
    return {
        "op": "choose_cards_apnap",
        "actor": actor,
        "players": [target],
        "target": target,
        "zone": "battlefield",
        "predicate": predicate.to_dict(),
        "count": 1,
        "then": "exile",
        "prompt": _DEFAULT_PROMPT,
        FIELD: {
            "schema_version": SCHEMA_VERSION,
            "metric": "mana_value",
            "target_opponent_only": True,
        },
    }


def parse_opponent_exile_greatest_mv_effect(
    effect: Any,
    *,
    actor: str = "$controller",
) -> OpponentExileGreatestMvSpec:
    """Strictly parse and validate one greatest-MV exile effect mapping."""
    if not isinstance(effect, Mapping):
        raise ValueError("Greatest-mana-value exile effect must be a mapping")
    raw = thaw_value(effect)
    if not isinstance(raw, Mapping) or set(raw) != _EXPECTED_EFFECT_KEYS:
        raise ValueError("Greatest-mana-value exile effect has unexpected keys")
    target = raw.get("target")
    if (
        type(target) is not str
        or not target.strip()
        or (actor == "$controller" and target != "$target.0")
        or (actor != "$controller" and (target.startswith("$") or target == actor))
    ):
        raise ValueError("Greatest-mana-value exile lost its bound opponent target")
    if type(raw.get("count")) is not int or raw.get("count") != 1:
        raise ValueError("Greatest-mana-value exile requires count == 1")
    spec = OpponentExileGreatestMvSpec(target_player=target, types_any=SUPPORTED_TYPES)
    if raw != spec.effect(actor=actor):
        raise ValueError("Greatest-mana-value exile requires its exact closed effect shape")
    return spec


def node_capabilities(
    *,
    effects: Any,
    target_schema: Any,
    mechanic_ids: Iterable[str] = (),
) -> tuple[str, ...]:
    """Return reused capability dependencies iff node shape matches exactly."""
    if not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    effect = effects[0]
    if not isinstance(effect, Mapping) or FIELD not in effect:
        return ()
    if not isinstance(target_schema, Mapping):
        return ()
    mechanics = set(mechanic_ids)
    if MECHANIC not in mechanics:
        return ()
    try:
        spec = parse_opponent_exile_greatest_mv_effect(effect)
        if type(target_schema.get("count")) is not int:
            return ()
        if thaw_value(target_schema) != spec.target_schema:
            return ()
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def program_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return capability dependencies for this spell program."""
    if program is None:
        return ()
    effects = getattr(program, "effects", ())
    secondary = (
        getattr(program, "target_schema", None),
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
        getattr(program, "event", None) == "resolve"
        and getattr(program, "active_zone", None) == "stack"
        and getattr(program, "cost_schema", None) is None
        and not getattr(program, "handlers", ())
        and getattr(program, "event_condition", None) is None
        and not contains_nested_key(secondary, FIELD)
        and isinstance(effects, (list, tuple))
        and len(effects) == 1
    )
    if not valid:
        raise ValueError(
            "Greatest-mana-value exile requires a single unconditional resolving spell effect"
        )
    spec = parse_opponent_exile_greatest_mv_effect(effects[0])
    target_schema = getattr(program, "target_schema", None)
    if (
        not isinstance(target_schema, Mapping)
        or type(target_schema.get("count")) is not int
        or thaw_value(target_schema) != spec.target_schema
    ):
        raise ValueError(
            "Greatest-mana-value exile requires its exact single-opponent target schema"
        )
    return DEPENDENCIES


def is_opponent_exile_greatest_mv_program(program: Any) -> bool:
    """True iff ``program`` is a valid targeted-opponent greatest-MV exile program."""
    try:
        return bool(program_dependencies(program))
    except ValueError:
        return False


def is_closed_opponent_exile_greatest_mv_program(program: Any) -> bool:
    """True iff ``program`` carries every required reused capability dependency."""
    return is_closed_native_program(program_dependencies, program)


def greatest_mv_candidate_refs(
    rows: Sequence[Any],
    mana_values: Mapping[str, int],
) -> tuple[str, ...]:
    """Return refs of all rows tied for greatest mana value.

    Because the permanent is untargeted and exiled (not destroyed or sacrificed),
    indestructible, hexproof, shroud, protection, and sacrifice prohibitions do
    not filter out candidates.
    """
    if not rows:
        return ()
    maximum: int | None = None
    for row in rows:
        mv = mana_values[row.ref]
        if type(mv) is not int or mv < 0:
            raise ValueError(f"Invalid public mana value {mv!r} for {row.ref!r}")
        if maximum is None or mv > maximum:
            maximum = mv
    return tuple(row.ref for row in rows if mana_values[row.ref] == maximum)


def select_greatest_mv_candidates(
    host: Any,
    seat: str,
    *,
    types_any: Iterable[str] = SUPPORTED_TYPES,
) -> tuple[tuple[str, ...], int | None]:
    """Collect greatest-MV eligible permanent refs controlled by ``seat``."""
    canonical = _canonical_types_any(types_any)
    predicate = ObjectQuerySpec(zones=("battlefield",), types_any=canonical)
    rows: list[Any] = []
    mana_values: dict[str, int] = {}
    for object_id in host.state.players[seat].zones.get("battlefield", ()):
        card = host.state.cards[object_id]
        if card.controller != seat:
            continue
        effective = host._effective_card_data(card)
        types, subtypes, supertypes = host._type_parts(
            str(effective.get("type_line") or "")
        )
        row = object_query_result(
            card,
            effective,
            type_parts=(types, subtypes, supertypes),
            known_to_actor=True,
            attached_to_ref=None,
        )
        if not object_matches_query(row, predicate):
            continue
        try:
            mv = public_mana_value(effective)
        except ValueError as exc:
            raise GameRuleError(str(exc)) from exc
        rows.append(row)
        mana_values[row.ref] = mv
    tied = greatest_mv_candidate_refs(rows, mana_values)
    max_mv = mana_values[tied[0]] if tied else None
    return tied, max_mv


def require_resolving_opponent(host: Any, item: Any, target: str) -> str:
    """Validate that ``item`` is a current trusted resolving spell targeting ``target``."""
    program = host.semantics.get(item.semantic_key) if item.semantic_key else None
    if (
        program is None
        or not host.semantic_program_is_current_trusted(program)
        or not is_closed_opponent_exile_greatest_mv_program(program)
        or item.kind not in {"spell", "spell_copy"}
        or item.context.get("currently_resolving") is not True
        or item.context.get("targets_revalidated") is not True
        or tuple(item.targets) != (target,)
        or target not in host.active_seats
        or target == item.controller
        or not TeamLedger.read(host.state).are_opponents(item.controller, target)
    ):
        raise ValueError(
            "Greatest-mana-value exile requires a current resolving spell targeting an active opponent"
        )
    return target


def apply_opponent_exile_greatest_mv(
    host: Any,
    *,
    controller: str,
    target_opponent: str,
    chosen_ref: str | None = None,
    types_any: Iterable[str] = SUPPORTED_TYPES,
    reason: str = "opponent_exile_greatest_mv",
    replacement_selections: Sequence[Any] = (),
) -> OpponentExileGreatestMvResult:
    """Exile one greatest-MV eligible permanent chosen by ``target_opponent``.

    Validates active controller and opponent relationship, ignores
    indestructible/hexproof/sacrifice prohibitions, handles 0 eligible
    permanents cleanly, requires explicit choice on ties, and routes the move
    through ``host.move_card(..., "exile", ...)`` so destination replacements
    apply unchanged.
    """
    if controller not in host.active_seats:
        raise GameRuleError("Greatest-mana-value exile requires an active controller")
    if target_opponent not in host.active_seats or target_opponent == controller:
        raise GameRuleError("Greatest-mana-value exile requires an active opponent target")
    if not TeamLedger.read(host.state).are_opponents(controller, target_opponent):
        raise GameRuleError("Target player must be an opponent of the controller")

    candidates, max_mv = select_greatest_mv_candidates(
        host,
        target_opponent,
        types_any=types_any,
    )
    if not candidates:
        if chosen_ref is not None:
            raise GameRuleError(
                "Cannot choose a permanent when the opponent controls no eligible permanents"
            )
        return OpponentExileGreatestMvResult(
            target_opponent=target_opponent,
            exiled_ref=None,
            mana_value=None,
            destination=None,
            candidates=(),
            replaced=False,
        )

    if chosen_ref is None:
        if len(candidates) != 1:
            raise GameRuleError(
                "Opponent must choose among permanents tied for greatest mana value"
            )
        selected_ref = candidates[0]
    else:
        if chosen_ref not in candidates:
            raise GameRuleError(
                f"Chosen permanent {chosen_ref!r} is not among greatest-mana-value candidates"
            )
        selected_ref = chosen_ref

    target_card = None
    for object_id in host.state.players[target_opponent].zones.get("battlefield", ()):
        candidate = host.state.cards[object_id]
        if candidate.ref == selected_ref:
            target_card = candidate
            break
    if target_card is None:
        raise GameRuleError(f"Selected permanent {selected_ref!r} is no longer on the battlefield")

    moved = host.move_card(
        target_card.object_id,
        "exile",
        reason=reason,
        replacement_selections=tuple(replacement_selections),
    )
    destination = getattr(moved, "zone", None) if moved is not None else "exile"
    if destination is None:
        destination = "exile"
    return OpponentExileGreatestMvResult(
        target_opponent=target_opponent,
        exiled_ref=selected_ref,
        mana_value=max_mv,
        destination=str(destination),
        candidates=candidates,
        replaced=str(destination) != "exile",
    )


__all__ = [
    "CAPABILITY",
    "CORE_MECHANICS",
    "DEPENDENCIES",
    "FIELD",
    "MECHANIC",
    "OpponentExileGreatestMvResult",
    "OpponentExileGreatestMvSpec",
    "QUANTITY_CAPABILITY",
    "REPLACEMENT_CAPABILITY",
    "REVALIDATE_CAPABILITY",
    "SCHEMA_VERSION",
    "SUPPORTED_TYPES",
    "TEMPLATE",
    "apply_opponent_exile_greatest_mv",
    "greatest_mv_candidate_refs",
    "is_closed_opponent_exile_greatest_mv_program",
    "is_opponent_exile_greatest_mv_program",
    "node_capabilities",
    "opponent_exile_greatest_mv_effect",
    "opponent_exile_greatest_mv_target_schema",
    "parse_opponent_exile_greatest_mv_effect",
    "program_dependencies",
    "require_resolving_opponent",
    "select_greatest_mv_candidates",
]
