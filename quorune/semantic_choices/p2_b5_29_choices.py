"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-209``
(``p2-b5-29``).

1. ``HyperionsAtomicVisionBeholdChoiceHandler`` — Auto-continues for the
   optional ``behold a Hero`` additional cost node (descriptor built via
   lazy-imported ``FixedBeholdAdditionalCost``).
2. ``HyperionsAtomicVisionChoiceHandler`` — Prompts controller via
   ``ObjectChoice`` to select one target tapped creature on the battlefield;
   emits ``HyperionsAtomicVisionIntent`` carrying behold state and scry order.
3. ``MisterImmortalReturnChoiceHandler`` — Auto-continues for the
   ``{2}{G}: Return this card from your graveyard or from exile to the
   battlefield tapped`` activated ability, emitting
   ``MisterImmortalReturnIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_static_control_13_runtime import (
    HYPERIONS_ATOMIC_VISION_BEHOLD_CAPABILITY,
    HYPERIONS_ATOMIC_VISION_BEHOLD_HANDLER_ID,
    HYPERIONS_ATOMIC_VISION_BEHOLD_OP,
    HYPERIONS_ATOMIC_VISION_BEHOLD_SUBTYPE,
    HYPERIONS_ATOMIC_VISION_CAPABILITY,
    HYPERIONS_ATOMIC_VISION_HANDLER_ID,
    HYPERIONS_ATOMIC_VISION_NAME,
    HYPERIONS_ATOMIC_VISION_OP,
    HYPERIONS_ATOMIC_VISION_SCRY_AMOUNT,
    MISTER_IMMORTAL_NAME,
    MISTER_IMMORTAL_RETURN_CAPABILITY,
    MISTER_IMMORTAL_RETURN_HANDLER_ID,
    MISTER_IMMORTAL_RETURN_OP,
    HyperionsAtomicVisionIntent,
    MisterImmortalReturnIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    legal_tapped_creatures_on_battlefield,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(item) for item in response if item is not None and str(item))
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_refs(response[key], field_name)
        return ()
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_scry_choices(response: Any) -> tuple[tuple[str, ...], tuple[str, ...]]:
    if not isinstance(response, Mapping):
        return (), ()
    top_raw = response.get("scry_top_order") or ()
    bottom_raw = response.get("scry_bottom_refs") or ()
    top = tuple(str(x) for x in top_raw if x) if isinstance(top_raw, (list, tuple)) else ()
    bottom = tuple(str(x) for x in bottom_raw if x) if isinstance(bottom_raw, (list, tuple)) else ()
    return top, bottom


