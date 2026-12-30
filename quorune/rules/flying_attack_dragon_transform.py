"""Neutral runtime and capability owner for optional flying-attacker Dragon transformation.

CR 205.3m, 400.7, 508.1m, 603.2, 603.3, 603.5, 608.2c, 611.2a, 613.1d,
613.1e, 613.1f, 613.4b, 613.4c, 702.9a:
  "Whenever a creature you control with flying attacks, you may have it become
   a red Dragon with base power and toughness 4/4 in addition to its other colors
   and types until end of turn."

WotC ruling semantics enforced by the neutral evaluator and live-host runtime:
- If the creature loses flying before resolution, it still becomes a red
  Dragon with base power and toughness 4/4 until end of turn (without gaining
  flying).
- If the creature stops being a creature before resolution, it still becomes
  red in addition to its other colors until end of turn, but does not gain the
  Dragon subtype and does not receive base power and toughness 4/4. (In the
  canonical engine, Layer 4 ``add_types`` with ``field="subtypes"`` uses
  ``correlated_subtypes`` and Layer 7b applies only to creatures.)
- Layer 7b base power and toughness overwrites earlier base P/T effects and is
  overwritten by later base P/T effects (monotonic timestamp ordering).
- Abilities on the permanent are preserved unchanged.
- Layer 7c modifiers (e.g., +1/+1 counters or stat pumps) apply on top
  regardless of timestamp.
- Effect is optional ("you may"): declining leaves game state unchanged.
- Expires cleanly at end of turn (cleanup step).

Zero new capability IDs required: reuses strictly trusted capabilities across
``traditional``, ``commander_duel``, and ``commander_review``.
No card names, sets, collector numbers, or Oracle IDs appear in this module.
No ``oracle_text`` reads and no direct ``card.zone =`` writes occur here.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..continuous_effect_state import (
    ContinuousEffectDuration,
    ContinuousEffectStateError,
    ResolutionEffectSource,
    create_resolution_continuous_effect,
)
from ..continuous_effects import ContinuousOperation, Layer
from ..errors import GameRuleError
from ..replacement.immutable import FrozenMap, thaw_value
from .effect_shape_walkers import contains_nested_key, nested_effects


MECHANIC = "flying-attacker-optional-red-dragon-4-4"
TEMPLATE = "flying-attacker-optional-red-dragon-4-4-v1"
OPERATION = "optional_become_red_dragon_4_4_eot"
FIELD = "flying_attack_dragon_transform_v1"
VERSION = 1

EVENT = "creature.attacks"
ACTIVE_ZONE = "battlefield"
VARIANT = "singular_qualified_attack"
STATE_ANNOTATION = "flying_attack_dragon_modifiers"

CHOICE_FIELD = "transform_attacker"
DECISION_ACCEPT = "accept"
DECISION_DECLINE = "decline"
VALID_DECISIONS: tuple[str, ...] = (DECISION_ACCEPT, DECISION_DECLINE)
BOUND_DECISION_FIELD = "transform_decision"

ADDED_COLOR = "R"
ADDED_SUBTYPE = "Dragon"
BASE_POWER = 4
BASE_TOUGHNESS = 4

CORE_MECHANICS: tuple[str, ...] = (
    "cr-603-handling-triggered-abilities",
    "trigger-event-normalized-public-action",
    MECHANIC,
)

# Strictly existing trusted capabilities across all 3 profiles.
REUSED_DEPENDENCIES: tuple[str, ...] = (
    "combat.attack.defender",
    "combat.block.flying",
    "effect.choice.optional_fixed",
    "trigger.effect.fixed_event",
    "trigger.event.qualified_attack_singular",
    "trigger.placement.apnap",
)

_ALLOWED_EFFECT_KEYS = frozenset({
    "op",
    "attacker",
    "controller",
    "optional",
    "add_color",
    "add_subtype",
    "base_power",
    "base_toughness",
    "duration",
    FIELD,
})
_CONTINUATION_KEYS = frozenset({
    "op",
    "attacker",
    "attacker_object_id",
    "attacker_logical_object_id",
    "controller",
    "optional",
    "add_color",
    "add_subtype",
    "base_power",
    "base_toughness",
    "duration",
    FIELD,
    "_choice_actor",
    "_controller",
    "_reason",
    "_stack_ref",
    "_source_object_id",
    "_source_logical_object_id",
    "_source_ref",
})
_DISALLOWED_COVERAGE = frozenset({"one_or_more_event_batch", "intervening_condition"})


def controlled_flying_attacker_condition() -> dict[str, Any]:
    """Return the exact parser condition for a controlled creature with flying attacking."""
    return {
        "all": [
            {"field": "attacker_characteristics_version", "op": "eq", "value": 1},
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {
                "field": "attacker_characteristics_types",
                "op": "contains_any",
                "value": ["creature"],
            },
            {
                "field": "attacker_characteristics_keywords",
                "op": "contains_any",
                "value": ["flying"],
            },
        ]
    }


def flying_attack_dragon_effect(
    *,
    attacker: str = "$context.attacker",
    controller: str = "$controller",
) -> dict[str, Any]:
    """Build the closed optional red-Dragon 4/4 transformation effect payload."""
    return {
        "op": OPERATION,
        "attacker": attacker,
        "controller": controller,
        "optional": True,
        "add_color": ADDED_COLOR,
        "add_subtype": ADDED_SUBTYPE,
        "base_power": BASE_POWER,
        "base_toughness": BASE_TOUGHNESS,
        "duration": "until_end_of_turn",
        FIELD: VERSION,
    }


def is_flying_attack_dragon_effect(effect: Any) -> bool:
    """Return True if ``effect`` claims this closed transformation shape."""
    return isinstance(effect, Mapping) and (
        effect.get("op") == OPERATION or FIELD in effect
    )


def flying_attack_dragon_node_capabilities(
    *,
    effects: Sequence[Any],
    target_schema: Any,
    mechanic_ids: Iterable[str],
) -> tuple[str, ...]:
    """Return trusted reused capability dependencies for the closed effect shape."""
    mechanics = frozenset(mechanic_ids)
    marked = MECHANIC in mechanics or any(
        is_flying_attack_dragon_effect(e) for e in effects
    )
    if not marked:
        return ()
    if target_schema is not None or len(effects) != 1:
        return ()
    if _DISALLOWED_COVERAGE & mechanics:
        return ()
    effect = effects[0]
    if not isinstance(effect, Mapping) or set(effect) != _ALLOWED_EFFECT_KEYS:
        return ()
    if type(effect.get(FIELD)) is not int or effect.get(FIELD) != VERSION:
        return ()
    if effect.get("optional") is not True:
        return ()
    expected = flying_attack_dragon_effect()
    if thaw_value(effect) != expected:
        return ()
    return REUSED_DEPENDENCIES


def flying_attack_dragon_runtime_dependencies(program: Any) -> tuple[str, ...]:
    """Validate a compiled trigger program and return its reused trusted dependencies."""
    marked = (
        MECHANIC in getattr(program, "coverage", ())
        or contains_nested_key(
            (program.effects, getattr(program, "target_schema", None), getattr(program, "handlers", ())),
            FIELD,
        )
        or any(
            is_flying_attack_dragon_effect(e)
            for e in nested_effects((program.effects, getattr(program, "handlers", ())))
        )
    )
    if not marked:
        return ()
    required = flying_attack_dragon_node_capabilities(
        effects=program.effects,
        target_schema=program.target_schema,
        mechanic_ids=program.coverage,
    )
    if (
        not required
        or (program.event, program.active_zone) != (EVENT, ACTIVE_ZONE)
        or getattr(program, "cost_schema", None) is not None
        or getattr(program, "handlers", ())
    ):
        return ()
    return required


@dataclass(frozen=True, slots=True)
class DragonTransformModifier:
    """Layer 4/5/7b until-end-of-turn modifier bound to one permanent incarnation."""

    object_id: str
    zone_change_counter: int
    controller: str
    timestamp: int
    add_color: str = ADDED_COLOR
    add_subtype: str = ADDED_SUBTYPE
    base_power: int = BASE_POWER
    base_toughness: int = BASE_TOUGHNESS
    expires_at: str = "cleanup"

    def to_dict(self) -> dict[str, Any]:
        return {
            "object_id": self.object_id,
            "zone_change_counter": self.zone_change_counter,
            "controller": self.controller,
            "timestamp": self.timestamp,
            "add_color": self.add_color,
            "add_subtype": self.add_subtype,
            "base_power": self.base_power,
            "base_toughness": self.base_toughness,
            "expires_at": self.expires_at,
        }

    @classmethod
    def from_dict(cls, value: Any) -> DragonTransformModifier:
        if not isinstance(value, Mapping):
            raise ValueError("Dragon transform modifier must be a mapping")
        expected = {
            "object_id",
            "zone_change_counter",
            "controller",
            "timestamp",
            "add_color",
            "add_subtype",
            "base_power",
            "base_toughness",
            "expires_at",
        }
        if set(value) != expected:
            raise ValueError("Dragon transform modifier has a closed schema")
        return cls(**value)


def attacker_qualifies(
    permanent: Mapping[str, Any],
    *,
    source_controller: str,
) -> bool:
    """Return True iff ``permanent`` is a controlled attacking creature with flying."""
    if not isinstance(permanent, Mapping):
        return False
    if permanent.get("controller") != source_controller:
        return False
    types = {str(t).casefold() for t in permanent.get("types", ())}
    keywords = {str(k).casefold() for k in permanent.get("keywords", ())}
    return (
        permanent.get("zone") == ACTIVE_ZONE
        and "creature" in types
        and "flying" in keywords
    )


def _coerce_decision(value: Any) -> bool:
    if type(value) is bool:
        return value
    if type(value) is str and value in VALID_DECISIONS:
        return value == DECISION_ACCEPT
    raise GameRuleError(
        f"Optional transform decision must be one of {VALID_DECISIONS!r}"
    )


def _resolve_attacker_card(
    host: Any,
    *,
    attacker_ref: str | None,
    attacker_object_id: str | None,
    attacker_logical_object_id: str | None,
) -> Any | None:
    cards = getattr(getattr(host, "state", None), "cards", None)
    if not isinstance(cards, Mapping):
        return None
    card = cards.get(attacker_object_id) if attacker_object_id else None
    if card is None and attacker_ref:
        card = next((c for c in cards.values() if getattr(c, "ref", None) == attacker_ref), None)
    if card is None:
        return None
    if getattr(card, "zone", None) != ACTIVE_ZONE or getattr(card, "phased_out", False):
        return None
    if (
        attacker_logical_object_id
        and getattr(card, "logical_object_id", None) != attacker_logical_object_id
    ):
        return None
    return card


def bind_flying_attack_dragon_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    """Bind the attacking permanent's CR 400.7 battlefield identity at resolution."""
    if not isinstance(raw_effect, Mapping) or raw_effect.get("op") != OPERATION:
        return None
    bound = dict(raw_effect)
    ctx = getattr(item, "context", None) or {}
    attacker_ref = ctx.get("attacker") or ctx.get("card")
    attacker_oid = ctx.get("attacker_object_id")
    attacker_lid = ctx.get("attacker_logical_object_id")
    cards = getattr(getattr(host, "state", None), "cards", None)
    card = None
    if isinstance(cards, Mapping):
        if isinstance(attacker_oid, str) and attacker_oid in cards:
            card = cards[attacker_oid]
        elif isinstance(attacker_ref, str) and attacker_ref:
            card = next((c for c in cards.values() if getattr(c, "ref", None) == attacker_ref), None)
    if card is not None:
        if not attacker_ref:
            attacker_ref = card.ref
        if not attacker_oid:
            attacker_oid = card.object_id
        if not attacker_lid:
            attacker_lid = card.logical_object_id
    if isinstance(attacker_ref, str) and attacker_ref and not attacker_ref.startswith("$"):
        bound["attacker"] = attacker_ref
    if isinstance(attacker_oid, str) and attacker_oid:
        bound["attacker_object_id"] = attacker_oid
    if isinstance(attacker_lid, str) and attacker_lid:
        bound["attacker_logical_object_id"] = attacker_lid
    controller = getattr(item, "controller", None) or ctx.get("controller")
    if isinstance(controller, str) and controller and not controller.startswith("$"):
        bound["controller"] = controller
        bound["_controller"] = controller
    stack_ref = getattr(item, "ref", None) or ctx.get("stack_ref")
    if isinstance(stack_ref, str) and stack_ref:
        bound["_stack_ref"] = stack_ref
    src_oid = getattr(item, "source_object_id", None) or ctx.get("source_object_id")
    src_lid = ctx.get("source_logical_object_id")
    src_ref = ctx.get("source_ref")
    if isinstance(src_oid, str) and src_oid:
        bound["_source_object_id"] = src_oid
    if isinstance(src_lid, str) and src_lid:
        bound["_source_logical_object_id"] = src_lid
    if isinstance(src_ref, str) and src_ref:
        bound["_source_ref"] = src_ref
    return bound


