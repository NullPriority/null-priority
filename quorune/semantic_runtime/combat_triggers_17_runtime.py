"""Consolidated P2 Stage B runtime module: combat_triggers_17_runtime.

Bundles: p2_b3_11_runtime, p2_b4_38_runtime
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import hashlib
from typing import Any
from collections.abc import Mapping, Sequence

from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from .semantic_runtime_helpers_01 import shared_stack_source_ids_f6bcfd86 as _stack_source_ids
from ..characteristic_evaluation import type_parts
from ..entity_models import StackItem
from ..rules.p2_common import apnap_order
from .context import SemanticNodeError
from .semantic_runtime_helpers_02 import shared_card_by_ref_5158c88d as _card_by_ref


# === p2_b3_11_runtime ===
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
            "authored_by": "quorune.semantic_runtime.combat_triggers_17_runtime",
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


# === p2_b4_38_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

FORTUNATE_FEW_ORACLE_ID = "d732d9b8-dea0-41c4-8cff-67b2b3d36ecb"
FORTUNATE_FEW_NAME = "Fortunate Few"
FORTUNATE_FEW_OP = "p2_b4_38_fortunate_few"
FORTUNATE_FEW_HANDLER_ID = "choice.p2_b4_38.fortunate_few.v1"
FORTUNATE_FEW_CAPABILITY = "spell.fortunate_few.choose_and_destroy_other_nonlands"
FORTUNATE_FEW_EVENT = "p2.b4_38.fortunate_few.resolved"

KINDRED_CHARGE_ORACLE_ID = "eb0b5b5f-54d3-49c6-9ad8-d44a5551acdb"
KINDRED_CHARGE_NAME = "Kindred Charge"
KINDRED_CHARGE_OP = "p2_b4_38_kindred_charge"
KINDRED_CHARGE_HANDLER_ID = "choice.p2_b4_38.kindred_charge.v1"
KINDRED_CHARGE_CAPABILITY = (
    "spell.kindred_charge.copy_chosen_type_with_haste_exile_end_step"
)
KINDRED_CHARGE_EVENT = "p2.b4_38.kindred_charge.resolved"

KINDRED_CHARGE_EXILE_OP = "p2_b4_38_kindred_charge_exile"
KINDRED_CHARGE_EXILE_HANDLER_ID = "choice.p2_b4_38.kindred_charge_exile.v1"
KINDRED_CHARGE_EXILE_EVENT = "p2.b4_38.kindred_charge.delayed_exile_resolved"
KINDRED_CHARGE_RIDERS_STAT = "p2_b4_38_kindred_charge_exile_riders"

P2_B4_38_ORACLE_IDS: dict[str, str] = {
    FORTUNATE_FEW_NAME: FORTUNATE_FEW_ORACLE_ID,
    KINDRED_CHARGE_NAME: KINDRED_CHARGE_ORACLE_ID,
}

P2_B4_38_OPS: frozenset[str] = frozenset(
    {
        FORTUNATE_FEW_OP,
        KINDRED_CHARGE_OP,
        KINDRED_CHARGE_EXILE_OP,
    }
)

_PERMANENT_TYPES: frozenset[str] = frozenset(
    {"artifact", "battle", "creature", "enchantment", "land", "planeswalker"}
)


# ---------------------------------------------------------------------------
# Shared helpers
# ---------------------------------------------------------------------------



def _card_type_line(card: Any, host: Any | None = None) -> str:
    if host is not None:
        chars = getattr(host, "characteristics_of", None)
        if callable(chars):
            try:
                view = chars(card)
                tl = getattr(view, "type_line", None)
                if isinstance(tl, str) and tl.strip():
                    return tl
            except Exception:
                pass
    tl = getattr(card, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_tl = ann.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    db = getattr(host, "db", None) if host is not None else None
    oracle_id = getattr(card, "oracle_id", None)
    if db is not None and isinstance(oracle_id, str) and oracle_id:
        getter = getattr(db, "get", None)
        if callable(getter):
            try:
                rec = getter(oracle_id)
                if rec is not None:
                    rec_tl = getattr(rec, "type_line", None)
                    if isinstance(rec_tl, str) and rec_tl.strip():
                        return rec_tl
            except Exception:
                pass
    return ""


def _card_type_parts(card: Any, host: Any | None = None) -> tuple[frozenset[str], frozenset[str]]:
    tl = _card_type_line(card, host)
    if not tl:
        return frozenset(), frozenset()
    parsed = type_parts(tl)
    if isinstance(parsed, tuple) and len(parsed) == 2:
        card_types, subtypes = parsed
        return (
            frozenset(str(t).casefold() for t in card_types),
            frozenset(str(s).casefold() for s in subtypes),
        )
    if isinstance(parsed, tuple) and len(parsed) >= 3:
        # quorune.characteristic_evaluation.type_parts -> (types, subtypes, supertypes)
        card_types, subtypes = parsed[0], parsed[1]
        return (
            frozenset(str(t).casefold() for t in card_types),
            frozenset(str(s).casefold() for s in subtypes),
        )
    return frozenset(), frozenset()


def _card_name(card: Any, host: Any | None = None) -> str:
    name = getattr(card, "printed_name", None)
    if isinstance(name, str) and name.strip():
        return name
    name = getattr(card, "name", None)
    if isinstance(name, str) and name.strip():
        return name
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        ann_name = ann.get("name")
        if isinstance(ann_name, str) and ann_name.strip():
            return ann_name
    return str(getattr(card, "ref", "Token"))


def _is_nonland_permanent(card: Any, host: Any | None = None) -> bool:
    if getattr(card, "zone", None) != "battlefield":
        return False
    types, _subtypes = _card_type_parts(card, host)
    if not types:
        return False
    if "land" in types:
        return False
    return bool(types & _PERMANENT_TYPES)


def _is_indestructible(card: Any, host: Any | None = None) -> bool:
    if host is not None:
        chars = getattr(host, "characteristics_of", None)
        if callable(chars):
            try:
                view = chars(card)
                kws = getattr(view, "keywords", ()) or ()
                if any(str(kw).casefold() == "indestructible" for kw in kws):
                    return True
            except Exception:
                pass
    for attr in ("keywords", "temporary_keywords"):
        kws = getattr(card, attr, None) or ()
        if any(str(kw).casefold() == "indestructible" for kw in kws):
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("indestructible"):
            return True
        for key in ("keywords", "granted_keywords", "temporary_keywords"):
            vals = ann.get(key)
            if isinstance(vals, (list, tuple, set, frozenset)):
                if any(str(v).casefold() == "indestructible" for v in vals):
                    return True
    return False


def _has_changeling(card: Any, host: Any | None = None) -> bool:
    if host is not None:
        chars = getattr(host, "characteristics_of", None)
        if callable(chars):
            try:
                view = chars(card)
                kws = getattr(view, "keywords", ()) or ()
                if any(str(kw).casefold() == "changeling" for kw in kws):
                    return True
            except Exception:
                pass
    for attr in ("keywords", "temporary_keywords"):
        kws = getattr(card, attr, None) or ()
        if any(str(kw).casefold() == "changeling" for kw in kws):
            return True
    ann = getattr(card, "annotations", None)
    if isinstance(ann, Mapping):
        if ann.get("changeling") or ann.get("all_creature_types"):
            return True
        for key in ("keywords", "granted_keywords", "temporary_keywords"):
            vals = ann.get(key)
            if isinstance(vals, (list, tuple, set, frozenset)):
                if any(str(v).casefold() == "changeling" for v in vals):
                    return True
    return False


def _emit_event(
    sink: Any,
    code: str,
    summary: str,
    details: Mapping[str, Any],
    *,
    changed_players: Sequence[str] = (),
    actor: str | None = None,
) -> None:
    log_fn = getattr(sink, "_log", None)
    if callable(log_fn):
        log_fn(
            actor,
            code,
            summary,
            dict(details),
            changed_players=list(changed_players),
            importance=2,
        )


def _next_stack_id(state: Any) -> str:
    existing = {str(getattr(item, "stack_id", "")) for item in state.stack}
    seq = len(state.stack) + 1
    while str(seq) in existing:
        seq += 1
    return str(seq)


# ---------------------------------------------------------------------------
# Fortunate Few helpers
# ---------------------------------------------------------------------------

def fortunate_few_player_order(state: Any, controller: str) -> tuple[str, ...]:
    """Return in-game seats starting with ``controller``, then each other
    in-game player in APNAP turn order (CR 101.4)."""
    ordered = apnap_order(tuple(state.turn_order), controller)
    result: list[str] = []
    for seat in ordered:
        player = state.players.get(seat)
        if player is not None and getattr(player, "in_game", True):
            result.append(seat)
    return tuple(result)


def fortunate_few_legal_refs(
    host: Any,
    chooser: str,
    already_chosen: Sequence[str] = (),
) -> tuple[str, ...]:
    """Return sorted refs of nonland permanents ``chooser`` doesn't control
    that haven't been chosen yet."""
    excluded = set(already_chosen)
    refs: list[str] = []
    for card in host.state.cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) == chooser:
            continue
        if card.ref in excluded:
            continue
        if _is_nonland_permanent(card, host):
            refs.append(card.ref)
    return tuple(sorted(refs))


