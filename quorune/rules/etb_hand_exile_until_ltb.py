"""Neutral runtime and capability owner for ETB opposing-hand exile until LTB.

Covers both classic linked two-trigger abilities (CR 607.2a, 603.10, 400.7) and
modern single-duration abilities ("until this permanent leaves the battlefield",
CR 610.3). Reuses existing trusted capabilities with zero new capabilities.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Any

from ..conditional_exile_model import conditional_source_remains
from ..continuous_effect_model import ContinuousObjectIdentity
from ..errors import GameRuleError
from ..linked_ability_exile_model import LINKED_ABILITY_EXILE_CAPABILITY
from ..linked_ability_exile_state import linked_exile_snapshot, record_linked_ability_exile
from ..linked_exile_return_model import CONDITIONAL_EXILE_CAPABILITY, ExiledObjectIdentity
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap, thaw_value
from ..zone_transitions import ZoneTransitionOwner
from .effect_shape_walkers import contains_nested_key
from .hand_inspection import HandCardPredicateSpec


FIELD = "etb_hand_exile_until_ltb_version"
VERSION = 1
SPEC_FIELD = "etb_hand_exile_until_ltb"
OPERATION = "etb_hand_exile_until_ltb"
RETURN_OPERATION = "etb_hand_exile_until_ltb_return"
MECHANIC = "etb-hand-exile-until-ltb"

TEMPLATE_SINGLE_DURATION = "etb-target-opponent-hand-exile-until-ltb-v1"
TEMPLATE_LINKED_EXILE = "etb-target-opponent-hand-linked-exile-v1"
TEMPLATE_LINKED_RETURN = "ltb-return-linked-hand-exiled-to-hand-v1"

PAIR_SINGLE_DURATION = "etb-hand-exile-until-ltb:single-duration"
PAIR_LINKED_TWO_TRIGGER = "etb-hand-exile-until-ltb:linked-two-trigger"

DEPENDENCIES = (
    "choice.target_hand.fixed_inspection_move",
    LINKED_ABILITY_EXILE_CAPABILITY,
    CONDITIONAL_EXILE_CAPABILITY,
    "target.revalidate_resolution",
    "trigger.effect.fixed_event",
    "trigger.placement.apnap",
    "trigger.event.normalized_zone_change",
    "zone.change.destination_replacement",
)

_ALLOWED_EXILE_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD, "target"})
_ALLOWED_RETURN_EFFECT_KEYS = frozenset({"op", FIELD, "controller", "ability_pair"})
_ALLOWED_SPEC_KEYS = frozenset({"mode", "quality", "controller", "target", "ability_pair"})
_CONTINUATION_KEYS = frozenset({
    "op",
    FIELD,
    SPEC_FIELD,
    "target",
    "_choice_actor",
    "_target_player",
    "_stack_label",
    "_source_object_id",
    "_source_logical_object_id",
    "_hand_incarnations",
})


class EtbHandExileMode(str, Enum):
    """Distinguishes CR 610.3 single-duration vs CR 607.2a linked two-trigger exile."""

    SINGLE_DURATION = "single_duration"
    LINKED_TWO_TRIGGER = "linked_two_trigger"


class HandExileQuality(str, Enum):
    """Closed set of opposing-hand card quality predicates."""

    ANY_CARD = "any_card"
    NONLAND = "nonland"
    NONCREATURE_NONLAND = "noncreature_nonland"
    NONCREATURE = "noncreature"
    CREATURE = "creature"


def default_ability_pair(mode: EtbHandExileMode) -> str:
    if mode is EtbHandExileMode.SINGLE_DURATION:
        return PAIR_SINGLE_DURATION
    return PAIR_LINKED_TWO_TRIGGER


def hand_card_predicate_for_quality(quality: HandExileQuality) -> HandCardPredicateSpec:
    """Return the canonical HandCardPredicateSpec for a closed card quality."""
    if quality is HandExileQuality.ANY_CARD:
        return HandCardPredicateSpec(ObjectQuerySpec(zones=("hand",)))
    if quality is HandExileQuality.NONLAND:
        return HandCardPredicateSpec(ObjectQuerySpec(zones=("hand",), excluded_types=("land",)))
    if quality is HandExileQuality.NONCREATURE_NONLAND:
        return HandCardPredicateSpec(
            ObjectQuerySpec(zones=("hand",), excluded_types=("creature", "land"))
        )
    if quality is HandExileQuality.NONCREATURE:
        return HandCardPredicateSpec(ObjectQuerySpec(zones=("hand",), excluded_types=("creature",)))
    if quality is HandExileQuality.CREATURE:
        return HandCardPredicateSpec(ObjectQuerySpec(zones=("hand",), types_all=("creature",)))
    raise ValueError(f"Unsupported hand exile quality: {quality!r}")


def etb_hand_exile_target_schema() -> dict[str, Any]:
    """Return the canonical closed single-opponent target schema."""
    return {
        "zones": ["player"],
        "categories": ["player"],
        "count": 1,
        "player_relation": "opponent",
    }


@dataclass(frozen=True, slots=True)
class EtbHandExileSpec:
    """Closed specification for an ETB opposing-hand reveal and exile instruction."""

    mode: EtbHandExileMode
    quality: HandExileQuality
    controller: str = "$controller"
    target: str = "$target.0"
    ability_pair: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.mode, EtbHandExileMode):
            raise ValueError(f"Unsupported ETB hand exile mode: {self.mode!r}")
        if not isinstance(self.quality, HandExileQuality):
            raise ValueError(f"Unsupported hand exile quality: {self.quality!r}")
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("ETB hand exile controller must be a nonempty string")
        if type(self.target) is not str or not self.target.strip():
            raise ValueError("ETB hand exile target must be a nonempty string")
        pair = self.ability_pair or default_ability_pair(self.mode)
        if type(pair) is not str or not pair.strip() or pair != pair.strip():
            raise ValueError("ETB hand exile ability_pair must be a trimmed nonempty string")
        object.__setattr__(self, "ability_pair", pair)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode.value,
            "quality": self.quality.value,
            "controller": self.controller,
            "target": self.target,
            "ability_pair": self.ability_pair,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> EtbHandExileSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("ETB hand exile spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("ETB hand exile spec has invalid keys")
        return cls(
            mode=EtbHandExileMode(data["mode"]),
            quality=HandExileQuality(data["quality"]),
            controller=data["controller"],
            target=data["target"],
            ability_pair=data["ability_pair"],
        )


@dataclass(frozen=True, slots=True)
class EtbHandExileResult:
    """Committed outcome of resolving one ETB opposing-hand exile trigger."""

    actor: str
    target_player: str
    mode: EtbHandExileMode
    quality: HandExileQuality
    source_identity: ContinuousObjectIdentity
    revealed_refs: tuple[str, ...]
    exiled_ref: str | None
    exiled_object_id: str | None
    exiled_logical_object_id: str | None
    skipped_source_left: bool
    fizzled: bool
    no_eligible: bool
    applied: bool
    permanent_exile: bool


@dataclass(frozen=True, slots=True)
class LtbHandReturnResult:
    """Committed outcome of returning linked exiled hand cards to owners' hands."""

    actor: str
    source_identity: ContinuousObjectIdentity
    ability_pair: str
    returned_refs: tuple[str, ...]
    no_linked_exile: bool
    applied: bool


