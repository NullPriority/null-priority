"""Semantic choice handlers for:
- Apostle's Blessing: Target artifact or creature you control gains protection
  from artifacts or from the color of your choice until end of turn.
- Rage Extractor: Whenever you cast a spell with {H} (any Phyrexian mana
  symbol) in its mana cost, this artifact deals damage equal to that spell's
  mana value to any target.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.protection_choice_and_phyrexian_cast_burn import (
    APOSTLES_BLESSING_CAPABILITY,
    APOSTLES_BLESSING_HANDLER_ID,
    APOSTLES_BLESSING_NAME,
    APOSTLES_BLESSING_OP,
    PROTECTION_QUALITY_OPTIONS,
    RAGE_EXTRACTOR_CAPABILITY,
    RAGE_EXTRACTOR_HANDLER_ID,
    RAGE_EXTRACTOR_NAME,
    RAGE_EXTRACTOR_OP,
    ApostlesBlessingProtectionIntent,
    RageExtractorDamageIntent,
    classify_any_target,
    is_apostles_blessing_target_legal,
    legal_any_target_refs,
    spell_mana_value_for_rage_extractor,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _optional_int(raw: Any) -> int | None:
    if isinstance(raw, int) and not isinstance(raw, bool):
        return raw
    return None


def _extract_choice_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "selected", "ref", "target"):
            val = response.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
            if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                return val[0].strip()
    val = getattr(response, "value", None)
    if isinstance(val, str) and val.strip():
        return val.strip()
    values = getattr(response, "values", None)
    if isinstance(values, Mapping):
        inner = values.get(field_name)
        if isinstance(inner, str) and inner.strip():
            return inner.strip()
    raise SemanticChoiceError(f"Missing scalar choice value for field {field_name!r}.")


def _extract_target_ref(item: Any, effect: Mapping[str, Any]) -> str:
    for key in ("target_ref", "target", "target_player"):
        val = effect.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, Mapping):
            ref = val.get("ref") or val.get("object_id") or val.get("seat")
            if ref:
                return str(ref).strip()
    targets = getattr(item, "targets", ()) or ()
    for target in targets:
        if isinstance(target, str) and target.strip():
            return target.strip()
        if isinstance(target, Mapping):
            ref = target.get("ref") or target.get("object_id") or target.get("seat")
            if ref:
                return str(ref).strip()
        ref = getattr(target, "ref", None) or getattr(target, "object_id", None)
        if ref:
            return str(ref).strip()
    return ""


# ---------------------------------------------------------------------------
# Apostle's Blessing
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ApostlesBlessingChoiceHandler:
    """Choice handler for Apostle's Blessing: target is chosen on cast and
    validated on resolution; if still legal, the controller chooses either
    ``artifacts`` or one of the five colors on resolution (2011-06-01 ruling).
    """

    handler_id: str = APOSTLES_BLESSING_HANDLER_ID
    operation: str = APOSTLES_BLESSING_OP
    capability: str = APOSTLES_BLESSING_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "107.4f",
        "115.1a",
        "514.2",
        "608.2b",
        "702.16",
        "702.16d",
        "704.5n",
    )
    capability_dependencies: tuple[str, ...] = (APOSTLES_BLESSING_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        target_ref = _extract_target_ref(item, effect)
        turn_seq = _optional_int(effect.get("turn_sequence"))
        target_legal = is_apostles_blessing_target_legal(
            host_or_query, controller, target_ref
        )

        if not target_legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": APOSTLES_BLESSING_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_ref": target_ref,
                        "target_legal": False,
                        "turn_sequence": turn_seq,
                    }
                ),
                preparation_intents=(
                    ApostlesBlessingProtectionIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        quality="",
                        target_legal=False,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="apostles_blessing_target_illegal",
                ),
            )

        preset_quality = str(effect.get("quality") or "").strip().lower()
        if preset_quality in PROTECTION_QUALITY_OPTIONS:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": APOSTLES_BLESSING_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_ref": target_ref,
                        "quality": preset_quality,
                        "target_legal": True,
                        "turn_sequence": turn_seq,
                    }
                ),
                preparation_intents=(
                    ApostlesBlessingProtectionIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        quality=preset_quality,
                        target_legal=True,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="apostles_blessing_quality_preset",
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{APOSTLES_BLESSING_NAME}: Choose artifacts or a color for "
                f"protection until end of turn."
            ),
            choice=ScalarChoice(
                field_name="protection_quality",
                legal_values=PROTECTION_QUALITY_OPTIONS,
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": APOSTLES_BLESSING_NAME,
                    "controller": controller,
                    "target_ref": target_ref,
                }
            ),
            simultaneous_actors=(controller,) if controller else (),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": APOSTLES_BLESSING_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "target_legal": True,
                    "turn_sequence": turn_seq,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
        *,
        actor: str | None = None,
    ) -> SemanticChoiceCompletion:
        controller = str(
            continuation_effect.get("controller") or getattr(item, "controller", "") or ""
        )
        if actor is not None and controller and actor != controller:
            raise SemanticChoiceError(
                f"Only {controller!r} may choose the protection attribute for {APOSTLES_BLESSING_NAME}."
            )
        quality = _extract_choice_value(response, "protection_quality").lower()
        if quality not in PROTECTION_QUALITY_OPTIONS:
            raise SemanticChoiceError(
                f"Invalid protection quality {quality!r} for {APOSTLES_BLESSING_NAME}; "
                f"expected one of {PROTECTION_QUALITY_OPTIONS}."
            )
        source_ref = str(continuation_effect.get("source_ref") or "")
        target_ref = str(continuation_effect.get("target_ref") or "")
        turn_seq = _optional_int(continuation_effect.get("turn_sequence"))
        target_legal = is_apostles_blessing_target_legal(
            host_or_query, controller, target_ref
        )
        return SemanticChoiceCompletion(
            intents=(
                ApostlesBlessingProtectionIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    quality=quality,
                    target_legal=target_legal,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
            repeat_effect=None,
        )


# ---------------------------------------------------------------------------
# Rage Extractor
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RageExtractorChoiceHandler:
    """Choice handler for Rage Extractor's triggered ability: deals damage
    equal to the triggering Phyrexian-cost spell's mana value to any target.
    """

    handler_id: str = RAGE_EXTRACTOR_HANDLER_ID
    operation: str = RAGE_EXTRACTOR_OP
    capability: str = RAGE_EXTRACTOR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "107.4f",
        "115.1a",
        "120.3",
        "202.3",
        "603.2",
        "608.2b",
    )
    capability_dependencies: tuple[str, ...] = (RAGE_EXTRACTOR_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        ctx = getattr(item, "context", None)
        if not isinstance(ctx, Mapping):
            ctx = {}
        spell_ref = str(effect.get("spell_ref") or ctx.get("spell_ref") or "")
        mana_cost = str(
            effect.get("spell_mana_cost") or ctx.get("spell_mana_cost") or ""
        )
        x_val = _optional_int(effect.get("x_value", ctx.get("x_value"))) or 0
        explicit_mv = effect.get("damage_amount", ctx.get("spell_mana_value"))
        damage_amount = spell_mana_value_for_rage_extractor(
            host_or_query,
            None,
            mana_cost=mana_cost,
            x_value=x_val,
            explicit_mana_value=explicit_mv,
        )
        turn_seq = _optional_int(effect.get("turn_sequence"))
        target_ref = _extract_target_ref(item, effect)

        if target_ref:
            target_kind = classify_any_target(host_or_query, target_ref)
            target_legal = bool(target_kind)
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": RAGE_EXTRACTOR_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "spell_ref": spell_ref,
                        "spell_mana_cost": mana_cost,
                        "damage_amount": damage_amount,
                        "target_ref": target_ref,
                        "target_kind": target_kind,
                        "target_legal": target_legal,
                        "turn_sequence": turn_seq,
                    }
                ),
                preparation_intents=(
                    RageExtractorDamageIntent(
                        controller=controller,
                        source_ref=source_ref,
                        spell_ref=spell_ref,
                        spell_mana_cost=mana_cost,
                        damage_amount=damage_amount,
                        target_ref=target_ref,
                        target_kind=target_kind,
                        target_legal=target_legal,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=(
                        "rage_extractor_target_bound"
                        if target_legal
                        else "rage_extractor_target_illegal"
                    ),
                ),
            )

        legal_targets = legal_any_target_refs(host_or_query)
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": RAGE_EXTRACTOR_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "spell_ref": spell_ref,
                        "spell_mana_cost": mana_cost,
                        "damage_amount": damage_amount,
                        "target_ref": "",
                        "target_kind": "",
                        "target_legal": False,
                        "turn_sequence": turn_seq,
                    }
                ),
                preparation_intents=(
                    RageExtractorDamageIntent(
                        controller=controller,
                        source_ref=source_ref,
                        spell_ref=spell_ref,
                        spell_mana_cost=mana_cost,
                        damage_amount=damage_amount,
                        target_ref="",
                        target_kind="",
                        target_legal=False,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="rage_extractor_no_legal_targets",
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{RAGE_EXTRACTOR_NAME}: Choose any target to deal "
                f"{damage_amount} damage to."
            ),
            choice=ScalarChoice(
                field_name="damage_target",
                legal_values=legal_targets,
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": RAGE_EXTRACTOR_NAME,
                    "controller": controller,
                    "spell_ref": spell_ref,
                    "damage_amount": damage_amount,
                }
            ),
            simultaneous_actors=(controller,) if controller else (),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": RAGE_EXTRACTOR_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "spell_ref": spell_ref,
                    "spell_mana_cost": mana_cost,
                    "damage_amount": damage_amount,
                    "turn_sequence": turn_seq,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
        *,
        actor: str | None = None,
    ) -> SemanticChoiceCompletion:
        controller = str(
            continuation_effect.get("controller") or getattr(item, "controller", "") or ""
        )
        if actor is not None and controller and actor != controller:
            raise SemanticChoiceError(
                f"Only {controller!r} may choose the target for {RAGE_EXTRACTOR_NAME}."
            )
        target_ref = _extract_choice_value(response, "damage_target")
        target_kind = classify_any_target(host_or_query, target_ref)
        if not target_kind:
            raise SemanticChoiceError(
                f"Invalid damage target {target_ref!r} for {RAGE_EXTRACTOR_NAME}."
            )
        return SemanticChoiceCompletion(
            intents=(
                RageExtractorDamageIntent(
                    controller=controller,
                    source_ref=str(continuation_effect.get("source_ref") or ""),
                    spell_ref=str(continuation_effect.get("spell_ref") or ""),
                    spell_mana_cost=str(continuation_effect.get("spell_mana_cost") or ""),
                    damage_amount=int(continuation_effect.get("damage_amount", 0) or 0),
                    target_ref=target_ref,
                    target_kind=target_kind,
                    target_legal=True,
                    turn_sequence=_optional_int(continuation_effect.get("turn_sequence")),
                ),
            ),
            prepend_effects=(),
            repeat_effect=None,
        )


PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_CHOICE_HANDLERS: tuple[Any, ...] = (
    ApostlesBlessingChoiceHandler(),
    RageExtractorChoiceHandler(),
)

__all__ = [
    "PROTECTION_CHOICE_AND_PHYREXIAN_CAST_BURN_CHOICE_HANDLERS",
    "ApostlesBlessingChoiceHandler",
    "RageExtractorChoiceHandler",
]