# ---------------------------------------------------------------------------
# Kindred Charge helpers
# ---------------------------------------------------------------------------

def card_has_creature_type(card: Any, creature_type: str, host: Any | None = None) -> bool:
    """Return True if ``card`` is a creature on the battlefield with
    ``creature_type`` (case-insensitive, respecting changeling)."""
    if getattr(card, "zone", None) != "battlefield":
        return False
    types, subtypes = _card_type_parts(card, host)
    if "creature" not in types:
        return False
    target = creature_type.strip().casefold()
    if not target:
        return False
    if target in subtypes:
        return True
    return _has_changeling(card, host)


def controlled_creatures_of_type(
    host: Any,
    controller: str,
    creature_type: str,
) -> tuple[Any, ...]:
    """Return creatures controlled by ``controller`` on the battlefield of
    ``creature_type``, ordered deterministically by ``object_id``."""
    matches = [
        card
        for card in host.state.cards.values()
        if getattr(card, "zone", None) == "battlefield"
        and getattr(card, "controller", None) == controller
        and card_has_creature_type(card, creature_type, host)
    ]
    return tuple(sorted(matches, key=lambda c: str(c.object_id)))


def available_creature_types_for_controller(
    host: Any,
    controller: str,
) -> tuple[str, ...]:
    """Return sorted unique creature subtypes among creatures controlled by
    ``controller`` on the battlefield."""
    found: set[str] = set()
    for card in host.state.cards.values():
        if getattr(card, "zone", None) != "battlefield":
            continue
        if getattr(card, "controller", None) != controller:
            continue
        types, subtypes = _card_type_parts(card, host)
        if "creature" not in types:
            continue
        for st in subtypes:
            if st:
                found.add(st.title())
    return tuple(sorted(found))


