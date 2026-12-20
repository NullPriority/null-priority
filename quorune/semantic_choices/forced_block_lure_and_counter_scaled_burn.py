"""Semantic choice handlers for Avalanche Tusker (choose defending player if
needed, choose target creature defending player controls to block it this
combat if able) and Bring Low (choose target creature for 3 damage, or 5
damage if it has a +1/+1 counter on it as it resolves).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.forced_block_lure_and_counter_scaled_burn import (
    AVALANCHE_TUSKER_CAPABILITY,
    AVALANCHE_TUSKER_HANDLER_ID,
    AVALANCHE_TUSKER_NAME,
    AVALANCHE_TUSKER_OP,
    BRING_LOW_CAPABILITY,
    BRING_LOW_HANDLER_ID,
    BRING_LOW_NAME,
    BRING_LOW_OP,
    AvalancheTuskerIntent,
    BringLowIntent,
    is_legal_avalanche_tusker_target,
    is_legal_bring_low_target,
    legal_avalanche_tusker_targets,
    legal_bring_low_targets,
    legal_opponent_seats,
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
from .semantic_choice_helpers_01 import (
    shared_extract_single_ref_da9b516e as _extract_single_ref,
    shared_extract_str_01e289f5 as _extract_str,
)


def _optional_int(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


# ---------------------------------------------------------------------------
# Avalanche Tusker
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AvalancheTuskerChoiceHandler:
    handler_id: str = AVALANCHE_TUSKER_HANDLER_ID
    operation: str = AVALANCHE_TUSKER_OP
    capability: str = AVALANCHE_TUSKER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1d",
        "CR 508.1",
        "CR 508.2",
        "CR 509.1b",
        "CR 509.1c",
        "CR 509.1d",
        "CR 603.2",
        "CR 608.2b",
    )
    capability_dependencies: tuple[str, ...] = (AVALANCHE_TUSKER_CAPABILITY,)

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
        defending_player = str(effect.get("defending_player") or "")
        target_ref = str(effect.get("target_creature_ref") or "")
        had_target = bool(effect.get("had_target", True))
        target_illegal = bool(effect.get("target_illegal", False))
        turn_sequence = _optional_int(effect.get("turn_sequence"))
        combat_id = str(effect.get("combat_id") or "")

        if not had_target or target_illegal:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="avalanche_tusker_target_illegal"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    AvalancheTuskerIntent(
                        controller=controller,
                        source_ref=source_ref,
                        defending_player=defending_player,
                        target_creature_ref=target_ref,
                        had_target=had_target,
                        target_illegal=True,
                        turn_sequence=turn_sequence,
                        combat_id=combat_id,
                    ),
                ),
            )

        # Step 1: bind defending player if not yet specified.
        if not defending_player:
            opponents = legal_opponent_seats(host_or_query, controller)
            if not opponents:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(
                        reason="avalanche_tusker_no_defending_player"
                    ),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        AvalancheTuskerIntent(
                            controller=controller,
                            source_ref=source_ref,
                            defending_player="",
                            target_creature_ref="",
                            had_target=False,
                            target_illegal=True,
                            turn_sequence=turn_sequence,
                            combat_id=combat_id,
                        ),
                    ),
                )
            if len(opponents) == 1:
                defending_player = opponents[0]
            else:
                continuation = {
                    "op": AVALANCHE_TUSKER_OP,
                    "phase": "choose_defending_player",
                    "controller": controller,
                    "source_ref": source_ref,
                    "legal_opponents": opponents,
                    "turn_sequence": turn_sequence,
                    "combat_id": combat_id,
                }
                request = SemanticChoiceRequest(
                    prompt=(
                        f"{AVALANCHE_TUSKER_NAME}: Choose the defending player "
                        "for this attack trigger."
                    ),
                    choice=ScalarChoice(
                        field_name="defending_player",
                        legal_values=opponents,
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "controller": controller,
                            "source_ref": source_ref,
                            "phase": "choose_defending_player",
                        }
                    ),
                )
                return SemanticChoicePreparation(
                    request=request,
                    auto_continue=None,
                    continuation_effect=FrozenMap(continuation),
                    preparation_intents=(),
                )

        # Step 2: if target is already bound, validate legality for resolution.
        if target_ref:
            still_legal = is_legal_avalanche_tusker_target(
                host_or_query,
                controller=controller,
                defending_player=defending_player,
                target_ref=target_ref,
                source_ref=source_ref,
            )
            if not still_legal:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(
                        reason="avalanche_tusker_target_no_longer_legal"
                    ),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        AvalancheTuskerIntent(
                            controller=controller,
                            source_ref=source_ref,
                            defending_player=defending_player,
                            target_creature_ref=target_ref,
                            had_target=had_target,
                            target_illegal=True,
                            turn_sequence=turn_sequence,
                            combat_id=combat_id,
                        ),
                    ),
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="avalanche_tusker_target_bound"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    AvalancheTuskerIntent(
                        controller=controller,
                        source_ref=source_ref,
                        defending_player=defending_player,
                        target_creature_ref=target_ref,
                        had_target=True,
                        target_illegal=False,
                        turn_sequence=turn_sequence,
                        combat_id=combat_id,
                    ),
                ),
            )

        # Step 3: choose target creature defending player controls.
        legal_refs = legal_avalanche_tusker_targets(
            host_or_query,
            controller=controller,
            defending_player=defending_player,
            source_ref=source_ref,
        )
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="avalanche_tusker_no_legal_target"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    AvalancheTuskerIntent(
                        controller=controller,
                        source_ref=source_ref,
                        defending_player=defending_player,
                        target_creature_ref="",
                        had_target=False,
                        target_illegal=True,
                        turn_sequence=turn_sequence,
                        combat_id=combat_id,
                    ),
                ),
            )

        continuation = {
            "op": AVALANCHE_TUSKER_OP,
            "phase": "choose_target_creature",
            "controller": controller,
            "source_ref": source_ref,
            "defending_player": defending_player,
            "legal_refs": legal_refs,
            "turn_sequence": turn_sequence,
            "combat_id": combat_id,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{AVALANCHE_TUSKER_NAME}: Choose target creature "
                f"{defending_player} controls to block it this combat if able."
            ),
            choice=ObjectChoice(
                field_name="target_creature_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "defending_player": defending_player,
                    "phase": "choose_target_creature",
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
        phase = str(continuation_effect.get("phase") or "")
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        turn_sequence = _optional_int(continuation_effect.get("turn_sequence"))
        combat_id = str(continuation_effect.get("combat_id") or "")

        if phase == "choose_defending_player":
            legal_opponents = tuple(
                str(p) for p in (continuation_effect.get("legal_opponents") or ())
            )
            chosen_player = _extract_str(response, "defending_player")
            if chosen_player not in legal_opponents:
                raise SemanticChoiceError(
                    f"{AVALANCHE_TUSKER_NAME}: illegal defending player {chosen_player!r}"
                )
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": AVALANCHE_TUSKER_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "defending_player": chosen_player,
                            "turn_sequence": turn_sequence,
                            "combat_id": combat_id,
                        }
                    ),
                ),
            )

        if phase == "choose_target_creature":
            defending_player = str(continuation_effect.get("defending_player") or "")
            legal_refs = tuple(
                str(r) for r in (continuation_effect.get("legal_refs") or ())
            )
            chosen_ref = _extract_single_ref(response, "target_creature_ref")
            if chosen_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{AVALANCHE_TUSKER_NAME}: illegal target creature ref {chosen_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    AvalancheTuskerIntent(
                        controller=controller,
                        source_ref=source_ref,
                        defending_player=defending_player,
                        target_creature_ref=chosen_ref,
                        had_target=True,
                        target_illegal=False,
                        turn_sequence=turn_sequence,
                        combat_id=combat_id,
                    ),
                ),
            )

        raise SemanticChoiceError(
            f"{AVALANCHE_TUSKER_NAME}: unknown continuation phase {phase!r}"
        )


# ---------------------------------------------------------------------------
# Bring Low
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BringLowChoiceHandler:
    handler_id: str = BRING_LOW_HANDLER_ID
    operation: str = BRING_LOW_OP
    capability: str = BRING_LOW_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 120.3",
        "CR 120.3e",
        "CR 122.1a",
        "CR 608.2b",
        "CR 608.2h",
    )
    capability_dependencies: tuple[str, ...] = (BRING_LOW_CAPABILITY,)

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
        target_ref = str(effect.get("target_creature_ref") or "")
        had_target = bool(effect.get("had_target", True))
        target_illegal = bool(effect.get("target_illegal", False))

        if not had_target or target_illegal:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="bring_low_target_illegal"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BringLowIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_creature_ref=target_ref,
                        had_target=had_target,
                        target_illegal=True,
                    ),
                ),
            )

        if target_ref:
            still_legal = is_legal_bring_low_target(
                host_or_query,
                controller=controller,
                target_ref=target_ref,
            )
            if not still_legal:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(
                        reason="bring_low_target_no_longer_legal"
                    ),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        BringLowIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_creature_ref=target_ref,
                            had_target=had_target,
                            target_illegal=True,
                        ),
                    ),
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="bring_low_target_bound"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BringLowIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_creature_ref=target_ref,
                        had_target=True,
                        target_illegal=False,
                    ),
                ),
            )

        legal_refs = legal_bring_low_targets(host_or_query, controller=controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="bring_low_no_legal_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BringLowIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_creature_ref="",
                        had_target=False,
                        target_illegal=True,
                    ),
                ),
            )

        continuation = {
            "op": BRING_LOW_OP,
            "controller": controller,
            "source_ref": source_ref,
            "legal_refs": legal_refs,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{BRING_LOW_NAME}: Choose target creature (deals 3 damage, "
                "or 5 if it has a +1/+1 counter on it)."
            ),
            choice=ObjectChoice(
                field_name="target_creature_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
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
        legal_refs = tuple(
            str(r) for r in (continuation_effect.get("legal_refs") or ())
        )
        chosen_ref = _extract_single_ref(response, "target_creature_ref")
        if chosen_ref not in legal_refs:
            raise SemanticChoiceError(
                f"{BRING_LOW_NAME}: illegal target creature ref {chosen_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                BringLowIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_creature_ref=chosen_ref,
                    had_target=True,
                    target_illegal=False,
                ),
            ),
        )


FORCED_BLOCK_LURE_AND_COUNTER_SCALED_BURN_CHOICE_HANDLERS: tuple[Any, ...] = (
    AvalancheTuskerChoiceHandler(),
    BringLowChoiceHandler(),
)


def register_forced_block_lure_and_counter_scaled_burn_choices(
    registry: Any,
) -> None:
    """Register Avalanche Tusker and Bring Low choice handlers."""
    for handler in FORCED_BLOCK_LURE_AND_COUNTER_SCALED_BURN_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "AvalancheTuskerChoiceHandler",
    "BringLowChoiceHandler",
    "FORCED_BLOCK_LURE_AND_COUNTER_SCALED_BURN_CHOICE_HANDLERS",
    "register_forced_block_lure_and_counter_scaled_burn_choices",
)