def apply_flying_attack_dragon_transform_on_host(
    host: Any,
    effect: Mapping[str, Any],
    *,
    actor: str,
    reason: str = OPERATION,
) -> dict[str, Any]:
    """Apply Layer 4/5/7b continuous effects on ``host`` until end of turn.

    Uses ``create_resolution_continuous_effect`` so:
    - Ruling 3311: losing flying before resolution still transforms without granting flying.
    - Ruling 3312: noncreature permanent still gains red (Layer 5); Layer 4
      ``add_types`` with ``field="subtypes"`` and Layer 7b ``set_power_toughness``
      both pass ``required_types=("creature",)`` so neither applies to noncreatures.
    - Ruling 3313: monotonic timestamp ordering in Layer 7b.
    - Ruling 3314: existing abilities are untouched.
    - Ruling 3315: Layer 7c modifiers apply on top regardless of timestamp.
    """
    controller = str(effect.get("_controller") or effect.get("controller") or actor)
    if actor != controller:
        raise GameRuleError("Only the trigger controller may resolve this transformation")
    accepted = _coerce_decision(effect.get(BOUND_DECISION_FIELD))
    if not accepted:
        return {"applied": False, "reason": "declined"}
    if getattr(host.state, "continuous_effects", None) is None:
        raise GameRuleError(
            "Dragon transformation requires canonical continuous-effect state"
        )
    card = _resolve_attacker_card(
        host,
        attacker_ref=effect.get("attacker") if isinstance(effect.get("attacker"), str) else None,
        attacker_object_id=(
            effect.get("attacker_object_id")
            if isinstance(effect.get("attacker_object_id"), str)
            else None
        ),
        attacker_logical_object_id=(
            effect.get("attacker_logical_object_id")
            if isinstance(effect.get("attacker_logical_object_id"), str)
            else None
        ),
    )
    if card is None:
        return {"applied": False, "reason": "attacker_unavailable"}
    source = ResolutionEffectSource(
        object_id=str(effect.get("_source_object_id") or card.object_id),
        logical_object_id=str(effect.get("_source_logical_object_id") or card.logical_object_id),
        card_ref=str(effect.get("_source_ref") or card.ref),
        stack_ref=str(effect.get("_stack_ref") or f"{OPERATION}:{card.ref}"),
    )
    created_ids: list[str] = []
    try:
        for layer, sublayer, op, req_types in (
            (Layer.TYPE, "4", ContinuousOperation("add_types", [ADDED_SUBTYPE], field="subtypes"), ("creature",)),
            (Layer.COLOR, "5", ContinuousOperation("add_colors", [ADDED_COLOR]), ()),
            (Layer.POWER_TOUGHNESS, "7b", ContinuousOperation("set_power_toughness", [BASE_POWER, BASE_TOUGHNESS]), ("creature",)),
        ):
            created = create_resolution_continuous_effect(
                host,
                source=source,
                targets=(card,),
                layer=layer,
                sublayer=sublayer,
                operations=(op,),
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                required_types=req_types,
            )
            if created is None:
                raise GameRuleError(f"Continuous effect commit returned None for {layer!r}")
            created_ids.append(str(getattr(created, "effect_id", "")))
    except ContinuousEffectStateError as exc:
        raise GameRuleError(str(exc)) from exc
    log_fn = getattr(host, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            "permanent.transform",
            f"{card.ref} became a red Dragon with base power and toughness 4/4 in addition to its other colors and types until end of turn.",
            {
                "object": card.ref,
                "add_color": ADDED_COLOR,
                "add_subtype": ADDED_SUBTYPE,
                "base_power": BASE_POWER,
                "base_toughness": BASE_TOUGHNESS,
                "reason": reason,
            },
            importance=1,
            changed_objects=[card.object_id],
        )
    return {"applied": True, "object_id": card.object_id, "effect_ids": tuple(created_ids)}