def queue_kindred_charge_end_step_triggers(host: Any) -> list[str]:
    """Queue delayed exile triggers for any active Kindred Charge riders on
    ``PlayerState.stats`` at the beginning of the next end step (CR 603.7b).

    Returns the list of newly queued ``stack_id`` values.
    """
    state = host.state
    queued: list[str] = []
    for seat in tuple(state.turn_order):
        player = state.players.get(seat)
        if player is None or not getattr(player, "in_game", True):
            continue
        riders = player.stats.get(KINDRED_CHARGE_RIDERS_STAT)
        if not isinstance(riders, list) or not riders:
            continue
        for rider in riders:
            if not isinstance(rider, dict) or not rider.get("active"):
                continue
            token_ids = tuple(str(oid) for oid in rider.get("token_object_ids", ()) if oid)
            rider["active"] = False
            alive_ids = tuple(
                oid
                for oid in token_ids
                if oid in state.cards and state.cards[oid].zone == "battlefield"
            )
            if not alive_ids:
                continue
            stack_id = _next_stack_id(state)
            effect = {
                "op": KINDRED_CHARGE_EXILE_OP,
                "p2_b4_38_version": 1,
                "_actor": seat,
                "player": seat,
                "_source_ref": str(rider.get("source_ref", "")),
                "_source_object_id": rider.get("source_object_id"),
                "token_object_ids": list(alive_ids),
                "rider_id": str(rider.get("rider_id", "")),
            }
            item = StackItem(
                stack_id=stack_id,
                ref=f"stack:{stack_id}",
                kind="trigger",
                controller=seat,
                card_object_id=None,
                source_object_id=rider.get("source_object_id"),
                label=f"{KINDRED_CHARGE_NAME} delayed exile trigger",
                context={"effects": [effect]},
            )
            state.stack.append(item)
            queued.append(stack_id)
    return queued


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FortunateFewIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    chosen_refs: tuple[str, ...]
    player_choices: tuple[tuple[str, str | None], ...]
    reason: str = ""


