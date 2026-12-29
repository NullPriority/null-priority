"""Neutral runtime and capability owner for optional colored-hand reveal target shrink.

CR 115.1, 400.7, 603.5, 608.2b, 608.2c, 608.2h, 611.2, 613.4c, 701.20a, 701.20b:
"When this creature enters, you may reveal X <color> cards in your hand.
If you do, target creature gets -X/-X until end of turn."
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from ..target_protection import TargetProtectionVerdict
from .effect_shape_walkers import contains_nested_key


FIELD = "colored_hand_reveal_shrink_version"
VERSION = 1
SPEC_FIELD = "colored_hand_reveal_shrink"
OPERATION = "colored_hand_reveal_shrink"
CAPABILITY = "hand.reveal.colored_count_trigger_shrink"
MECHANIC = "colored-hand-reveal-shrink"
TEMPLATE = "optional-colored-hand-reveal-target-shrink-v1"

COLOR_LETTERS: Mapping[str, str] = FrozenMap({
    "white": "W",
    "blue": "U",
    "black": "B",
    "red": "R",
    "green": "G",
})
VALID_COLORS = ("W", "U", "B", "R", "G")

DEPENDENCIES = (
    CAPABILITY,
    "hand.reveal.colored_count_result",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "target.revalidate_resolution",
)

_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD, "card"})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "color", "power_coeff", "toughness_coeff", "optional"})
_CONTINUATION_KEYS = frozenset({
    "op",
    FIELD,
    SPEC_FIELD,
    "card",
    "_choice_actor",
    "_stack_label",
    "_source_ref",
    "_target_ref",
    "_target_object_id",
    "_target_logical_object_id",
    "_hand_incarnations",
})


def colored_hand_reveal_shrink_target_schema() -> dict[str, Any]:
    """Return the canonical closed single-creature target schema."""
    return {
        "zones": ["battlefield"],
        "categories": ["permanent"],
        "count": 1,
        "types_any": ["creature"],
    }


@dataclass(frozen=True, slots=True)
class ColoredHandRevealShrinkSpec:
    """Closed specification for optional colored-hand reveal with Layer 7c -X/-X until EOT."""

    color: str
    controller: str = "$controller"
    power_coeff: int = -1
    toughness_coeff: int = -1
    optional: bool = True

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Colored hand reveal shrink controller must be a nonempty string")
        if type(self.color) is not str or self.color not in VALID_COLORS:
            raise ValueError(f"Unsupported color for colored hand reveal shrink: {self.color!r}")
        if (
            type(self.power_coeff) is not int
            or type(self.toughness_coeff) is not int
            or self.power_coeff != -1
            or self.toughness_coeff != -1
        ):
            raise ValueError("Colored hand reveal shrink requires exact -1/-1 coefficients")
        if type(self.optional) is not bool or self.optional is not True:
            raise ValueError("Colored hand reveal shrink requires optional=True")

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "color": self.color,
            "power_coeff": self.power_coeff,
            "toughness_coeff": self.toughness_coeff,
            "optional": self.optional,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> ColoredHandRevealShrinkSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Colored hand reveal shrink spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Colored hand reveal shrink spec has invalid keys")
        return cls(
            color=data["color"],
            controller=data["controller"],
            power_coeff=data["power_coeff"],
            toughness_coeff=data["toughness_coeff"],
            optional=data["optional"],
        )


@dataclass(frozen=True, slots=True)
class ColoredHandRevealShrinkResult:
    """Committed outcome of resolving one colored-hand reveal shrink trigger."""

    actor: str
    color: str
    target_ref: str | None
    target_object_id: str | None
    target_logical_object_id: str | None
    revealed_refs: tuple[str, ...]
    revealed_count: int
    power_delta: int
    toughness_delta: int
    declined: bool
    fizzled: bool
    no_eligible: bool
    applied: bool


def colored_hand_reveal_shrink_effect(
    *,
    color: str,
    controller: str = "$controller",
    power_coeff: int = -1,
    toughness_coeff: int = -1,
    optional: bool = True,
) -> dict[str, Any]:
    """Build the closed effect dict for an optional colored-hand reveal shrink instruction."""
    spec = ColoredHandRevealShrinkSpec(
        color=color,
        controller=controller,
        power_coeff=power_coeff,
        toughness_coeff=toughness_coeff,
        optional=optional,
    )
    return {
        "op": "choose_objects",
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
        "card": "$target.0",
    }


def parse_colored_hand_reveal_shrink_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
) -> ColoredHandRevealShrinkSpec:
    """Validate and decode one closed colored-hand reveal shrink effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Colored hand reveal shrink effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != "choose_objects"
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
        or raw.get("card") != "$target.0"
    ):
        raise ValueError("Colored hand reveal shrink effect has an invalid shape or version")
    spec = ColoredHandRevealShrinkSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("Colored hand reveal shrink controller does not match expected controller")
    return spec