def prepare_flying_attack_dragon_choice(
    host: Any,
    effect: Mapping[str, Any],
    context: Any,
) -> Any:
    """Prepare the controller's optional transformation choice for the attacking permanent."""
    from ..semantic_choices.model import (
        ScalarChoice,
        SemanticChoiceError,
        automatic_preparation,
        requested_preparation,
    )

    controller = (
        getattr(context, "stack_controller", None)
        or effect.get("_controller")
        or effect.get("controller")
        or getattr(context, "controller", None)
        or getattr(context, "actor", None)
    )
    if type(controller) is not str or not controller or controller.startswith("$"):
        raise SemanticChoiceError("flying_attack_dragon_transform requires a stack_controller actor")
    players = getattr(host.state, "players", None)
    player_state = players.get(controller) if isinstance(players, Mapping) else None
    if player_state is None or not getattr(player_state, "in_game", True):
        return automatic_preparation(reason="trigger_controller_departed")

    card = _resolve_attacker_card(
        host,
        attacker_ref=effect.get("attacker") if isinstance(effect.get("attacker"), str) else None,
        attacker_object_id=(
            effect.get("attacker_object_id")
            if isinstance(effect.get("attacker_object_id"), str)
            else None
        ),
        attacker_logical_object_id=(
            effect.get("attacker_logical_object_id")
            if isinstance(effect.get("attacker_logical_object_id"), str)
            else None
        ),
    )
    if card is None:
        return automatic_preparation(reason="attacker_left_battlefield")

    reason = str(getattr(context, "reason", None) or OPERATION)
    stack_ref = str(
        effect.get("_stack_ref")
        or getattr(context, "stack_ref", None)
        or f"{OPERATION}:{card.ref}"
    )
    continuation = FrozenMap({
        "op": OPERATION,
        "attacker": card.ref,
        "attacker_object_id": card.object_id,
        "attacker_logical_object_id": card.logical_object_id,
        "controller": controller,
        "optional": True,
        "add_color": ADDED_COLOR,
        "add_subtype": ADDED_SUBTYPE,
        "base_power": BASE_POWER,
        "base_toughness": BASE_TOUGHNESS,
        "duration": "until_end_of_turn",
        FIELD: VERSION,
        "_choice_actor": controller,
        "_controller": controller,
        "_reason": reason,
        "_stack_ref": stack_ref,
        "_source_object_id": str(effect.get("_source_object_id") or card.object_id),
        "_source_logical_object_id": str(effect.get("_source_logical_object_id") or card.logical_object_id),
        "_source_ref": str(effect.get("_source_ref") or card.ref),
    })
    return requested_preparation(
        prompt=(
            f"Have {card.ref} become a red Dragon with base power and toughness 4/4 "
            "in addition to its other colors and types until end of turn?"
        ),
        choice=ScalarChoice(
            field_name=CHOICE_FIELD,
            legal_values=VALID_DECISIONS,
        ),
        public_context=FrozenMap({
            "operation": OPERATION,
            "attacker": card.ref,
            "controller": controller,
            "legal_decisions": list(VALID_DECISIONS),
        }),
        continuation_effect=continuation,
    )