@dataclass(frozen=True, slots=True)
class KindredChargeIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    chosen_creature_type: str
    reason: str = ""


@dataclass(frozen=True, slots=True)
class KindredChargeDelayedExileIntent:
    actor: str
    source_ref: str
    source_object_id: str | None
    token_object_ids: tuple[str, ...]
    rider_id: str
    reason: str = ""


P2_B4_38_INTENT_TYPES: tuple[type, ...] = (
    FortunateFewIntent,
    KindredChargeIntent,
    KindredChargeDelayedExileIntent,
)


# ---------------------------------------------------------------------------
# Intent execution
# ---------------------------------------------------------------------------

def _execute_fortunate_few(sink: Any, intent: FortunateFewIntent) -> dict[str, Any]:
    state = sink.state
    reason = intent.reason or FORTUNATE_FEW_NAME
    chosen_set = set(intent.chosen_refs)

    to_destroy: list[Any] = []
    indestructible_skipped: list[str] = []
    for card in sorted(state.cards.values(), key=lambda c: str(c.object_id)):
        if not _is_nonland_permanent(card, sink):
            continue
        if card.ref in chosen_set:
            continue
        if _is_indestructible(card, sink):
            indestructible_skipped.append(card.ref)
            continue
        to_destroy.append(card)

    destroyed_refs: list[str] = []
    changed_players: set[str] = set()
    if to_destroy:
        from ..zone_transitions import ZoneTransitionOwner

        changes = [(card.object_id, "graveyard") for card in to_destroy]
        destroyed_refs = [card.ref for card in to_destroy]
        for card in to_destroy:
            changed_players.add(card.owner)
            changed_players.add(card.controller)
        ZoneTransitionOwner(sink).move_cards_simultaneously(
            changes,
            reason=reason,
        )

    payload = {
        "controller": intent.actor,
        "source_ref": intent.source_ref,
        "chosen_refs": list(intent.chosen_refs),
        "player_choices": [
            {"seat": seat, "ref": ref} for seat, ref in intent.player_choices
        ],
        "destroyed_refs": destroyed_refs,
        "indestructible_refs": indestructible_skipped,
    }
    _emit_event(
        sink,
        FORTUNATE_FEW_EVENT,
        (
            f"{FORTUNATE_FEW_NAME}: kept {len(intent.chosen_refs)} chosen "
            f"nonland permanent(s), destroyed {len(destroyed_refs)} other "
            f"nonland permanent(s) ({len(indestructible_skipped)} indestructible)."
        ),
        payload,
        changed_players=sorted(changed_players),
        actor=intent.actor,
    )
    return payload


def _execute_kindred_charge(sink: Any, intent: KindredChargeIntent) -> dict[str, Any]:
    state = sink.state
    reason = intent.reason or KINDRED_CHARGE_NAME
    chosen_type = intent.chosen_creature_type.strip()
    sources = controlled_creatures_of_type(sink, intent.actor, chosen_type)

    created_ids: list[str] = []
    created_refs: list[str] = []
    source_refs: list[str] = []

    player = state.players.get(intent.actor)
    rider_list: list[dict[str, Any]] = []
    if player is not None:
        existing_riders = player.stats.get(KINDRED_CHARGE_RIDERS_STAT)
        if isinstance(existing_riders, list):
            rider_list = existing_riders
        else:
            player.stats[KINDRED_CHARGE_RIDERS_STAT] = rider_list
    rider_id = f"kc:{intent.source_ref}:{len(rider_list) + 1}"

    for card in sources:
        source_refs.append(card.ref)
        token_name = _card_name(card, sink)
        new_ids = list(
            sink.create_token(
                intent.actor,
                name=token_name,
                quantity=1,
                copy_of=card.object_id,
                copy_source_zone="battlefield",
                temporary_keywords=("haste",),
                reason=reason,
            )
        )
        for tok_handle in new_ids:
            tok = state.cards.get(tok_handle) or _card_by_ref(sink, tok_handle)
            if tok is not None:
                created_ids.append(tok.object_id)
                created_refs.append(tok.ref)
                if isinstance(tok.annotations, dict):
                    tok.annotations["kindred_charge_token"] = True
                    tok.annotations["kindred_charge_rider_id"] = rider_id
                    tok.annotations["kindred_charge_chosen_type"] = chosen_type
                    granted = tok.annotations.get("granted_keywords")
                    if isinstance(granted, list):
                        if "haste" not in (str(k).casefold() for k in granted):
                            granted.append("haste")
                    else:
                        tok.annotations["granted_keywords"] = ["haste"]
            else:
                created_ids.append(tok_handle)

    if created_ids and player is not None:
        rider_list.append(
            {
                "rider_id": rider_id,
                "controller": intent.actor,
                "source_ref": intent.source_ref,
                "source_object_id": intent.source_object_id,
                "chosen_creature_type": chosen_type,
                "token_object_ids": list(created_ids),
                "token_refs": list(created_refs),
                "created_turn": getattr(state, "turn_number", None),
                "active": True,
            }
        )

    payload = {
        "controller": intent.actor,
        "source_ref": intent.source_ref,
        "chosen_creature_type": chosen_type,
        "source_refs": source_refs,
        "tokens_created": created_ids,
        "token_refs": created_refs,
        "rider_id": rider_id if created_ids else None,
        "haste_granted": bool(created_ids),
    }
    _emit_event(
        sink,
        KINDRED_CHARGE_EVENT,
        (
            f"{KINDRED_CHARGE_NAME}: chose {chosen_type}; created "
            f"{len(created_ids)} token copy/copies with haste (exile at next end step)."
        ),
        payload,
        changed_players=[intent.actor] if created_ids else [],
        actor=intent.actor,
    )
    return payload


