"""Stage B real runtime handlers, bindings, and intents for P2 Bundle ``p2-b2-33`` (``p2-sb-48``).

Cards covered (2, ``counter.lifecycle`` / Vanishing):
1. Idris, Soul of the TARDIS (``abb5210f-597c-450d-9239-6253a9136680``, ``{1}{U}{R}``, 3/3)
   - Vanishing 3 (already compiled natively: ``vanishing-fixed-entry-counter-v1``,
     ``vanishing-upkeep-v1``, ``vanishing-sacrifice-v1``).
   - Imprint (``permanent.enter.self``): exile another artifact you control until Idris
     leaves the battlefield (CR 610.3 via ``ConditionalExileBinding`` +
     ``owner.remember_conditional_exile``). Does not target; chosen on resolution. If Idris
     leaves the battlefield before resolution, nothing is exiled.
   - Linked static ability: Idris has all activated and triggered abilities of the exiled
     card and gets +X/+X, where X is the exiled card's mana value (CR 202.3e, X=0 in exile),
     committed via Layer 6 ``add_ability_fragment`` (``GrantedActivatedAbilitySpec`` and
     ``GrantedTriggeredAbilitySpec``) and Layer 7c ``modify_power_toughness`` continuous
     effects with ``ContinuousEffectDuration.UNTIL_SOURCE_LEAVES``.
2. Regenerations Restored (``a1e691f3-a3e9-4cfa-a761-d7e020364dfa``, ``{W}{U}``)
   - Vanishing 12 (already compiled natively).
   - Triggered ability (``counter.removed``): Whenever one or more time counters are removed
     from this enchantment, scry 1 (native ``scry`` op) and you gain 1 life (native ``life``
     op). Then if this enchantment is still on the battlefield with no time counters on it,
     exile it. When you do (CR 603.12 reflexive trigger), take an extra turn after this one
     (via ``sink.schedule_extra_turn``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.p2_common import mana_value_from_cost
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan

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
    from ..control_effects import prepare_source_presence_duration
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
        history = prepare_source_presence_duration(sink.state, res_source)
        if history is not None:
            create_resolution_continuous_effect_components(
                sink,
                source=res_source,
                targets=[source_card],
                components=tuple(components),
                duration=ContinuousEffectDuration.UNTIL_SOURCE_LEAVES,
                duration_history=history,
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
    from ..model import StackItem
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
