"""Stage B real runtime handlers/intents for P2 Batch 1 ``p2-sb-07`` (``p2-b1-13``).

Covers 4 cards (zero churn in ``executor.py``, real ``CommanderEngine`` dispatch):
1. Paladin Danse, Steel Maverick (``ac830812-2f33-4f9e-ba3a-ea665989011c``, PIP)
   - ``PaladinDanseIndestructibleHandler`` / ``PaladinDanseIndestructibleIntent``
2. Enhanced Surveillance (``bfb5104b-01e3-4d37-ac93-1dc342121531``, MKC)
   - ``surveil_grant_keywords_for_card`` feeding ``SurveilChoiceHandler._optional_grants``
3. Tangletrove Kelp (``1d7d9404-cad6-4c1a-bd47-7a31ebb2791c``, MKC)
   - ``TangletroveKelpAnimateHandler`` / ``TangletroveKelpAnimateIntent``
4. Dusk Legion Sergeant (``f8b12c43-d83a-4e5b-a525-5ee1ae850817``, LCC)
   - ``DuskLegionSergeantPersistHandler`` / ``DuskLegionSergeantPersistIntent``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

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
            "authored_by": "quorune.semantic_runtime.p2_b1_13_runtime",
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
