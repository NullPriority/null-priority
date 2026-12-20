"""Semantic choice handlers for Bioshift (choose two target creatures with the
same controller, then choose how many +1/+1 counters to move when resolving)
and Coerced Confession (choose target player to mill four cards).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.plus_counter_transfer_and_mill_creature_draw import (
    BIOSHIFT_CAPABILITY,
    BIOSHIFT_HANDLER_ID,
    BIOSHIFT_NAME,
    BIOSHIFT_OP,
    BioshiftIntent,
    COERCED_CONFESSION_CAPABILITY,
    COERCED_CONFESSION_HANDLER_ID,
    COERCED_CONFESSION_MILL_COUNT,
    COERCED_CONFESSION_NAME,
    COERCED_CONFESSION_OP,
    CoercedConfessionIntent,
    legal_bioshift_target_pairs,
    legal_coerced_confession_targets,
    plus_one_counter_count,
)
from ..semantic_runtime.semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_scalar_value(response: Any, field_name: str) -> Any:
    if isinstance(response, Mapping):
        return response.get(field_name)
    return response


@dataclass(frozen=True)
class BioshiftChoiceHandler:
    handler_id: str = BIOSHIFT_HANDLER_ID
    operation: str = BIOSHIFT_OP
    capability: str = BIOSHIFT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 122.1a",
        "CR 122.5",
        "CR 122.6",
        "CR 122.6a",
        "CR 608.2b",
        "CR 608.2d",
    )
    capability_dependencies: tuple[str, ...] = (BIOSHIFT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_pairs = legal_bioshift_target_pairs(host_or_query, controller)
        legal_pair_set = frozenset(legal_pairs)

        has_from = "from_ref" in effect and effect.get("from_ref") is not None
        has_to = "to_ref" in effect and effect.get("to_ref") is not None

        if has_from and has_to:
            from_ref = str(effect.get("from_ref") or "").strip()
            to_ref = str(effect.get("to_ref") or "").strip()
            if (from_ref, to_ref) not in legal_pair_set:
                raise SemanticChoiceError(
                    f"{BIOSHIFT_NAME}: illegal target creature pair ({from_ref!r}, {to_ref!r})"
                )
            from_card = _card_by_ref(host_or_query, from_ref)
            available = plus_one_counter_count(from_card) if from_card is not None else 0

            if "count" in effect and effect.get("count") is not None:
                raw_count = effect.get("count")
                if isinstance(raw_count, bool) or not isinstance(raw_count, int):
                    raise SemanticChoiceError(
                        f"{BIOSHIFT_NAME}: invalid counter count {raw_count!r}"
                    )
                if raw_count < 0 or raw_count > available:
                    raise SemanticChoiceError(
                        f"{BIOSHIFT_NAME}: count {raw_count} out of range 0..{available}"
                    )
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="bioshift_explicit_move"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        BioshiftIntent(
                            controller=controller,
                            source_ref=source_ref,
                            from_ref=from_ref,
                            to_ref=to_ref,
                            count=raw_count,
                        ),
                    ),
                )

            if available == 0:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="bioshift_no_plus_one_counters"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        BioshiftIntent(
                            controller=controller,
                            source_ref=source_ref,
                            from_ref=from_ref,
                            to_ref=to_ref,
                            count=0,
                        ),
                    ),
                )

            # Ruling (2013-01-24): You decide how many counters to move when Bioshift resolves.
            legal_counts = tuple(range(available + 1))
            continuation = {
                "op": BIOSHIFT_OP,
                "stage": "count",
                "controller": controller,
                "source_ref": source_ref,
                "from_ref": from_ref,
                "to_ref": to_ref,
            }
            request = SemanticChoiceRequest(
                prompt=(
                    f"{BIOSHIFT_NAME}: Choose how many +1/+1 counters (0-{available}) "
                    f"to move from {from_ref} onto {to_ref}."
                ),
                choice=ScalarChoice(
                    field_name="count",
                    legal_values=legal_counts,
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "controller": controller,
                        "from_ref": from_ref,
                        "to_ref": to_ref,
                        "available_counters": available,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
            )

        if not legal_pairs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="bioshift_no_legal_target_pairs"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BioshiftIntent(
                        controller=controller,
                        source_ref=source_ref,
                        from_ref="",
                        to_ref="",
                        count=0,
                    ),
                ),
            )

        encoded_pairs = tuple(f"{src}->{dst}" for src, dst in legal_pairs)
        continuation = {
            "op": BIOSHIFT_OP,
            "stage": "pair",
            "controller": controller,
            "source_ref": source_ref,
            "legal_pairs": encoded_pairs,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{BIOSHIFT_NAME}: Choose a source creature and another target creature "
                f"with the same controller ('from_ref->to_ref')."
            ),
            choice=ScalarChoice(
                field_name="target_pair",
                legal_values=encoded_pairs,
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "legal_pair_count": len(encoded_pairs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        stage = str(continuation_effect.get("stage") or "count")

        if stage == "pair":
            raw_pair = _extract_scalar_value(response, "target_pair")
            token = str(raw_pair or "").strip()
            legal_pairs = frozenset(request.choice.legal_values)
            if token not in legal_pairs or "->" not in token:
                raise SemanticChoiceError(
                    f"{BIOSHIFT_NAME}: illegal target pair {raw_pair!r}"
                )
            from_ref, to_ref = token.split("->", 1)
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": BIOSHIFT_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "from_ref": from_ref,
                            "to_ref": to_ref,
                        }
                    ),
                ),
                repeat_effect=None,
            )

        from_ref = str(continuation_effect.get("from_ref") or "")
        to_ref = str(continuation_effect.get("to_ref") or "")
        raw_count = _extract_scalar_value(response, "count")
        if isinstance(raw_count, bool) or not isinstance(raw_count, int):
            raise SemanticChoiceError(
                f"{BIOSHIFT_NAME}: invalid counter count {raw_count!r}"
            )
        if raw_count not in request.choice.legal_values:
            raise SemanticChoiceError(
                f"{BIOSHIFT_NAME}: count {raw_count!r} is not in legal choices {request.choice.legal_values!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                BioshiftIntent(
                    controller=controller,
                    source_ref=source_ref,
                    from_ref=from_ref,
                    to_ref=to_ref,
                    count=raw_count,
                ),
            ),
            prepend_effects=(),
            repeat_effect=None,
        )


@dataclass(frozen=True)
class CoercedConfessionChoiceHandler:
    handler_id: str = COERCED_CONFESSION_HANDLER_ID
    operation: str = COERCED_CONFESSION_OP
    capability: str = COERCED_CONFESSION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 121.1",
        "CR 401.1",
        "CR 404.1",
        "CR 608.2b",
        "CR 608.2h",
        "CR 701.17a",
        "CR 701.17b",
    )
    capability_dependencies: tuple[str, ...] = (COERCED_CONFESSION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_players = legal_coerced_confession_targets(host_or_query)
        legal_set = frozenset(legal_players)

        if "target_player" in effect and effect.get("target_player") is not None:
            target_player = str(effect.get("target_player") or "").strip()
            if target_player and target_player not in legal_set:
                raise SemanticChoiceError(
                    f"{COERCED_CONFESSION_NAME}: illegal target player {target_player!r}"
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="coerced_confession_explicit_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    CoercedConfessionIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_player=target_player,
                    ),
                ),
            )

        if not legal_players:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="coerced_confession_no_legal_players"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    CoercedConfessionIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_player="",
                    ),
                ),
            )

        continuation = {
            "op": COERCED_CONFESSION_OP,
            "controller": controller,
            "source_ref": source_ref,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{COERCED_CONFESSION_NAME}: Choose target player to mill "
                f"{COERCED_CONFESSION_MILL_COUNT} cards. You draw a card for each "
                f"creature card put into their graveyard this way."
            ),
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=legal_players,
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "mill_count": COERCED_CONFESSION_MILL_COUNT,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        raw_player = _extract_scalar_value(response, "target_player")
        target_player = str(raw_player or "").strip()
        if target_player not in request.choice.legal_values:
            raise SemanticChoiceError(
                f"{COERCED_CONFESSION_NAME}: illegal target player {raw_player!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                CoercedConfessionIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                ),
            ),
            prepend_effects=(),
            repeat_effect=None,
        )


PLUS_COUNTER_TRANSFER_AND_MILL_CREATURE_DRAW_CHOICE_HANDLERS: tuple[Any, ...] = (
    BioshiftChoiceHandler(),
    CoercedConfessionChoiceHandler(),
)


def register_plus_counter_transfer_and_mill_creature_draw_choices(
    registry: Any,
) -> None:
    """Register Bioshift and Coerced Confession choice handlers."""
    for handler in PLUS_COUNTER_TRANSFER_AND_MILL_CREATURE_DRAW_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "BIOSHIFT_CAPABILITY",
    "BIOSHIFT_HANDLER_ID",
    "BIOSHIFT_OP",
    "COERCED_CONFESSION_CAPABILITY",
    "COERCED_CONFESSION_HANDLER_ID",
    "COERCED_CONFESSION_OP",
    "PLUS_COUNTER_TRANSFER_AND_MILL_CREATURE_DRAW_CHOICE_HANDLERS",
    "BioshiftChoiceHandler",
    "CoercedConfessionChoiceHandler",
    "register_plus_counter_transfer_and_mill_creature_draw_choices",
)
