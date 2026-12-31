"""Neutral runtime and capability helper for combat-damage dynamic punisher sacrifices.

CR 118.12, 118.12a, 119.3, 400.7, 510.3a, 603.2, 608.2c, 614.6, 701.17a:
"Whenever this creature deals combat damage to a player, that player loses life equal
to the number of creatures they control unless they sacrifice a creature of their choice."
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key
from .event_player_targets import is_source_combat_damage_player_binding


FIELD = "dynamic_punisher_sacrifice_version"
VERSION = 1
SPEC_FIELD = "dynamic_punisher_sacrifice"
OPERATION = "dynamic_punisher_sacrifice"
CAPABILITY = "trigger.combat_damage.player_dynamic_punisher_sacrifice"
MECHANIC = "dynamic-punisher-sacrifice"
TEMPLATE = "combat-damage-dynamic-punisher-sacrifice-v1"

DEPENDENCIES = (
    CAPABILITY,
    "choice.affected_player.fixed_sacrifice",
    "life.change.effect",
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
    "zone.change.destination_replacement",
)

SUPPORTED_PERMANENT_TYPES: tuple[str, ...] = (
    "creature",
    "artifact",
    "enchantment",
    "land",
    "permanent",
    "planeswalker",
)
_SUPPORTED_PERMANENT_TYPE_SET = frozenset(SUPPORTED_PERMANENT_TYPES)
_ALLOWED_EFFECT_KEYS = frozenset({"op", FIELD, SPEC_FIELD})
_ALLOWED_SPEC_KEYS = frozenset({"controller", "affected_player", "permanent_type"})


@dataclass(frozen=True, slots=True)
class DynamicPunisherSacrificeSpec:
    """Closed specification for a damaged-player sacrifice-unless-dynamic-life-loss trigger."""

    controller: str = "$controller"
    affected_player: str = "$context.target"
    permanent_type: str = "creature"

    def __post_init__(self) -> None:
        if type(self.controller) is not str or not self.controller.strip():
            raise ValueError("Dynamic punisher sacrifice controller must be a nonempty string")
        if type(self.affected_player) is not str or not self.affected_player.strip():
            raise ValueError("Dynamic punisher sacrifice affected_player must be a nonempty string")
        if type(self.permanent_type) is not str or self.permanent_type not in _SUPPORTED_PERMANENT_TYPE_SET:
            raise ValueError(
                f"Unsupported permanent type for dynamic punisher sacrifice: {self.permanent_type!r}"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "controller": self.controller,
            "affected_player": self.affected_player,
            "permanent_type": self.permanent_type,
        }

    @classmethod
    def from_dict(cls, raw: Any) -> DynamicPunisherSacrificeSpec:
        if not isinstance(raw, Mapping):
            raise ValueError("Dynamic punisher sacrifice spec must be a mapping")
        data = thaw_value(raw)
        if not isinstance(data, Mapping) or set(data) != _ALLOWED_SPEC_KEYS:
            raise ValueError("Dynamic punisher sacrifice spec has invalid keys")
        return cls(
            controller=data["controller"],
            affected_player=data["affected_player"],
            permanent_type=data["permanent_type"],
        )


@dataclass(frozen=True, slots=True)
class DynamicPunisherSacrificeResult:
    """Committed outcome of resolving one dynamic punisher sacrifice trigger."""

    affected_player: str
    permanent_count_at_resolution: int
    eligible_count: int
    sacrificed_ref: str | None
    sacrificed_object_id: str | None
    sacrificed_logical_object_id: str | None
    sacrificed: bool
    declined: bool
    no_eligible: bool
    life_loss_requested: int
    life_lost: int


def dynamic_punisher_sacrifice_effect(
    *,
    controller: str = "$controller",
    affected_player: str = "$context.target",
    permanent_type: str = "creature",
) -> dict[str, Any]:
    """Build the closed effect dict for a combat-damage dynamic punisher sacrifice."""
    spec = DynamicPunisherSacrificeSpec(
        controller=controller,
        affected_player=affected_player,
        permanent_type=permanent_type,
    )
    return {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: spec.to_dict(),
    }


def parse_dynamic_punisher_sacrifice_effect(
    effect: Any,
    *,
    expected_controller: str | None = None,
    expected_affected_player: str | None = None,
) -> DynamicPunisherSacrificeSpec:
    """Validate and decode one closed dynamic punisher sacrifice effect dict."""
    if not isinstance(effect, Mapping):
        raise ValueError("Dynamic punisher sacrifice effect must be a mapping")
    raw = thaw_value(effect)
    if (
        not isinstance(raw, Mapping)
        or set(raw) != _ALLOWED_EFFECT_KEYS
        or raw.get("op") != OPERATION
        or type(raw.get(FIELD)) is not int
        or raw.get(FIELD) != VERSION
    ):
        raise ValueError("Dynamic punisher sacrifice effect has an invalid shape or version")
    spec = DynamicPunisherSacrificeSpec.from_dict(raw[SPEC_FIELD])
    if expected_controller is not None and spec.controller != expected_controller:
        raise ValueError("Dynamic punisher sacrifice controller does not match expected controller")
    if expected_affected_player is not None and spec.affected_player != expected_affected_player:
        raise ValueError("Dynamic punisher sacrifice affected player does not match expected target")
    return spec


def dynamic_punisher_sacrifice_node_capabilities(
    effects: Any,
    target_schema: Any,
) -> tuple[str, ...]:
    """Return required capabilities when effects/schema match this owner exactly."""
    if target_schema is not None or not isinstance(effects, (list, tuple)) or len(effects) != 1:
        return ()
    try:
        parse_dynamic_punisher_sacrifice_effect(
            effects[0],
            expected_controller="$controller",
            expected_affected_player="$context.target",
        )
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
    event_condition = getattr(program, "event_condition", None)
    return (
        active_zone == "battlefield"
        and is_source_combat_damage_player_binding(event, event_condition)
    )


def dynamic_punisher_sacrifice_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate and return required runtime capabilities for a matching program."""
    deps = getattr(program, "capability_dependencies", ()) or ()
    effects = getattr(program, "effects", ()) or ()
    handlers = getattr(program, "handlers", ()) or ()
    if CAPABILITY not in deps and not contains_nested_key((effects, handlers), FIELD):
        return ()
    required = dynamic_punisher_sacrifice_node_capabilities(
        effects,
        getattr(program, "target_schema", None),
    )
    if not required or not _program_shape_valid(program):
        raise ValueError(
            "Dynamic punisher sacrifice requires its exact untargeted battlefield "
            "source combat damage to player trigger program"
        )
    return required