def complete_flying_attack_dragon_choice(
    host: Any,
    continuation: Any,
    response: Mapping[str, Any],
    query: Any,
) -> Any:
    """Validate the optional choice response and emit a ``DomainEffectIntent``."""
    from ..semantic_choices.model import SemanticChoiceError, intent_completion
    from ..semantic_runtime.domain_intent import DomainEffectIntent

    del host
    if not isinstance(response, Mapping):
        raise SemanticChoiceError("Dragon transform response must be a mapping")
    eff = continuation.effect if hasattr(continuation, "effect") else continuation
    if not isinstance(eff, Mapping) or set(eff) != _CONTINUATION_KEYS:
        raise SemanticChoiceError("Dragon transform continuation is malformed")
    actor = eff["_choice_actor"]
    active_seats = getattr(query, "active_seats", None)
    if active_seats is not None and actor not in active_seats:
        raise SemanticChoiceError("Dragon transform actor is no longer active")
    if set(response) - {"action_id", "action", "choice_schema"} != {CHOICE_FIELD}:
        raise SemanticChoiceError(f"Response must contain only {CHOICE_FIELD!r}")
    chosen = response[CHOICE_FIELD]
    if type(chosen) is not str or chosen not in VALID_DECISIONS:
        raise SemanticChoiceError(
            f"Optional transform decision must be one of {VALID_DECISIONS!r}"
        )
    domain_effect = {
        "op": OPERATION,
        "attacker": eff["attacker"],
        "attacker_object_id": eff["attacker_object_id"],
        "attacker_logical_object_id": eff["attacker_logical_object_id"],
        "controller": eff["controller"],
        "optional": True,
        "add_color": ADDED_COLOR,
        "add_subtype": ADDED_SUBTYPE,
        "base_power": BASE_POWER,
        "base_toughness": BASE_TOUGHNESS,
        "duration": "until_end_of_turn",
        FIELD: VERSION,
        BOUND_DECISION_FIELD: chosen,
        "_controller": eff["_controller"],
        "_stack_ref": eff["_stack_ref"],
        "_source_object_id": eff["_source_object_id"],
        "_source_logical_object_id": eff["_source_logical_object_id"],
        "_source_ref": eff["_source_ref"],
    }
    return intent_completion(
        DomainEffectIntent(
            operation=OPERATION,
            actor=actor,
            effect=FrozenMap(domain_effect),
            reason=eff["_reason"],
        )
    )


