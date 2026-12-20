"""Consolidated P2 Stage B runtime module: draw_library_06_runtime.

Bundles: p2_b1_13_runtime, p2_b7_37_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping
import random

from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from .semantic_runtime_helpers_01 import shared_stack_source_ids_f6bcfd86 as _stack_source_ids
from ..characteristic_evaluation import type_parts
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_6554e55c as _current_turn_sequence
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_f4d5c2a5 as _ensure_stats_list
from .semantic_runtime_helpers_01 import shared_log_event_94dfe0c7 as _log_event
from .semantic_runtime_helpers_02 import shared_card_by_ref_e07b1332 as _card_by_ref
from .semantic_runtime_helpers_02 import shared_card_by_oid_687b2761 as _card_by_oid
from .semantic_runtime_helpers_01 import shared_card_db_entry_39b59279 as _card_db_entry


# === p2_b1_13_runtime ===
# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

PALADIN_DANSE_NAME = "Paladin Danse, Steel Maverick"
PALADIN_DANSE_ORACLE_ID = "ac830812-2f33-4f9e-ba3a-ea665989011c"
PALADIN_DANSE_TEMPLATE_ID = "p2-b1-13-paladin-danse-indestructible-v1"
PALADIN_DANSE_OP = "p2_b1_13_paladin_danse_indestructible"
PALADIN_DANSE_HANDLER_ID = "p2.b1_13.paladin_danse.indestructible.v1"
PALADIN_DANSE_CAPABILITY = "activation.grant_indestructible.controlled_artifact_or_human_eot"
PALADIN_DANSE_RUNTIME_DEPS: tuple[str, ...] = (
    "activation.source_zone_change.fixed",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "permanent.indestructible.ordinary",
)

ENHANCED_SURVEILLANCE_NAME = "Enhanced Surveillance"
ENHANCED_SURVEILLANCE_ORACLE_ID = "bfb5104b-01e3-4d37-ac93-1dc342121531"
ENHANCED_SURVEILLANCE_TEMPLATE_ID = "p2-b1-13-enhanced-surveillance-surveil-bonus-v1"
ENHANCED_SURVEILLANCE_OP = "p2_b1_13_enhanced_surveillance_surveil_bonus"
ENHANCED_SURVEILLANCE_CAPABILITY = "static.surveil.optional_additional_two_cards"
ENHANCED_SURVEILLANCE_GRANT_KEYWORD = "You may look at two additional cards while you surveil"

TANGLETROVE_KELP_NAME = "Tangletrove Kelp"
TANGLETROVE_KELP_ORACLE_ID = "1d7d9404-cad6-4c1a-bd47-7a31ebb2791c"
TANGLETROVE_KELP_TEMPLATE_ID = "p2-b1-13-tangletrove-kelp-animate-clues-v1"
TANGLETROVE_KELP_OP = "p2_b1_13_tangletrove_kelp_animate_clues"
TANGLETROVE_KELP_HANDLER_ID = "p2.b1_13.tangletrove_kelp.animate_clues.v1"
TANGLETROVE_KELP_CAPABILITY = "trigger.combat_begin.animate_other_clues_6_6_plant_eot"
TANGLETROVE_KELP_RUNTIME_DEPS: tuple[str, ...] = (
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "trigger.placement.apnap",
)

DUSK_LEGION_SERGEANT_NAME = "Dusk Legion Sergeant"
DUSK_LEGION_SERGEANT_ORACLE_ID = "f8b12c43-d83a-4e5b-a525-5ee1ae850817"
DUSK_LEGION_SERGEANT_TEMPLATE_ID = "p2-b1-13-dusk_legion_sergeant-grant-persist-v1"
DUSK_LEGION_SERGEANT_OP = "p2_b1_13_dusk_legion_sergeant_grant_persist"
DUSK_LEGION_SERGEANT_HANDLER_ID = "p2.b1_13.dusk_legion_sergeant.grant_persist.v1"
DUSK_LEGION_SERGEANT_CAPABILITY = "activation.grant_persist.controlled_nontoken_vampires_eot"
DUSK_LEGION_SERGEANT_RUNTIME_DEPS: tuple[str, ...] = (
    "activation.source_zone_change.fixed",
    "continuous.resolution.fixed_characteristics_until_end_of_turn",
    "counter.producer.effect_entry",
    "counter.producer.persist",
)

GRANTED_PERSIST_PROGRAM_KEY = "granted:keyword:persist:v1"
GRANTED_PERSIST_ABILITY_ID = "granted:keyword:persist"

P2_B1_13_ORACLE_IDS: tuple[str, ...] = (
    PALADIN_DANSE_ORACLE_ID,
    ENHANCED_SURVEILLANCE_ORACLE_ID,
    TANGLETROVE_KELP_ORACLE_ID,
    DUSK_LEGION_SERGEANT_ORACLE_ID,
)

# ---------------------------------------------------------------------------
# Stack-effect binding hook (called from stack_effect_binding.py)
# ---------------------------------------------------------------------------




def bind_p2_b1_13_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    """Bind resolving stack-item source metadata for ``p2-b1-13`` operations."""
    op = raw_effect.get("op")
    if op == TANGLETROVE_KELP_OP:
        if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
            raise ValueError("Tangletrove Kelp trigger requires a resolving triggered ability")
        source_obj_id, source_logical_id = _stack_source_ids(host, item)
        return {
            **dict(raw_effect),
            "_source_object_id": source_obj_id,
            "_source_logical_object_id": source_logical_id,
        }
    if op == PALADIN_DANSE_OP:
        if item.context.get("currently_resolving") is not True:
            raise ValueError("Paladin Danse activation requires a resolving stack item")
        return {**dict(raw_effect), "_actor": item.controller}
    if op == DUSK_LEGION_SERGEANT_OP:
        if item.context.get("currently_resolving") is not True:
            raise ValueError("Dusk Legion Sergeant activation requires a resolving stack item")
        return {**dict(raw_effect), "_actor": item.controller}
    return None


# ---------------------------------------------------------------------------
# Enhanced Surveillance static surveil-bonus hook (called from engine_coordination.py)
# ---------------------------------------------------------------------------


_ENHANCED_SURVEILLANCE_LINE = "you may look at an additional two cards each time you surveil."


def surveil_grant_keywords_for_card(engine: Any, card: Any, effective: Mapping[str, Any]) -> tuple[str, ...]:
    """Return synthetic optional surveil grant keywords contributed by a battlefield static ability."""
    if card.zone != "battlefield" or card.phased_out or card.face_down:
        return ()
    if effective.get("abilities_removed"):
        return ()
    semantics = getattr(engine, "semantics", None)
    grants: list[str] = []
    if semantics is not None and card.oracle_id:
        for program in semantics.programs_for_oracle(card.oracle_id):
            if program.active_zone != "battlefield" or program.event != "continuous":
                continue
            if not engine.semantic_program_is_current_trusted(program):
                continue
            for eff in program.effects:
                if (
                    isinstance(eff, Mapping)
                    and eff.get("op") == ENHANCED_SURVEILLANCE_OP
                    and eff.get("additional_looks") == 2
                    and eff.get("optional") is True
                ):
                    grants.append(ENHANCED_SURVEILLANCE_GRANT_KEYWORD)
    if grants:
        return tuple(grants)
    oracle_text = str(effective.get("oracle_text") or "")
    for line in oracle_text.splitlines():
        if " ".join(line.strip().split()).casefold() == _ENHANCED_SURVEILLANCE_LINE:
            grants.append(ENHANCED_SURVEILLANCE_GRANT_KEYWORD)
    return tuple(grants)


# ---------------------------------------------------------------------------
# 1. Paladin Danse, Steel Maverick
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PaladinDanseIndestructibleIntent:
    actor: str
    stack_ref: str
    keyword: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.keyword, self.reason)):
            raise SemanticNodeError("Paladin Danse indestructible intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class PaladinDanseIndestructibleHandler:
    operation: str = PALADIN_DANSE_OP
    handler_id: str = PALADIN_DANSE_HANDLER_ID
    schema_version: int = 1
    family: str = "continuous.ability_grant"
    rule_references: tuple[str, ...] = ("602.2", "611.2c", "613.1f", "702.12")
    capability_dependencies: tuple[str, ...] = PALADIN_DANSE_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Paladin Danse activation requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        keyword = str(effect.get("keyword") or "Indestructible")
        if keyword != "Indestructible":
            raise SemanticNodeError(f"Unsupported Paladin Danse keyword {keyword!r}")
        intent = PaladinDanseIndestructibleIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            keyword=keyword,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_paladin_danse_indestructible_intent(
    sink: Any,
    intent: PaladinDanseIndestructibleIntent,
) -> tuple[str, ...]:
    """Grant indestructible until end of turn to controlled artifact or Human creatures (CR 611.2c)."""
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
    from ..continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Paladin Danse requires its current resolving stack ability")

    targets = []
    for card in sink.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != intent.actor:
            continue
        types, subtypes, _ = sink._effective_type_parts(card)
        if "creature" in types and ("artifact" in types or "human" in subtypes):
            targets.append(card)
    targets.sort(key=lambda c: c.ref)
    if not targets:
        return ()

    src_oid, src_lid = _stack_source_ids(sink, item)
    if not src_oid or not src_lid:
        src_oid = src_lid = None
    source = ResolutionEffectSource(
        stack_ref=item.ref,
        object_id=src_oid,
        logical_object_id=src_lid,
    )
    create_resolution_continuous_effect(
        sink,
        source=source,
        targets=targets,
        layer=Layer.ABILITY,
        sublayer="6",
        operations=(ContinuousOperation("add_ability", intent.keyword),),
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
    )
    refs = tuple(card.ref for card in targets)
    sink._log(
        intent.actor,
        "effect.mass_modify",
        f"Controlled artifact and Human creatures gained {intent.keyword.lower()} until end of turn.",
        {"objects": list(refs), "keywords": [intent.keyword], "reason": intent.reason},
        importance=1,
        changed_objects=[card.object_id for card in targets],
    )
    return refs


# ---------------------------------------------------------------------------
# 3. Tangletrove Kelp
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class TangletroveKelpAnimateIntent:
    actor: str
    stack_ref: str
    source_object_id: str | None
    source_logical_object_id: str | None
    power: int
    toughness: int
    add_card_types: tuple[str, ...]
    add_subtypes: tuple[str, ...]
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Tangletrove Kelp animate intent requires nonempty identities")
        if type(self.power) is not int or type(self.toughness) is not int:
            raise SemanticNodeError("Tangletrove Kelp power and toughness must be exact integers")
        if not self.add_card_types or not self.add_subtypes:
            raise SemanticNodeError("Tangletrove Kelp requires card types and subtypes to add")


@dataclass(frozen=True, slots=True)
class TangletroveKelpAnimateHandler:
    operation: str = TANGLETROVE_KELP_OP
    handler_id: str = TANGLETROVE_KELP_HANDLER_ID
    schema_version: int = 1
    family: str = "continuous.animation"
    rule_references: tuple[str, ...] = ("507.1", "603.2", "611.2c", "613.1d", "613.4b")
    capability_dependencies: tuple[str, ...] = TANGLETROVE_KELP_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Tangletrove Kelp trigger requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        power = effect.get("power", 6)
        toughness = effect.get("toughness", 6)
        if type(power) is not int or type(toughness) is not int:
            raise SemanticNodeError("Tangletrove Kelp stats must be exact integers")
        card_types = tuple(str(t) for t in (effect.get("add_card_types") or ("Creature",)))
        subtypes = tuple(str(t) for t in (effect.get("add_subtypes") or ("Plant",)))
        raw_src_oid = effect.get("_source_object_id")
        raw_src_lid = effect.get("_source_logical_object_id")
        intent = TangletroveKelpAnimateIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            source_object_id=raw_src_oid if isinstance(raw_src_oid, str) and raw_src_oid else None,
            source_logical_object_id=raw_src_lid if isinstance(raw_src_lid, str) and raw_src_lid else None,
            power=power,
            toughness=toughness,
            add_card_types=card_types,
            add_subtypes=subtypes,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_tangletrove_kelp_animate_intent(
    sink: Any,
    intent: TangletroveKelpAnimateIntent,
) -> tuple[str, ...]:
    """Animate other controlled Clues into 6/6 Plant creatures in addition to other types until EOT."""
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
    from ..continuous_effect_state import (
        ResolutionContinuousComponent,
        ResolutionEffectSource,
        create_resolution_continuous_effect_components,
    )

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Tangletrove Kelp requires its current resolving stack trigger")

    fallback_oid, fallback_lid = _stack_source_ids(sink, item)
    src_oid = intent.source_object_id or fallback_oid
    src_lid = intent.source_logical_object_id or fallback_lid

    targets = []
    for card in sink.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != intent.actor:
            continue
        # Exclude the original Tangletrove Kelp incarnation ("other Clues").
        if src_lid is not None and card.logical_object_id == src_lid:
            continue
        if src_lid is None and src_oid is not None and card.object_id == src_oid:
            continue
        _, subtypes, _ = sink._effective_type_parts(card)
        if "clue" in subtypes:
            targets.append(card)
    targets.sort(key=lambda c: c.ref)
    if not targets:
        return ()

    if not src_oid or not src_lid:
        eff_src_oid = eff_src_lid = None
    else:
        eff_src_oid, eff_src_lid = src_oid, src_lid
    source = ResolutionEffectSource(
        stack_ref=item.ref,
        object_id=eff_src_oid,
        logical_object_id=eff_src_lid,
    )
    components = (
        ResolutionContinuousComponent(
            Layer.TYPE,
            "4",
            (
                ContinuousOperation("add_types", intent.add_card_types, field="card_types"),
                ContinuousOperation("add_types", intent.add_subtypes, field="subtypes"),
            ),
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
        f"Other controlled Clues became {intent.power}/{intent.toughness} {' '.join(intent.add_subtypes)} creatures until end of turn.",
        {
            "objects": list(refs),
            "power": intent.power,
            "toughness": intent.toughness,
            "reason": intent.reason,
        },
        importance=1,
        changed_objects=[card.object_id for card in targets],
    )
    return refs


# ---------------------------------------------------------------------------
# 4. Dusk Legion Sergeant
# ---------------------------------------------------------------------------


def build_granted_persist_program() -> Any:
    """Build the canonical SemanticProgram for a granted Persist trigger (CR 702.79a)."""
    from ..death_return import DeathReturnSpec
    from ..rules.capabilities import load_default_capability_registry
    from ..semantics import SemanticProgram

    spec = DeathReturnSpec.for_keyword("persist")
    caps = load_default_capability_registry()
    deps = sorted(("counter.producer.effect_entry", spec.capability_id, "trigger.placement.apnap"))
    closure = caps.closure(deps, profile="commander_review")
    import hashlib

    oracle_hash = hashlib.sha256(f"CR {spec.rule_id}: Persist".encode("utf-8")).hexdigest()
    rulings_hash = hashlib.sha256(b"2023-11-10:Dusk Legion Sergeant").hexdigest()
    return SemanticProgram(
        key=GRANTED_PERSIST_PROGRAM_KEY,
        oracle_id="keyword:persist",
        ability_id=GRANTED_PERSIST_ABILITY_ID,
        event="permanent.graveyard.self",
        active_zone="battlefield",
        effects=[spec.effect_descriptor()],
        event_condition=spec.event_condition(),
        trust_level="trusted",
        label="Persist",
        requires_arbiter=False,
        provenance={
            "granted_only": True,
            "keyword": "persist",
            "rule_id": spec.rule_id,
            "source_oracle_hash": oracle_hash,
            "source_rulings_hash": rulings_hash,
            "authored_by": "quorune.semantic_runtime.draw_library_06_runtime",
            "review_status": "reviewed",
        },
        tests=["tests.test_p2_sb_07.P2Sb07DuskLegionSergeantEngineTests.test_dusk_legion_sergeant_grants_persist_and_returns_under_owner_with_minus_counter"],
        capability_dependencies=deps,
        capability_closure=closure.to_dict(),
    )


@dataclass(frozen=True, slots=True)
class DuskLegionSergeantPersistIntent:
    actor: str
    stack_ref: str
    keyword: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.keyword, self.reason)):
            raise SemanticNodeError("Dusk Legion Sergeant persist intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class DuskLegionSergeantPersistHandler:
    operation: str = DUSK_LEGION_SERGEANT_OP
    handler_id: str = DUSK_LEGION_SERGEANT_HANDLER_ID
    schema_version: int = 1
    family: str = "continuous.ability_grant"
    rule_references: tuple[str, ...] = ("602.2", "611.2c", "613.1f", "702.79a")
    capability_dependencies: tuple[str, ...] = DUSK_LEGION_SERGEANT_RUNTIME_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        if context.source is None or not context.source.stack_ref:
            raise SemanticNodeError("Dusk Legion Sergeant activation requires a resolving stack item")
        actor = context.query.require_active_seat(context.actor)
        keyword = str(effect.get("keyword") or "Persist")
        if keyword != "Persist":
            raise SemanticNodeError(f"Unsupported Dusk Legion Sergeant keyword {keyword!r}")
        intent = DuskLegionSergeantPersistIntent(
            actor=actor,
            stack_ref=context.source.stack_ref,
            keyword=keyword,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_dusk_legion_sergeant_persist_intent(
    sink: Any,
    intent: DuskLegionSergeantPersistIntent,
) -> tuple[str, ...]:
    """Grant persist until end of turn to each controlled nontoken Vampire creature (CR 611.2c, 702.79a)."""
    from ..ability_fragments import GrantedTriggeredAbilitySpec, ability_fragment_to_dict
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
    from ..continuous_effect_state import ResolutionEffectSource, create_resolution_continuous_effect

    item = sink.state.stack[-1] if sink.state.stack else None
    if (
        item is None
        or item.ref != intent.stack_ref
        or item.controller != intent.actor
        or item.context.get("currently_resolving") is not True
    ):
        raise SemanticNodeError("Dusk Legion Sergeant requires its current resolving stack ability")

    targets = []
    for card in sink.state.cards.values():
        if card.zone != "battlefield" or card.phased_out or card.controller != intent.actor:
            continue
        if card.is_token:
            continue
        types, subtypes, _ = sink._effective_type_parts(card)
        if "creature" in types and "vampire" in subtypes:
            targets.append(card)
    targets.sort(key=lambda c: c.ref)
    if not targets:
        return ()

    if sink.semantics.get(GRANTED_PERSIST_PROGRAM_KEY) is None:
        sink.semantics.put(build_granted_persist_program())

    fragment = ability_fragment_to_dict(
        GrantedTriggeredAbilitySpec(
            ability_id=GRANTED_PERSIST_ABILITY_ID,
            semantic_key=GRANTED_PERSIST_PROGRAM_KEY,
            event="permanent.graveyard.self",
            label="Persist",
        )
    )
    src_oid, src_lid = _stack_source_ids(sink, item)
    if not src_oid or not src_lid:
        src_oid = src_lid = None
    source = ResolutionEffectSource(
        stack_ref=item.ref,
        object_id=src_oid,
        logical_object_id=src_lid,
    )
    create_resolution_continuous_effect(
        sink,
        source=source,
        targets=targets,
        layer=Layer.ABILITY,
        sublayer="6",
        operations=(
            ContinuousOperation("add_ability", "Persist"),
            ContinuousOperation("add_ability_fragment", fragment),
        ),
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
    )
    refs = tuple(card.ref for card in targets)
    sink._log(
        intent.actor,
        "effect.mass_modify",
        "Controlled nontoken Vampire creatures gained persist until end of turn.",
        {"objects": list(refs), "keywords": ["Persist"], "reason": intent.reason},
        importance=1,
        changed_objects=[card.object_id for card in targets],
    )
    return refs


# ---------------------------------------------------------------------------
# Aggregated registration & dispatch
# ---------------------------------------------------------------------------

P2_B1_13_HANDLERS = (
    PaladinDanseIndestructibleHandler(),
    TangletroveKelpAnimateHandler(),
    DuskLegionSergeantPersistHandler(),
)

P2_B1_13_INTENT_TYPES = (
    PaladinDanseIndestructibleIntent,
    TangletroveKelpAnimateIntent,
    DuskLegionSergeantPersistIntent,
)


def execute_p2_b1_13_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, PaladinDanseIndestructibleIntent):
        return intent.actor, execute_paladin_danse_indestructible_intent(sink, intent)
    if isinstance(intent, TangletroveKelpAnimateIntent):
        return intent.actor, execute_tangletrove_kelp_animate_intent(sink, intent)
    if isinstance(intent, DuskLegionSergeantPersistIntent):
        return intent.actor, execute_dusk_legion_sergeant_persist_intent(sink, intent)
    raise TypeError(f"Unsupported p2_b1_13 intent {type(intent).__name__}")


# === p2_b7_37_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

MOMIR_VIG_NAME = "Momir Vig, Simic Visionary"
MOMIR_VIG_GREEN_TEMPLATE_ID = "p2-b7-37-momir-vig-green-v1"
MOMIR_VIG_GREEN_OP = "p2_b7_37_momir_vig_green"
MOMIR_VIG_GREEN_HANDLER_ID = "choice.p2_b7_37.momir_vig_green.v1"
MOMIR_VIG_GREEN_CAPABILITY = "trigger.cast_spell.momir_vig_green_creature_tutor_top"
MOMIR_VIG_GREEN_EVENT = "p2.b7_37.momir_vig.green_resolved"
MOMIR_VIG_GREEN_STATS_KEY = "p2_b7_37_momir_vig_green_records"

MOMIR_VIG_BLUE_TEMPLATE_ID = "p2-b7-37-momir-vig-blue-v1"
MOMIR_VIG_BLUE_OP = "p2_b7_37_momir_vig_blue"
MOMIR_VIG_BLUE_HANDLER_ID = "choice.p2_b7_37.momir_vig_blue.v1"
MOMIR_VIG_BLUE_CAPABILITY = "trigger.cast_spell.momir_vig_blue_creature_reveal_draw"
MOMIR_VIG_BLUE_EVENT = "p2.b7_37.momir_vig.blue_resolved"
MOMIR_VIG_BLUE_STATS_KEY = "p2_b7_37_momir_vig_blue_records"

ORZHOV_PONTIFF_NAME = "Orzhov Pontiff"
ORZHOV_PONTIFF_HAUNT_TEMPLATE_ID = "p2-b7-37-orzhov-pontiff-haunt-v1"
ORZHOV_PONTIFF_HAUNT_OP = "p2_b7_37_orzhov_pontiff_haunt"
ORZHOV_PONTIFF_HAUNT_HANDLER_ID = "choice.p2_b7_37.orzhov_pontiff_haunt.v1"
ORZHOV_PONTIFF_HAUNT_CAPABILITY = "trigger.dies.orzhov_pontiff_haunt_exile"
ORZHOV_PONTIFF_HAUNT_EVENT = "p2.b7_37.orzhov_pontiff.haunt_resolved"
ORZHOV_PONTIFF_HAUNT_STATS_KEY = "p2_b7_37_orzhov_pontiff_haunt_links"

ORZHOV_PONTIFF_MODAL_TEMPLATE_ID = "p2-b7-37-orzhov-pontiff-modal-v1"
ORZHOV_PONTIFF_MODAL_OP = "p2_b7_37_orzhov_pontiff_modal"
ORZHOV_PONTIFF_MODAL_HANDLER_ID = "choice.p2_b7_37.orzhov_pontiff_modal.v1"
ORZHOV_PONTIFF_MODAL_CAPABILITY = (
    "trigger.etb_or_haunted_dies.orzhov_pontiff_modal_anthem_or_debuff"
)
ORZHOV_PONTIFF_MODAL_EVENT = "p2.b7_37.orzhov_pontiff.modal_resolved"
ORZHOV_PONTIFF_MODAL_STATS_KEY = "p2_b7_37_orzhov_pontiff_modal_records"
ORZHOV_PONTIFF_MODE_PUMP_OWN = "pump_own"
ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS = "debuff_others"

P2_B7_37_OPS: frozenset[str] = frozenset(
    {
        MOMIR_VIG_GREEN_OP,
        MOMIR_VIG_BLUE_OP,
        ORZHOV_PONTIFF_HAUNT_OP,
        ORZHOV_PONTIFF_MODAL_OP,
    }
)


# ---------------------------------------------------------------------------
# Generic helpers
# ---------------------------------------------------------------------------















def _card_type_line(host_or_query: Any, card: Any) -> str:
    if card is None:
        return ""
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        ann_tl = annotations.get("type_line")
        if isinstance(ann_tl, str) and ann_tl.strip():
            return ann_tl
    entry = _card_db_entry(host_or_query, card)
    tl = getattr(entry, "type_line", None)
    if isinstance(tl, str) and tl.strip():
        return tl
    return ""


def _card_colors(host_or_query: Any, card: Any) -> frozenset[str]:
    if card is None:
        return frozenset()
    colors: set[str] = set()
    annotations = getattr(card, "annotations", None) or {}
    if isinstance(annotations, Mapping):
        ann_colors = annotations.get("colors")
        if isinstance(ann_colors, (list, tuple, set, frozenset)):
            for c in ann_colors:
                if isinstance(c, str) and c.strip():
                    colors.add(c.strip().upper())
            if colors:
                return frozenset(colors)
    entry = _card_db_entry(host_or_query, card)
    if entry is not None:
        entry_colors = getattr(entry, "colors", None)
        if isinstance(entry_colors, (list, tuple, set, frozenset)):
            for c in entry_colors:
                if isinstance(c, str) and c.strip():
                    colors.add(c.strip().upper())
            if colors:
                return frozenset(colors)
        mana_cost = str(getattr(entry, "mana_cost", "") or "")
        for sym in ("W", "U", "B", "R", "G"):
            if f"{{{sym}" in mana_cost or f"/{sym}}}" in mana_cost:
                colors.add(sym)
    return frozenset(colors)


def _is_creature_card(host_or_query: Any, card: Any) -> bool:
    tl = _card_type_line(host_or_query, card)
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


def is_green_creature_spell(host_or_query: Any, card: Any) -> bool:
    return _is_creature_card(host_or_query, card) and "G" in _card_colors(host_or_query, card)


def is_blue_creature_spell(host_or_query: Any, card: Any) -> bool:
    return _is_creature_card(host_or_query, card) and "U" in _card_colors(host_or_query, card)


def _library_creature_refs(host_or_query: Any, controller: str) -> tuple[str, ...]:
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return ()
    library = (getattr(pstate, "zones", None) or {}).get("library") or []
    cards = getattr(state, "cards", None) or {}
    refs: list[str] = []
    for oid in library:
        card = cards.get(oid)
        if card is not None and _is_creature_card(host_or_query, card):
            refs.append(str(getattr(card, "ref", oid)))
    return tuple(refs)


def _battlefield_creature_cards(host_or_query: Any) -> list[Any]:
    state = _resolve_state(host_or_query)
    cards = getattr(state, "cards", None) or {}
    result: list[Any] = []
    for card in cards.values():
        if str(getattr(card, "zone", "") or "") != "battlefield":
            continue
        if _is_creature_card(host_or_query, card):
            result.append(card)
    return result


def _battlefield_creature_refs(host_or_query: Any) -> tuple[str, ...]:
    return tuple(
        str(getattr(card, "ref", card.object_id))
        for card in _battlefield_creature_cards(host_or_query)
    )


def _resolve_target_ref(effect: Mapping[str, Any], item: Any) -> str:
    for key in ("target_ref", "haunted_ref", "target"):
        raw = effect.get(key)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    targets = effect.get("targets")
    if isinstance(targets, (list, tuple)) and targets:
        first = targets[0]
        if isinstance(first, str) and first.strip():
            return first.strip()
        if isinstance(first, Mapping):
            for key in ("ref", "target_ref", "object_id"):
                val = first.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("target_ref", "haunted_ref", "target"):
            raw = context.get(key)
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
        ctx_targets = context.get("targets")
        if isinstance(ctx_targets, (list, tuple)) and ctx_targets:
            first = ctx_targets[0]
            if isinstance(first, str) and first.strip():
                return first.strip()
    return ""


def _resolve_spell_ref(effect: Mapping[str, Any], item: Any) -> str:
    for key in ("spell_ref", "cast_spell_ref", "triggering_spell_ref"):
        raw = effect.get(key)
        if isinstance(raw, str) and raw.strip():
            return raw.strip()
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        for key in ("spell_ref", "cast_spell_ref", "triggering_spell_ref"):
            raw = context.get(key)
            if isinstance(raw, str) and raw.strip():
                return raw.strip()
    return ""


def _resolve_pontiff_mode(effect: Mapping[str, Any], item: Any) -> str | None:
    sources: list[Any] = [effect]
    context = getattr(item, "context", None)
    if isinstance(context, Mapping):
        sources.append(context)
    for src in sources:
        raw = src.get("mode")
        if isinstance(raw, str):
            norm = raw.strip().lower()
            if norm in (ORZHOV_PONTIFF_MODE_PUMP_OWN, "pump", "plus", "0", "mode_0"):
                return ORZHOV_PONTIFF_MODE_PUMP_OWN
            if norm in (ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS, "debuff", "minus", "1", "mode_1"):
                return ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS
        if isinstance(raw, int) and not isinstance(raw, bool):
            if raw == 0:
                return ORZHOV_PONTIFF_MODE_PUMP_OWN
            if raw == 1:
                return ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS
    return None


def _move_card_to_zone(
    sink: Any,
    card: Any,
    dest_zone: str,
    *,
    owner_seat: str,
    exiling_controller: str | None = None,
) -> None:
    oid = str(getattr(card, "object_id", "") or "")
    if callable(getattr(sink, "active_seats", None)) and callable(getattr(sink, "move_card", None)):
        from ..zone_transitions import ZoneTransitionOwner

        if dest_zone == "exile" and exiling_controller is not None:
            ZoneTransitionOwner(sink).move_card(
                oid,
                dest_zone,
                controller=owner_seat,
                exiling_controller=exiling_controller,
            )
        else:
            ZoneTransitionOwner(sink).move_card(oid, dest_zone, controller=owner_seat)
        return
    if callable(getattr(sink, "move_card", None)):
        sink.move_card(oid, dest_zone, controller=owner_seat)
        return
    state = _resolve_state(sink)
    players = getattr(state, "players", None) or {}
    old_zone = str(getattr(card, "zone", "") or "")
    old_owner = str(getattr(card, "owner", "") or owner_seat)
    old_pstate = players.get(old_owner)
    if old_pstate is not None and old_zone:
        old_list = (getattr(old_pstate, "zones", None) or {}).get(old_zone)
        if isinstance(old_list, list) and oid in old_list:
            old_list.remove(oid)
    dest_pstate = players.get(owner_seat)
    if dest_pstate is not None:
        dest_zones = getattr(dest_pstate, "zones", None)
        if isinstance(dest_zones, dict):
            dest_list = dest_zones.setdefault(dest_zone, [])
            if oid not in dest_list:
                dest_list.append(oid)
    card.zone = dest_zone


def _shuffle_library(sink: Any, library: list[str], *, seed_tag: str) -> None:
    if len(library) <= 1:
        return
    rng = getattr(sink, "rng", None)
    if isinstance(rng, random.Random):
        rng.shuffle(library)
        return
    random.Random(seed_tag).shuffle(library)


def _apply_eot_pt_mod(
    card: Any,
    *,
    power_delta: int,
    toughness_delta: int,
    source_ref: str,
    source_tag: str,
    turn_sequence: int,
) -> None:
    anns = getattr(card, "annotations", None)
    if not isinstance(anns, dict):
        anns = dict(anns) if isinstance(anns, Mapping) else {}
        card.annotations = anns
    anns["power_mod"] = int(anns.get("power_mod", 0) or 0) + power_delta
    anns["toughness_mod"] = int(anns.get("toughness_mod", 0) or 0) + toughness_delta
    temp_mods = anns.get("temporary_modifiers")
    if not isinstance(temp_mods, list):
        temp_mods = []
        anns["temporary_modifiers"] = temp_mods
    temp_mods.append(
        {
            "source_ref": source_ref,
            "power_delta": power_delta,
            "toughness_delta": toughness_delta,
            "duration": "until_end_of_turn",
            "source_tag": source_tag,
            "turn_sequence": turn_sequence,
        }
    )


def get_haunted_creature_ref(host_or_query: Any, controller: str, pontiff_ref: str) -> str | None:
    """Return the creature ref currently haunted by ``pontiff_ref``, if any."""
    state = _resolve_state(host_or_query)
    pstate = (getattr(state, "players", None) or {}).get(controller)
    if pstate is None:
        return None
    stats = getattr(pstate, "stats", None) or {}
    links = stats.get(ORZHOV_PONTIFF_HAUNT_STATS_KEY) or []
    for rec in reversed(links):
        if isinstance(rec, Mapping) and rec.get("source_ref") == pontiff_ref:
            ref = rec.get("haunted_ref")
            if isinstance(ref, str) and ref:
                return ref
    return None


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MomirVigGreenTutorIntent:
    controller: str
    source_ref: str
    source_object_id: str
    spell_ref: str
    searched: bool
    selected_ref: str = ""


@dataclass(frozen=True, slots=True)
class MomirVigBlueRevealIntent:
    controller: str
    source_ref: str
    source_object_id: str
    spell_ref: str


@dataclass(frozen=True, slots=True)
class OrzhovPontiffHauntIntent:
    controller: str
    source_ref: str
    source_object_id: str
    target_ref: str


@dataclass(frozen=True, slots=True)
class OrzhovPontiffModalIntent:
    controller: str
    source_ref: str
    source_object_id: str
    mode: str
    trigger_reason: str = ""


P2_B7_37_INTENT_TYPES = (
    MomirVigGreenTutorIntent,
    MomirVigBlueRevealIntent,
    OrzhovPontiffHauntIntent,
    OrzhovPontiffModalIntent,
)


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_momir_vig_green_tutor(
    sink: Any,
    intent: MomirVigGreenTutorIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        zones = {}
        pstate.zones = zones
    library = zones.setdefault("library", [])

    found_ref = ""
    revealed_refs: list[str] = []
    shuffled = False
    placed_on_top = False

    if intent.searched:
        chosen_card = None
        if intent.selected_ref:
            candidate = _card_by_ref(sink, intent.selected_ref) or _card_by_oid(sink, intent.selected_ref)
            if (
                candidate is not None
                and str(candidate.object_id) in library
                and _is_creature_card(sink, candidate)
            ):
                chosen_card = candidate
        if chosen_card is not None:
            chosen_oid = str(chosen_card.object_id)
            found_ref = str(getattr(chosen_card, "ref", chosen_oid))
            revealed_refs.append(found_ref)
            library.remove(chosen_oid)
        _shuffle_library(
            sink,
            library,
            seed_tag=f"p2_b7_37:momir_green:{intent.controller}:{intent.source_ref}:{len(library)}:{_current_turn_sequence(sink)}",
        )
        shuffled = True
        if chosen_card is not None:
            # Top of library is index -1.
            library.append(str(chosen_card.object_id))
            chosen_card.zone = "library"
            placed_on_top = True

    details: dict[str, Any] = {
        "card_name": MOMIR_VIG_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "spell_ref": intent.spell_ref,
        "searched": intent.searched,
        "found_ref": found_ref,
        "revealed_refs": revealed_refs,
        "shuffled": shuffled,
        "placed_on_top": placed_on_top,
    }
    _ensure_stats_list(pstate, MOMIR_VIG_GREEN_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        MOMIR_VIG_GREEN_EVENT,
        f"{MOMIR_VIG_NAME} (green): searched={intent.searched}, found={found_ref or 'none'}, shuffled={shuffled}",
        details,
    )
    return intent.controller, details


def _execute_momir_vig_blue_reveal(
    sink: Any,
    intent: MomirVigBlueRevealIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    zones = getattr(pstate, "zones", None)
    if not isinstance(zones, dict):
        zones = {}
        pstate.zones = zones
    library = zones.setdefault("library", [])
    hand = zones.setdefault("hand", [])

    if not library:
        details: dict[str, Any] = {
            "card_name": MOMIR_VIG_NAME,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "source_object_id": intent.source_object_id,
            "spell_ref": intent.spell_ref,
            "empty_library": True,
            "revealed_ref": "",
            "is_creature": False,
            "moved_to_hand": False,
        }
        _ensure_stats_list(pstate, MOMIR_VIG_BLUE_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            MOMIR_VIG_BLUE_EVENT,
            f"{MOMIR_VIG_NAME} (blue): library is empty",
            details,
        )
        return intent.controller, details

    top_oid = str(library[-1])
    top_card = _card_by_oid(sink, top_oid)
    revealed_ref = str(getattr(top_card, "ref", top_oid)) if top_card is not None else top_oid
    is_creature = top_card is not None and _is_creature_card(sink, top_card)
    moved_to_hand = False

    if is_creature and top_card is not None:
        _move_card_to_zone(sink, top_card, "hand", owner_seat=intent.controller)
        if top_oid in library:
            library.remove(top_oid)
        if top_oid not in hand:
            hand.append(top_oid)
        top_card.zone = "hand"
        moved_to_hand = True

    details = {
        "card_name": MOMIR_VIG_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "spell_ref": intent.spell_ref,
        "empty_library": False,
        "revealed_ref": revealed_ref,
        "is_creature": is_creature,
        "moved_to_hand": moved_to_hand,
    }
    _ensure_stats_list(pstate, MOMIR_VIG_BLUE_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        MOMIR_VIG_BLUE_EVENT,
        f"{MOMIR_VIG_NAME} (blue): revealed {revealed_ref}, is_creature={is_creature}, moved_to_hand={moved_to_hand}",
        details,
    )
    return intent.controller, details


def _execute_orzhov_pontiff_haunt(
    sink: Any,
    intent: OrzhovPontiffHauntIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    target = _card_by_ref(sink, intent.target_ref) or _card_by_oid(sink, intent.target_ref)
    if (
        target is None
        or str(getattr(target, "zone", "") or "") != "battlefield"
        or not _is_creature_card(sink, target)
    ):
        details: dict[str, Any] = {
            "card_name": ORZHOV_PONTIFF_NAME,
            "controller": intent.controller,
            "source_ref": intent.source_ref,
            "source_object_id": intent.source_object_id,
            "haunted_ref": intent.target_ref,
            "fizzled": True,
            "exiled": False,
        }
        _ensure_stats_list(pstate, ORZHOV_PONTIFF_HAUNT_STATS_KEY).append(dict(details))
        _log_event(
            sink,
            intent.controller,
            ORZHOV_PONTIFF_HAUNT_EVENT,
            f"{ORZHOV_PONTIFF_NAME}: haunt target '{intent.target_ref}' illegal on resolution (fizzled)",
            details,
        )
        return intent.controller, details

    source_card = _card_by_oid(sink, intent.source_object_id) or _card_by_ref(sink, intent.source_ref)
    exiled = False
    if source_card is not None:
        owner = str(getattr(source_card, "owner", None) or intent.controller)
        _move_card_to_zone(
            sink,
            source_card,
            "exile",
            owner_seat=owner,
            exiling_controller=intent.controller,
        )
        src_anns = getattr(source_card, "annotations", None)
        if not isinstance(src_anns, dict):
            src_anns = dict(src_anns) if isinstance(src_anns, Mapping) else {}
            source_card.annotations = src_anns
        src_anns["haunting_ref"] = str(getattr(target, "ref", target.object_id))
        src_anns["haunting_object_id"] = str(target.object_id)
        exiled = True

    tgt_anns = getattr(target, "annotations", None)
    if not isinstance(tgt_anns, dict):
        tgt_anns = dict(tgt_anns) if isinstance(tgt_anns, Mapping) else {}
        target.annotations = tgt_anns
    haunted_by = tgt_anns.get("haunted_by_refs")
    if not isinstance(haunted_by, list):
        haunted_by = []
        tgt_anns["haunted_by_refs"] = haunted_by
    if intent.source_ref not in haunted_by:
        haunted_by.append(intent.source_ref)

    details = {
        "card_name": ORZHOV_PONTIFF_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "haunted_ref": str(getattr(target, "ref", target.object_id)),
        "haunted_object_id": str(target.object_id),
        "fizzled": False,
        "exiled": exiled,
    }
    _ensure_stats_list(pstate, ORZHOV_PONTIFF_HAUNT_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        ORZHOV_PONTIFF_HAUNT_EVENT,
        f"{ORZHOV_PONTIFF_NAME}: exiled haunting {details['haunted_ref']}",
        details,
    )
    return intent.controller, details


def _execute_orzhov_pontiff_modal(
    sink: Any,
    intent: OrzhovPontiffModalIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    pstate = (getattr(state, "players", None) or {}).get(intent.controller)
    if pstate is None:
        raise SemanticNodeError(f"Unknown controller seat '{intent.controller}'")

    if intent.mode not in (ORZHOV_PONTIFF_MODE_PUMP_OWN, ORZHOV_PONTIFF_MODE_DEBUFF_OTHERS):
        raise SemanticNodeError(f"Invalid Orzhov Pontiff mode '{intent.mode}'")

    turn_seq = _current_turn_sequence(sink)
    affected_refs: list[str] = []
    if intent.mode == ORZHOV_PONTIFF_MODE_PUMP_OWN:
        delta = 1
        for creature in _battlefield_creature_cards(sink):
            if str(getattr(creature, "controller", "") or "") == intent.controller:
                _apply_eot_pt_mod(
                    creature,
                    power_delta=1,
                    toughness_delta=1,
                    source_ref=intent.source_ref,
                    source_tag=ORZHOV_PONTIFF_MODAL_TEMPLATE_ID,
                    turn_sequence=turn_seq,
                )
                affected_refs.append(str(getattr(creature, "ref", creature.object_id)))
    else:
        delta = -1
        for creature in _battlefield_creature_cards(sink):
            if str(getattr(creature, "controller", "") or "") != intent.controller:
                _apply_eot_pt_mod(
                    creature,
                    power_delta=-1,
                    toughness_delta=-1,
                    source_ref=intent.source_ref,
                    source_tag=ORZHOV_PONTIFF_MODAL_TEMPLATE_ID,
                    turn_sequence=turn_seq,
                )
                affected_refs.append(str(getattr(creature, "ref", creature.object_id)))

    details: dict[str, Any] = {
        "card_name": ORZHOV_PONTIFF_NAME,
        "controller": intent.controller,
        "source_ref": intent.source_ref,
        "source_object_id": intent.source_object_id,
        "mode": intent.mode,
        "trigger_reason": intent.trigger_reason,
        "power_delta": delta,
        "toughness_delta": delta,
        "affected_refs": affected_refs,
        "turn_sequence": turn_seq,
    }
    _ensure_stats_list(pstate, ORZHOV_PONTIFF_MODAL_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.controller,
        ORZHOV_PONTIFF_MODAL_EVENT,
        f"{ORZHOV_PONTIFF_NAME}: mode={intent.mode}, {delta:+d}/{delta:+d} to {len(affected_refs)} creature(s)",
        details,
    )
    return intent.controller, details


def execute_p2_b7_37_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, MomirVigGreenTutorIntent):
        return _execute_momir_vig_green_tutor(sink, intent)
    if isinstance(intent, MomirVigBlueRevealIntent):
        return _execute_momir_vig_blue_reveal(sink, intent)
    if isinstance(intent, OrzhovPontiffHauntIntent):
        return _execute_orzhov_pontiff_haunt(sink, intent)
    if isinstance(intent, OrzhovPontiffModalIntent):
        return _execute_orzhov_pontiff_modal(sink, intent)
    raise TypeError(f"Unsupported p2_b7_37 intent: {type(intent).__name__}")


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b7_37_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B7_37_OPS:
        return None
    controller = str(raw_effect.get("controller") or getattr(item, "controller", "") or "")
    if not controller:
        raise SemanticNodeError(f"Missing controller for {op}")
    source_ref = str(raw_effect.get("source_ref") or getattr(item, "ref", "") or "")
    source_object_id = str(
        raw_effect.get("source_object_id")
        or getattr(item, "source_object_id", "")
        or ""
    )
    bound = dict(raw_effect)
    bound["controller"] = controller
    bound["source_ref"] = source_ref
    if source_object_id:
        bound["source_object_id"] = source_object_id

    if op in (MOMIR_VIG_GREEN_OP, MOMIR_VIG_BLUE_OP):
        spell_ref = _resolve_spell_ref(raw_effect, item)
        if spell_ref:
            bound["spell_ref"] = spell_ref
    elif op == ORZHOV_PONTIFF_HAUNT_OP:
        target_ref = _resolve_target_ref(raw_effect, item)
        if target_ref:
            bound["target_ref"] = target_ref
    elif op == ORZHOV_PONTIFF_MODAL_OP:
        mode = _resolve_pontiff_mode(raw_effect, item)
        if mode is not None:
            bound["mode"] = mode
    return bound


__all__ = [
    "DUSK_LEGION_SERGEANT_CAPABILITY",
    "DUSK_LEGION_SERGEANT_HANDLER_ID",
    "DUSK_LEGION_SERGEANT_NAME",
    "DUSK_LEGION_SERGEANT_OP",
    "DUSK_LEGION_SERGEANT_ORACLE_ID",
    "DUSK_LEGION_SERGEANT_RUNTIME_DEPS",
    "DUSK_LEGION_SERGEANT_TEMPLATE_ID",
    "DuskLegionSergeantPersistHandler",
    "DuskLegionSergeantPersistIntent",
    "ENHANCED_SURVEILLANCE_CAPABILITY",
    "ENHANCED_SURVEILLANCE_GRANT_KEYWORD",
    "ENHANCED_SURVEILLANCE_NAME",
    "ENHANCED_SURVEILLANCE_OP",
    "ENHANCED_SURVEILLANCE_ORACLE_ID",
    "ENHANCED_SURVEILLANCE_TEMPLATE_ID",
    "GRANTED_PERSIST_ABILITY_ID",
    "GRANTED_PERSIST_PROGRAM_KEY",
    "P2_B1_13_HANDLERS",
    "P2_B1_13_INTENT_TYPES",
    "P2_B1_13_ORACLE_IDS",
    "PALADIN_DANSE_CAPABILITY",
    "PALADIN_DANSE_HANDLER_ID",
    "PALADIN_DANSE_NAME",
    "PALADIN_DANSE_OP",
    "PALADIN_DANSE_ORACLE_ID",
    "PALADIN_DANSE_RUNTIME_DEPS",
    "PALADIN_DANSE_TEMPLATE_ID",
    "PaladinDanseIndestructibleHandler",
    "PaladinDanseIndestructibleIntent",
    "TANGLETROVE_KELP_CAPABILITY",
    "TANGLETROVE_KELP_HANDLER_ID",
    "TANGLETROVE_KELP_NAME",
    "TANGLETROVE_KELP_OP",
    "TANGLETROVE_KELP_ORACLE_ID",
    "TANGLETROVE_KELP_RUNTIME_DEPS",
    "TANGLETROVE_KELP_TEMPLATE_ID",
    "TangletroveKelpAnimateHandler",
    "TangletroveKelpAnimateIntent",
    "bind_p2_b1_13_effect",
    "build_granted_persist_program",
    "execute_dusk_legion_sergeant_persist_intent",
    "execute_p2_b1_13_intent",
    "execute_paladin_danse_indestructible_intent",
    "execute_tangletrove_kelp_animate_intent",
    "surveil_grant_keywords_for_card",
]
