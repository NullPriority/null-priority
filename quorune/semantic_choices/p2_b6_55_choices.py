"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-295``
(``p2-b6-55``).

1. ``CryOfTheCarnariumHandler`` — Auto-continues with
   ``CryOfTheCarnariumIntent`` to apply -2/-2 until end of turn to all
   creatures, exile creature cards put into graveyards from the battlefield
   this turn, and arm the CR 614.1a die-replacement shield for the turn.
2. ``TestOfTalentsTargetHandler`` — Chooses target instant or sorcery spell
   on the stack, counters it, and prepends ``p2_b6_55_test_of_talents_exile``.
3. ``TestOfTalentsExileChoiceHandler`` — Searches the countered spell's
   controller's graveyard, hand, and library for any number of cards with the
   same name, exiles the chosen cards, shuffles that player's library, and has
   them draw a card for each card exiled from their hand this way.
"""

from __future__ import annotations

from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_55_runtime import (
    CRY_CAPABILITY,
    CRY_HANDLER_ID,
    CRY_NAME,
    CRY_OP,
    TEST_CAPABILITY,
    TEST_EXILE_HANDLER_ID,
    TEST_EXILE_OP,
    TEST_HANDLER_ID,
    TEST_NAME,
    TEST_OP,
    CryOfTheCarnariumIntent,
    TestOfTalentsCounterIntent,
    TestOfTalentsExileIntent,
    _card_by_object_id_or_ref,
    _find_stack_item_by_ref,
    legal_instant_or_sorcery_spell_refs,
    matching_name_refs_for_player,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "ref", "target_ref", "value", "choice"):
            val = response.get(key)
            if isinstance(val, str):
                return val
    raise SemanticChoiceError(
        f"Expected single ref string response for '{field_name}', got {type(response).__name__}"
    )


def _extract_multi_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        if response.lower() in ("", "none", "decline"):
            return ()
        return (response,)
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError("Multi-ref response entries must be strings")
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected ref list response for '{field_name}', got {type(response).__name__}"
    )


class CryOfTheCarnariumHandler:
    handler_id: str = CRY_HANDLER_ID
    operation: str = CRY_OP
    capability: str = CRY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 400.7",
        "CR 608.2",
        "CR 613.4c",
        "CR 614.1a",
        "CR 700.4",
    )
    capability_dependencies: tuple[str, ...] = (CRY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        intent = CryOfTheCarnariumIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="cry_of_the_carnarium_no_choice"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        return SemanticChoiceCompletion(
            intents=(
                CryOfTheCarnariumIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                ),
            ),
            prepend_effects=(),
        )


class TestOfTalentsTargetHandler:
    handler_id: str = TEST_HANDLER_ID
    operation: str = TEST_OP
    capability: str = TEST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 608.2",
        "CR 701.5a",
        "CR 701.19a",
        "CR 701.20a",
    )
    capability_dependencies: tuple[str, ...] = (TEST_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        exclude_stack_id = str(getattr(item, "stack_id", "") or "")
        prebound_target = str(effect.get("target_ref") or "")
        legal_refs = legal_instant_or_sorcery_spell_refs(
            host_or_query,
            exclude_object_id=source_object_id,
            exclude_stack_id=exclude_stack_id,
        )
        if prebound_target and prebound_target in legal_refs:
            legal_refs = (prebound_target,)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_instant_or_sorcery_spell_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )
        request = SemanticChoiceRequest(
            prompt=f"{TEST_NAME}: choose target instant or sorcery spell to counter.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("stack",),
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": TEST_NAME,
                    "controller": controller,
                    "source_ref": source_ref,
                    "legal_count": len(legal_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": TEST_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                }
            ),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        exclude_stack_id = str(getattr(item, "stack_id", "") or "")
        target_ref = _extract_single_ref(response, "target_ref")
        legal_refs = legal_instant_or_sorcery_spell_refs(
            host_or_query,
            exclude_object_id=source_object_id,
            exclude_stack_id=exclude_stack_id,
        )
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"{TEST_NAME}: '{target_ref}' is not a legal instant or sorcery spell target."
            )
        target_item = _find_stack_item_by_ref(host_or_query, target_ref)
        target_card_oid = ""
        target_controller = ""
        target_name = ""
        if target_item is not None:
            target_card_oid = str(
                getattr(target_item, "card_object_id", None)
                or getattr(target_item, "source_object_id", None)
                or ""
            )
            target_controller = str(getattr(target_item, "controller", "") or "")
            target_name = str(getattr(target_item, "label", "") or "")
        target_card = _card_by_object_id_or_ref(host_or_query, target_card_oid or target_ref)
        if target_card is not None:
            target_card_oid = str(getattr(target_card, "object_id", "") or target_card_oid)
            target_name = str(
                getattr(target_card, "printed_name", "")
                or getattr(target_card, "name", "")
                or target_name
            )
            if not target_controller:
                target_controller = str(getattr(target_card, "controller", "") or "")

        counter_intent = TestOfTalentsCounterIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_ref=target_ref,
            target_object_id=target_card_oid,
            target_name=target_name,
            target_controller=target_controller,
        )
        exile_effect = {
            "op": TEST_EXILE_OP,
            "controller": controller,
            "source_ref": source_ref,
            "source_object_id": source_object_id,
            "target_player": target_controller,
            "target_name": target_name,
        }
        return SemanticChoiceCompletion(
            intents=(counter_intent,),
            prepend_effects=(exile_effect,),
        )


class TestOfTalentsExileChoiceHandler:
    handler_id: str = TEST_EXILE_HANDLER_ID
    operation: str = TEST_EXILE_OP
    capability: str = TEST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 608.2",
        "CR 701.19a",
        "CR 701.20a",
    )
    capability_dependencies: tuple[str, ...] = (TEST_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        target_player = str(effect.get("target_player") or "")
        target_name = str(effect.get("target_name") or "")
        legal_refs = matching_name_refs_for_player(host_or_query, target_player, target_name)
        if not legal_refs:
            intent = TestOfTalentsExileIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_player=target_player,
                target_name=target_name,
                selected_refs=(),
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_matching_cards_to_exile"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )
        request = SemanticChoiceRequest(
            prompt=f"{TEST_NAME}: choose any number of cards named '{target_name}' in {target_player}'s graveyard, hand, and library to exile.",
            choice=ObjectChoice(
                field_name="selected_refs",
                legal_refs=legal_refs,
                zones=("graveyard", "hand", "library"),
                minimum=0,
                maximum=min(len(legal_refs), len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": TEST_NAME,
                    "controller": controller,
                    "target_player": target_player,
                    "target_name": target_name,
                    "matching_count": len(legal_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": TEST_EXILE_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "target_player": target_player,
                    "target_name": target_name,
                }
            ),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        target_player = str(effect.get("target_player") or "")
        target_name = str(effect.get("target_name") or "")
        selected_refs = _extract_multi_refs(response, "selected_refs")
        legal_refs = set(matching_name_refs_for_player(host_or_query, target_player, target_name))
        for ref in selected_refs:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{TEST_NAME}: '{ref}' is not a legal matching card named '{target_name}'."
                )
        intent = TestOfTalentsExileIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_player=target_player,
            target_name=target_name,
            selected_refs=tuple(selected_refs),
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B6_55_CHOICE_HANDLERS: tuple[Any, ...] = (
    CryOfTheCarnariumHandler(),
    TestOfTalentsTargetHandler(),
    TestOfTalentsExileChoiceHandler(),
)
