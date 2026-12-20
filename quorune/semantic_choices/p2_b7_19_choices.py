"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-319``
(``p2-b7-19``).

1. ``ExperimentalOverloadChoiceHandler`` — Creates an X/X blue and red Weird
   creature token (X = instant and sorcery cards in your graveyard), optionally
   returns an instant or sorcery card from your graveyard to your hand, and
   exiles Experimental Overload.
2. ``PollywogSymbioteCostReductionChoiceHandler`` — Static cost reduction of
   ``{1}`` for each creature spell you cast if it has mutate.
3. ``PollywogSymbioteLootChoiceHandler`` — Triggered loot ability: whenever you
   cast a creature spell, if it has mutate, draw a card and prepend the
   mandatory discard step.
4. ``PollywogSymbioteDiscardChoiceHandler`` — Mandatory discard step following
   Pollywog Symbiote's draw.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_19_runtime import (
    EXPERIMENTAL_OVERLOAD_CAPABILITY,
    EXPERIMENTAL_OVERLOAD_HANDLER_ID,
    EXPERIMENTAL_OVERLOAD_NAME,
    EXPERIMENTAL_OVERLOAD_OP,
    POLLYWOG_SYMBIOTE_COST_CAPABILITY,
    POLLYWOG_SYMBIOTE_COST_HANDLER_ID,
    POLLYWOG_SYMBIOTE_COST_OP,
    POLLYWOG_SYMBIOTE_DISCARD_HANDLER_ID,
    POLLYWOG_SYMBIOTE_DISCARD_OP,
    POLLYWOG_SYMBIOTE_LOOT_CAPABILITY,
    POLLYWOG_SYMBIOTE_LOOT_HANDLER_ID,
    POLLYWOG_SYMBIOTE_LOOT_OP,
    POLLYWOG_SYMBIOTE_NAME,
    ExperimentalOverloadIntent,
    PollywogSymbioteCostReductionIntent,
    PollywogSymbioteDiscardIntent,
    PollywogSymbioteDrawIntent,
    _card_by_ref,
    graveyard_instant_sorcery_refs,
    legal_hand_refs,
    pollywog_symbiote_cost_reduction,
    pollywog_symbiote_should_trigger,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        cleaned = response.strip()
        return cleaned if cleaned else None
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return None
        if len(response) == 1 and isinstance(response[0], str):
            cleaned = response[0].strip()
            return cleaned if cleaned else None
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(
        f"Expected optional object ref for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class ExperimentalOverloadChoiceHandler:
    handler_id: str = EXPERIMENTAL_OVERLOAD_HANDLER_ID
    operation: str = EXPERIMENTAL_OVERLOAD_OP
    capability: str = EXPERIMENTAL_OVERLOAD_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 111.3",
        "CR 404.1",
        "CR 406.1",
        "CR 608.2",
        "CR 701.10",
    )
    capability_dependencies: tuple[str, ...] = (EXPERIMENTAL_OVERLOAD_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_oid = str(
            effect.get("source_object_id")
            or getattr(item, "card_object_id", None)
            or getattr(item, "source_object_id", "")
            or ""
        )
        gy_refs = graveyard_instant_sorcery_refs(host_or_query, controller)
        if not gy_refs:
            intent = ExperimentalOverloadIntent(
                controller=controller,
                source_ref=source_ref,
                return_card_ref=None,
                source_object_id=source_oid,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_instant_or_sorcery_in_graveyard"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["source_object_id"] = source_oid
        request = SemanticChoiceRequest(
            prompt=(
                f"{EXPERIMENTAL_OVERLOAD_NAME}: You may return an instant or sorcery card "
                "from your graveyard to your hand."
            ),
            choice=ObjectChoice(
                field_name="return_card_ref",
                zones=("graveyard",),
                legal_refs=gy_refs,
                minimum=0,
                maximum=min(1, len(gy_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": EXPERIMENTAL_OVERLOAD_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": len(gy_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_oid = str(
            effect.get("source_object_id")
            or getattr(item, "card_object_id", None)
            or getattr(item, "source_object_id", "")
            or ""
        )
        chosen_ref = _extract_optional_ref(response, "return_card_ref")
        if chosen_ref is not None and chosen_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal graveyard card choice for {EXPERIMENTAL_OVERLOAD_NAME}: {chosen_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                ExperimentalOverloadIntent(
                    controller=controller,
                    source_ref=source_ref,
                    return_card_ref=chosen_ref,
                    source_object_id=source_oid,
                ),
            ),
        )


@dataclass(frozen=True)
class PollywogSymbioteCostReductionChoiceHandler:
    handler_id: str = POLLYWOG_SYMBIOTE_COST_HANDLER_ID
    operation: str = POLLYWOG_SYMBIOTE_COST_OP
    capability: str = POLLYWOG_SYMBIOTE_COST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 601.2f",
        "CR 702.140a",
    )
    capability_dependencies: tuple[str, ...] = (POLLYWOG_SYMBIOTE_COST_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        spell_ref = str(effect.get("spell_ref") or "")
        spell_card = _card_by_ref(host_or_query, spell_ref) if spell_ref else None
        if "qualifying_spell" in effect:
            qualifying = bool(effect["qualifying_spell"])
            reduction = 1 if qualifying else 0
        else:
            reduction = pollywog_symbiote_cost_reduction(
                host_or_query,
                controller,
                spell_card,
                spell_types=tuple(effect.get("spell_types") or ()),
                has_mutate=effect.get("has_mutate"),
                per_source=True,
            )
            qualifying = reduction > 0
        intent = PollywogSymbioteCostReductionIntent(
            controller=controller,
            source_ref=source_ref,
            spell_ref=spell_ref,
            reduction=reduction,
            qualifying_spell=qualifying,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason="mutate_cost_reduced" if qualifying else "not_mutate_creature_spell"
            ),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{POLLYWOG_SYMBIOTE_NAME} cost reduction has no interactive choice to complete"
        )


@dataclass(frozen=True)
class PollywogSymbioteLootChoiceHandler:
    handler_id: str = POLLYWOG_SYMBIOTE_LOOT_HANDLER_ID
    operation: str = POLLYWOG_SYMBIOTE_LOOT_OP
    capability: str = POLLYWOG_SYMBIOTE_LOOT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 603.2",
        "CR 603.4",
        "CR 701.8",
        "CR 702.140a",
    )
    capability_dependencies: tuple[str, ...] = (POLLYWOG_SYMBIOTE_LOOT_CAPABILITY,)

    def _is_qualifying(
        self,
        host_or_query: Any,
        controller: str,
        effect: Mapping[str, Any],
    ) -> bool:
        if "qualifying_spell" in effect:
            return bool(effect["qualifying_spell"])
        spell_ref = str(effect.get("spell_ref") or "")
        if not spell_ref:
            return True
        spell_card = _card_by_ref(host_or_query, spell_ref)
        return pollywog_symbiote_should_trigger(
            host_or_query,
            controller,
            spell_card,
            spell_controller=effect.get("spell_controller"),
            spell_types=tuple(effect.get("spell_types") or ()),
            has_mutate=effect.get("has_mutate"),
        )

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        spell_ref = str(effect.get("spell_ref") or "")
        qualifying = self._is_qualifying(host_or_query, controller, effect)
        if not qualifying:
            intent = PollywogSymbioteDrawIntent(
                controller=controller,
                source_ref=source_ref,
                spell_ref=spell_ref,
                qualifying_spell=False,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="pollywog_intervening_if_not_met"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )
        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["spell_ref"] = spell_ref
        request = SemanticChoiceRequest(
            prompt=f"{POLLYWOG_SYMBIOTE_NAME}: Draw a card, then discard a card.",
            choice=ScalarChoice(
                field_name="action",
                legal_values=("resolve",),
            ),
            public_context=FrozenMap(
                {
                    "card_name": POLLYWOG_SYMBIOTE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "spell_ref": spell_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        spell_ref = str(effect.get("spell_ref") or "")
        next_effect = FrozenMap(
            {
                "op": POLLYWOG_SYMBIOTE_DISCARD_OP,
                "controller": controller,
                "source_ref": source_ref,
            }
        )
        return SemanticChoiceCompletion(
            intents=(
                PollywogSymbioteDrawIntent(
                    controller=controller,
                    source_ref=source_ref,
                    spell_ref=spell_ref,
                    qualifying_spell=True,
                ),
            ),
            prepend_effects=(next_effect,),
        )


@dataclass(frozen=True)
class PollywogSymbioteDiscardChoiceHandler:
    handler_id: str = POLLYWOG_SYMBIOTE_DISCARD_HANDLER_ID
    operation: str = POLLYWOG_SYMBIOTE_DISCARD_OP
    capability: str = POLLYWOG_SYMBIOTE_LOOT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 603.2",
        "CR 603.4",
        "CR 701.8",
        "CR 702.140a",
    )
    capability_dependencies: tuple[str, ...] = (POLLYWOG_SYMBIOTE_LOOT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        hand_refs = legal_hand_refs(host_or_query, controller)
        if not hand_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_hand_no_discard"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{POLLYWOG_SYMBIOTE_NAME}: Discard a card.",
            choice=ObjectChoice(
                field_name="discard_ref",
                zones=("hand",),
                legal_refs=hand_refs,
                minimum=1,
                maximum=min(1, len(hand_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": POLLYWOG_SYMBIOTE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        discard_ref = _extract_single_ref(response, "discard_ref")
        if discard_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal discard choice for {POLLYWOG_SYMBIOTE_NAME}: {discard_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                PollywogSymbioteDiscardIntent(
                    controller=controller,
                    source_ref=source_ref,
                    discard_ref=discard_ref,
                ),
            ),
        )


P2_B7_19_CHOICE_HANDLERS = (
    ExperimentalOverloadChoiceHandler(),
    PollywogSymbioteCostReductionChoiceHandler(),
    PollywogSymbioteLootChoiceHandler(),
    PollywogSymbioteDiscardChoiceHandler(),
)