def _card_effective_types(host: Any, card: Any) -> set[str]:
    data = host._effective_card_data(card)
    if not isinstance(data, Mapping):
        raise ValueError("Effective card characteristics must be a mapping")
    type_line = str(data.get("type_line") or "")
    card_types = host._type_parts(type_line)[0]
    return {str(t).casefold() for t in card_types}


def _matches_permanent_type(types: set[str], permanent_type: str) -> bool:
    if permanent_type == "permanent":
        return True
    return permanent_type in types


def controlled_matching_permanents(
    host: Any,
    *,
    player: str,
    permanent_type: str = "creature",
) -> tuple[Any, ...]:
    """Return all live battlefield non-phased-out permanents controlled by ``player`` matching type.

    Under CR 118.12, this count includes permanents that cannot be sacrificed.
    """
    if permanent_type not in _SUPPORTED_PERMANENT_TYPE_SET:
        raise ValueError(f"Unsupported permanent type: {permanent_type!r}")
    matched: list[Any] = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != player:
            continue
        if not _matches_permanent_type(_card_effective_types(host, card), permanent_type):
            continue
        matched.append(card)
    matched.sort(key=lambda entry: (entry.ref, entry.object_id))
    return tuple(matched)


def eligible_sacrifice_candidates(
    host: Any,
    *,
    player: str,
    permanent_type: str = "creature",
) -> tuple[Any, ...]:
    """Return live battlefield permanents ``player`` controls that may legally be sacrificed."""
    from ..sacrifice_prohibition_model import sacrifice_is_prohibited

    return tuple(
        card
        for card in controlled_matching_permanents(
            host,
            player=player,
            permanent_type=permanent_type,
        )
        if not sacrifice_is_prohibited(host.state, card)
    )