def _target_schema_matches(target_schema: Any) -> bool:
    if not isinstance(target_schema, Mapping):
        return False
    return thaw_value(target_schema) == colored_hand_reveal_shrink_target_schema()


def colored_hand_reveal_shrink_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required capabilities when effects/target_schema match this owner exactly."""
    if not _target_schema_matches(target_schema) or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        parse_colored_hand_reveal_shrink_effect(effects[0], expected_controller="$controller")
    except (TypeError, ValueError, KeyError):
        return ()
    return DEPENDENCIES


def _program_shape_valid(program: Any) -> bool:
    if (
        getattr(program, "cost_schema", None) is not None
        or getattr(program, "trigger_limit", None) is not None
        or getattr(program, "handlers", ())
    ):
        return False
    return (
        getattr(program, "event", None) == "permanent.enter.self"
        and getattr(program, "active_zone", None) == "battlefield"
        and _target_schema_matches(getattr(program, "target_schema", None))
    )


def colored_hand_reveal_shrink_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    deps = getattr(program, "capability_dependencies", ()) or ()
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if CAPABILITY not in deps and not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = colored_hand_reveal_shrink_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "Colored hand reveal shrink requires its exact targeted battlefield entry trigger program"
        )
    return required


def _card_effective_types(host: Any, card: Any) -> set[str]:
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        raise ValueError("Effective card characteristics must be a mapping")
    type_line = str(data.get("type_line") or "")
    card_types = host._type_parts(type_line)[0]
    return {str(t).casefold() for t in card_types}


def _card_matches_color(host: Any, card: Any, color: str) -> bool:
    if not card.is_card_object or card.face_down:
        return False
    data = host._effective_card_data(card)
    colors = data.get("colors") or ()
    return color in colors


def eligible_colored_hand_cards(
    host: Any,
    *,
    actor: str,
    color: str,
) -> tuple[Any, ...]:
    """Return current cards in ``actor``'s hand matching ``color`` (including multicolor)."""
    if type(actor) is not str or actor not in host.active_seats:
        return ()
    if color not in VALID_COLORS:
        return ()
    player = host.state.players.get(actor)
    if player is None:
        return ()
    matches: list[Any] = []
    for oid in player.zones["hand"]:
        card = host.state.cards.get(oid)
        if card is None or card.zone != "hand" or card.owner != actor:
            continue
        if _card_matches_color(host, card, color):
            matches.append(card)
    matches.sort(key=lambda entry: (entry.ref, entry.object_id))
    return tuple(matches)


def _find_target_card(
    host: Any,
    *,
    target_ref: str | None,
    target_object_id: str | None,
    target_logical_object_id: str | None,
) -> Any | None:
    if target_object_id is not None:
        card = host.state.cards.get(target_object_id)
        if card is None:
            return None
        if target_logical_object_id is not None and card.logical_object_id != target_logical_object_id:
            return None
        if target_ref is not None and card.ref != target_ref:
            return None
        return card
    if not target_ref:
        return None
    for card in host.state.cards.values():
        if card.ref == target_ref:
            if target_logical_object_id is not None and card.logical_object_id != target_logical_object_id:
                return None
            return card
    return None


def revalidate_shrink_target(
    host: Any,
    *,
    actor: str,
    target_ref: str | None,
    target_object_id: str | None = None,
    target_logical_object_id: str | None = None,
    source_ref: str | None = None,
    stack_item: Any | None = None,
) -> Any | None:
    """CR 608.2b: revalidate the chosen target creature before offering any private reveal."""
    from ..target_protection_engine_adapter import target_protection_verdict_for_row

    card = _find_target_card(
        host,
        target_ref=target_ref,
        target_object_id=target_object_id,
        target_logical_object_id=target_logical_object_id,
    )
    if card is None or card.zone != "battlefield" or card.phased_out:
        return None
    try:
        if "creature" not in _card_effective_types(host, card):
            return None
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    row = {
        "category": "permanent",
        "zone": "battlefield",
        "card": card,
        "ref": card.ref,
        "controller": card.controller,
    }
    verdict = target_protection_verdict_for_row(
        host,
        acting_controller=actor,
        row=row,
        source_ref=source_ref,
        acting_source=stack_item,
    )
    if verdict is not TargetProtectionVerdict.ALLOWED:
        return None
    return card


