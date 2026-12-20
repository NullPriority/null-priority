"""Stage B semantic choice handlers for P2 Batch 7 ``p2-sb-305``
(``p2-b7-05``).

1. ``AetherGustChoiceHandler`` / ``AetherGustPositionChoiceHandler`` —
   Target a red or green spell or permanent; its owner chooses whether to put
   it on the top or bottom of their library.
2. ``MastermindsAcquisitionChoiceHandler`` /
   ``MastermindsAcquisitionSearchChoiceHandler`` /
   ``MastermindsAcquisitionWishChoiceHandler`` — Choose one: search your library
   for a card into your hand then shuffle, or put a card you own from outside
   the game into your hand.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b7_05_runtime import (
    AETHER_GUST_CAPABILITY,
    AETHER_GUST_HANDLER_ID,
    AETHER_GUST_NAME,
    AETHER_GUST_OP,
    AETHER_GUST_POSITIONS,
    AETHER_GUST_POSITION_HANDLER_ID,
    AETHER_GUST_POSITION_OP,
    MASTERMINDS_ACQUISITION_CAPABILITY,
    MASTERMINDS_ACQUISITION_HANDLER_ID,
    MASTERMINDS_ACQUISITION_MODES,
    MASTERMINDS_ACQUISITION_NAME,
    MASTERMINDS_ACQUISITION_OP,
    MASTERMINDS_ACQUISITION_SEARCH_HANDLER_ID,
    MASTERMINDS_ACQUISITION_SEARCH_OP,
    MASTERMINDS_ACQUISITION_WISH_HANDLER_ID,
    MASTERMINDS_ACQUISITION_WISH_OP,
    AetherGustIntent,
    MastermindsAcquisitionSearchIntent,
    MastermindsAcquisitionWishIntent,
    _card_by_ref,
    _is_legal_aether_gust_card,
    legal_aether_gust_targets,
    legal_masterminds_library_cards,
    legal_masterminds_outside_cards,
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
        return response or None
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return None
        if len(response) == 1 and isinstance(response[0], str):
            return response[0] or None
        raise SemanticChoiceError(
            f"Expected at most one ref for '{field_name}', got {response!r}"
        )
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected optional ref for '{field_name}', got {response!r}"
    )


def _extract_scalar_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "mode", "position"):
            if key in response:
                return _extract_scalar_value(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected scalar value for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class AetherGustChoiceHandler:
    handler_id: str = AETHER_GUST_HANDLER_ID
    operation: str = AETHER_GUST_OP
    capability: str = AETHER_GUST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 105.1",
        "CR 115.1",
        "CR 400.7",
        "CR 401.2",
        "CR 608.2",
    )
    capability_dependencies: tuple[str, ...] = (AETHER_GUST_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_aether_gust_targets(host_or_query, source_ref=source_ref)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_red_or_green_spell_or_permanent"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{AETHER_GUST_NAME}: Choose target spell or permanent that's red or green.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield", "stack"),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": AETHER_GUST_NAME,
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
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {AETHER_GUST_NAME}: {target_ref!r}"
            )
        target_card = _card_by_ref(host_or_query, target_ref)
        owner = str(getattr(target_card, "owner", "") or controller)
        follow_up = {
            "op": AETHER_GUST_POSITION_OP,
            "p2_b7_05_version": 1,
            "controller": owner,
            "spell_controller": controller,
            "source_ref": source_ref,
            "target_ref": target_ref,
        }
        return SemanticChoiceCompletion(prepend_effects=(follow_up,))


@dataclass(frozen=True)
class AetherGustPositionChoiceHandler:
    handler_id: str = AETHER_GUST_POSITION_HANDLER_ID
    operation: str = AETHER_GUST_POSITION_OP
    capability: str = AETHER_GUST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 105.1",
        "CR 400.7",
        "CR 401.2",
        "CR 608.2b",
    )
    capability_dependencies: tuple[str, ...] = (AETHER_GUST_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        owner = str(effect.get("controller") or getattr(item, "controller", "") or "")
        spell_controller = str(effect.get("spell_controller") or owner)
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        target_card = _card_by_ref(host_or_query, target_ref)
        if not _is_legal_aether_gust_card(host_or_query, target_card, source_ref=source_ref):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_no_longer_legal"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{AETHER_GUST_NAME}: Put {target_ref} on the top or bottom of your library.",
            choice=ScalarChoice(
                field_name="position",
                legal_values=AETHER_GUST_POSITIONS,
            ),
            public_context=FrozenMap(
                {
                    "card_name": AETHER_GUST_NAME,
                    "capability": self.capability,
                    "controller": owner,
                    "spell_controller": spell_controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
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
        owner = str(effect.get("controller") or getattr(item, "controller", "") or "")
        spell_controller = str(effect.get("spell_controller") or owner)
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        position = _extract_scalar_value(response, "position")
        if position not in request.choice.legal_values:
            raise SemanticChoiceError(
                f"Illegal library position for {AETHER_GUST_NAME}: {position!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                AetherGustIntent(
                    controller=spell_controller,
                    owner=owner,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    position=position,
                ),
            ),
        )


@dataclass(frozen=True)
class MastermindsAcquisitionChoiceHandler:
    handler_id: str = MASTERMINDS_ACQUISITION_HANDLER_ID
    operation: str = MASTERMINDS_ACQUISITION_OP
    capability: str = MASTERMINDS_ACQUISITION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 108.5",
        "CR 400.11",
        "CR 608.2c",
        "CR 700.2",
        "CR 701.20",
        "CR 701.23",
    )
    capability_dependencies: tuple[str, ...] = (MASTERMINDS_ACQUISITION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        request = SemanticChoiceRequest(
            prompt=(
                f"{MASTERMINDS_ACQUISITION_NAME}: Choose one — "
                "search_library (Search your library for a card, put it into your hand, then shuffle) or "
                "outside_the_game (Put a card you own from outside the game into your hand)."
            ),
            choice=ScalarChoice(
                field_name="mode",
                legal_values=MASTERMINDS_ACQUISITION_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MASTERMINDS_ACQUISITION_NAME,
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
        mode = _extract_scalar_value(response, "mode")
        if mode not in request.choice.legal_values:
            raise SemanticChoiceError(
                f"Illegal mode for {MASTERMINDS_ACQUISITION_NAME}: {mode!r}"
            )
        follow_up_op = (
            MASTERMINDS_ACQUISITION_SEARCH_OP
            if mode == "search_library"
            else MASTERMINDS_ACQUISITION_WISH_OP
        )
        follow_up = {
            "op": follow_up_op,
            "p2_b7_05_version": 1,
            "controller": controller,
            "source_ref": source_ref,
        }
        return SemanticChoiceCompletion(prepend_effects=(follow_up,))


@dataclass(frozen=True)
class MastermindsAcquisitionSearchChoiceHandler:
    handler_id: str = MASTERMINDS_ACQUISITION_SEARCH_HANDLER_ID
    operation: str = MASTERMINDS_ACQUISITION_SEARCH_OP
    capability: str = MASTERMINDS_ACQUISITION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 701.20",
        "CR 701.23",
        "CR 701.23b",
    )
    capability_dependencies: tuple[str, ...] = (MASTERMINDS_ACQUISITION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_masterminds_library_cards(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="library_empty"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    MastermindsAcquisitionSearchIntent(
                        controller=controller,
                        source_ref=source_ref,
                        chosen_ref=None,
                        shuffle=True,
                    ),
                ),
            )
        request = SemanticChoiceRequest(
            prompt=f"{MASTERMINDS_ACQUISITION_NAME}: Search your library for a card to put into your hand (you may fail to find).",
            choice=ObjectChoice(
                field_name="chosen_ref",
                zones=("library",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": MASTERMINDS_ACQUISITION_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "mode": "search_library",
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
        chosen_ref = _extract_optional_ref(response, "chosen_ref")
        if chosen_ref is not None and chosen_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal library card for {MASTERMINDS_ACQUISITION_NAME}: {chosen_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                MastermindsAcquisitionSearchIntent(
                    controller=controller,
                    source_ref=source_ref,
                    chosen_ref=chosen_ref,
                    shuffle=True,
                ),
            ),
        )


@dataclass(frozen=True)
class MastermindsAcquisitionWishChoiceHandler:
    handler_id: str = MASTERMINDS_ACQUISITION_WISH_HANDLER_ID
    operation: str = MASTERMINDS_ACQUISITION_WISH_OP
    capability: str = MASTERMINDS_ACQUISITION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 108.5",
        "CR 309.2d",
        "CR 400.11",
    )
    capability_dependencies: tuple[str, ...] = (MASTERMINDS_ACQUISITION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_masterminds_outside_cards(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_card_owned_outside_the_game"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    MastermindsAcquisitionWishIntent(
                        controller=controller,
                        source_ref=source_ref,
                        chosen_ref=None,
                    ),
                ),
            )
        request = SemanticChoiceRequest(
            prompt=f"{MASTERMINDS_ACQUISITION_NAME}: Choose a card you own from outside the game to put into your hand.",
            choice=ObjectChoice(
                field_name="chosen_ref",
                zones=("outside",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": MASTERMINDS_ACQUISITION_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "mode": "outside_the_game",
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
        chosen_ref = _extract_optional_ref(response, "chosen_ref")
        if chosen_ref is not None and chosen_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal outside-the-game card for {MASTERMINDS_ACQUISITION_NAME}: {chosen_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                MastermindsAcquisitionWishIntent(
                    controller=controller,
                    source_ref=source_ref,
                    chosen_ref=chosen_ref,
                ),
            ),
        )


P2_B7_05_CHOICE_HANDLERS = (
    AetherGustChoiceHandler(),
    AetherGustPositionChoiceHandler(),
    MastermindsAcquisitionChoiceHandler(),
    MastermindsAcquisitionSearchChoiceHandler(),
    MastermindsAcquisitionWishChoiceHandler(),
)