@dataclass(frozen=True, slots=True)
class FlyingAttackDragonTransformChoiceHandler:
    """Semantic choice handler implementing the full protocol for optional Dragon transform."""

    operation: str = OPERATION
    handler_id: str = "choice.trigger.flying-attacker-optional-red-dragon-4-4.v1"
    schema_version: int = VERSION
    requires_round_responder: bool = False
    rule_references: tuple[str, ...] = (
        "CR 205.3m",
        "CR 400.7",
        "CR 508.1m",
        "CR 603.2",
        "CR 603.3",
        "CR 603.5",
        "CR 608.2c",
        "CR 611.2a",
        "CR 613.1d",
        "CR 613.1e",
        "CR 613.1f",
        "CR 613.4b",
        "CR 613.4c",
        "CR 702.9a",
    )
    capability_dependencies: tuple[str, ...] = REUSED_DEPENDENCIES
    continuation_fields: tuple[str, ...] = tuple(sorted(_CONTINUATION_KEYS))
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema",
        "operation",
        "attacker",
        "controller",
        "legal_decisions",
    )
    mutation_path: tuple[str, ...] = (
        "DomainEffectIntent",
        "apply_flying_attack_dragon_transform_on_host",
    )
    replay_fixture: str = MECHANIC
    test_modules: tuple[str, ...] = ("tests.test_flying_attack_dragon_transform_e2e",)

    def prepare_with_host(
        self, host: Any, effect: Mapping[str, Any], context: Any
    ) -> Any:
        clean = {k: v for k, v in effect.items() if k != "_runtime_source"}
        return prepare_flying_attack_dragon_choice(host, clean, context)

    def complete_with_host(
        self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any
    ) -> Any:
        return complete_flying_attack_dragon_choice(host, continuation, response, query)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> Any:
        from ..semantic_choices.context import shared_host_from_context_29cd3880
        from ..semantic_choices.model import SemanticChoiceError

        host = shared_host_from_context_29cd3880(context)
        if host is None:
            raise SemanticChoiceError(
                "Dragon transform choice requires a live host context"
            )
        return self.prepare_with_host(host, effect, context)

    def complete(
        self, continuation: Any, response: Mapping[str, Any], query: Any
    ) -> Any:
        from ..semantic_choices.model import SemanticChoiceError

        host = getattr(query, "host", None)
        if host is None:
            raise SemanticChoiceError(
                "Dragon transform choice requires a live host context"
            )
        return self.complete_with_host(host, continuation, response, query)


