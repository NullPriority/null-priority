"""Consolidated P2 Stage B runtime module: bounce_exile_02_runtime.

Bundles: p2_b2_33_runtime, p2_b4_32_runtime
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.p2_common import mana_value_from_cost
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan
from .context import SemanticNodeError
from .semantic_runtime_helpers_01 import shared_resolve_state_87928090 as _resolve_state
from .semantic_runtime_helpers_02 import shared_current_turn_sequence_d6fcaa9f as _current_turn_sequence
from .semantic_runtime_helpers_02 import shared_card_by_ref_ed11a9b8 as _card_by_ref
from .semantic_runtime_helpers_03 import shared_card_by_object_id_or_ref_f35c3c72 as _card_by_object_id_or_ref
from .semantic_runtime_helpers_03 import shared_log_event_b0ad1a91 as _log_event
from .semantic_runtime_helpers_01 import shared_ensure_stats_list_8efb1da7 as _ensure_stats_list


# === p2_b2_33_runtime ===
# ---------------------------------------------------------------------------
# Constants & metadata
# ---------------------------------------------------------------------------

IDRIS_NAME = "Idris, Soul of the TARDIS"
IDRIS_ORACLE_ID = "abb5210f-597c-450d-9239-6253a9136680"
IDRIS_IMPRINT_TEMPLATE_ID = "p2-b2-33-idris-imprint-etb-v1"
IDRIS_STATIC_TEMPLATE_ID = "p2-b2-33-idris-imprint-static-v1"
IDRIS_IMPRINT_CAPABILITY = "trigger.etb.idris_imprint_artifact_until_leaves"
IDRIS_STATIC_CAPABILITY = "continuous.idris_imprint_abilities_and_pump"
IDRIS_IMPRINT_OP = "p2_b2_33_idris_imprint_etb"
IDRIS_IMPRINT_HANDLER_ID = "choice.p2_b2_33.idris-imprint-etb.v1"
IDRIS_IMPRINT_ANNOTATION = "p2_b2_33_idris_imprint_v1"
IDRIS_IMPRINT_RUNTIME_DEPS: tuple[str, ...] = (
    "zone.exile_until_source_departure.fixed",
    "zone.change.destination_replacement",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)
IDRIS_STATIC_RUNTIME_DEPS: tuple[str, ...] = (
    "continuous.ability.linked_exile_activations",
    "zone.exile_until_source_departure.fixed",
)

REGENERATIONS_NAME = "Regenerations Restored"
REGENERATIONS_ORACLE_ID = "a1e691f3-a3e9-4cfa-a761-d7e020364dfa"
REGENERATIONS_TEMPLATE_ID = "p2-b2-33-regenerations-restored-time-removed-v1"
REGENERATIONS_CAPABILITY = (
    "trigger.counter_removed.regenerations_restored_scry_life_exile_extra_turn"
)
REGENERATIONS_CHECK_EXILE_OP = "p2_b2_33_regenerations_check_exile"
REGENERATIONS_EXTRA_TURN_OP = "p2_b2_33_regenerations_extra_turn"
REGENERATIONS_CHECK_EXILE_HANDLER_ID = "p2.b2_33.regenerations-check-exile.v1"
REGENERATIONS_EXTRA_TURN_HANDLER_ID = "p2.b2_33.regenerations-extra-turn.v1"
REGENERATIONS_RUNTIME_DEPS: tuple[str, ...] = (
    "library.scry.fixed_controller",
    "life.gain.fixed_public_scope",
    "turn.extra.fixed_after_current",
    "counter.lifecycle.vanishing",
    "trigger.event.normalized_counter_removal",
    "zone.change.destination_replacement",
    "trigger.placement.apnap",
)
REGENERATIONS_CHECK_EXILE_DEPS: tuple[str, ...] = (
    "turn.extra.fixed_after_current",
    "zone.change.destination_replacement",
)
REGENERATIONS_EXTRA_TURN_DEPS: tuple[str, ...] = (
    "turn.extra.fixed_after_current",
)

P2_B2_33_CAPABILITIES: tuple[str, ...] = (
    IDRIS_IMPRINT_CAPABILITY,
    IDRIS_STATIC_CAPABILITY,
    REGENERATIONS_CAPABILITY,
)

P2_B2_33_ORACLE_IDS: dict[str, str] = {
    IDRIS_NAME: IDRIS_ORACLE_ID,
    REGENERATIONS_NAME: REGENERATIONS_ORACLE_ID,
}

P2_B2_33_OPS: frozenset[str] = frozenset({
    IDRIS_IMPRINT_OP,
    REGENERATIONS_CHECK_EXILE_OP,
    REGENERATIONS_EXTRA_TURN_OP,
})

_MANA_KEYS = ("W", "U", "B", "R", "G", "C", "GENERIC")


# ---------------------------------------------------------------------------
# Shared source identity helper
# ---------------------------------------------------------------------------


def _source_identity_for_item(host: Any, item: Any) -> tuple[str, str, str]:
    source_oid = getattr(item, "source_object_id", None)
    ctx = item.context if isinstance(getattr(item, "context", None), Mapping) else {}
    if type(source_oid) is not str or not source_oid:
        source_ref = ctx.get("source")
        if isinstance(source_ref, str) and source_ref:
            found = next((c for c in host.state.cards.values() if c.ref == source_ref), None)
            if found is not None:
                source_oid = found.object_id
    if type(source_oid) is not str or not source_oid:
        raise ValueError("p2-b2-33 trigger requires a source object identity")
    card = host.state.cards.get(source_oid)
    logical = (
        getattr(item, "source_logical_object_id", None)
        or ctx.get("source_logical_object_id")
        or (card.logical_object_id if card is not None else None)
    )
    ref = card.ref if card is not None else (ctx.get("source") or source_oid)
    if type(logical) is not str or not logical:
        raise ValueError("p2-b2-33 trigger requires a source logical identity")
    return source_oid, logical, str(ref)


def _mana_pairs_from_mapping(raw: Mapping[str, Any] | None) -> tuple[tuple[str, int], ...]:
    if not isinstance(raw, Mapping):
        return ()
    pairs: list[tuple[str, int]] = []
    for key in _MANA_KEYS:
        val = raw.get(key, 0)
        if type(val) is int and val > 0:
            pairs.append((key, val))
    return tuple(pairs)


def _card_mana_value(sink: Any, card: Any) -> int:
    """Compute mana value of an exiled card (CR 202.3e: X is 0 in exile)."""
    rec = None
    try:
        rec = sink.card_record(card)
    except Exception:
        rec = None
    mana_cost = ""
    if rec is not None:
        mana_cost = str(getattr(rec, "mana_cost", "") or "")
        if mana_cost:
            try:
                return max(0, int(mana_value_from_cost(mana_cost)))
            except Exception:
                pass
        mv = getattr(rec, "mana_value", None)
        if isinstance(mv, (int, float)) and not isinstance(mv, bool):
            return max(0, int(mv))
    raw_cost = str(getattr(card, "printed_mana_cost", "") or "")
    if raw_cost:
        try:
            return max(0, int(mana_value_from_cost(raw_cost)))
        except Exception:
            pass
    return 0


def _extract_imprint_ability_fragments(
    sink: Any,
    exiled_card: Any,
    source_object_id: str,
) -> list[dict[str, Any]]:
    """Build Layer 6 ``add_ability_fragment`` payloads for activated & triggered abilities
    of the exiled artifact card (CR 607 / Idris, Soul of the TARDIS).
    """
    from ..ability_fragments import GrantedTriggeredAbilitySpec
    from ..granted_activation_model import GrantedActivatedAbilitySpec

    rec = None
    try:
        rec = sink.card_record(exiled_card)
    except Exception:
        rec = None
    oracle_id = getattr(rec, "oracle_id", None) if rec is not None else getattr(exiled_card, "oracle_id", None)
    if type(oracle_id) is not str or not oracle_id:
        return []

    semantics = getattr(sink, "semantics", None)
    if semantics is None or not hasattr(semantics, "programs_for_oracle"):
        return []

    programs = tuple(semantics.programs_for_oracle(oracle_id))
    fragments: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for idx, prog in enumerate(programs):
        active_zone = str(getattr(prog, "active_zone", "") or "")
        event = str(getattr(prog, "event", "") or "")
        ability_id = str(getattr(prog, "ability_id", "") or f"imprint-ab-{idx}")
        prog_key = str(getattr(prog, "key", "") or "")
        label = str(getattr(prog, "label", "") or ability_id)
        if not prog_key or active_zone != "battlefield" or event in ("", "unresolved", "continuous"):
            continue

        # 1. Fixed mana abilities (e.g., Sol Ring: "{T}: Add {C}{C}.")
        mana_handler = None
        for handler in getattr(prog, "handlers", ()) or ():
            if isinstance(handler, Mapping) and handler.get("handler_id") == "ability.activated.mana.fixed-output.v1":
                mana_handler = handler
                break
        if mana_handler is not None and event == "activate":
            ability_doc = mana_handler.get("ability")
            if isinstance(ability_doc, Mapping):
                cost_text = str(ability_doc.get("cost_text") or "{T}")
                effect_text = str(ability_doc.get("effect_text") or label)
                mana_pairs = _mana_pairs_from_mapping(ability_doc.get("mana_cost"))
                modes = ability_doc.get("modes") or ()
                outputs: list[tuple[tuple[str, int], ...]] = []
                for mode in modes:
                    if isinstance(mode, Mapping):
                        bundle = _mana_pairs_from_mapping(mode.get("bundle"))
                        if bundle and bundle not in outputs:
                            outputs.append(bundle)
                tap_source = bool(ability_doc.get("tap_source", False))
                sacrifice_source = bool(ability_doc.get("sacrifice_source", False))
                life_payment = int(ability_doc.get("life_payment", 0) or 0)
                use_v2 = sacrifice_source or life_payment > 0
                frag_id = f"idris-imprint:{source_object_id}:{ability_id}"
                if frag_id not in seen_ids and outputs:
                    seen_ids.add(frag_id)
                    spec = GrantedActivatedAbilitySpec(
                        ability_id=frag_id,
                        semantic_key=prog_key,
                        cost_text=cost_text,
                        effect_text=effect_text,
                        mana=mana_pairs,
                        tap_source=tap_source,
                        sorcery_speed=False,
                        mana_ability=True,
                        fixed_mana_outputs=tuple(outputs),
                        sacrifice_source=sacrifice_source,
                        life_payment=life_payment,
                        schema_version=2 if use_v2 else 1,
                    )
                    fragments.append({"kind": "granted_activated", "value": spec.to_dict()})
            continue

        # 2. Non-mana activated abilities (e.g., Wayfarer's Bauble)
        if event == "activate":
            cost_schema = getattr(prog, "cost_schema", None)
            if not isinstance(cost_schema, Mapping):
                continue
            if cost_schema.get("uncompiled_costs") or cost_schema.get("complex_symbols"):
                continue
            if cost_schema.get("discard_source") or cost_schema.get("exile_source"):
                continue
            if cost_schema.get("loyalty_delta") is not None or cost_schema.get("source_counter_removal_cost") is not None:
                continue
            if int(cost_schema.get("energy_payment", 0) or 0) > 0:
                continue
            cost_text = str(cost_schema.get("text") or "Activate")
            effect_text = str(label or cost_text)
            mana_pairs = _mana_pairs_from_mapping(cost_schema.get("mana"))
            tap_source = bool(cost_schema.get("tap_source", False))
            untap_source = bool(cost_schema.get("untap_source", False))
            sacrifice_source = bool(cost_schema.get("sacrifice_source", False))
            life_payment = int(cost_schema.get("life_payment", 0) or 0)
            sorcery_speed = bool(cost_schema.get("sorcery_speed", False))
            raw_choices = cost_schema.get("choices") or ()
            if raw_choices:
                # Only include closed choice schemas compatible with GrantedActivatedAbilitySpec.
                norm_choices = tuple(FrozenMap(dict(c)) for c in raw_choices if isinstance(c, Mapping))
                if len(norm_choices) != len(raw_choices):
                    continue
            else:
                norm_choices = ()
            use_v2 = untap_source or sacrifice_source or life_payment > 0 or bool(norm_choices)
            frag_id = f"idris-imprint:{source_object_id}:{ability_id}"
            if frag_id not in seen_ids:
                seen_ids.add(frag_id)
                try:
                    spec = GrantedActivatedAbilitySpec(
                        ability_id=frag_id,
                        semantic_key=prog_key,
                        cost_text=cost_text,
                        effect_text=effect_text,
                        mana=mana_pairs,
                        tap_source=tap_source,
                        sorcery_speed=sorcery_speed,
                        mana_ability=False,
                        fixed_mana_outputs=(),
                        untap_source=untap_source,
                        sacrifice_source=sacrifice_source,
                        life_payment=life_payment,
                        choices=norm_choices,
                        schema_version=2 if use_v2 else 1,
                    )
                    fragments.append({"kind": "granted_activated", "value": spec.to_dict()})
                except Exception:
                    continue
            continue

        # 3. Triggered abilities (active on battlefield; e.g., Ichor Wellspring)
        frag_id = f"idris-imprint:{source_object_id}:{ability_id}"
        if frag_id not in seen_ids:
            seen_ids.add(frag_id)
            spec = GrantedTriggeredAbilitySpec(
                ability_id=ability_id,
                semantic_key=prog_key,
                event=event,
                label=label,
                schema_version=1,
            )
            fragments.append({"kind": "granted_triggered", "value": spec.to_dict()})

    return fragments


# ---------------------------------------------------------------------------
# 1. Idris, Soul of the TARDIS — Imprint ETB + linked abilities & +X/+X
# ---------------------------------------------------------------------------


def bind_idris_imprint_etb(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Idris's Imprint ETB trigger to its source incarnation."""
    del raw_effect
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Idris Imprint trigger requires a resolving triggered ability")
    source_oid, source_logical, source_ref = _source_identity_for_item(host, item)
    return {
        "op": IDRIS_IMPRINT_OP,
        "p2_b2_33_version": 1,
        "player": item.controller,
        "source_object_id": source_oid,
        "source_logical_object_id": source_logical,
        "source_ref": source_ref,
        "stack_ref": item.ref,
    }


