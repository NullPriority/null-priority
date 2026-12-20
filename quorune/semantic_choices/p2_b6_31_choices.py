"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-271``
(``p2-b6-31``).

1. ``EntsFuryChoiceHandler`` — Selects target creature you control and
   prepends ``EntsFuryOpponentChoiceHandler``.
2. ``EntsFuryOpponentChoiceHandler`` — Selects target creature you don't
   control and emits ``EntsFuryIntent``.
3. ``GollumSchemingGuideChoiceHandler`` — Looks at top two library cards,
   chooses ``keep`` or ``swap``, emits ``GollumReorderIntent``, and prepends
   ``GollumChooseKindChoiceHandler``.
4. ``GollumChooseKindChoiceHandler`` — Chooses ``land`` or ``nonland`` and
   prepends ``GollumOpponentGuessChoiceHandler``.
5. ``GollumOpponentGuessChoiceHandler`` — Chosen opponent guesses ``yes`` or
   ``no`` and emits ``GollumGuessResolveIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_31_runtime import (
    ENTS_FURY_CAPABILITY,
    ENTS_FURY_HANDLER_ID,
    ENTS_FURY_NAME,
    ENTS_FURY_OP,
    ENTS_FURY_OPPONENT_HANDLER_ID,
    ENTS_FURY_OPPONENT_OP,
    GOLLUM_CAPABILITY,
    GOLLUM_CHOOSE_KIND_HANDLER_ID,
    GOLLUM_CHOOSE_KIND_OP,
    GOLLUM_HANDLER_ID,
    GOLLUM_NAME,
    GOLLUM_OP,
    GOLLUM_OPPONENT_GUESS_HANDLER_ID,
    GOLLUM_OPPONENT_GUESS_OP,
    EntsFuryIntent,
    GollumGuessResolveIntent,
    GollumReorderIntent,
    _current_turn_sequence,
    choose_opponent_seat,
    legal_controlled_creatures,
    legal_opponent_creatures,
    top_two_library_refs,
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
    if isinstance(response, str) and response:
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "ref", "selected_ref", "value", "choice"):
            val = response.get(key)
            if isinstance(val, str) and val:
                return val
            if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                return val[0]
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    raise SemanticChoiceError(
        f"Expected single ref for '{field_name}', got {type(response).__name__}"
    )


def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response.lower()
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice"):
            val = response.get(key)
            if isinstance(val, str):
                return val.lower()
    raise SemanticChoiceError(
        f"Expected scalar string for '{field_name}', got {type(response).__name__}"
    )


