"""Stage B semantic choice handlers for P2 Batch 6 ``p2-sb-248``
(``p2-b6-08``).

1. ``AdventureAwaitsChoiceHandler`` — Looks at the top five cards of your
   library; optionally reveals a creature card from among them and puts it
   into your hand, puts the rest on the bottom in a random order, and draws a
   card if you didn't put a card into your hand this way.
2. ``DefendTheCelestusChoiceHandler`` — Chooses one, two, or three target
   creatures you control. For 1 target (3 counters) or 3 targets (1 each),
   emits ``DefendTheCelestusIntent`` directly; for 2 targets, prepends
   ``DEFEND_THE_CELESTUS_DISTRIBUTE_OP`` to pick ``2,1`` or ``1,2``.
3. ``DefendTheCelestusDistributeChoiceHandler`` — Picks how to split three
   +1/+1 counters between two target creatures you control (``"2,1"`` or
   ``"1,2"``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b6_08_runtime import (
    ADVENTURE_AWAITS_CAPABILITY,
    ADVENTURE_AWAITS_HANDLER_ID,
    ADVENTURE_AWAITS_LOOK_COUNT,
    ADVENTURE_AWAITS_NAME,
    ADVENTURE_AWAITS_OP,
    DEFEND_THE_CELESTUS_CAPABILITY,
    DEFEND_THE_CELESTUS_DISTRIBUTE_HANDLER_ID,
    DEFEND_THE_CELESTUS_DISTRIBUTE_OP,
    DEFEND_THE_CELESTUS_HANDLER_ID,
    DEFEND_THE_CELESTUS_MAX_TARGETS,
    DEFEND_THE_CELESTUS_NAME,
    DEFEND_THE_CELESTUS_OP,
    DEFEND_THE_CELESTUS_TOTAL_COUNTERS,
    AdventureAwaitsIntent,
    DefendTheCelestusIntent,
    legal_adventure_awaits_creatures,
    legal_own_creatures,
    top_library_cards,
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


def _extract_optional_single_ref(response: Any, field_name: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return "" if response.lower() in ("", "decline", "none") else response
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return ""
        if len(response) == 1 and isinstance(response[0], str):
            return "" if response[0].lower() in ("", "decline", "none") else response[0]
        raise SemanticChoiceError(
            f"Expected at most 1 ref for {field_name}, got {len(response)}"
        )
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_card_ref",
            "selected_ref",
            "selected_refs",
            "card_ref",
            "target_ref",
            "refs",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_optional_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported optional single-ref response: {type(response).__name__}"
    )


def _extract_multi_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError("Multi-ref response entries must be strings")
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_refs",
            "selected_refs",
            "refs",
            "values",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported multi-ref response: {type(response).__name__}"
    )


def _extract_distribution(response: Any) -> tuple[int, int]:
    if isinstance(response, str):
        raw = response.strip()
    elif isinstance(response, Mapping):
        raw_val = response.get("distribution", response.get("value", response.get("choice")))
        if isinstance(raw_val, str):
            raw = raw_val.strip()
        elif isinstance(raw_val, (list, tuple)) and len(raw_val) == 2:
            a, b = raw_val
            if type(a) is int and type(b) is int and a >= 1 and b >= 1 and a + b == 3:
                return (a, b)
            raise SemanticChoiceError(f"Illegal counter distribution for two targets: {raw_val}")
        else:
            raise SemanticChoiceError(f"Unsupported distribution response: {type(raw_val).__name__}")
    elif isinstance(response, (list, tuple)) and len(response) == 2:
        a, b = response
        if type(a) is int and type(b) is int and a >= 1 and b >= 1 and a + b == 3:
            return (a, b)
        raise SemanticChoiceError(f"Illegal counter distribution for two targets: {response}")
    else:
        raise SemanticChoiceError(f"Unsupported distribution response: {type(response).__name__}")

    if raw == "2,1":
        return (2, 1)
    if raw == "1,2":
        return (1, 2)
    raise SemanticChoiceError(f"Illegal distribution choice for Defend the Celestus: {raw!r}")


@dataclass(frozen=True)
class AdventureAwaitsChoiceHandler:
    handler_id: str = ADVENTURE_AWAITS_HANDLER_ID
    operation: str = ADVENTURE_AWAITS_OP
    capability: str = ADVENTURE_AWAITS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 121.1", "CR 401.4", "CR 701.16")
    capability_dependencies: tuple[str, ...] = (ADVENTURE_AWAITS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        looked_refs = top_library_cards(host_or_query, controller, ADVENTURE_AWAITS_LOOK_COUNT)
        creature_refs = legal_adventure_awaits_creatures(host_or_query, controller, looked_refs)
        if not creature_refs:
            intent = AdventureAwaitsIntent(
                controller=controller,
                source_ref=source_ref,
                selected_card_ref="",
                looked_card_refs=looked_refs,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_creature_among_top_five"),
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(intent,),
            )
        continuation = dict(effect)
        continuation["looked_card_refs"] = list(looked_refs)
        request = SemanticChoiceRequest(
            prompt=(
                f"{ADVENTURE_AWAITS_NAME}: You may reveal a creature card from among the "
                "top five cards of your library and put it into your hand."
            ),
            choice=ObjectChoice(
                field_name="selected_card_ref",
                legal_refs=creature_refs,
                zones=("library",),
                minimum=0,
                maximum=1,
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": ADVENTURE_AWAITS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "looked_count": len(looked_refs),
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
        raw_looked = effect.get("looked_card_refs")
        if isinstance(raw_looked, (list, tuple)) and all(isinstance(r, str) for r in raw_looked):
            looked_refs = tuple(raw_looked)
        else:
            looked_refs = top_library_cards(host_or_query, controller, ADVENTURE_AWAITS_LOOK_COUNT)
        selected_ref = _extract_optional_single_ref(response, "selected_card_ref")
        if selected_ref:
            legal = set(legal_adventure_awaits_creatures(host_or_query, controller, looked_refs))
            if selected_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature card choice for Adventure Awaits: {selected_ref}"
                )
        intent = AdventureAwaitsIntent(
            controller=controller,
            source_ref=source_ref,
            selected_card_ref=selected_ref,
            looked_card_refs=looked_refs,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class DefendTheCelestusChoiceHandler:
    handler_id: str = DEFEND_THE_CELESTUS_HANDLER_ID
    operation: str = DEFEND_THE_CELESTUS_OP
    capability: str = DEFEND_THE_CELESTUS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 122.1", "CR 601.2d", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (DEFEND_THE_CELESTUS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        own_creatures = legal_own_creatures(host_or_query, controller)
        if not own_creatures:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target_creature"),
                continuation_effect=FrozenMap(dict(effect)),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{DEFEND_THE_CELESTUS_NAME}: Choose one, two, or three target "
                "creatures you control."
            ),
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=own_creatures,
                zones=("battlefield",),
                minimum=1,
                maximum=min(DEFEND_THE_CELESTUS_MAX_TARGETS, len(own_creatures)),
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": DEFEND_THE_CELESTUS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "total_counters": DEFEND_THE_CELESTUS_TOTAL_COUNTERS,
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
        selected = _extract_multi_refs(response, "target_refs")
        if len(selected) < 1 or len(selected) > DEFEND_THE_CELESTUS_MAX_TARGETS:
            raise SemanticChoiceError(
                f"Defend the Celestus requires 1 to 3 targets, got {len(selected)}"
            )
        if len(set(selected)) != len(selected):
            raise SemanticChoiceError("Defend the Celestus targets must be distinct")
        legal = set(legal_own_creatures(host_or_query, controller))
        for ref in selected:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target creature for Defend the Celestus: {ref}"
                )

        if len(selected) == 1:
            intent = DefendTheCelestusIntent(
                controller=controller,
                source_ref=source_ref,
                allocations=((selected[0], DEFEND_THE_CELESTUS_TOTAL_COUNTERS),),
            )
            return SemanticChoiceCompletion(intents=(intent,))

        if len(selected) == 3:
            intent = DefendTheCelestusIntent(
                controller=controller,
                source_ref=source_ref,
                allocations=tuple((ref, 1) for ref in selected),
            )
            return SemanticChoiceCompletion(intents=(intent,))

        # len(selected) == 2: prompt for (2,1) or (1,2) split.
        next_effect = FrozenMap(
            {
                "op": DEFEND_THE_CELESTUS_DISTRIBUTE_OP,
                "controller": controller,
                "source_ref": source_ref,
                "target_refs": list(selected),
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class DefendTheCelestusDistributeChoiceHandler:
    handler_id: str = DEFEND_THE_CELESTUS_DISTRIBUTE_HANDLER_ID
    operation: str = DEFEND_THE_CELESTUS_DISTRIBUTE_OP
    capability: str = DEFEND_THE_CELESTUS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 601.2d", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (DEFEND_THE_CELESTUS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_refs = tuple(effect.get("target_refs") or ())
        if len(target_refs) != 2:
            raise SemanticChoiceError(
                f"Expected exactly 2 target_refs for distribution, got {len(target_refs)}"
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{DEFEND_THE_CELESTUS_NAME}: Choose how to distribute three +1/+1 "
                "counters between the two targets."
            ),
            choice=ScalarChoice(
                field_name="distribution",
                legal_values=("2,1", "1,2"),
            ),
            public_context=FrozenMap(
                {
                    "card_name": DEFEND_THE_CELESTUS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_refs": list(target_refs),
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
        target_refs = tuple(effect.get("target_refs") or ())
        if len(target_refs) != 2:
            raise SemanticChoiceError(
                f"Expected exactly 2 target_refs for distribution, got {len(target_refs)}"
            )
        first_amt, second_amt = _extract_distribution(response)
        intent = DefendTheCelestusIntent(
            controller=controller,
            source_ref=source_ref,
            allocations=((target_refs[0], first_amt), (target_refs[1], second_amt)),
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_08_CHOICE_HANDLERS = (
    AdventureAwaitsChoiceHandler(),
    DefendTheCelestusChoiceHandler(),
    DefendTheCelestusDistributeChoiceHandler(),
)