def _validate_selected_refs(selected_refs: Any) -> tuple[str, ...]:
    if not isinstance(selected_refs, (list, tuple)):
        raise ValueError("Selected hand cards must be a list or tuple of refs")
    refs = tuple(selected_refs)
    if any(type(ref) is not str or not ref for ref in refs):
        raise ValueError("Selected hand card refs must be nonempty strings")
    if len(set(refs)) != len(refs):
        raise ValueError("Selected hand card refs must be distinct")
    return refs


def resolve_colored_hand_reveal_shrink(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    selected_refs: Sequence[str] = (),
    target_ref: str | None = None,
    target_object_id: str | None = None,
    target_logical_object_id: str | None = None,
    source_card: Any | None = None,
    source_ref: str | None = None,
    reason: str = OPERATION,
    stack_item: Any | None = None,
) -> ColoredHandRevealShrinkResult:
    """Resolve one optional colored-hand reveal shrink trigger atomically.

    Guarantees:
    - Wrong actor, malformed spec, or invalid selection structure fail closed with
      ``GameRuleError`` BEFORE any mutation.
    - Target legality is revalidated FIRST (CR 608.2b): if the target left the
      battlefield, changed incarnation, stopped being a creature, or gained
      hexproof/shroud/protection, the ability fizzles and NO cards are revealed.
    - Declining or selecting X=0 reveals nothing and applies no stat modification
      or events.
    - Wrong-color, non-hand, foreign, duplicate, or stale selections raise
      ``GameRuleError`` BEFORE revealing any card or modifying stats.
    - All selected cards are revealed via canonical ``commit_colored_hand_reveal``
      (unrevealed hand cards stay strictly private).
    - Layer 7c ``-X/-X`` until end of turn is applied immediately via canonical
      ``_apply_modify_stats_until_end_of_turn`` with no priority window between
      reveal and stat modification.
    """
    from ..effect_runtime.hand_inspection import commit_colored_hand_reveal
    from ..effect_runtime.temporary_characteristic_effects import _apply_modify_stats_until_end_of_turn
    from ..errors import GameRuleError
    from ..semantic_runtime.colored_hand_reveal import RevealColoredHandCardsIntent

    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Colored hand reveal shrink requires an active acting player")

    try:
        spec = parse_colored_hand_reveal_shrink_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    resolved_controller = actor if spec.controller == "$controller" else spec.controller
    if resolved_controller != actor:
        raise GameRuleError("Only the controlling player may resolve colored hand reveal shrink")
    if stack_item is not None and getattr(stack_item, "controller", None) != actor:
        raise GameRuleError("Acting player does not control the resolving ability")

    effective_source_ref = (
        source_ref
        if source_ref is not None
        else (getattr(source_card, "ref", None) or getattr(stack_item, "ref", None) or "source:unknown")
    )

    resolved_target_ref = target_ref
    if resolved_target_ref is None and stack_item is not None:
        stack_targets = getattr(stack_item, "targets", ()) or ()
        if len(stack_targets) == 1 and type(stack_targets[0]) is str and stack_targets[0]:
            resolved_target_ref = stack_targets[0]
    if resolved_target_ref is None and target_object_id is None:
        raise GameRuleError("Colored hand reveal shrink requires a target creature identity")

    # Step 1 (CR 608.2b): revalidate target BEFORE revealing anything.
    target = revalidate_shrink_target(
        host,
        actor=actor,
        target_ref=resolved_target_ref,
        target_object_id=target_object_id,
        target_logical_object_id=target_logical_object_id,
        source_ref=effective_source_ref,
        stack_item=stack_item,
    )
    if target is None:
        return ColoredHandRevealShrinkResult(
            actor=actor,
            color=spec.color,
            target_ref=resolved_target_ref,
            target_object_id=target_object_id,
            target_logical_object_id=target_logical_object_id,
            revealed_refs=(),
            revealed_count=0,
            power_delta=0,
            toughness_delta=0,
            declined=False,
            fizzled=True,
            no_eligible=False,
            applied=False,
        )

    # Step 2: validate selection structure BEFORE checking/mutating state.
    try:
        refs = _validate_selected_refs(selected_refs)
    except ValueError as exc:
        raise GameRuleError(str(exc)) from exc

    eligible = eligible_colored_hand_cards(host, actor=actor, color=spec.color)
    if not refs:
        return ColoredHandRevealShrinkResult(
            actor=actor,
            color=spec.color,
            target_ref=target.ref,
            target_object_id=target.object_id,
            target_logical_object_id=target.logical_object_id,
            revealed_refs=(),
            revealed_count=0,
            power_delta=0,
            toughness_delta=0,
            declined=bool(eligible),
            fizzled=False,
            no_eligible=not eligible,
            applied=False,
        )

    by_ref = {card.ref: card for card in eligible}
    if any(ref not in by_ref for ref in refs):
        raise GameRuleError("Selected card is not a matching colored card in the actor's hand")

    snapshots = tuple(
        FrozenMap({
            "object_id": by_ref[ref].object_id,
            "logical_object_id": by_ref[ref].logical_object_id,
            "ref": by_ref[ref].ref,
            "player": actor,
            "name": by_ref[ref].printed_name,
        })
        for ref in refs
    )

    # Step 3: reveal validated cards atomically via canonical reveal owner.
    try:
        intent = RevealColoredHandCardsIntent(
            actor=actor,
            source_ref=effective_source_ref,
            color=spec.color,
            snapshots=snapshots,
        )
    except (TypeError, ValueError) as exc:
        raise GameRuleError(str(exc)) from exc

    revealed_refs = commit_colored_hand_reveal(host, intent)

    # Step 4: apply Layer 7c -X/-X until end of turn immediately (no priority window).
    count = len(revealed_refs)
    power_delta = spec.power_coeff * count
    toughness_delta = spec.toughness_coeff * count
    _apply_modify_stats_until_end_of_turn(
        host,
        {
            "op": "modify_stats_until_end_of_turn",
            "card": target.ref,
            "power": power_delta,
            "toughness": toughness_delta,
        },
        actor=actor,
        operation="modify_stats_until_end_of_turn",
        reason=reason,
    )

    return ColoredHandRevealShrinkResult(
        actor=actor,
        color=spec.color,
        target_ref=target.ref,
        target_object_id=target.object_id,
        target_logical_object_id=target.logical_object_id,
        revealed_refs=revealed_refs,
        revealed_count=count,
        power_delta=power_delta,
        toughness_delta=toughness_delta,
        declined=False,
        fizzled=False,
        no_eligible=False,
        applied=True,
    )