def _validate_stack_item_context(stack_item: Any, *, affected_player: str) -> None:
    from ..errors import GameRuleError

    context = getattr(stack_item, "context", None)
    if not isinstance(context, Mapping):
        return
    if "event" in context and context["event"] not in {"damage.dealt", "damage.dealt.self"}:
        raise GameRuleError("Dynamic punisher sacrifice requires a combat damage trigger event")
    if "combat" in context and context["combat"] is not True:
        raise GameRuleError("Dynamic punisher sacrifice requires combat damage")
    if "target_kind" in context and context["target_kind"] != "player":
        raise GameRuleError("Dynamic punisher sacrifice requires combat damage dealt to a player")
    if "target" in context and context["target"] != affected_player:
        raise GameRuleError("Only the player dealt combat damage may make this sacrifice choice")


def resolve_dynamic_punisher_sacrifice(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    affected_player: str,
    selected_ref: str | None = None,
    source_card: Any | None = None,
    source_ref: str | None = None,
    reason: str = OPERATION,
    replacement_selections: Sequence[str | Mapping[str, Any]] = (),
    stack_item: Any | None = None,
) -> DynamicPunisherSacrificeResult:
    """Resolve one combat-damage punisher sacrifice-unless-dynamic-life-loss instruction.

    Guarantees (CR 118.12 / 118.12a / 614.6 / 701.17a):
    - Only the damaged player (``affected_player``) may choose: ``actor != affected_player``
      raises ``GameRuleError`` BEFORE any state mutation.
    - Malformed effects, inactive players, invalid/uncontrolled/non-matching/prohibited
      ``selected_ref`` values all fail closed with ``GameRuleError`` preserving state hash.
    - If the player sacrifices an eligible matching permanent (including if a destination
      replacement redirects it to another zone), NO life is lost.
    - If the player declines (``selected_ref=None``), controls 0 matching permanents, or
      cannot sacrifice any controlled matching permanent, they lose life equal to the total
      number of matching permanents they control at resolution (including prohibited ones).
    - Zero matching permanents is a clean no-op with zero state mutation.
    """
    from ..errors import GameRuleError
    from ..life_state import LifeChange, commit_life_changes, plan_life_changes
    from ..semantic_runtime.zone_move_intent import MoveObjectsSimultaneouslyIntent
    from ..zone_trigger_events import ZoneTransitionKind
    from .counted_sacrifice_tokens import committed_sacrifice_count

    del source_card, source_ref
    if type(affected_player) is not str or not affected_player or affected_player not in host.active_seats:
        raise GameRuleError("Dynamic punisher sacrifice requires an active damaged player")
    if type(actor) is not str or not actor or actor not in host.active_seats:
        raise GameRuleError("Dynamic punisher sacrifice requires an active acting player")
    if actor != affected_player:
        raise GameRuleError("Only the damaged player may choose whether to sacrifice")

    try:
        spec = parse_dynamic_punisher_sacrifice_effect(effect)
    except (TypeError, ValueError, KeyError) as exc:
        raise GameRuleError(str(exc)) from exc

    if spec.affected_player != "$context.target" and spec.affected_player != affected_player:
        raise GameRuleError("Effect affected_player does not match the damaged player")
    if stack_item is not None:
        _validate_stack_item_context(stack_item, affected_player=affected_player)

    matching = controlled_matching_permanents(
        host,
        player=affected_player,
        permanent_type=spec.permanent_type,
    )
    count = len(matching)
    eligible = eligible_sacrifice_candidates(
        host,
        player=affected_player,
        permanent_type=spec.permanent_type,
    )
    eligible_count = len(eligible)

    if selected_ref is not None:
        if type(selected_ref) is not str or not selected_ref:
            raise GameRuleError("Selected permanent reference must be a nonempty string")
        by_ref = {card.ref: card for card in eligible}
        chosen = by_ref.get(selected_ref)
        if chosen is None:
            raise GameRuleError(
                "Selected permanent is not an eligible matching permanent the damaged player may sacrifice"
            )
        chosen_oid = chosen.object_id
        chosen_lid = chosen.logical_object_id
        chosen_ref = chosen.ref
        host.move_objects_simultaneously_intent(
            MoveObjectsSimultaneouslyIntent(
                actor=affected_player,
                object_refs=(chosen_ref,),
                expected_zones=("battlefield",),
                destination="graveyard",
                reason=reason,
                transition_kind=ZoneTransitionKind.SACRIFICE,
                controlled_only=True,
                replacement_selections=tuple(replacement_selections),
            )
        )
        if committed_sacrifice_count(host, ((chosen_oid, chosen_lid),)) == 1:
            return DynamicPunisherSacrificeResult(
                affected_player=affected_player,
                permanent_count_at_resolution=count,
                eligible_count=eligible_count,
                sacrificed_ref=chosen_ref,
                sacrificed_object_id=chosen_oid,
                sacrificed_logical_object_id=chosen_lid,
                sacrificed=True,
                declined=False,
                no_eligible=False,
                life_loss_requested=0,
                life_lost=0,
            )

    no_eligible = eligible_count == 0
    declined = not no_eligible
    life_loss_requested = count
    life_lost = 0
    if life_loss_requested > 0:
        plan = plan_life_changes(host, (LifeChange(affected_player, -life_loss_requested),))
        transitions = commit_life_changes(host, plan)
        life_lost = sum(
            transition.before - transition.after
            for transition in transitions
            if transition.player == affected_player
        )
    return DynamicPunisherSacrificeResult(
        affected_player=affected_player,
        permanent_count_at_resolution=count,
        eligible_count=eligible_count,
        sacrificed_ref=None,
        sacrificed_object_id=None,
        sacrificed_logical_object_id=None,
        sacrificed=False,
        declined=declined,
        no_eligible=no_eligible,
        life_loss_requested=life_loss_requested,
        life_lost=life_lost,
    )