# ---------------------------------------------------------------------------
# 1. Hyperion's Atomic Vision — optional Behold Hero additional cost node
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HyperionsAtomicVisionBeholdChoiceHandler:
    operation: str = HYPERIONS_ATOMIC_VISION_BEHOLD_OP
    handler_id: str = HYPERIONS_ATOMIC_VISION_BEHOLD_HANDLER_ID
    schema_version: int = 1
    family: str = "casting.additional_cost.behold"
    rule_references: tuple[str, ...] = ("701.4",)
    capability_dependencies: tuple[str, ...] = (HYPERIONS_ATOMIC_VISION_BEHOLD_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ()
    replay_fixture: str = "hyperions_atomic_vision_behold"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            auto_continue=AutoContinue(
                reason="behold_hero_additional_cost_cast_time",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(intents=(), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Hyperion's Atomic Vision — destroy target tapped creature, conditional scry 2
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HyperionsAtomicVisionChoiceHandler:
    operation: str = HYPERIONS_ATOMIC_VISION_OP
    handler_id: str = HYPERIONS_ATOMIC_VISION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.destroy_conditional_scry"
    rule_references: tuple[str, ...] = ("608.2b", "701.4", "701.7", "701.18")
    capability_dependencies: tuple[str, ...] = (HYPERIONS_ATOMIC_VISION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_29_version",
        "_actor",
        "_source_ref",
        "behold_subtype",
        "scry_amount",
        "hero_beheld",
        "beheld_ref",
    )
    reads_paths: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.hand",
        "players.zones.graveyard",
        "players.zones.library",
    )
    replay_fixture: str = "hyperions_atomic_vision_destroy_scry"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_29_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_29_version for {HYPERIONS_ATOMIC_VISION_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        behold_subtype = str(effect.get("behold_subtype") or HYPERIONS_ATOMIC_VISION_BEHOLD_SUBTYPE)
        scry_amount = int(effect.get("scry_amount", HYPERIONS_ATOMIC_VISION_SCRY_AMOUNT))
        hero_beheld = bool(effect.get("hero_beheld", False))
        beheld_ref = str(effect.get("beheld_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))

        legal = tuple(
            effect.get("legal_tapped_creature_refs")
            or legal_tapped_creatures_on_battlefield(context)
        )

        continuation = FrozenMap(
            {
                "op": HYPERIONS_ATOMIC_VISION_OP,
                "p2_b5_29_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "behold_subtype": behold_subtype,
                "scry_amount": scry_amount,
                "hero_beheld": hero_beheld,
                "beheld_ref": beheld_ref,
            }
        )

        if not legal:
            intent = HyperionsAtomicVisionIntent(
                source_ref=source_ref,
                controller=actor,
                target_ref="",
                hero_beheld=hero_beheld,
                beheld_ref=beheld_ref,
                scry_amount=scry_amount,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_tapped_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target tapped creature for {HYPERIONS_ATOMIC_VISION_NAME}.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": HYPERIONS_ATOMIC_VISION_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                    "hero_beheld": hero_beheld,
                    "scry_amount": scry_amount,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_29_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_29_version for {HYPERIONS_ATOMIC_VISION_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        scry_amount = int(effect.get("scry_amount", HYPERIONS_ATOMIC_VISION_SCRY_AMOUNT))
        hero_beheld = bool(effect.get("hero_beheld", False))
        beheld_ref = str(effect.get("beheld_ref") or "")
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))

        legal = set(
            effect.get("legal_tapped_creature_refs")
            or legal_tapped_creatures_on_battlefield(context)
        )
        chosen = _extract_refs(response, "target_ref")
        if len(chosen) != 1:
            raise SemanticChoiceError(
                f"{HYPERIONS_ATOMIC_VISION_NAME}: must choose exactly 1 target tapped creature, got {len(chosen)}"
            )
        target_ref = chosen[0]
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"{HYPERIONS_ATOMIC_VISION_NAME}: illegal target tapped creature {target_ref!r}"
            )

        scry_top_order, scry_bottom_refs = _extract_scry_choices(response)
        intent = HyperionsAtomicVisionIntent(
            source_ref=source_ref,
            controller=actor,
            target_ref=target_ref,
            hero_beheld=hero_beheld,
            beheld_ref=beheld_ref,
            scry_amount=scry_amount,
            scry_top_order=scry_top_order,
            scry_bottom_refs=scry_bottom_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Mister Immortal — return from graveyard or exile to battlefield tapped
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MisterImmortalReturnChoiceHandler:
    operation: str = MISTER_IMMORTAL_RETURN_OP
    handler_id: str = MISTER_IMMORTAL_RETURN_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.self_return_tapped"
    rule_references: tuple[str, ...] = ("400.7", "602.2")
    capability_dependencies: tuple[str, ...] = (MISTER_IMMORTAL_RETURN_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_29_version",
        "_actor",
        "_source_ref",
        "source_object_id",
        "from_zone",
        "enter_tapped",
    )
    reads_paths: tuple[str, ...] = (
        "players.zones.graveyard",
        "players.zones.exile",
        "players.zones.battlefield",
    )
    replay_fixture: str = "mister_immortal_return_tapped"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_29_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_29_version for {MISTER_IMMORTAL_NAME}"
            )
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        source_oid = str(effect.get("source_object_id") or "")
        from_zone = str(effect.get("from_zone") or "")
        enter_tapped = bool(effect.get("enter_tapped", True))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))

        if not source_oid or not from_zone:
            card = _card_by_object_id_or_ref(context, source_oid or source_ref)
            if card is not None:
                source_oid = source_oid or str(getattr(card, "object_id", "") or "")
                from_zone = from_zone or str(getattr(card, "zone", "") or "")

        intent = MisterImmortalReturnIntent(
            source_ref=source_ref,
            source_object_id=source_oid,
            controller=actor,
            from_zone=from_zone,
            enter_tapped=enter_tapped,
            turn_sequence=turn_seq,
        )
        continuation = FrozenMap(
            {
                "op": MISTER_IMMORTAL_RETURN_OP,
                "p2_b5_29_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "source_object_id": source_oid,
                "from_zone": from_zone,
                "enter_tapped": enter_tapped,
            }
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=continuation,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="self_return_from_graveyard_or_exile_tapped",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = str(effect.get("_actor") or effect.get("controller") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        source_oid = str(effect.get("source_object_id") or "")
        from_zone = str(effect.get("from_zone") or "")
        enter_tapped = bool(effect.get("enter_tapped", True))
        turn_seq = int(effect.get("turn_sequence", _current_turn_sequence(context)))
        intent = MisterImmortalReturnIntent(
            source_ref=source_ref,
            source_object_id=source_oid,
            controller=actor,
            from_zone=from_zone,
            enter_tapped=enter_tapped,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_29_CHOICE_HANDLERS = (
    HyperionsAtomicVisionBeholdChoiceHandler(),
    HyperionsAtomicVisionChoiceHandler(),
    MisterImmortalReturnChoiceHandler(),
)