def etb_hand_exile_effect(
    *,
    mode: EtbHandExileMode,
    quality: HandExileQuality,
    controller: str = "$controller",
    target: str = "$target.0",
    ability_pair: str | None = None,
) -> dict[str, Any]:
    """Build the closed effect dict for an ETB opposing-hand exile trigger."""
    spec = EtbHandExileSpec(
        mode=mode,
        quality=quality,
        controller=controller,
        target=target,
        ability_pair=ability_pair or default_ability_pair(mode),
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
        "target": target,
    }


def ltb_hand_return_effect(
    *,
    controller: str = "$controller",
    ability_pair: str = PAIR_LINKED_TWO_TRIGGER,
) -> dict[str, Any]:
    """Build the closed effect dict for the linked LTB return-to-owner's-hand trigger."""
    if type(controller) is not str or not controller.strip():
        raise ValueError("LTB hand return controller must be a nonempty string")
    if type(ability_pair) is not str or not ability_pair.strip() or ability_pair != ability_pair.strip():
        raise ValueError("LTB hand return ability_pair must be a trimmed nonempty string")
    return {
        "op": RETURN_OPERATION,
        FIELD: VERSION,
        "controller": controller,
        "ability_pair": ability_pair,
    }


def parse_etb_hand_exile_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> EtbHandExileSpec:
    """Validate and decode one closed ETB opposing-hand exile effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("ETB hand exile effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EXILE_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("ETB hand exile effect has an invalid shape or version")
    spec = EtbHandExileSpec.from_dict(raw[SPEC_FIELD])
    if raw.get("target") != spec.target:
        raise ValueError("ETB hand exile effect target disagrees with spec target")
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("ETB hand exile controller does not match expected controller")
    return spec


def parse_ltb_hand_return_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> tuple[str, str]:
    """Validate and decode one closed LTB linked hand-return effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("LTB hand return effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_RETURN_EFFECT_KEYS
        or raw.get("op") != RETURN_OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("LTB hand return effect has an invalid shape or version")
    controller = raw["controller"]
    ability_pair = raw["ability_pair"]
    if type(controller) is not str or not controller.strip():
        raise ValueError("LTB hand return controller must be a nonempty string")
    if type(ability_pair) is not str or not ability_pair.strip() or ability_pair != ability_pair.strip():
        raise ValueError("LTB hand return ability_pair must be a trimmed nonempty string")
    if expected_controller is not None and controller != expected_controller:
        raise ValueError("LTB hand return controller does not match expected controller")
    return controller, ability_pair


def _target_schema_matches(target_schema: Any) -> bool:
    if not isinstance(target_schema, Mapping):
        return False
    return thaw_value(target_schema) == etb_hand_exile_target_schema()


def etb_hand_exile_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required capabilities when effects/target_schema match this owner."""
    if not _target_schema_matches(target_schema) or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        parse_etb_hand_exile_effect(effects[0], expected_controller="$controller")
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def ltb_hand_return_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required capabilities when effects/target_schema match the LTB return."""
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        parse_ltb_hand_return_effect(effects[0], expected_controller="$controller")
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def ltb_hand_return_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching LTB return program."""
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if not any(isinstance(e, Mapping) and e.get("op") == RETURN_OPERATION for e in effects):
        return ()
    if (
        getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or handlers
    ):
        raise ValueError("LTB hand return requires a plain triggered ability program")
    if (getattr(program, "event", None), getattr(program, "active_zone", None)) != (
        "permanent.leave.self",
        "battlefield",
    ):
        raise ValueError("LTB hand return requires a self-leave battlefield trigger")
    required = ltb_hand_return_node_capabilities(effects, getattr(program, "target_schema", None))
    if not required:
        raise ValueError("LTB hand return requires its exact untargeted leave-battlefield program")
    return required


def etb_hand_exile_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching ETB/LTB program."""
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if not contains_nested_key((effects, handlers), FIELD):
        return ()
    if (
        getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or handlers
    ):
        raise ValueError("ETB hand exile/return requires a plain triggered ability program")
    event = getattr(program, "event", None)
    active_zone = getattr(program, "active_zone", None)
    target_schema = getattr(program, "target_schema", None)
    if (event, active_zone) == ("permanent.enter.self", "battlefield"):
        required = etb_hand_exile_node_capabilities(effects, target_schema)
        if not required:
            raise ValueError("ETB hand exile requires its exact targeted battlefield entry program")
        return required
    if (event, active_zone) == ("permanent.leave.self", "battlefield"):
        required = ltb_hand_return_node_capabilities(effects, target_schema)
        if not required:
            raise ValueError("LTB hand return requires its exact untargeted leave-battlefield program")
        return required
    raise ValueError("ETB hand exile/return requires a self-entry or self-leave battlefield trigger")


def _card_types(host: Any, card: Any) -> set[str]:
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        raise ValueError("Effective card characteristics must be a mapping")
    type_line = str(data.get("type_line") or "")
    card_types = host._type_parts(type_line)[0]
    return {str(t).casefold() for t in card_types}


def card_matches_hand_exile_quality(host: Any, card: Any, quality: HandExileQuality) -> bool:
    """Return True if ``card`` satisfies ``quality`` using current effective characteristics."""
    if not card.is_card_object or card.face_down:
        return False
    types = _card_types(host, card)
    if quality is HandExileQuality.ANY_CARD:
        return True
    if quality is HandExileQuality.NONLAND:
        return "land" not in types
    if quality is HandExileQuality.NONCREATURE_NONLAND:
        return "creature" not in types and "land" not in types
    if quality is HandExileQuality.NONCREATURE:
        return "creature" not in types
    if quality is HandExileQuality.CREATURE:
        return "creature" in types
    raise ValueError(f"Unsupported hand exile quality: {quality!r}")


def _row_matches_hand_exile_quality(row: Any, quality: HandExileQuality) -> bool:
    if not row.physical_card or row.face_down:
        return False
    types = {str(t).casefold() for t in row.types}
    if quality is HandExileQuality.ANY_CARD:
        return True
    if quality is HandExileQuality.NONLAND:
        return "land" not in types
    if quality is HandExileQuality.NONCREATURE_NONLAND:
        return "creature" not in types and "land" not in types
    if quality is HandExileQuality.NONCREATURE:
        return "creature" not in types
    if quality is HandExileQuality.CREATURE:
        return "creature" in types
    raise ValueError(f"Unsupported hand exile quality: {quality!r}")


def _hand_cards(host: Any, owner: str) -> tuple[Any, ...]:
    player = host.state.players.get(owner)
    if player is None:
        return ()
    rows = []
    for oid in player.zones["hand"]:
        card = host.state.cards.get(oid)
        if card is not None and card.zone == "hand" and card.owner == owner:
            rows.append(card)
    rows.sort(key=lambda entry: (entry.ref, entry.object_id))
    return tuple(rows)


def _reveal_target_hand(host: Any, *, actor: str, target_player: str, cards: Sequence[Any], source_ref: str) -> tuple[str, ...]:
    """Publish only ``target_player``'s hand cards to all seats without touching other hands."""
    revealed_refs: list[str] = []
    seats = set(host.seats)
    changed_objects: list[str] = []
    for card in cards:
        if set(card.known_to) != seats:
            card.known_to = sorted(set(card.known_to).union(seats))
        revealed_refs.append(card.ref)
        changed_objects.append(card.object_id)
    host._log(
        actor,
        "hand.reveal",
        f"{target_player} revealed their hand.",
        {
            "player": target_player,
            "actor": actor,
            "source": source_ref,
            "cards": list(revealed_refs),
            "public": True,
        },
        changed_objects=changed_objects,
        changed_players=[target_player],
    )
    return tuple(revealed_refs)


def resolve_etb_hand_exile(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    target_player: str,
    source_identity: ContinuousObjectIdentity,
    selected_ref: str | None = None,
    stack_ref: str | None = None,
    reason: str = OPERATION,
    replacement_selections: Sequence[Any] = (),
) -> EtbHandExileResult:
    """Resolve one ETB opposing-hand reveal and exile trigger.

    Key rules invariants:
    - Target opponent legality is revalidated FIRST (CR 608.2b): if the target is
      no longer an active opponent, fizzle with zero reveals and zero movement.
    - CR 610.3 (SINGLE_DURATION): if ``source_identity`` is no longer on the
      battlefield when this resolves, DO NOT exile any card.
    - CR 607.2a (LINKED_TWO_TRIGGER): if ``source_identity`` already left the
      battlefield (and its LTB trigger already resolved), STILL reveal, choose,
      and exile the card — it remains exiled permanently.
    - Only ``target_player``'s hand is revealed; other opponents' hands remain
      strictly private.
    """
    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("ETB hand exile requires an active acting player")
    if not isinstance(source_identity, ContinuousObjectIdentity):
        raise GameRuleError("ETB hand exile requires a typed ContinuousObjectIdentity source")

    try:
        spec = parse_etb_hand_exile_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve ETB hand exile")

    # Step 1 (CR 608.2b): revalidate target opponent BEFORE revealing anything.
    if (
        type(target_player) is not str
        or not target_player
        or target_player == actor
        or target_player not in host.active_seats
    ):
        return EtbHandExileResult(
            actor=actor,
            target_player=str(target_player or ""),
            mode=spec.mode,
            quality=spec.quality,
            source_identity=source_identity,
            revealed_refs=(),
            exiled_ref=None,
            exiled_object_id=None,
            exiled_logical_object_id=None,
            skipped_source_left=False,
            fizzled=True,
            no_eligible=False,
            applied=False,
            permanent_exile=False,
        )

    source_remains = conditional_source_remains(source_identity, host.state.cards)
    source_ref = stack_ref or source_identity.object_id
    hand = _hand_cards(host, target_player)

    # Step 2 (CR 610.3 + Brain Maggot 2014-04-26 / Kitesail Freebooter 2020-06-23 rulings):
    # if source already left, reveal ONLY target opponent's hand and do NOT exile any card.
    if spec.mode is EtbHandExileMode.SINGLE_DURATION and not source_remains:
        revealed_refs = _reveal_target_hand(
            host,
            actor=actor,
            target_player=target_player,
            cards=hand,
            source_ref=source_ref,
        )
        return EtbHandExileResult(
            actor=actor,
            target_player=target_player,
            mode=spec.mode,
            quality=spec.quality,
            source_identity=source_identity,
            revealed_refs=revealed_refs,
            exiled_ref=None,
            exiled_object_id=None,
            exiled_logical_object_id=None,
            skipped_source_left=True,
            fizzled=False,
            no_eligible=False,
            applied=False,
            permanent_exile=False,
        )

    # Step 3: inspect target opponent's hand and validate choice BEFORE mutating state.
    eligible = tuple(card for card in hand if card_matches_hand_exile_quality(host, card, spec.quality))
    if not eligible:
        revealed_refs = _reveal_target_hand(
            host,
            actor=actor,
            target_player=target_player,
            cards=hand,
            source_ref=source_ref,
        )
        return EtbHandExileResult(
            actor=actor,
            target_player=target_player,
            mode=spec.mode,
            quality=spec.quality,
            source_identity=source_identity,
            revealed_refs=revealed_refs,
            exiled_ref=None,
            exiled_object_id=None,
            exiled_logical_object_id=None,
            skipped_source_left=False,
            fizzled=False,
            no_eligible=True,
            applied=False,
            permanent_exile=False,
        )

    by_ref = {card.ref: card for card in eligible}
    if type(selected_ref) is not str or selected_ref not in by_ref:
        raise GameRuleError("Choose one eligible revealed card from the target opponent's hand")
    chosen = by_ref[selected_ref]

    # Step 4: reveal only target opponent's hand, then exile via ZoneTransitionOwner.
    revealed_refs = _reveal_target_hand(
        host,
        actor=actor,
        target_player=target_player,
        cards=hand,
        source_ref=source_ref,
    )

    moved = ZoneTransitionOwner(host).move_card(
        chosen.object_id,
        "exile",
        reason=reason,
        replacement_selections=tuple(replacement_selections),
    )

    exiled_ref: str | None = None
    exiled_oid: str | None = None
    exiled_logical: str | None = None
    applied = False
    permanent_exile = False

    if moved.zone == "exile" and moved.is_card_object and not moved.is_token and not moved.is_spell_copy:
        exiled_ref = moved.ref
        exiled_oid = moved.object_id
        exiled_logical = moved.logical_object_id
        record_linked_ability_exile(
            host,
            source=source_identity,
            ability_pair=spec.ability_pair,
            objects=(ExiledObjectIdentity(moved.object_id, moved.ref, moved.logical_object_id),),
        )
        applied = True
        if spec.mode is EtbHandExileMode.LINKED_TWO_TRIGGER and not source_remains:
            permanent_exile = True

    return EtbHandExileResult(
        actor=actor,
        target_player=target_player,
        mode=spec.mode,
        quality=spec.quality,
        source_identity=source_identity,
        revealed_refs=revealed_refs,
        exiled_ref=exiled_ref,
        exiled_object_id=exiled_oid,
        exiled_logical_object_id=exiled_logical,
        skipped_source_left=False,
        fizzled=False,
        no_eligible=False,
        applied=applied,
        permanent_exile=permanent_exile,
    )


def _return_linked_to_owners_hand(
    host: Any,
    *,
    actor: str,
    source_identity: ContinuousObjectIdentity,
    ability_pair: str,
    reason: str,
    replacement_selections: Sequence[Any] = (),
) -> LtbHandReturnResult:
    snapshot = linked_exile_snapshot(host, source=source_identity, ability_pair=ability_pair)
    if not snapshot.objects:
        return LtbHandReturnResult(
            actor=actor,
            source_identity=source_identity,
            ability_pair=ability_pair,
            returned_refs=(),
            no_linked_exile=True,
            applied=False,
        )
    moves = tuple((identity.object_id, "hand") for identity in snapshot.objects)
    moved = ZoneTransitionOwner(host).move_cards_simultaneously(
        moves,
        reason=reason,
        replacement_selections=tuple(replacement_selections),
    )
    returned_refs = tuple(card.ref for card in moved)
    return LtbHandReturnResult(
        actor=actor,
        source_identity=source_identity,
        ability_pair=ability_pair,
        returned_refs=returned_refs,
        no_linked_exile=False,
        applied=bool(returned_refs),
    )


def resolve_ltb_linked_hand_return(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    source_identity: ContinuousObjectIdentity,
    reason: str = RETURN_OPERATION,
    replacement_selections: Sequence[Any] = (),
) -> LtbHandReturnResult:
    """Resolve a classic linked LTB trigger returning the exiled card to its owner's hand."""
    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("LTB hand return requires an active acting player")
    if not isinstance(source_identity, ContinuousObjectIdentity):
        raise GameRuleError("LTB hand return requires a typed ContinuousObjectIdentity source")
    try:
        controller, ability_pair = parse_ltb_hand_return_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc
    resolved_controller = actor if controller == "$controller" else controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve LTB hand return")
    return _return_linked_to_owners_hand(
        host,
        actor=actor,
        source_identity=source_identity,
        ability_pair=ability_pair,
        reason=reason,
        replacement_selections=replacement_selections,
    )


def resolve_single_duration_hand_departure(
    host: Any,
    *,
    actor: str,
    source_identity: ContinuousObjectIdentity,
    ability_pair: str = PAIR_SINGLE_DURATION,
    reason: str = RETURN_OPERATION,
    replacement_selections: Sequence[Any] = (),
) -> LtbHandReturnResult:
    """Return exiled cards when a CR 610.3 single-duration source leaves the battlefield."""
    if not isinstance(source_identity, ContinuousObjectIdentity):
        raise GameRuleError("Single-duration return requires a typed ContinuousObjectIdentity source")
    if conditional_source_remains(source_identity, host.state.cards):
        raise GameRuleError("Single-duration exile cannot return while the source remains on the battlefield")
    return _return_linked_to_owners_hand(
        host,
        actor=actor,
        source_identity=source_identity,
        ability_pair=ability_pair,
        reason=reason,
        replacement_selections=replacement_selections,
    )


def return_single_duration_hand_after_departures(
    host: Any,
    snapshots: Sequence[tuple[Any, Any]],
) -> tuple[LtbHandReturnResult, ...]:
    """Return CR 610.3 single-duration hand-exiled cards for committed battlefield departures."""
    if not snapshots:
        return ()
    results: list[LtbHandReturnResult] = []
    for card, departure in snapshots:
        if getattr(departure, "origin", None) != "battlefield":
            continue
        logical_id = getattr(departure, "logical_object_id", None)
        if type(logical_id) is not str or not logical_id:
            continue
        source_identity = ContinuousObjectIdentity(card.object_id, logical_id)
        if conditional_source_remains(source_identity, host.state.cards):
            continue
        try:
            snapshot = linked_exile_snapshot(
                host,
                source=source_identity,
                ability_pair=PAIR_SINGLE_DURATION,
            )
        except GameRuleError:
            continue
        if not snapshot.objects:
            continue
        actor = str(
            getattr(departure, "controller", None)
            or getattr(card, "controller", None)
            or getattr(card, "owner", "")
        )
        results.append(
            resolve_single_duration_hand_departure(
                host,
                actor=actor,
                source_identity=source_identity,
                ability_pair=PAIR_SINGLE_DURATION,
                reason=f"CR 610.3 single-duration departure return ({card.ref})",
            )
        )
    return tuple(results)


def _source_present_in_query(query: Any, source: ContinuousObjectIdentity) -> bool:
    return any(
        row.object_id == source.object_id and row.logical_object_id == source.logical_object_id
        for row in query.objects(zones=("battlefield",), include_phased_out=True)
    )


def _query_target_player(effect: Mapping[str, Any], context: Any) -> str:
    raw = effect.get("target")
    if type(raw) is str and raw and raw != "$target.0":
        return raw
    stack_item = getattr(context.query, "stack_object", None) or getattr(context.query, "stack_item", None)
    if callable(stack_item):
        view = stack_item(context.stack_ref)
        targets = getattr(view, "targets", ()) or () if view is not None else ()
        if len(targets) == 1 and type(targets[0]) is str and targets[0]:
            return targets[0]
    return ""


def prepare_etb_hand_exile(effect: Mapping[str, Any], context: Any) -> Any:
    """Offer a choice from the target opponent's revealed hand on resolution."""
    from ..semantic_choices.context import shared_host_from_context_29cd3880
    from ..semantic_choices.model import (
        ObjectChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    try:
        spec = parse_etb_hand_exile_effect(effect, expected_controller=None)
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if spec.controller != "$controller" and spec.controller != context.stack_controller:
        raise SemanticChoiceError("ETB hand exile controller does not match expected controller")
    if context.actor != context.stack_controller or context.actor not in context.query.active_seats:
        raise SemanticChoiceError("ETB hand exile requires its active stack controller")

    source_ctx = context.query.resolution_source
    if source_ctx is None or source_ctx.object_id is None or source_ctx.logical_object_id is None:
        raise SemanticChoiceError("ETB hand exile requires the original source identity")
    source_identity = ContinuousObjectIdentity(source_ctx.object_id, source_ctx.logical_object_id)

    target_player = _query_target_player(effect, context)
    if not target_player or target_player == context.actor or target_player not in context.query.active_seats:
        return automatic_preparation(
            continuation_effect=FrozenMap(dict(effect)),
            reason="Target opponent is no longer legal",
        )

    hand_rows = tuple(
        sorted(context.query.objects(zones=("hand",), owner=target_player), key=lambda row: row.ref)
    )
    host = shared_host_from_context_29cd3880(context)
    source_ref = context.stack_ref or source_identity.object_id

    def _reveal_only_intent() -> DomainEffectIntent:
        return DomainEffectIntent(
            actor=context.actor,
            operation=OPERATION,
            effect={
                "op": OPERATION,
                FIELD: VERSION,
                SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
                "target": effect["target"],
                "target_player": target_player,
                "selected_ref": None,
                "source_object_id": source_identity.object_id,
                "source_logical_object_id": source_identity.logical_object_id,
                "stack_ref": context.stack_ref,
            },
            reason=context.stack_label,
        )

    if spec.mode is EtbHandExileMode.SINGLE_DURATION and not _source_present_in_query(context.query, source_identity):
        if host is not None:
            _reveal_target_hand(
                host,
                actor=context.actor,
                target_player=target_player,
                cards=_hand_cards(host, target_player),
                source_ref=source_ref,
            )
            return automatic_preparation(
                continuation_effect=FrozenMap(dict(effect)),
                reason="Source left the battlefield before single-duration exile",
            )
        return automatic_preparation(
            continuation_effect=FrozenMap(dict(effect)),
            intent=_reveal_only_intent(),
            reason="Source left the battlefield before single-duration exile",
        )

    legal = tuple(row for row in hand_rows if _row_matches_hand_exile_quality(row, spec.quality))
    if not legal:
        if host is not None:
            _reveal_target_hand(
                host,
                actor=context.actor,
                target_player=target_player,
                cards=_hand_cards(host, target_player),
                source_ref=source_ref,
            )
            return automatic_preparation(
                continuation_effect=FrozenMap(dict(effect)),
                reason="Target opponent revealed no eligible card to exile",
            )
        return automatic_preparation(
            continuation_effect=FrozenMap(dict(effect)),
            intent=_reveal_only_intent(),
            reason="Target opponent revealed no eligible card to exile",
        )

    if host is not None:
        _reveal_target_hand(
            host,
            actor=context.actor,
            target_player=target_player,
            cards=_hand_cards(host, target_player),
            source_ref=source_ref,
        )

    return requested_preparation(
        prompt="Choose an eligible revealed card from the target opponent's hand to exile.",
        choice=ObjectChoice(
            field_name="cards",
            legal_refs=tuple(row.ref for row in legal),
            zones=("hand",),
            minimum=1,
            maximum=1,
            optional=False,
            visibility="public",
            owner_relation="opponent",
        ),
        public_context=FrozenMap({
            "stack": context.stack_ref,
            "operation": OPERATION,
            "target_player": target_player,
            "objects": [{"id": row.ref, "name": row.printed_name, "owner": row.owner} for row in hand_rows],
            "revealed_refs": [row.ref for row in hand_rows],
            "legal_refs": [row.ref for row in legal],
        }),
        continuation_effect=FrozenMap({
            **dict(effect),
            "_choice_actor": context.actor,
            "_target_player": target_player,
            "_stack_label": context.stack_label,
            "_source_object_id": source_identity.object_id,
            "_source_logical_object_id": source_identity.logical_object_id,
            "_hand_incarnations": {row.ref: row.logical_object_id for row in hand_rows},
        }),
    )


def complete_etb_hand_exile(
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the chosen card and emit the atomic domain resolution intent."""
    from ..semantic_choices.model import SemanticChoiceCompletion, SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    effect = continuation.effect
    if set(effect) != _CONTINUATION_KEYS:
        raise SemanticChoiceError("ETB hand exile continuation is malformed")
    actor = effect["_choice_actor"]
    target_player = effect["_target_player"]
    if actor != continuation.semantic_frame.controller or actor not in query.active_seats:
        raise SemanticChoiceError("ETB hand exile actor is no longer active or controlling")
    if target_player == actor or target_player not in query.active_seats:
        return SemanticChoiceCompletion()

    try:
        spec = parse_etb_hand_exile_effect(
            {
                "op": effect["op"],
                FIELD: effect[FIELD],
                SPEC_FIELD: effect[SPEC_FIELD],
                "target": effect["target"],
            },
            expected_controller=None,
        )
        if spec.controller != "$controller" and spec.controller != continuation.semantic_frame.controller:
            raise SemanticChoiceError("ETB hand exile controller does not match expected controller")
        source_identity = ContinuousObjectIdentity(
            effect["_source_object_id"],
            effect["_source_logical_object_id"],
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc

    if spec.mode is EtbHandExileMode.SINGLE_DURATION and not _source_present_in_query(query, source_identity):
        domain_effect = {
            "op": OPERATION,
            FIELD: VERSION,
            SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
            "target": effect["target"],
            "target_player": target_player,
            "selected_ref": None,
            "source_object_id": source_identity.object_id,
            "source_logical_object_id": source_identity.logical_object_id,
        }
        return intent_completion(
            intent=DomainEffectIntent(
                actor=actor,
                operation=OPERATION,
                effect=domain_effect,
                reason=effect["_stack_label"],
            ),
        )

    hand_rows = tuple(
        sorted(query.objects(zones=("hand",), owner=target_player), key=lambda row: row.ref)
    )
    if {row.ref: row.logical_object_id for row in hand_rows} != dict(effect["_hand_incarnations"]):
        raise SemanticChoiceError("Target opponent's hand incarnations changed")

    refs = response.get("cards")
    if not isinstance(refs, (list, tuple)) or len(refs) != 1 or type(refs[0]) is not str or not refs[0]:
        raise SemanticChoiceError("Choose exactly one eligible revealed card")
    legal_refs = {row.ref for row in hand_rows if _row_matches_hand_exile_quality(row, spec.quality)}
    if refs[0] not in legal_refs:
        raise SemanticChoiceError("Chosen card is not eligible to exile")

    domain_effect = {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
        "target": effect["target"],
        "target_player": target_player,
        "selected_ref": refs[0],
        "source_object_id": source_identity.object_id,
        "source_logical_object_id": source_identity.logical_object_id,
    }
    return intent_completion(
        intent=DomainEffectIntent(
            actor=actor,
            operation=OPERATION,
            effect=domain_effect,
            reason=effect["_stack_label"],
        ),
    )


__all__ = [
    "DEPENDENCIES",
    "EtbHandExileMode",
    "EtbHandExileResult",
    "EtbHandExileSpec",
    "FIELD",
    "HandExileQuality",
    "LtbHandReturnResult",
    "MECHANIC",
    "OPERATION",
    "PAIR_LINKED_TWO_TRIGGER",
    "PAIR_SINGLE_DURATION",
    "RETURN_OPERATION",
    "SPEC_FIELD",
    "TEMPLATE_LINKED_EXILE",
    "TEMPLATE_LINKED_RETURN",
    "TEMPLATE_SINGLE_DURATION",
    "VERSION",
    "card_matches_hand_exile_quality",
    "complete_etb_hand_exile",
    "default_ability_pair",
    "etb_hand_exile_effect",
    "etb_hand_exile_node_capabilities",
    "etb_hand_exile_runtime_dependencies",
    "etb_hand_exile_target_schema",
    "hand_card_predicate_for_quality",
    "ltb_hand_return_effect",
    "ltb_hand_return_node_capabilities",
    "ltb_hand_return_runtime_dependencies",
    "parse_etb_hand_exile_effect",
    "parse_ltb_hand_return_effect",
    "prepare_etb_hand_exile",
    "resolve_etb_hand_exile",
    "resolve_ltb_linked_hand_return",
    "resolve_single_duration_hand_departure",
]