@dataclass(frozen=True)
class EntsFuryChoiceHandler:
    handler_id: str = ENTS_FURY_HANDLER_ID
    operation: str = ENTS_FURY_OP
    capability: str = ENTS_FURY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 608.2", "CR 701.12")
    capability_dependencies: tuple[str, ...] = (ENTS_FURY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        own_refs = legal_controlled_creatures(host_or_query, controller)
        opp_refs = legal_opponent_creatures(host_or_query, controller)
        if not own_refs or not opp_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{ENTS_FURY_NAME}: Choose target creature you control.",
            choice=ObjectChoice(
                field_name="target_own_ref",
                legal_refs=own_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(own_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ENTS_FURY_NAME,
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        target_own_ref = _extract_single_ref(response, "target_own_ref")
        legal = set(legal_controlled_creatures(host_or_query, controller))
        if target_own_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal controlled creature target for {ENTS_FURY_NAME}: {target_own_ref}"
            )
        next_effect = FrozenMap(
            {
                "op": ENTS_FURY_OPPONENT_OP,
                "controller": controller,
                "source_ref": source_ref,
                "target_own_ref": target_own_ref,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class EntsFuryOpponentChoiceHandler:
    handler_id: str = ENTS_FURY_OPPONENT_HANDLER_ID
    operation: str = ENTS_FURY_OPPONENT_OP
    capability: str = ENTS_FURY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 608.2", "CR 701.12")
    capability_dependencies: tuple[str, ...] = (ENTS_FURY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        target_own_ref = str(effect.get("target_own_ref") or "")
        opp_refs = legal_opponent_creatures(host_or_query, controller)
        if not opp_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_opponent_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{ENTS_FURY_NAME}: Choose target creature you don't control to fight.",
            choice=ObjectChoice(
                field_name="target_opp_ref",
                legal_refs=opp_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(opp_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ENTS_FURY_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_own_ref": target_own_ref,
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        target_own_ref = str(effect.get("target_own_ref") or "")
        target_opp_ref = _extract_single_ref(response, "target_opp_ref")
        legal = set(legal_opponent_creatures(host_or_query, controller))
        if target_opp_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal opponent creature target for {ENTS_FURY_NAME}: {target_opp_ref}"
            )
        turn_seq = _current_turn_sequence(host_or_query)
        return SemanticChoiceCompletion(
            intents=(
                EntsFuryIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_own_ref=target_own_ref,
                    target_opp_ref=target_opp_ref,
                    turn_sequence=turn_seq,
                ),
            )
        )


@dataclass(frozen=True)
class GollumSchemingGuideChoiceHandler:
    handler_id: str = GOLLUM_HANDLER_ID
    operation: str = GOLLUM_OP
    capability: str = GOLLUM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 506.4",
        "CR 509.1b",
        "CR 608.2",
        "CR 701.16",
    )
    capability_dependencies: tuple[str, ...] = (GOLLUM_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        top_refs = top_two_library_refs(host_or_query, controller)
        legal_orders = ("keep", "swap") if len(top_refs) >= 2 else ("keep",)
        request = SemanticChoiceRequest(
            prompt=f"{GOLLUM_NAME}: Put the top two cards of your library back in any order.",
            choice=ScalarChoice(
                field_name="order",
                legal_values=legal_orders,
            ),
            public_context=FrozenMap(
                {
                    "card_name": GOLLUM_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "top_count": len(top_refs),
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        order = _extract_scalar(response, "order")
        if order not in ("keep", "swap"):
            raise SemanticChoiceError(f"Illegal order for {GOLLUM_NAME}: {order}")
        turn_seq = _current_turn_sequence(host_or_query)
        next_effect_dict: dict[str, Any] = {
            "op": GOLLUM_CHOOSE_KIND_OP,
            "controller": controller,
            "source_ref": source_ref,
        }
        explicit_opp = effect.get("opponent_seat")
        if isinstance(explicit_opp, str) and explicit_opp:
            next_effect_dict["opponent_seat"] = explicit_opp
        return SemanticChoiceCompletion(
            intents=(
                GollumReorderIntent(
                    controller=controller,
                    source_ref=source_ref,
                    order=order,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(FrozenMap(next_effect_dict),),
        )


@dataclass(frozen=True)
class GollumChooseKindChoiceHandler:
    handler_id: str = GOLLUM_CHOOSE_KIND_HANDLER_ID
    operation: str = GOLLUM_CHOOSE_KIND_OP
    capability: str = GOLLUM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 506.4",
        "CR 509.1b",
        "CR 608.2",
        "CR 701.16",
    )
    capability_dependencies: tuple[str, ...] = (GOLLUM_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        request = SemanticChoiceRequest(
            prompt=f"{GOLLUM_NAME}: Choose land or nonland.",
            choice=ScalarChoice(
                field_name="chosen_kind",
                legal_values=("land", "nonland"),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GOLLUM_NAME,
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        chosen_kind = _extract_scalar(response, "chosen_kind")
        if chosen_kind not in ("land", "nonland"):
            raise SemanticChoiceError(
                f"Illegal chosen_kind for {GOLLUM_NAME}: {chosen_kind}"
            )
        explicit_opp = effect.get("opponent_seat")
        opponent_seat = choose_opponent_seat(
            host_or_query,
            controller,
            explicit_opp if isinstance(explicit_opp, str) else None,
        )
        next_effect = FrozenMap(
            {
                "op": GOLLUM_OPPONENT_GUESS_OP,
                "controller": controller,
                "opponent_seat": opponent_seat,
                "source_ref": source_ref,
                "chosen_kind": chosen_kind,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class GollumOpponentGuessChoiceHandler:
    handler_id: str = GOLLUM_OPPONENT_GUESS_HANDLER_ID
    operation: str = GOLLUM_OPPONENT_GUESS_OP
    capability: str = GOLLUM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 121.1",
        "CR 506.4",
        "CR 509.1b",
        "CR 608.2",
        "CR 701.16",
    )
    capability_dependencies: tuple[str, ...] = (GOLLUM_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        chosen_kind = str(effect.get("chosen_kind") or "nonland")
        explicit_opp = effect.get("opponent_seat")
        opponent_seat = choose_opponent_seat(
            host_or_query,
            controller,
            explicit_opp if isinstance(explicit_opp, str) else None,
        )
        if not opponent_seat:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_opponent_available"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{GOLLUM_NAME}: Does {opponent_seat} guess the top card of "
                f"{controller}'s library is {chosen_kind}?"
            ),
            choice=ScalarChoice(
                field_name="guess",
                legal_values=("yes", "no"),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GOLLUM_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "opponent_seat": opponent_seat,
                    "source_ref": source_ref,
                    "chosen_kind": chosen_kind,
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        chosen_kind = str(effect.get("chosen_kind") or "nonland").lower()
        explicit_opp = effect.get("opponent_seat")
        opponent_seat = choose_opponent_seat(
            host_or_query,
            controller,
            explicit_opp if isinstance(explicit_opp, str) else None,
        )
        guess = _extract_scalar(response, "guess")
        if guess not in ("yes", "no"):
            raise SemanticChoiceError(f"Illegal guess for {GOLLUM_NAME}: {guess}")
        turn_seq = _current_turn_sequence(host_or_query)
        return SemanticChoiceCompletion(
            intents=(
                GollumGuessResolveIntent(
                    controller=controller,
                    opponent_seat=opponent_seat,
                    source_ref=source_ref,
                    chosen_kind=chosen_kind,
                    guess=guess,
                    turn_sequence=turn_seq,
                ),
            )
        )


P2_B6_31_CHOICE_HANDLERS: tuple[Any, ...] = (
    EntsFuryChoiceHandler(),
    EntsFuryOpponentChoiceHandler(),
    GollumSchemingGuideChoiceHandler(),
    GollumChooseKindChoiceHandler(),
    GollumOpponentGuessChoiceHandler(),
)