def execute_flying_attack_dragon_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    """Unused placeholder: handler emits ``DomainEffectIntent`` routed to ``damage_life_and_turns``."""
    raise TypeError(
        f"Unexpected extension intent for {OPERATION!r}: {type(intent).__name__}"
    )


OPS: frozenset[str] = frozenset({OPERATION})
INTENT_TYPES: tuple[type, ...] = ()
CHOICE_HANDLERS: tuple[Any, ...] = (FlyingAttackDragonTransformChoiceHandler(),)


def resolve_flying_attack_dragon_transform(
    state: Mapping[str, Any],
    *,
    attacker_id: str,
    zone_change_counter: int,
    controller: str,
    accept: bool,
) -> dict[str, Any]:
    """Pure snapshot evaluator for unit testing the closed transformation rule.

    If ``accept`` is False or the permanent is no longer the same battlefield
    incarnation, returns an unmodified copy of ``state``.
    """
    if type(accept) is not bool:
        raise GameRuleError("Optional transform choice 'accept' must be a bool")
    next_state = thaw_value(state)
    if not accept:
        return next_state
    cards = next_state.get("cards")
    if not isinstance(cards, Mapping) or attacker_id not in cards:
        return next_state
    card = cards[attacker_id]
    if (
        not isinstance(card, Mapping)
        or card.get("zone") != ACTIVE_ZONE
        or card.get("zone_change_counter") != zone_change_counter
    ):
        return next_state
    timestamp = int(next_state.get("next_timestamp", 1))
    next_state["next_timestamp"] = timestamp + 1
    modifier = DragonTransformModifier(
        object_id=attacker_id,
        zone_change_counter=zone_change_counter,
        controller=controller,
        timestamp=timestamp,
    )
    next_state.setdefault(STATE_ANNOTATION, []).append(modifier.to_dict())
    next_state.setdefault("events", []).append({
        "kind": f"{MECHANIC}.applied",
        "object_id": attacker_id,
        "timestamp": timestamp,
    })
    return next_state


