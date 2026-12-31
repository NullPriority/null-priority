"""Neutral runtime and capability helper for APNAP reveal-top mana-value life loss to hand.

CR 101.4, 119.3, 119.8, 202.3, 400.2, 608.2c, 701.16a, 704.3:
"At the beginning of your upkeep, each player reveals the top card of their library,
loses life equal to that card's mana value, then puts it into their hand."
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..carddb_characteristics import library_reveal_printed_identity
from ..public_quantity_reductions import public_mana_value
from ..replacement.immutable import thaw_value
from .effect_shape_walkers import contains_nested_key


FIELD = "each_player_reveal_mv_loss_version"
VERSION = 1
SPEC_FIELD = "each_player_reveal_mv_loss"
OPERATION = "each_player_reveal_mv_loss"
CAPABILITY = "trigger.upkeep.each_player_reveal_top_mv_life_loss_to_hand"
MECHANIC = "each-player-reveal-top-mv-life-loss-hand"
TEMPLATE = "each-player-reveal-top-mv-life-loss-hand-v1"

DEPENDENCIES = (
    CAPABILITY,
    "life.change.effect",
    "zone.change.destination_replacement",
    "trigger.placement.apnap",
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "order", "public_reveal", "destination"})


@dataclass(frozen=True, slots=True)
class EachPlayerRevealMvLossSpec:
    """Closed specification for APNAP top-card reveal, mana-value life loss, and hand move."""

    controller: str = "$controller"
    order: str = "apnap"
    public_reveal: bool = True
    destination: str = "hand"

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Each-player reveal MV loss controller must be a nonempty string")
        if self.order != "apnap":
            raise ValueError(f"Unsupported resolution order: {self.order!r}")
        if type(self.public_reveal) is not bool or self.public_reveal is not True:
            raise ValueError("Each-player reveal MV loss requires public_reveal=True")
        if self.destination != "hand":
            raise ValueError(f"Unsupported destination: {self.destination!r}")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "order": self.order,
            "public_reveal": self.public_reveal,
            "destination": self.destination,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> EachPlayerRevealMvLossSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Each-player reveal MV loss spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Each-player reveal MV loss spec has invalid keys")
        return cls(
            controller=data["controller"],
            order=data["order"],
            public_reveal=data["public_reveal"],
            destination=data["destination"],
        )


@dataclass(frozen=True, slots=True)
class PlayerRevealMvLossOutcome:
    """Outcome for a single active player in APNAP order."""

    player: str
    revealed_ref: str | None
    revealed_name: str | None
    mana_value: int
    life_lost: int
    destination: str | None
    moved_to_hand: bool
    empty_library: bool


@dataclass(frozen=True, slots=True)
class EachPlayerRevealMvLossResult:
    """Committed outcomes across all active players in APNAP order."""

    outcomes: tuple[PlayerRevealMvLossOutcome, ...]

    @property
    def apnap_order(self) -> tuple[str, ...]:
        return tuple(entry.player for entry in self.outcomes)

    @property
    def life_lost_by_player(self) -> dict[str, int]:
        return {entry.player: entry.life_lost for entry in self.outcomes}


def each_player_reveal_mv_loss_effect(
    *,
    controller: str = "$controller",
) -> dict[str, Any]:
    """Build the closed effect dict for an APNAP reveal/MV-loss/hand instruction."""
    spec = EachPlayerRevealMvLossSpec(controller=controller)
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_each_player_reveal_mv_loss_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> EachPlayerRevealMvLossSpec:
    """Validate and decode one closed each-player reveal MV loss effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Each-player reveal MV loss effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Each-player reveal MV loss effect has an invalid shape or version")
    spec = EachPlayerRevealMvLossSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("Each-player reveal MV loss controller does not match expected controller")
    return spec