def _resolve_affected_player_from_context(context: Any, effect: Mapping[str, Any]) -> str:
    from ..semantic_choices.model import SemanticChoiceError

    candidate = effect.get("_affected_player")
    if candidate is None:
        candidate = getattr(context, "affected_player", None)
    if candidate is None:
        event_ctx = getattr(context, "event_context", None)
        if isinstance(event_ctx, Mapping) and event_ctx.get("target_kind") == "player":
            candidate = event_ctx.get("target")
    if type(candidate) is not str or not candidate:
        raise SemanticChoiceError("Dynamic punisher sacrifice requires an authoritative damaged player")
    if candidate not in context.query.active_seats:
        raise SemanticChoiceError("Dynamic punisher sacrifice damaged player is no longer active")
    return candidate


def _query_matching_and_eligible(
    query: Any,
    *,
    player: str,
    permanent_type: str,
) -> tuple[int, tuple[tuple[str, str], ...]]:
    rows = query.objects(zones=("battlefield",), controller=player)
    total = 0
    eligible: list[tuple[str, str]] = []
    for row in rows:
        if getattr(row, "phased_out", False):
            continue
        row_types = {str(t).casefold() for t in row.types}
        if not _matches_permanent_type(row_types, permanent_type):
            continue
        total += 1
        if not getattr(row, "sacrifice_prohibited", False):
            eligible.append((row.ref, row.logical_object_id))
    return total, tuple(sorted(eligible))