@dataclass(frozen=True, slots=True)
class IdrisImprintExileIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    source_ref: str
    target_card_ref: str
    expected_logical_object_id: str
    reason: str

    def __post_init__(self) -> None:
        for field_name in (
            "actor",
            "stack_ref",
            "source_object_id",
            "source_logical_object_id",
            "source_ref",
            "target_card_ref",
            "expected_logical_object_id",
            "reason",
        ):
            val = getattr(self, field_name)
            if type(val) is not str or not val:
                raise SemanticNodeError(f"Idris imprint intent requires nonempty {field_name}")


def execute_idris_imprint_exile_intent(
    sink: Any,
    intent: IdrisImprintExileIntent,
) -> dict[str, Any]:
    """Exile the chosen artifact until Idris leaves the battlefield and commit
    Idris's Layer 6 granted abilities and Layer 7c +X/+X continuous effects.

    Per CR 610.3: if Idris has already left the battlefield when this trigger
    resolves, the chosen artifact is NOT exiled at all.
    """
    from ..conditional_exile_model import ConditionalExileBinding, conditional_source_remains
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousObjectIdentity
    from ..continuous_effect_state import (
        ResolutionContinuousComponent,
        ResolutionEffectSource,
        create_resolution_continuous_effect_components,
    )
    from ..continuous_effects import ContinuousOperation, Layer
    from ..linked_exile_return_model import ExiledObjectIdentity
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    source_identity = ContinuousObjectIdentity(
        intent.source_object_id,
        intent.source_logical_object_id,
    )
    if not conditional_source_remains(source_identity, sink.state.cards):
        return {"exiled_ref": None, "mana_value": 0, "granted_fragments": 0}

    source_card = sink.state.cards.get(intent.source_object_id)
    if source_card is None or source_card.zone != "battlefield" or source_card.phased_out:
        return {"exiled_ref": None, "mana_value": 0, "granted_fragments": 0}

    target = sink._resolve_object(intent.actor, intent.target_card_ref, zones={"battlefield"})
    if (
        target is None
        or target.zone != "battlefield"
        or target.phased_out
        or target.object_id == source_card.object_id
        or target.controller != intent.actor
        or target.logical_object_id != intent.expected_logical_object_id
    ):
        return {"exiled_ref": None, "mana_value": 0, "granted_fragments": 0}

    effective = sink._effective_card_data(target)
    types, _subtypes, _supertypes = sink._type_parts(str(effective.get("type_line") or ""))
    if "artifact" not in {t.casefold() for t in types}:
        return {"exiled_ref": None, "mana_value": 0, "granted_fragments": 0}

    owner = ZoneTransitionOwner(sink)
    owner.move_cards_simultaneously(
        [(target.object_id, "exile")],
        reason=intent.reason,
        transition_kinds={target.object_id: ZoneTransitionKind.ORDINARY},
        exiling_controllers={target.object_id: intent.actor},
    )

    exiled = sink.state.cards.get(target.object_id)
    if exiled is None or exiled.zone != "exile" or exiled.is_token:
        # Either destination replacement redirected it away from exile, or it was a token
        # that ceased to exist (CR 111.7 / 111.8): nothing imprinted.
        return {"exiled_ref": None, "mana_value": 0, "granted_fragments": 0}

    if not conditional_source_remains(source_identity, sink.state.cards):
        return {"exiled_ref": exiled.ref, "mana_value": 0, "granted_fragments": 0}

    # Link for automatic return when Idris leaves the battlefield (CR 610.3).
    exiled_identity = ExiledObjectIdentity(
        object_id=exiled.object_id,
        ref=exiled.ref,
        logical_object_id=exiled.logical_object_id,
    )
    binding = ConditionalExileBinding(
        binding_id=f"{intent.stack_ref}:idris-imprint",
        source=source_identity,
        objects=(exiled_identity,),
        schema_version=1,
    )
    owner.remember_conditional_exile(binding)

    mv = _card_mana_value(sink, exiled)
    granted_fragments = _extract_imprint_ability_fragments(sink, exiled, source_card.object_id)

    components: list[ResolutionContinuousComponent] = []
    if granted_fragments:
        components.append(
            ResolutionContinuousComponent(
                layer=Layer.ABILITY,
                sublayer="6",
                operations=tuple(
                    ContinuousOperation("add_ability_fragment", frag)
                    for frag in granted_fragments
                ),
            )
        )
    if mv != 0:
        components.append(
            ResolutionContinuousComponent(
                layer=Layer.POWER_TOUGHNESS,
                sublayer="7c",
                operations=(ContinuousOperation("modify_power_toughness", (mv, mv)),),
            )
        )

    if components:
        res_source = ResolutionEffectSource(
            stack_ref=intent.stack_ref,
            object_id=source_identity.object_id,
            logical_object_id=source_identity.logical_object_id,
            card_ref=source_card.ref,
        )
        create_resolution_continuous_effect_components(
            sink,
            source=res_source,
            targets=[source_card],
            components=tuple(components),
            duration=ContinuousEffectDuration.ZONE_OBJECT,
        )

    existing = list(source_card.annotations.get(IDRIS_IMPRINT_ANNOTATION, ()))
    existing.append({
        "source_logical_object_id": source_identity.logical_object_id,
        "exiled_object_id": exiled.object_id,
        "exiled_ref": exiled.ref,
        "exiled_logical_object_id": exiled.logical_object_id,
        "mana_value": mv,
        "granted_fragment_count": len(granted_fragments),
    })
    source_card.annotations[IDRIS_IMPRINT_ANNOTATION] = existing

    sink._log(
        intent.actor,
        "idris.imprint",
        f"{IDRIS_NAME} imprinted {exiled.printed_name} (MV {mv}, +{mv}/+{mv}, {len(granted_fragments)} ability grant(s)).",
        {
            "source_ref": source_card.ref,
            "exiled_ref": exiled.ref,
            "mana_value": mv,
            "granted_fragment_count": len(granted_fragments),
        },
        importance=1,
        changed_objects=[source_card.object_id, exiled.object_id],
    )
    return {
        "exiled_ref": exiled.ref,
        "mana_value": mv,
        "granted_fragments": len(granted_fragments),
    }