def each_player_reveal_mv_loss_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required capabilities when effects/schema match this owner exactly."""
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        parse_each_player_reveal_mv_loss_effect(effects[0], expected_controller="$controller")
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def _program_shape_valid(program: Any) -> bool:
    if (
        getattr(program, "target_schema", None) is not None
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
    ):
        return False
    event = getattr(program, "event", None)
    active_zone = getattr(program, "active_zone", None)
    return event == "step.begin" and active_zone == "battlefield"


def each_player_reveal_mv_loss_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    deps = getattr(program, "capability_dependencies", ()) or ()
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if CAPABILITY not in deps and not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = each_player_reveal_mv_loss_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "Each-player reveal MV loss requires its exact untargeted battlefield step trigger program"
        )
    return required


def _selections_for_seat(
    selections: Mapping[str, Sequence[Any]] | Sequence[Any] | None,
    seat: str,
) -> tuple[Any, ...]:
    if selections is None:
        return ()
    if isinstance(selections, Mapping):
        entry = selections.get(seat)
        return tuple(entry) if entry else ()
    if isinstance(selections, Sequence) and not isinstance(selections, (str, bytes)):
        return tuple(selections)
    raise ValueError("Replacement selections must be a mapping or sequence")


def resolve_each_player_reveal_mv_loss(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    source_card: Any | None = None,
    source_ref: str | None = None,
    reason: str = OPERATION,
    stack_item: Any | None = None,
    life_replacement_selections: Mapping[str, Sequence[Any]] | Sequence[Any] | None = None,
    zone_replacement_selections: Mapping[str, Sequence[Any]] | Sequence[Any] | None = None,
) -> EachPlayerRevealMvLossResult:
    """Resolve one APNAP reveal-top, lose-MV-life, put-into-hand instruction.

    Guarantees:
    - Wrong actor, invalid spec, or mismatched stack controller fail closed with
      ``GameRuleError`` BEFORE any mutation.
    - Iterates active players in canonical APNAP order (``host.apnap_order()``).
    - Empty library skips cleanly (no reveal, no life loss, no hand move).
    - Each revealed card is publicly logged via ``reveal_library_cards_intent``
      with ``public=True`` and ``public_top_name``, without retaining public
      ``revealed_to`` visibility once placed in hand.
    - Reuses canonical ``_apply_lose_life_equal_mana_value`` (which commits via
      ``prepare_life_change_batch`` / ``apply_life_changes``) so lands (MV 0)
      lose 0 life with no ``effect.life`` event, split/X cards use canonical MV,
      and life-loss replacements are respected.
    - Moves the revealed card to hand via ``host.move_card`` with ``reveal_to=()``
      so it is not a draw and remains hidden in hand while other hand/library
      cards stay redacted.
    - State-based actions are not checked mid-resolution; all active players finish
      their reveal -> loss -> hand sequence.
    """
    from ..effect_runtime.life_effects import _apply_lose_life_equal_mana_value
    from ..errors import GameRuleError
    from ..life_state import _current_life
    from ..semantic_runtime import RevealLibraryCardsIntent

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Each-player reveal MV loss requires an active acting player")

    try:
        spec = parse_each_player_reveal_mv_loss_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve each-player reveal MV loss")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")

    effective_source_ref = source_ref if source_ref is not None else getattr(source_card, "ref", None)
    outcomes: list[PlayerRevealMvLossOutcome] = []

    for seat in tuple(host.apnap_order()):
        if seat not in host.active_seats or seat not in host.state.players:
            continue
        library = host.state.players[seat].zones["library"]
        if not library:
            outcomes.append(
                PlayerRevealMvLossOutcome(
                    player=seat,
                    revealed_ref=None,
                    revealed_name=None,
                    mana_value=0,
                    life_lost=0,
                    destination=None,
                    moved_to_hand=False,
                    empty_library=True,
                )
            )
            continue

        card = host.state.cards[library[-1]]
        record = host.card_record(card)
        if record is not None and card.object_kind == "card":
            revealed_name = library_reveal_printed_identity(record)[0]
        else:
            revealed_name = card.printed_name

        try:
            mana_value = public_mana_value({"mana_value": record.mana_value if record is not None else 0})
        except (TypeError, ValueError, OverflowError) as exc:
            raise GameRuleError("Invalid revealed card mana value") from exc

        # Step 1: Publicly announce the top card reveal without retaining public visibility in hand.
        host.reveal_library_cards_intent(
            RevealLibraryCardsIntent(
                actor=actor,
                player=seat,
                viewer=seat,
                refs_top_first=(card.ref,),
                reason=reason,
                public=True,
            ),
            public_top_name=revealed_name,
        )

        # Step 2: Lose life equal to canonical mana value via canonical life-effects owner.
        life_before = _current_life(host, seat)
        if mana_value > 0:
            try:
                seat_life_selections = _selections_for_seat(life_replacement_selections, seat)
            except ValueError as exc:
                raise GameRuleError(str(exc)) from exc
            loss_effect: dict[str, Any] = {
                "op": "lose_life_equal_mana_value",
                "player": seat,
                "card": card.ref,
            }
            if effective_source_ref is not None:
                loss_effect["source"] = effective_source_ref
            if seat_life_selections:
                loss_effect["_replacement_selections"] = seat_life_selections
            _apply_lose_life_equal_mana_value(
                host,
                loss_effect,
                actor=actor,
                operation="lose_life_equal_mana_value",
                reason=reason,
            )
        life_after = _current_life(host, seat)
        life_lost = life_before - life_after

        # Step 3: Put the revealed card into its owner's hand (not a draw, hidden in hand).
        destination: str | None = None
        moved_to_hand = False
        if card.object_id in host.state.players[seat].zones["library"]:
            try:
                seat_zone_selections = _selections_for_seat(zone_replacement_selections, seat)
            except ValueError as exc:
                raise GameRuleError(str(exc)) from exc
            moved = host.move_card(
                card.object_id,
                "hand",
                reveal_to=(),
                reason=reason,
                log=False,
                semantic_events=False,
                replacement_selections=seat_zone_selections,
            )
            destination = moved.zone
            moved_to_hand = moved.zone == "hand"

        outcomes.append(
            PlayerRevealMvLossOutcome(
                player=seat,
                revealed_ref=card.ref,
                revealed_name=revealed_name,
                mana_value=mana_value,
                life_lost=life_lost,
                destination=destination,
                moved_to_hand=moved_to_hand,
                empty_library=False,
            )
        )

    return EachPlayerRevealMvLossResult(tuple(outcomes))


__all__ = [
    "CAPABILITY",
    "DEPENDENCIES",
    "EachPlayerRevealMvLossResult",
    "EachPlayerRevealMvLossSpec",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "PlayerRevealMvLossOutcome",
    "SPEC_FIELD",
    "TEMPLATE",
    "VERSION",
    "each_player_reveal_mv_loss_effect",
    "each_player_reveal_mv_loss_node_capabilities",
    "each_player_reveal_mv_loss_runtime_dependencies",
    "parse_each_player_reveal_mv_loss_effect",
    "resolve_each_player_reveal_mv_loss",
]