def _matching_query_hand_rows(query: Any, *, actor: str, color: str) -> tuple[tuple[Any, ...], tuple[Any, ...]]:
    rows = tuple(sorted(query.objects(zones=("hand",), owner=actor), key=lambda row: row.ref))
    return rows, tuple(
        row
        for row in rows
        if row.physical_card and not row.token and row.known_to_actor and color in row.colors
    )


def _query_target_creature(query: Any, *, target_ref: str) -> Any | None:
    if type(target_ref) is not str or not target_ref:
        return None
    for row in query.objects(zones=("battlefield",)):
        if row.ref == target_ref and "creature" in {str(t).casefold() for t in row.types}:
            return row
    return None


def _resolve_prepare_target_ref(effect: Mapping[str, Any], context: Any) -> str:
    raw_card = effect.get("card")
    if type(raw_card) is str and raw_card and raw_card != "$target.0":
        return raw_card
    stack_item = getattr(context.query, "stack_item", None)
    if callable(stack_item):
        view = stack_item(context.stack_ref)
        targets = getattr(view, "targets", ()) or () if view is not None else ()
        if len(targets) == 1 and type(targets[0]) is str and targets[0]:
            return targets[0]
    return ""


def prepare_colored_hand_reveal_shrink(effect: Mapping[str, Any], context: Any) -> Any:
    """Offer the actor-private colored hand choice on resolution only when target is legal."""
    from ..semantic_choices.model import (
        ObjectChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    try:
        raw_card = effect.get("card")
        normalized = dict(effect)
        if type(raw_card) is str and raw_card and raw_card != "$target.0":
            normalized["card"] = "$target.0"
        spec = parse_colored_hand_reveal_shrink_effect(normalized, expected_controller="$controller")
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    if context.actor != context.stack_controller or context.actor not in context.query.active_seats:
        raise SemanticChoiceError("Colored hand reveal shrink requires its active stack controller")

    target_ref = _resolve_prepare_target_ref(effect, context)
    target_row = _query_target_creature(context.query, target_ref=target_ref)
    if target_row is None:
        return automatic_preparation(
            continuation_effect=FrozenMap(dict(normalized)),
            reason="Target creature is no longer legal",
        )

    all_rows, legal = _matching_query_hand_rows(context.query, actor=context.actor, color=spec.color)
    if not legal:
        return automatic_preparation(
            continuation_effect=FrozenMap(dict(normalized)),
            reason="No matching colored card in hand to reveal",
        )

    source_ref = context.source_ref or context.card_ref or context.stack_ref
    return requested_preparation(
        prompt="Choose any number of matching cards in your hand to reveal.",
        choice=ObjectChoice(
            field_name="cards",
            legal_refs=tuple(row.ref for row in legal),
            zones=("hand",),
            minimum=0,
            maximum=len(legal),
            optional=True,
            visibility="actor_private",
            owner_relation="actor",
        ),
        public_context=FrozenMap({
            "stack": context.stack_ref,
            "operation": OPERATION,
            "objects": [{"id": row.ref, "name": row.printed_name} for row in legal],
        }),
        continuation_effect=FrozenMap({
            **dict(normalized),
            "_choice_actor": context.actor,
            "_stack_label": context.stack_label,
            "_source_ref": source_ref,
            "_target_ref": target_row.ref,
            "_target_object_id": target_row.object_id,
            "_target_logical_object_id": target_row.logical_object_id,
            "_hand_incarnations": {row.ref: row.logical_object_id for row in all_rows},
        }),
    )


def complete_colored_hand_reveal_shrink(
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the actor's private selection and emit the atomic domain resolution intent."""
    from ..semantic_choices.model import SemanticChoiceCompletion, SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    effect = continuation.effect
    if set(effect) != _CONTINUATION_KEYS:
        raise SemanticChoiceError("Colored hand reveal shrink continuation is malformed")
    actor = effect["_choice_actor"]
    if actor != continuation.semantic_frame.controller or actor not in query.active_seats:
        raise SemanticChoiceError("Colored hand reveal shrink actor is no longer active or controlling")
    try:
        spec = parse_colored_hand_reveal_shrink_effect(
            {
                "op": effect["op"],
                FIELD: effect[FIELD],
                SPEC_FIELD: effect[SPEC_FIELD],
                "card": effect["card"],
            },
            expected_controller="$controller",
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc

    target_row = _query_target_creature(query, target_ref=effect["_target_ref"])
    if (
        target_row is None
        or target_row.object_id != effect["_target_object_id"]
        or target_row.logical_object_id != effect["_target_logical_object_id"]
    ):
        # CR 608.2b: if the target changed incarnation or left, reveal nothing.
        return SemanticChoiceCompletion()

    all_rows, legal = _matching_query_hand_rows(query, actor=actor, color=spec.color)
    if {row.ref: row.logical_object_id for row in all_rows} != dict(effect["_hand_incarnations"]):
        raise SemanticChoiceError("Colored hand reveal shrink hand incarnations changed")

    try:
        refs = _validate_selected_refs(response.get("cards", ()))
    except ValueError as exc:
        raise SemanticChoiceError(str(exc)) from exc

    legal_refs = {row.ref for row in legal}
    if any(ref not in legal_refs for ref in refs):
        raise SemanticChoiceError("Choose distinct current matching colored cards in your hand")

    if not refs:
        return SemanticChoiceCompletion()

    domain_effect = {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
        "selected_refs": list(refs),
        "target_ref": effect["_target_ref"],
        "target_object_id": effect["_target_object_id"],
        "target_logical_object_id": effect["_target_logical_object_id"],
        "source_ref": effect["_source_ref"],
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
    "CAPABILITY",
    "COLOR_LETTERS",
    "ColoredHandRevealShrinkResult",
    "ColoredHandRevealShrinkSpec",
    "DEPENDENCIES",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "SPEC_FIELD",
    "TEMPLATE",
    "VALID_COLORS",
    "VERSION",
    "colored_hand_reveal_shrink_effect",
    "colored_hand_reveal_shrink_node_capabilities",
    "colored_hand_reveal_shrink_runtime_dependencies",
    "colored_hand_reveal_shrink_target_schema",
    "complete_colored_hand_reveal_shrink",
    "eligible_colored_hand_cards",
    "parse_colored_hand_reveal_shrink_effect",
    "prepare_colored_hand_reveal_shrink",
    "resolve_colored_hand_reveal_shrink",
    "revalidate_shrink_target",
]