def _execute_kindred_charge_delayed_exile(
    sink: Any,
    intent: KindredChargeDelayedExileIntent,
) -> dict[str, Any]:
    state = sink.state
    reason = intent.reason or f"{KINDRED_CHARGE_NAME} delayed exile"
    alive = [
        state.cards[oid]
        for oid in intent.token_object_ids
        if oid in state.cards and state.cards[oid].zone == "battlefield"
    ]
    exiled_ids: list[str] = []
    exiled_refs: list[str] = []
    if alive:
        from ..zone_transitions import ZoneTransitionOwner

        exiled_ids = [card.object_id for card in alive]
        exiled_refs = [card.ref for card in alive]
        transition = ZoneTransitionOwner(sink)
        for card in alive:
            transition.move_card(
                card.object_id,
                "exile",
                reason=reason,
                exiling_controller=intent.actor,
            )

    payload = {
        "controller": intent.actor,
        "source_ref": intent.source_ref,
        "rider_id": intent.rider_id,
        "exiled_object_ids": exiled_ids,
        "exiled_refs": exiled_refs,
    }
    _emit_event(
        sink,
        KINDRED_CHARGE_EXILE_EVENT,
        (
            f"{KINDRED_CHARGE_NAME}: delayed end-step trigger exiled "
            f"{len(exiled_ids)} token(s)."
        ),
        payload,
        changed_players=[intent.actor] if exiled_ids else [],
        actor=intent.actor,
    )
    return payload


def execute_p2_b4_38_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, FortunateFewIntent):
        return intent.actor, _execute_fortunate_few(sink, intent)
    if isinstance(intent, KindredChargeIntent):
        return intent.actor, _execute_kindred_charge(sink, intent)
    if isinstance(intent, KindredChargeDelayedExileIntent):
        return intent.actor, _execute_kindred_charge_delayed_exile(sink, intent)
    raise TypeError(f"Unsupported p2_b4_38 intent type: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binder
# ---------------------------------------------------------------------------

def bind_p2_b4_38_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_38_OPS:
        return None
    if raw_effect.get("p2_b4_38_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_38_version for {op!r}")

    bound = dict(raw_effect)
    actor = bound.get("_actor") or bound.get("player")
    if actor == "$controller" or not actor:
        actor = getattr(item, "controller", None)
    if not isinstance(actor, str) or not actor:
        raise SemanticNodeError(f"Missing controller for {op!r}")
    bound["_actor"] = actor
    bound.setdefault("player", actor)

    source_object_id = bound.get("_source_object_id") or getattr(item, "source_object_id", None)
    if source_object_id is not None:
        bound["_source_object_id"] = source_object_id
        card = host.state.cards.get(source_object_id)
        if card is not None:
            bound.setdefault("_source_ref", card.ref)
    bound.setdefault("_source_ref", str(getattr(item, "stack_id", "")))
    return bound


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