# ---------------------------------------------------------------------------
# 2. Regenerations Restored — check-exile + CR 603.12 reflexive extra turn
# ---------------------------------------------------------------------------


def bind_regenerations_check_exile(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Regenerations Restored's conditional self-exile step to its resolving trigger."""
    del raw_effect
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Regenerations Restored trigger requires a resolving triggered ability")
    source_oid, source_logical, source_ref = _source_identity_for_item(host, item)
    return {
        "op": REGENERATIONS_CHECK_EXILE_OP,
        "p2_b2_33_version": 1,
        "player": item.controller,
        "source_object_id": source_oid,
        "source_logical_object_id": source_logical,
        "source_ref": source_ref,
        "stack_ref": item.ref,
    }


def bind_regenerations_extra_turn(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any]:
    """Bind Regenerations Restored's reflexive extra-turn trigger."""
    del host
    if item.kind != "triggered_ability" or item.context.get("currently_resolving") is not True:
        raise ValueError("Regenerations Restored reflexive trigger requires a resolving triggered ability")
    return {
        "op": REGENERATIONS_EXTRA_TURN_OP,
        "p2_b2_33_version": 1,
        "player": str(raw_effect.get("player") or item.controller),
        "source_ref": str(raw_effect.get("source_ref") or ""),
        "stack_ref": item.ref,
    }


@dataclass(frozen=True, slots=True)
class RegenerationsCheckExileIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    source_ref: str
    reason: str

    def __post_init__(self) -> None:
        for field_name in (
            "actor",
            "stack_ref",
            "source_object_id",
            "source_logical_object_id",
            "source_ref",
            "reason",
        ):
            val = getattr(self, field_name)
            if type(val) is not str or not val:
                raise SemanticNodeError(
                    f"Regenerations Restored check-exile intent requires nonempty {field_name}"
                )


@dataclass(frozen=True, slots=True)
class RegenerationsCheckExileHandler:
    operation: str = REGENERATIONS_CHECK_EXILE_OP
    handler_id: str = REGENERATIONS_CHECK_EXILE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.vanishing_exile_reflexive"
    rule_references: tuple[str, ...] = ("122.1", "400.7", "603.12", "702.63")
    capability_dependencies: tuple[str, ...] = REGENERATIONS_CHECK_EXILE_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        actor = context.query.require_active_seat(context.actor)
        source_oid = str(effect.get("source_object_id") or "")
        source_logical = str(effect.get("source_logical_object_id") or "")
        source_ref = str(effect.get("source_ref") or "")
        stack_ref = str(effect.get("stack_ref") or (context.source.stack_ref if context.source else ""))
        if not (source_oid and source_logical and source_ref and stack_ref):
            raise SemanticNodeError("Regenerations Restored check-exile requires bound source identities")
        intent = RegenerationsCheckExileIntent(
            actor=actor,
            stack_ref=stack_ref,
            source_object_id=source_oid,
            source_logical_object_id=source_logical,
            source_ref=source_ref,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_regenerations_check_exile_intent(
    sink: Any,
    intent: RegenerationsCheckExileIntent,
) -> dict[str, Any]:
    """If Regenerations Restored is still on the battlefield with 0 time counters,
    exile it. If it actually moves to exile, enqueue the CR 603.12 reflexive trigger
    to take an extra turn after this one.
    """
    from ..entity_models import StackItem
    from ..trigger_processing import enqueue_trigger_batch
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    source = sink.state.cards.get(intent.source_object_id)
    if (
        source is None
        or source.zone != "battlefield"
        or source.phased_out
        or source.logical_object_id != intent.source_logical_object_id
    ):
        return {"exiled": False, "reflexive_ref": None}

    time_counters = int(source.counters.get("time", 0) or 0)
    if time_counters > 0:
        return {"exiled": False, "reflexive_ref": None}

    owner = ZoneTransitionOwner(sink)
    owner.move_cards_simultaneously(
        [(source.object_id, "exile")],
        reason=intent.reason,
        transition_kinds={source.object_id: ZoneTransitionKind.ORDINARY},
        exiling_controllers={source.object_id: intent.actor},
    )

    after = sink.state.cards.get(source.object_id)
    if after is None or after.zone != "exile":
        return {"exiled": False, "reflexive_ref": None}

    # CR 603.12: reflexive triggered ability "When you do, take an extra turn after this one."
    ref = sink._next_ref("S")
    item = StackItem(
        stack_id=sink._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=intent.actor,
        label=f"{REGENERATIONS_NAME} — extra turn",
        source_object_id=source.object_id,
        card_object_id=None,
        targets=[],
        visibility=list(sink.seats),
        context={
            "event": "trigger.reflexive",
            "reflexive_parent": intent.stack_ref,
            "source_logical_object_id": intent.source_logical_object_id,
            "dynamic_effects": [
                {
                    "op": REGENERATIONS_EXTRA_TURN_OP,
                    "p2_b2_33_version": 1,
                    "player": intent.actor,
                    "source_ref": intent.source_ref,
                }
            ],
        },
    )
    enqueue_trigger_batch(sink, (item,))
    return {"exiled": True, "reflexive_ref": ref}


@dataclass(frozen=True, slots=True)
class RegenerationsExtraTurnIntent:
    actor: str
    stack_ref: str
    source_ref: str
    reason: str

    def __post_init__(self) -> None:
        if any(type(v) is not str or not v for v in (self.actor, self.stack_ref, self.reason)):
            raise SemanticNodeError("Regenerations Restored extra-turn intent requires nonempty identities")


@dataclass(frozen=True, slots=True)
class RegenerationsExtraTurnHandler:
    operation: str = REGENERATIONS_EXTRA_TURN_OP
    handler_id: str = REGENERATIONS_EXTRA_TURN_HANDLER_ID
    schema_version: int = 1
    family: str = "turn.extra_turn_reflexive"
    rule_references: tuple[str, ...] = ("500.8", "603.12")
    capability_dependencies: tuple[str, ...] = REGENERATIONS_EXTRA_TURN_DEPS

    def lower(
        self,
        effect: Mapping[str, Any],
        context: ReadOnlyHandlerContext,
    ) -> IntentPlan:
        actor = context.query.require_active_seat(str(effect.get("player") or context.actor))
        stack_ref = str(effect.get("stack_ref") or (context.source.stack_ref if context.source else ""))
        source_ref = str(effect.get("source_ref") or "")
        if not stack_ref:
            raise SemanticNodeError("Regenerations Restored extra-turn requires a resolving stack item")
        intent = RegenerationsExtraTurnIntent(
            actor=actor,
            stack_ref=stack_ref,
            source_ref=source_ref,
            reason=context.default_reason,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


def execute_regenerations_extra_turn_intent(
    sink: Any,
    intent: RegenerationsExtraTurnIntent,
) -> str | None:
    """Schedule one extra turn for the trigger's controller after the current turn (CR 500.8)."""
    player = sink.state.players.get(intent.actor)
    if player is None or not player.in_game:
        return None
    entry = sink.schedule_extra_turn(
        intent.actor,
        source=intent.source_ref or intent.reason,
    )
    sink._log(
        intent.actor,
        "turn.extra_scheduled",
        f"{intent.actor} will take an extra turn after this one ({REGENERATIONS_NAME}).",
        {"turn_id": entry.turn_id, "source": intent.source_ref},
        importance=1,
    )
    return entry.turn_id


# ---------------------------------------------------------------------------
# Public registry exports
# ---------------------------------------------------------------------------

P2_B2_33_HANDLERS = (
    RegenerationsCheckExileHandler(),
    RegenerationsExtraTurnHandler(),
)

P2_B2_33_INTENT_TYPES = (
    IdrisImprintExileIntent,
    RegenerationsCheckExileIntent,
    RegenerationsExtraTurnIntent,
)


def execute_p2_b2_33_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, IdrisImprintExileIntent):
        return intent.actor, execute_idris_imprint_exile_intent(sink, intent)
    if isinstance(intent, RegenerationsCheckExileIntent):
        return intent.actor, execute_regenerations_check_exile_intent(sink, intent)
    if isinstance(intent, RegenerationsExtraTurnIntent):
        return intent.actor, execute_regenerations_extra_turn_intent(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b2-33 intent type: {type(intent).__name__}")


def bind_p2_b2_33_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op == IDRIS_IMPRINT_OP:
        return bind_idris_imprint_etb(host, item, raw_effect)
    if op == REGENERATIONS_CHECK_EXILE_OP:
        return bind_regenerations_check_exile(host, item, raw_effect)
    if op == REGENERATIONS_EXTRA_TURN_OP:
        return bind_regenerations_extra_turn(host, item, raw_effect)
    return None


# === p2_b4_32_runtime ===
# ---------------------------------------------------------------------------
# Identifiers & capability constants
# ---------------------------------------------------------------------------

BOUNTY_OF_THE_LUXA_ORACLE_ID = "e6b20c30-88c2-4cb0-a5e4-46f1df924a7c"
BOUNTY_OF_THE_LUXA_NAME = "Bounty of the Luxa"
BOUNTY_OF_THE_LUXA_CAPABILITY = (
    "trigger.bounty_of_the_luxa.first_main_phase_flood_toggle"
)
BOUNTY_OF_THE_LUXA_TEMPLATE_ID = "p2-b4-32-bounty-of-the-luxa-trigger-v1"
BOUNTY_OF_THE_LUXA_OP = "p2_b4_32_bounty_of_the_luxa_trigger"
BOUNTY_OF_THE_LUXA_HANDLER_ID = "choice.p2_b4_32.bounty_of_the_luxa_trigger.v1"
BOUNTY_OF_THE_LUXA_EVENT = "p2.b4_32.bounty_of_the_luxa.trigger_resolved"
BOUNTY_OF_THE_LUXA_STATS_KEY = "p2_b4_32_bounty_of_the_luxa_resolutions"
BOUNTY_FLOOD_COUNTER = "flood"

FLOORBOARDS_ORACLE_ID = "a1fc4269-f3e4-4a59-849d-aa1727eef23a"
FLOORBOARDS_NAME = "From Under the Floorboards"
FLOORBOARDS_MADNESS_CAPABILITY = (
    "keyword.from_under_the_floorboards.madness_xbb"
)
FLOORBOARDS_MADNESS_TEMPLATE_ID = "p2-b4-32-from-under-the-floorboards-madness-v1"
FLOORBOARDS_MADNESS_OP = "p2_b4_32_from_under_the_floorboards_madness"
FLOORBOARDS_MADNESS_HANDLER_ID = (
    "choice.p2_b4_32.from_under_the_floorboards_madness.v1"
)
FLOORBOARDS_MADNESS_CAST_EVENT = (
    "p2.b4_32.from_under_the_floorboards.madness_cast"
)
FLOORBOARDS_MADNESS_DECLINED_EVENT = (
    "p2.b4_32.from_under_the_floorboards.madness_declined"
)
FLOORBOARDS_MADNESS_STATS_KEY = "p2_b4_32_floorboards_madness_riders"

FLOORBOARDS_RESOLVE_CAPABILITY = (
    "spell.from_under_the_floorboards.zombies_and_life_madness_x"
)
FLOORBOARDS_RESOLVE_TEMPLATE_ID = "p2-b4-32-from-under-the-floorboards-resolve-v1"
FLOORBOARDS_RESOLVE_OP = "p2_b4_32_from_under_the_floorboards_resolve"
FLOORBOARDS_RESOLVE_HANDLER_ID = (
    "choice.p2_b4_32.from_under_the_floorboards_resolve.v1"
)
FLOORBOARDS_RESOLVED_EVENT = "p2.b4_32.from_under_the_floorboards.resolved"
FLOORBOARDS_RESOLVED_STATS_KEY = "p2_b4_32_floorboards_resolutions"

P2_B4_32_ORACLE_IDS: dict[str, str] = {
    BOUNTY_OF_THE_LUXA_NAME: BOUNTY_OF_THE_LUXA_ORACLE_ID,
    FLOORBOARDS_NAME: FLOORBOARDS_ORACLE_ID,
}

P2_B4_32_OPS: frozenset[str] = frozenset(
    {
        BOUNTY_OF_THE_LUXA_OP,
        FLOORBOARDS_MADNESS_OP,
        FLOORBOARDS_RESOLVE_OP,
    }
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------













def _draw_one_card(sink: Any, controller: str) -> str | None:
    draw_fn = getattr(sink, "draw_card", None)
    if callable(draw_fn):
        drawn = draw_fn(controller)
        if drawn is None:
            return None
        return str(getattr(drawn, "ref", drawn))
    state = _resolve_state(sink)
    player = (getattr(state, "players", None) or {}).get(controller)
    if player is None:
        return None
    zones = getattr(player, "zones", None) or {}
    library = zones.get("library")
    if not library:
        return None
    card_id = library[0]
    card = state.cards.get(card_id) or _card_by_ref(state, card_id)
    if card is None:
        return None
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(card.object_id, "hand", controller=controller)
    else:
        library.pop(0)
        hand = zones.setdefault("hand", [])
        hand.append(card.object_id)
        card.zone = "hand"
    return str(card.ref)


def _add_mana(player_state: Any, additions: Mapping[str, int]) -> dict[str, int]:
    pool = getattr(player_state, "mana_pool", None)
    if not isinstance(pool, dict):
        pool = {}
        player_state.mana_pool = pool
    for sym, amount in additions.items():
        if amount <= 0:
            continue
        pool[sym] = int(pool.get(sym, 0)) + int(amount)
    return dict(pool)


def _move_card_to_zone(
    sink: Any,
    card: Any,
    destination: str,
    *,
    controller: str | None = None,
    exiling_controller: str | None = None,
) -> bool:
    if card is None:
        return False
    target_controller = controller or str(
        getattr(card, "owner", None) or getattr(card, "controller", None) or ""
    )
    if destination == "exile" and exiling_controller is not None:
        zto = getattr(sink, "zone_transition_owner", None)
        if zto is not None and callable(getattr(zto, "move_card", None)):
            zto.move_card(
                card.object_id,
                destination,
                controller=target_controller,
                exiling_controller=exiling_controller,
            )
            return True
    move_fn = getattr(sink, "move_card", None)
    if callable(move_fn):
        move_fn(card.object_id, destination, controller=target_controller)
        return True
    state = _resolve_state(sink)
    old_zone = str(getattr(card, "zone", "") or "")
    players = getattr(state, "players", None) or {}
    old_owner = players.get(getattr(card, "controller", None)) or players.get(
        getattr(card, "owner", None)
    )
    if old_owner is not None and old_zone:
        old_list = (getattr(old_owner, "zones", None) or {}).get(old_zone)
        if isinstance(old_list, list):
            for ident in (card.object_id, card.ref):
                if ident in old_list:
                    old_list.remove(ident)
                    break
    dest_owner = players.get(target_controller)
    if dest_owner is not None:
        dest_list = getattr(dest_owner, "zones", {}).setdefault(destination, [])
        if card.object_id not in dest_list:
            dest_list.append(card.object_id)
    card.zone = destination
    card.controller = target_controller
    return True


def _next_token_object_id(state: Any, prefix: str, index: int) -> str:
    seq = len(getattr(state, "cards", None) or {}) + index + 1
    candidate = f"{prefix}_{seq}"
    cards = getattr(state, "cards", None) or {}
    while candidate in cards:
        seq += 1
        candidate = f"{prefix}_{seq}"
    return candidate




# ---------------------------------------------------------------------------
# Queries
# ---------------------------------------------------------------------------

def flood_counter_count(host_or_query: Any, card_ref: str) -> int:
    card = _card_by_ref(host_or_query, card_ref)
    if card is None:
        return 0
    counters = getattr(card, "counters", None)
    if not isinstance(counters, Mapping):
        return 0
    val = counters.get(BOUNTY_FLOOD_COUNTER, 0)
    return max(0, int(val)) if isinstance(val, int) and not isinstance(val, bool) else 0


def floorboards_madness_rider(
    host_or_query: Any,
    card_ref: str,
    *,
    turn_sequence: int | None = None,
) -> dict[str, Any] | None:
    """Return the active CR 400.7-matched madness rider for ``card_ref`` if
    its madness cost was paid this turn.
    """
    card = _card_by_object_id_or_ref(host_or_query, card_ref)
    state = _resolve_state(host_or_query)
    t_seq = _current_turn_sequence(state) if turn_sequence is None else turn_sequence
    target_ref = str(card.ref) if card is not None else str(card_ref)
    target_obj_id = str(getattr(card, "object_id", "") or "") if card is not None else None
    players = getattr(state, "players", None) or {}
    for pstate in players.values():
        stats = getattr(pstate, "stats", None)
        if not isinstance(stats, Mapping):
            continue
        entries = stats.get(FLOORBOARDS_MADNESS_STATS_KEY)
        if not isinstance(entries, list):
            continue
        for entry in reversed(entries):
            if not isinstance(entry, Mapping):
                continue
            if entry.get("card_ref") != target_ref:
                continue
            if target_obj_id is not None and entry.get("object_id") != target_obj_id:
                continue
            if entry.get("turn_sequence") != t_seq:
                continue
            if entry.get("madness_paid"):
                return dict(entry)
    return None


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BountyOfTheLuxaTriggerIntent:
    actor: str
    source_ref: str


@dataclass(frozen=True, slots=True)
class FromUnderTheFloorboardsMadnessIntent:
    actor: str
    source_ref: str
    decision: str
    x_value: int = 0
    turn_sequence: int = 0


@dataclass(frozen=True, slots=True)
class FromUnderTheFloorboardsResolveIntent:
    actor: str
    source_ref: str
    madness_paid: bool = False
    x_value: int = 0


P2_B4_32_INTENT_TYPES: tuple[type, ...] = (
    BountyOfTheLuxaTriggerIntent,
    FromUnderTheFloorboardsMadnessIntent,
    FromUnderTheFloorboardsResolveIntent,
)


# ---------------------------------------------------------------------------
# Stack effect binding
# ---------------------------------------------------------------------------

def bind_p2_b4_32_effect(
    host: Any,
    item: Any,
    raw_effect: Mapping[str, Any],
) -> dict[str, Any] | None:
    op = raw_effect.get("op")
    if op not in P2_B4_32_OPS:
        return None
    if raw_effect.get("p2_b4_32_version") != 1:
        raise SemanticNodeError(f"Unsupported p2_b4_32_version for {op}")

    actor = str(
        raw_effect.get("_actor")
        or getattr(item, "controller", None)
        or ""
    )
    source_ref = str(
        raw_effect.get("_source_ref")
        or getattr(item, "source_object_id", None)
        or getattr(item, "ref", None)
        or ""
    )
    bound = dict(raw_effect)
    bound["_actor"] = actor
    bound["_source_ref"] = source_ref

    ctx = getattr(item, "context", None) or {}
    if op == FLOORBOARDS_MADNESS_OP:
        if "decision" not in bound and "decision" in ctx:
            bound["decision"] = str(ctx["decision"])
        if "x_value" not in bound and "x_value" in ctx:
            bound["x_value"] = max(0, int(ctx["x_value"]))
    elif op == FLOORBOARDS_RESOLVE_OP:
        if "madness_paid" not in bound and "madness_paid" in ctx:
            bound["madness_paid"] = bool(ctx["madness_paid"])
        if "x_value" not in bound and "x_value" in ctx:
            bound["x_value"] = max(0, int(ctx["x_value"]))
    return bound


# ---------------------------------------------------------------------------
# Intent executors
# ---------------------------------------------------------------------------

def _execute_bounty_of_the_luxa_trigger(
    sink: Any,
    intent: BountyOfTheLuxaTriggerIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    source = _card_by_object_id_or_ref(sink, intent.source_ref)
    if source is None or getattr(source, "zone", None) != "battlefield":
        details = {
            "source_ref": intent.source_ref,
            "removed_flood_counters": 0,
            "branch": "source_left_battlefield",
            "drawn_ref": None,
            "mana_added": {},
        }
        _log_event(
            sink,
            intent.actor,
            BOUNTY_OF_THE_LUXA_EVENT,
            f"{BOUNTY_OF_THE_LUXA_NAME}: source no longer on battlefield",
            details,
        )
        return intent.actor, details

    counters = getattr(source, "counters", None)
    if not isinstance(counters, dict):
        counters = {}
        source.counters = counters

    removed = max(0, int(counters.get(BOUNTY_FLOOD_COUNTER, 0) or 0))
    if BOUNTY_FLOOD_COUNTER in counters:
        counters.pop(BOUNTY_FLOOD_COUNTER, None)

    drawn_ref: str | None = None
    mana_added: dict[str, int] = {}
    if removed == 0:
        counters[BOUNTY_FLOOD_COUNTER] = 1
        drawn_ref = _draw_one_card(sink, intent.actor)
        branch = "put_flood_and_draw"
    else:
        player = (getattr(state, "players", None) or {}).get(intent.actor)
        mana_added = {"C": 1, "G": 1, "U": 1}
        if player is not None:
            _add_mana(player, mana_added)
        branch = "add_cgu"

    details = {
        "source_ref": str(source.ref),
        "removed_flood_counters": removed,
        "final_flood_counters": int(counters.get(BOUNTY_FLOOD_COUNTER, 0) or 0),
        "branch": branch,
        "drawn_ref": drawn_ref,
        "mana_added": mana_added,
        "turn_sequence": _current_turn_sequence(state),
    }
    player = (getattr(state, "players", None) or {}).get(intent.actor)
    if player is not None:
        _ensure_stats_list(player, BOUNTY_OF_THE_LUXA_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.actor,
        BOUNTY_OF_THE_LUXA_EVENT,
        f"{BOUNTY_OF_THE_LUXA_NAME}: {branch} (removed={removed})",
        details,
    )
    return intent.actor, details


def _execute_floorboards_madness(
    sink: Any,
    intent: FromUnderTheFloorboardsMadnessIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    card = _card_by_object_id_or_ref(sink, intent.source_ref)
    decision = intent.decision if intent.decision in {"cast_madness", "decline"} else "decline"
    x_value = max(0, int(intent.x_value))
    t_seq = intent.turn_sequence or _current_turn_sequence(state)

    if card is not None and getattr(card, "zone", None) != "exile":
        _move_card_to_zone(
            sink,
            card,
            "exile",
            controller=str(getattr(card, "owner", None) or intent.actor),
            exiling_controller=intent.actor,
        )

    player = (getattr(state, "players", None) or {}).get(intent.actor)
    if decision == "cast_madness":
        rider = {
            "card_ref": str(card.ref) if card is not None else intent.source_ref,
            "object_id": str(getattr(card, "object_id", "") or "") if card is not None else "",
            "controller": intent.actor,
            "madness_paid": True,
            "x_value": x_value,
            "turn_sequence": t_seq,
        }
        if player is not None:
            _ensure_stats_list(player, FLOORBOARDS_MADNESS_STATS_KEY).append(rider)
        details = {
            "source_ref": rider["card_ref"],
            "decision": "cast_madness",
            "madness_paid": True,
            "x_value": x_value,
            "zone": str(getattr(card, "zone", "exile")) if card is not None else "exile",
            "turn_sequence": t_seq,
        }
        _log_event(
            sink,
            intent.actor,
            FLOORBOARDS_MADNESS_CAST_EVENT,
            f"{FLOORBOARDS_NAME}: madness cast chosen with X={x_value}",
            details,
        )
        return intent.actor, details

    if card is not None:
        _move_card_to_zone(
            sink,
            card,
            "graveyard",
            controller=str(getattr(card, "owner", None) or intent.actor),
        )
    details = {
        "source_ref": str(card.ref) if card is not None else intent.source_ref,
        "decision": "decline",
        "madness_paid": False,
        "x_value": 0,
        "zone": str(getattr(card, "zone", "graveyard")) if card is not None else "graveyard",
        "turn_sequence": t_seq,
    }
    _log_event(
        sink,
        intent.actor,
        FLOORBOARDS_MADNESS_DECLINED_EVENT,
        f"{FLOORBOARDS_NAME}: madness declined, moved to graveyard",
        details,
    )
    return intent.actor, details


def _execute_floorboards_resolve(
    sink: Any,
    intent: FromUnderTheFloorboardsResolveIntent,
) -> tuple[str, dict[str, Any]]:
    state = _resolve_state(sink)
    rider = None
    if not intent.madness_paid:
        rider = floorboards_madness_rider(sink, intent.source_ref)

    madness_paid = bool(intent.madness_paid or (rider is not None and rider.get("madness_paid")))
    if madness_paid:
        if intent.madness_paid:
            count = max(0, int(intent.x_value))
        else:
            count = max(0, int((rider or {}).get("x_value", 0)))
    else:
        count = 3

    created_refs: list[str] = []
    if count > 0:
        from ..token_creation import create_tokens

        refs = create_tokens(
            sink,
            intent.actor,
            name="Zombie",
            quantity=count,
            tapped=True,
            characteristics={
                "type_line": "Creature — Zombie",
                "colors": ["B"],
                "power": "2",
                "toughness": "2",
            },
            reason=FLOORBOARDS_NAME,
        )
        created_refs.extend(str(r) for r in refs)

    player = (getattr(state, "players", None) or {}).get(intent.actor)
    life_before = int(getattr(player, "life", 0)) if player is not None else 0
    if player is not None and count > 0:
        player.life = life_before + count
    life_after = int(getattr(player, "life", 0)) if player is not None else 0

    details = {
        "source_ref": intent.source_ref,
        "madness_paid": madness_paid,
        "x_value": max(0, int(intent.x_value)) if not rider else max(0, int(rider.get("x_value", 0))),
        "tokens_created": count,
        "token_refs": tuple(created_refs),
        "life_gained": count,
        "life_before": life_before,
        "life_after": life_after,
        "turn_sequence": _current_turn_sequence(state),
    }
    if player is not None:
        _ensure_stats_list(player, FLOORBOARDS_RESOLVED_STATS_KEY).append(dict(details))
    _log_event(
        sink,
        intent.actor,
        FLOORBOARDS_RESOLVED_EVENT,
        f"{FLOORBOARDS_NAME}: created {count} tapped 2/2 Zombie token(s) and gained {count} life",
        details,
    )
    return intent.actor, details


def execute_p2_b4_32_intent(sink: Any, intent: Any) -> tuple[str, dict[str, Any]]:
    if isinstance(intent, BountyOfTheLuxaTriggerIntent):
        return _execute_bounty_of_the_luxa_trigger(sink, intent)
    if isinstance(intent, FromUnderTheFloorboardsMadnessIntent):
        return _execute_floorboards_madness(sink, intent)
    if isinstance(intent, FromUnderTheFloorboardsResolveIntent):
        return _execute_floorboards_resolve(sink, intent)
    raise SemanticNodeError(f"Unsupported p2_b4_32 intent: {type(intent).__name__}")


__all__ = [
    "IDRIS_IMPRINT_ANNOTATION",
    "IDRIS_IMPRINT_CAPABILITY",
    "IDRIS_IMPRINT_HANDLER_ID",
    "IDRIS_IMPRINT_OP",
    "IDRIS_IMPRINT_RUNTIME_DEPS",
    "IDRIS_IMPRINT_TEMPLATE_ID",
    "IDRIS_NAME",
    "IDRIS_ORACLE_ID",
    "IDRIS_STATIC_CAPABILITY",
    "IDRIS_STATIC_RUNTIME_DEPS",
    "IDRIS_STATIC_TEMPLATE_ID",
    "IdrisImprintExileIntent",
    "P2_B2_33_CAPABILITIES",
    "P2_B2_33_HANDLERS",
    "P2_B2_33_INTENT_TYPES",
    "P2_B2_33_OPS",
    "P2_B2_33_ORACLE_IDS",
    "REGENERATIONS_CAPABILITY",
    "REGENERATIONS_CHECK_EXILE_DEPS",
    "REGENERATIONS_CHECK_EXILE_HANDLER_ID",
    "REGENERATIONS_CHECK_EXILE_OP",
    "REGENERATIONS_EXTRA_TURN_DEPS",
    "REGENERATIONS_EXTRA_TURN_HANDLER_ID",
    "REGENERATIONS_EXTRA_TURN_OP",
    "REGENERATIONS_NAME",
    "REGENERATIONS_ORACLE_ID",
    "REGENERATIONS_RUNTIME_DEPS",
    "REGENERATIONS_TEMPLATE_ID",
    "RegenerationsCheckExileHandler",
    "RegenerationsCheckExileIntent",
    "RegenerationsExtraTurnHandler",
    "RegenerationsExtraTurnIntent",
    "bind_idris_imprint_etb",
    "bind_p2_b2_33_effect",
    "bind_regenerations_check_exile",
    "bind_regenerations_extra_turn",
    "execute_idris_imprint_exile_intent",
    "execute_p2_b2_33_intent",
    "execute_regenerations_check_exile_intent",
    "execute_regenerations_extra_turn_intent",
]
