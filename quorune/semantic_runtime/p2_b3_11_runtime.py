"""Stage B runtime handlers, binders, and intents for P2 Bundle ``p2-b3-11`` (``p2-sb-71``).

Covers 2 cards:
1. Sparkshaper Visionary (``5e674793-6586-44a4-b936-a71203c5850a``, ``{2}{U}``)
   - ``At the beginning of combat on your turn, choose any number of target planeswalkers
     you control. Until end of turn, they become 3/3 blue Bird creatures with flying,
     hexproof, and "Whenever this creature deals combat damage to a player, scry 1."``
     (CR 507.1, 603.2, 606.2, 611.2c, 613.1d, 613.1e, 613.1f, 613.4b, 701.18, 702.9, 702.11)
2. Archivist of Gondor (``a086f7a5-1319-4c5d-b23f-41bec2f81027``, ``{2}{U}``)
   - ``When your commander deals combat damage to a player, if there is no monarch,
     you become the monarch.`` (CR 510, 603.4, 725.1, 903)
   - ``At the beginning of the monarch's end step, that player draws a card.``
     (CR 513.1, 603.2, 725.2a)
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
from typing import Any

from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

SPARKSHAPER_NAME = "Sparkshaper Visionary"
SPARKSHAPER_ORACLE_ID = "5e674793-6586-44a4-b936-a71203c5850a"
SPARKSHAPER_ANIMATE_OP = "p2_b3_11_sparkshaper_visionary_animate"
SPARKSHAPER_ANIMATE_HANDLER_ID = "choice.p2-b3-11.sparkshaper-visionary-animate.v1"
SPARKSHAPER_ANIMATE_CAPABILITY = "trigger.combat_begin.animate_planeswalkers_3_3_blue_bird_scry"
SPARKSHAPER_ANIMATE_TEMPLATE_ID = "p2-b3-11-sparkshaper-visionary-animate-v1"
SPARKSHAPER_ANIMATE_DEPS: tuple[str, ...] = (
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "trigger.placement.apnap",
    "target.revalidate_resolution",
)
SPARKSHAPER_SCRY_PROGRAM_KEY = "granted:p2-b3-11:combat-damage-player-scry-1:v1"
SPARKSHAPER_SCRY_ABILITY_ID = "granted:p2-b3-11:combat-damage-player-scry-1"

ARCHIVIST_NAME = "Archivist of Gondor"
ARCHIVIST_ORACLE_ID = "a086f7a5-1319-4c5d-b23f-41bec2f81027"
ARCHIVIST_MONARCH_OP = "p2_b3_11_archivist_commander_monarch"
ARCHIVIST_MONARCH_HANDLER_ID = "trigger.p2-b3-11.archivist-commander-monarch.v1"
ARCHIVIST_MONARCH_CAPABILITY = "trigger.commander_combat_damage.become_monarch_if_none"
ARCHIVIST_MONARCH_TEMPLATE_ID = "p2-b3-11-archivist-commander-monarch-v1"
ARCHIVIST_MONARCH_DEPS: tuple[str, ...] = (
    "trigger.placement.apnap",
)

ARCHIVIST_DRAW_OP = "p2_b3_11_archivist_monarch_end_step_draw"
ARCHIVIST_DRAW_HANDLER_ID = "trigger.p2-b3-11.archivist-monarch-end-step-draw.v1"
ARCHIVIST_DRAW_CAPABILITY = "trigger.end_step.monarch_draws_card"
ARCHIVIST_DRAW_TEMPLATE_ID = "p2-b3-11-archivist-monarch-end-step-draw-v1"
ARCHIVIST_DRAW_DEPS: tuple[str, ...] = (
    "trigger.placement.apnap",
)

P2_B3_11_OPS: frozenset[str] = frozenset({
    SPARKSHAPER_ANIMATE_OP,
    ARCHIVIST_MONARCH_OP,
    ARCHIVIST_DRAW_OP,
})

P2_B3_11_CAPABILITIES: tuple[str, ...] = (
    SPARKSHAPER_ANIMATE_CAPABILITY,
    ARCHIVIST_MONARCH_CAPABILITY,
    ARCHIVIST_DRAW_CAPABILITY,
)

P2_B3_11_ORACLE_IDS: dict[str, str] = {
    SPARKSHAPER_NAME: SPARKSHAPER_ORACLE_ID,
    ARCHIVIST_NAME: ARCHIVIST_ORACLE_ID,
}

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _stack_source_ids(host: Any, item: Any) -> tuple[str | None, str | None]:
    src_oid = item.source_object_id
    src_lid = item.context.get("source_logical_object_id") if isinstance(item.context, Mapping) else None
    if not src_lid and src_oid:
        source_card = host.state.cards.get(src_oid)
        if source_card is not None:
            src_lid = source_card.logical_object_id
    return (
        src_oid if isinstance(src_oid, str) and src_oid else None,
        src_lid if isinstance(src_lid, str) and src_lid else None,
    )


def _current_resolving_item(sink: Any, stack_ref: str, actor: str) -> Any:
    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != stack_ref
        or item.controller != actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("p2-b3-11 requires its current resolving stack trigger")
    return item


# ---------------------------------------------------------------------------
# Stack-effect binding hook (called from stack_effect_binding.py)
# ---------------------------------------------------------------------------


def bind_p2_b3_11_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    """Bind resolving stack-item metadata for ``p2-b3-11`` operations."""
    op = raw_effect.get("op")
    if op == SPARKSHAPER_ANIMATE_OP:
        if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
            raise ValueError("Sparkshaper Visionary trigger requires a resolving triggered ability")
        src_oid, src_lid = _stack_source_ids(host, item)
        return {
            **dict(raw_effect),
            "_source_object_id": src_oid,
            "_source_logical_object_id": src_lid,
        }
    if op == ARCHIVIST_MONARCH_OP:
        if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
            raise ValueError("Archivist of Gondor commander trigger requires a resolving triggered ability")
        ctx = item.context if isinstance(item.context, Mapping) else {}
        skip_reason: str | None = None
        if host.state.monarch is not None:
            skip_reason = "monarch_already_exists"
        elif ctx.get("combat") is not True or ctx.get("target_kind") != "player":
            skip_reason = "not_combat_damage_to_player"
        elif ctx.get("source_is_commander") is not True or ctx.get("source_owner") != item.controller:
            skip_reason = "not_own_commander"
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_skip_reason": skip_reason,
        }
    if op == ARCHIVIST_DRAW_OP:
        if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
            raise ValueError("Archivist of Gondor end-step trigger requires a resolving triggered ability")
        ctx = item.context if isinstance(item.context, Mapping) else {}
        monarch = host.state.monarch
        active_player = ctx.get("player")
        skip_reason = None
        if monarch is None:
            skip_reason = "no_monarch"
        elif active_player != monarch:
            skip_reason = "not_monarchs_end_step"
        return {
            **dict(raw_effect),
            "_actor": item.controller,
            "_monarch": monarch if skip_reason is None else None,
            "_skip_reason": skip_reason,
        }
    return None


# ---------------------------------------------------------------------------
# 1. Sparkshaper Visionary
# ---------------------------------------------------------------------------


def build_sparkshaper_scry_program() -> Any:
    """Build the canonical SemanticProgram for granted 'deals combat damage to a player, scry 1'."""
    from ..rules.capabilities import load_default_capability_registry
    from ..semantics import SemanticProgram

    caps = load_default_capability_registry()
    deps = sorted(("trigger.placement.apnap", "library.scry.fixed_controller"))
    closure = caps.closure(deps, profile="commander_review")
    oracle_hash = hashlib.sha256(
        b"Whenever this creature deals combat damage to a player, scry 1."
    ).hexdigest()
    rulings_hash = hashlib.sha256(b"2023-07-28:Sparkshaper Visionary").hexdigest()
    return SemanticProgram(
        key=SPARKSHAPER_SCRY_PROGRAM_KEY,
        oracle_id=SPARKSHAPER_ORACLE_ID,
        ability_id=SPARKSHAPER_SCRY_ABILITY_ID,
        event="damage.dealt",
        active_zone="battlefield",
        event_condition={
            "all": [
                {"field": "combat", "op": "eq", "value": True},
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "card", "op": "eq", "value": "$source.ref"},
            ]
        },
        effects=[
            {
                "op": "scry",
                "player": "$source.controller",
                "count": 1,
                "reason": "Sparkshaper Visionary granted scry 1 trigger",
            },
        ],
        trust_level="trusted",
        label="Whenever this creature deals combat damage to a player, scry 1.",
        requires_arbiter=False,
        provenance={
            "source_oracle_hash": oracle_hash,
            "source_rulings_hash": rulings_hash,
            "authored_by": "quorune.semantic_runtime.p2_b3_11_runtime",
            "review_status": "reviewed",
            "granted_only": True,
        },
        tests=[
            "tests.test_p2_sb_71.P2Sb71SparkshaperVisionaryEngineTests"
            ".test_sparkshaper_animates_planeswalker_and_grants_flying_hexproof_scry"
        ],
        capability_dependencies=deps,
        capability_closure=closure.to_dict(),
    )


@dataclass(frozen=True, slots=True)
class SparkshaperVisionaryAnimateIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None
    source_logical_object_id: str | None
    target_refs: tuple[str, ...]
    power: int
    toughness: int
    colors: tuple[str, ...]
    card_types: tuple[str, ...]
    subtypes: tuple[str, ...]
    keywords: tuple[str, ...]
    scry_count: int
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Sparkshaper Visionary animate intent requires nonempty identities")
        if type(self.power) is not int or type(self.toughness) is not int:
            raise SemanticNodeError("Sparkshaper Visionary power and toughness must be exact integers")
        if type(self.scry_count) is not int or self.scry_count != 1:
            raise SemanticNodeError("Sparkshaper Visionary scry_count must be 1")
        if not self.card_types or not self.subtypes or not self.colors:
            raise SemanticNodeError("Sparkshaper Visionary requires card_types, subtypes, and colors")


def execute_sparkshaper_visionary_animate_intent(
    sink: Any,
    intent: SparkshaperVisionaryAnimateIntent,
) -> tuple[str, ...]:
    """Turn chosen planeswalkers you control into 3/3 blue Bird creatures until end of turn."""
    from ..ability_fragments import GrantedTriggeredAbilitySpec, ability_fragment_to_dict
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
    from ..continuous_effect_state import (
        ResolutionContinuousComponent,
        ResolutionEffectSource,
        create_resolution_continuous_effect_components,
    )

    item = _current_resolving_item(sink, intent.stack_ref, intent.actor)
    if not intent.target_refs:
        return ()

    targets = []
    for ref in intent.target_refs:
        card = None
        for candidate in sink.state.cards.values():
            if candidate.ref == ref:
                card = candidate
                break
        if (
            card is None
            or card.zone != "battlefield"
            or card.phased_out
            or card.controller != intent.actor
        ):
            continue
        types, _, _ = sink._effective_type_parts(card)
        if "planeswalker" not in types:
            continue
        targets.append(card)
    if not targets:
        return ()

    if sink.semantics.get(SPARKSHAPER_SCRY_PROGRAM_KEY) is None:
        sink.semantics.put(build_sparkshaper_scry_program())

    scry_fragment = ability_fragment_to_dict(
        GrantedTriggeredAbilitySpec(
            ability_id=SPARKSHAPER_SCRY_ABILITY_ID,
            semantic_key=SPARKSHAPER_SCRY_PROGRAM_KEY,
            event="damage.dealt",
            label="Whenever this creature deals combat damage to a player, scry 1.",
        )
    )

    fallback_oid, fallback_lid = _stack_source_ids(sink, item)
    src_oid = intent.source_object_id or fallback_oid
    src_lid = intent.source_logical_object_id or fallback_lid
    if not src_oid or not src_lid:
        src_oid = src_lid = None
    source = ResolutionEffectSource(
        stack_ref=item.ref,
        object_id=src_oid,
        logical_object_id=src_lid,
    )
    ability_ops = (
        *(ContinuousOperation("add_ability", kw) for kw in intent.keywords),
        ContinuousOperation("add_ability_fragment", scry_fragment),
    )
    components = (
        ResolutionContinuousComponent(
            Layer.TYPE,
            "4",
            (
                ContinuousOperation("set_types", intent.card_types, field="card_types"),
                ContinuousOperation("set_types", intent.subtypes, field="subtypes"),
            ),
        ),
        ResolutionContinuousComponent(
            Layer.COLOR,
            "5",
            (ContinuousOperation("set_colors", intent.colors),),
        ),
        ResolutionContinuousComponent(
            Layer.ABILITY,
            "6",
            ability_ops,
        ),
        ResolutionContinuousComponent(
            Layer.POWER_TOUGHNESS,
            "7b",
            (ContinuousOperation("set_power_toughness", (intent.power, intent.toughness)),),
        ),
    )
    create_resolution_continuous_effect_components(
        sink,
        source=source,
        targets=targets,
        components=components,
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
    )
    refs = tuple(card.ref for card in targets)
    sink._log(
        intent.actor,
        "effect.mass_modify",
        (
            f"Sparkshaper Visionary turned {len(refs)} planeswalker(s) into "
            f"{intent.power}/{intent.toughness} blue Bird creatures with flying, hexproof, "
            "and combat-damage scry 1 until end of turn."
        ),
        {
            "objects": list(refs),
            "power": intent.power,
            "toughness": intent.toughness,
            "colors": list(intent.colors),
            "card_types": list(intent.card_types),
            "subtypes": list(intent.subtypes),
            "keywords": list(intent.keywords),
            "reason": intent.reason,
        },
        importance=1,
        changed_objects=[card.object_id for card in targets],
    )
    return refs


# ---------------------------------------------------------------------------
# 2. Archivist of Gondor
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class ArchivistCommanderMonarchIntent:
    actor: str
    stack_ref: str
    skip_reason: str | None
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Archivist commander monarch intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class ArchivistCommanderMonarchHandler:
    operation: str = ARCHIVIST_MONARCH_OP
    handler_id: str = ARCHIVIST_MONARCH_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.monarch"
    event: str = "damage.dealt"
    rule_references: tuple[str, ...] = ("510", "603.4", "725.1", "903")
    capability_dependencies: tuple[str, ...] = ARCHIVIST_MONARCH_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Archivist commander monarch trigger requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        skip_reason = effect.get("_skip_reason")
        if skip_reason is not None and type(skip_reason) is not str:
            raise SemanticNodeError("Archivist skip_reason must be a string or None")
        intent = ArchivistCommanderMonarchIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            skip_reason=skip_reason,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_archivist_commander_monarch_intent(
    sink: Any,
    intent: ArchivistCommanderMonarchIntent,
) -> str | None:
    """Become the monarch if there is no monarch (intervening-if, CR 603.4 / 725.1)."""
    _current_resolving_item(sink, intent.stack_ref, intent.actor)
    if intent.skip_reason is not None or sink.state.monarch is not None:
        return None
    return sink.become_monarch(intent.actor, reason=intent.reason or ARCHIVIST_NAME)


@dataclass(frozen=True, slots=True)
class ArchivistMonarchEndStepDrawIntent:
    actor: str
    stack_ref: str
    monarch: str | None
    count: int
    skip_reason: str | None
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Archivist monarch end-step draw intent requires nonempty identities")
        if type(self.count) is not int or self.count < 0:
            raise SemanticNodeError("Archivist draw count must be a non-negative integer")


@dataclass(frozen=True, slots=True)
class ArchivistMonarchEndStepDrawHandler:
    operation: str = ARCHIVIST_DRAW_OP
    handler_id: str = ARCHIVIST_DRAW_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.draw"
    event: str = "step.begin"
    rule_references: tuple[str, ...] = ("513.1", "603.2", "725.2a")
    capability_dependencies: tuple[str, ...] = ARCHIVIST_DRAW_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Archivist end-step draw trigger requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        count = effect.get("count", 1)
        if type(count) is not int or count < 0:
            raise SemanticNodeError("Archivist draw count must be a non-negative integer")
        monarch = effect.get("_monarch")
        skip_reason = effect.get("_skip_reason")
        if monarch is not None and type(monarch) is not str:
            raise SemanticNodeError("Archivist _monarch must be a seat string or None")
        if skip_reason is not None and type(skip_reason) is not str:
            raise SemanticNodeError("Archivist skip_reason must be a string or None")
        intent = ArchivistMonarchEndStepDrawIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            monarch=monarch,
            count=count,
            skip_reason=skip_reason,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_archivist_monarch_end_step_draw_intent(
    sink: Any,
    intent: ArchivistMonarchEndStepDrawIntent,
) -> list[str]:
    """Have the monarch draw a card at the beginning of the monarch's end step."""
    _current_resolving_item(sink, intent.stack_ref, intent.actor)
    if (
        intent.skip_reason is not None
        or intent.monarch is None
        or intent.count <= 0
        or intent.monarch not in sink.active_seats
    ):
        return []
    drawn = sink.draw(intent.monarch, intent.count, reason=intent.reason or ARCHIVIST_NAME)
    return list(drawn) if drawn is not None else []