def prepare_dynamic_punisher_sacrifice(effect: Mapping[str, Any], context: Any) -> Any:
    """Offer the optional sacrifice choice to the damaged player (never the attacker)."""
    from ..semantic_choices.model import (
        ObjectChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    try:
        spec = parse_dynamic_punisher_sacrifice_effect(
            effect,
            expected_controller="$controller",
            expected_affected_player="$context.target",
        )
    except (TypeError, ValueError, KeyError) as exc:
        raise SemanticChoiceError(str(exc)) from exc
    affected_player = _resolve_affected_player_from_context(context, effect)
    total_count, eligible = _query_matching_and_eligible(
        context.query,
        player=affected_player,
        permanent_type=spec.permanent_type,
    )
    continuation_effect = FrozenMap({
        **dict(effect),
        "_choice_actor": affected_player,
        "_affected_player": affected_player,
        "_stack_label": context.stack_label,
        "_permanent_count": total_count,
        "_sacrifice_candidates": eligible,
    })
    if not eligible:
        reason = (
            f"no eligible {spec.permanent_type} to sacrifice"
            if total_count > 0
            else f"no {spec.permanent_type}s controlled"
        )
        return automatic_preparation(
            continuation_effect=continuation_effect,
            reason=reason,
        )
    noun = spec.permanent_type
    plural = f"{noun}s"
    return requested_preparation(
        prompt=(
            f"Sacrifice a {noun} you control to avoid losing "
            f"{total_count} life (equal to the number of {plural} you control)?"
        ),
        choice=ObjectChoice(
            field_name="objects",
            legal_refs=tuple(ref for ref, _ in eligible),
            zones=("battlefield",),
            minimum=0,
            maximum=1,
            optional=True,
            controller_relation="actor",
            owner_relation="any",
        ),
        public_context=FrozenMap({
            "stack": context.stack_ref,
            "operation": effect["op"],
            "affected_player": affected_player,
            "permanent_count": total_count,
            "permanent_type": spec.permanent_type,
        }),
        continuation_effect=continuation_effect,
    )


def complete_dynamic_punisher_sacrifice(
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the damaged player's sealed selection and emit the domain resolution intent."""
    from ..semantic_choices.model import SemanticChoiceCompletion, SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    effect = continuation.effect
    expected_keys = {
        "op",
        FIELD,
        SPEC_FIELD,
        "_choice_actor",
        "_affected_player",
        "_stack_label",
        "_permanent_count",
        "_sacrifice_candidates",
    }
    if set(effect) != expected_keys:
        raise SemanticChoiceError("Dynamic punisher sacrifice continuation is malformed")
    actor = effect["_choice_actor"]
    affected_player = effect["_affected_player"]
    if type(affected_player) is not str or not affected_player or actor != affected_player:
        raise SemanticChoiceError("Only the damaged player may complete this sacrifice choice")
    if "actor" in response and response["actor"] != affected_player:
        raise SemanticChoiceError("Only the damaged player may respond to this sacrifice choice")
    if affected_player not in query.active_seats:
        raise SemanticChoiceError("Dynamic punisher sacrifice damaged player is no longer active")
    spec = parse_dynamic_punisher_sacrifice_effect(
        {"op": effect["op"], FIELD: effect[FIELD], SPEC_FIELD: effect[SPEC_FIELD]},
        expected_controller="$controller",
        expected_affected_player="$context.target",
    )
    total_count, current = _query_matching_and_eligible(
        query,
        player=affected_player,
        permanent_type=spec.permanent_type,
    )
    if thaw_value(effect["_sacrifice_candidates"]) != thaw_value(current):
        raise SemanticChoiceError("Dynamic punisher sacrifice candidates changed")
    selected = response.get("objects", ())
    legal = {ref for ref, _ in current}
    if (
        not isinstance(selected, (list, tuple))
        or len(selected) > 1
        or any(type(ref) is not str or ref not in legal for ref in selected)
    ):
        raise SemanticChoiceError("Dynamic punisher sacrifice selection is outside its sealed bounds")
    if not selected and total_count == 0:
        return SemanticChoiceCompletion()
    domain_effect = {
        "op": OPERATION,
        FIELD: VERSION,
        SPEC_FIELD: thaw_value(effect[SPEC_FIELD]),
        "affected_player": affected_player,
        "selected_ref": selected[0] if selected else None,
    }
    return intent_completion(
        intent=DomainEffectIntent(
            actor=affected_player,
            operation=OPERATION,
            effect=domain_effect,
            reason=effect["_stack_label"],
        ),
    )


__all__ = [
    "CAPABILITY",
    "DEPENDENCIES",
    "DynamicPunisherSacrificeResult",
    "DynamicPunisherSacrificeSpec",
    "FIELD",
    "MECHANIC",
    "OPERATION",
    "SPEC_FIELD",
    "SUPPORTED_PERMANENT_TYPES",
    "TEMPLATE",
    "VERSION",
    "complete_dynamic_punisher_sacrifice",
    "controlled_matching_permanents",
    "dynamic_punisher_sacrifice_effect",
    "dynamic_punisher_sacrifice_node_capabilities",
    "dynamic_punisher_sacrifice_runtime_dependencies",
    "eligible_sacrifice_candidates",
    "parse_dynamic_punisher_sacrifice_effect",
    "prepare_dynamic_punisher_sacrifice",
    "resolve_dynamic_punisher_sacrifice",
]