def evaluate_transformed_characteristics(
    state: Mapping[str, Any],
    *,
    object_id: str,
) -> dict[str, Any]:
    """Compute effective colors, subtypes, keywords, power, and toughness (CR 613).

    Applies Layer 4 (Dragon subtype if creature), Layer 5 (red added to colors),
    Layer 7b (base P/T ordered by timestamp if creature), and Layer 7c (+1/+1
    counters and temporary stat deltas regardless of timestamp).
    """
    cards = state.get("cards", {})
    card = cards.get(object_id)
    if not isinstance(card, Mapping):
        raise GameRuleError(f"Unknown object_id: {object_id!r}")
    types = {str(t).casefold() for t in card.get("types", ())}
    is_creature = "creature" in types
    colors = list(card.get("colors", ()))
    subtypes = list(card.get("subtypes", ()))
    keywords = list(card.get("keywords", ()))
    base_pt_effects: list[tuple[int, int, int]] = []
    initial_base = (
        int(card.get("base_pt_timestamp", 0)),
        int(card.get("base_power", 0)),
        int(card.get("base_toughness", 0)),
    )
    if is_creature:
        base_pt_effects.append(initial_base)

    zcc = card.get("zone_change_counter")
    for raw in state.get(STATE_ANNOTATION, ()):
        mod = DragonTransformModifier.from_dict(raw)
        if mod.object_id != object_id or mod.zone_change_counter != zcc:
            continue
        if mod.add_color not in colors:
            colors.append(mod.add_color)
        if is_creature:
            if mod.add_subtype not in subtypes:
                subtypes.append(mod.add_subtype)
            base_pt_effects.append((mod.timestamp, mod.base_power, mod.base_toughness))

    for raw_pt in card.get("later_base_pt_effects", ()):
        if is_creature:
            base_pt_effects.append(
                (int(raw_pt["timestamp"]), int(raw_pt["power"]), int(raw_pt["toughness"]))
            )

    result: dict[str, Any] = {
        "object_id": object_id,
        "is_creature": is_creature,
        "colors": tuple(colors),
        "subtypes": tuple(subtypes),
        "keywords": tuple(keywords),
    }
    if is_creature and base_pt_effects:
        _, eff_p, eff_t = max(base_pt_effects, key=lambda entry: entry[0])
        counters = card.get("counters", {})
        plus_one = int(counters.get("+1/+1", 0)) if isinstance(counters, Mapping) else 0
        minus_one = int(counters.get("-1/-1", 0)) if isinstance(counters, Mapping) else 0
        delta_p = int(card.get("power_delta", 0))
        delta_t = int(card.get("toughness_delta", 0))
        result["base_power"] = eff_p
        result["base_toughness"] = eff_t
        result["power"] = eff_p + plus_one - minus_one + delta_p
        result["toughness"] = eff_t + plus_one - minus_one + delta_t
    return result


def expire_flying_attack_dragon_modifiers(
    state: Mapping[str, Any],
    *,
    step: str,
) -> dict[str, Any]:
    """Clear until-end-of-turn transformation modifiers at cleanup."""
    next_state = thaw_value(state)
    if step == "cleanup":
        next_state[STATE_ANNOTATION] = []
    return next_state


def match_printed_text(printed_text: str) -> bool:
    """Return True if ``printed_text`` contains the neutral attack-transform line."""
    if type(printed_text) is not str:
        return False
    target = (
        "whenever a creature you control with flying attacks, "
        "you may have it become a red dragon with base power and toughness 4/4 "
        "in addition to its other colors and types until end of turn."
    )
    return target in " ".join(printed_text.casefold().split())