# ---------------------------------------------------------------------------
# Registry exports
# ---------------------------------------------------------------------------

P2_B3_11_HANDLERS: tuple[Any, ...] = (
    ArchivistCommanderMonarchHandler(),
    ArchivistMonarchEndStepDrawHandler(),
)

P2_B3_11_INTENT_TYPES: tuple[type, ...] = (
    SparkshaperVisionaryAnimateIntent,
    ArchivistCommanderMonarchIntent,
    ArchivistMonarchEndStepDrawIntent,
)


def execute_p2_b3_11_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, SparkshaperVisionaryAnimateIntent):
        return intent.actor, execute_sparkshaper_visionary_animate_intent(sink, intent)
    if isinstance(intent, ArchivistCommanderMonarchIntent):
        return intent.actor, execute_archivist_commander_monarch_intent(sink, intent)
    if isinstance(intent, ArchivistMonarchEndStepDrawIntent):
        return intent.actor, execute_archivist_monarch_end_step_draw_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b3-11 intent type {type(intent)!r}")


__all__ = [
    "ARCHIVIST_DRAW_CAPABILITY",
    "ARCHIVIST_DRAW_DEPS",
    "ARCHIVIST_DRAW_HANDLER_ID",
    "ARCHIVIST_DRAW_OP",
    "ARCHIVIST_DRAW_TEMPLATE_ID",
    "ARCHIVIST_MONARCH_CAPABILITY",
    "ARCHIVIST_MONARCH_DEPS",
    "ARCHIVIST_MONARCH_HANDLER_ID",
    "ARCHIVIST_MONARCH_OP",
    "ARCHIVIST_MONARCH_TEMPLATE_ID",
    "ARCHIVIST_NAME",
    "ARCHIVIST_ORACLE_ID",
    "P2_B3_11_CAPABILITIES",
    "P2_B3_11_HANDLERS",
    "P2_B3_11_INTENT_TYPES",
    "P2_B3_11_OPS",
    "P2_B3_11_ORACLE_IDS",
    "SPARKSHAPER_ANIMATE_CAPABILITY",
    "SPARKSHAPER_ANIMATE_DEPS",
    "SPARKSHAPER_ANIMATE_HANDLER_ID",
    "SPARKSHAPER_ANIMATE_OP",
    "SPARKSHAPER_ANIMATE_TEMPLATE_ID",
    "SPARKSHAPER_NAME",
    "SPARKSHAPER_ORACLE_ID",
    "SPARKSHAPER_SCRY_ABILITY_ID",
    "SPARKSHAPER_SCRY_PROGRAM_KEY",
    "ArchivistCommanderMonarchHandler",
    "ArchivistCommanderMonarchIntent",
    "ArchivistMonarchEndStepDrawHandler",
    "ArchivistMonarchEndStepDrawIntent",
    "SparkshaperVisionaryAnimateIntent",
    "bind_p2_b3_11_effect",
    "build_sparkshaper_scry_program",
    "execute_archivist_commander_monarch_intent",
    "execute_archivist_monarch_end_step_draw_intent",
    "execute_p2_b3_11_intent",
    "execute_sparkshaper_visionary_animate_intent",
]
