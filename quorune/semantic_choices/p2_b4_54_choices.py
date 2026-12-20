"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-174``
(``p2-b4-54``).

1. ``ReincarnationChoiceHandler`` — Prompts controller via ``ObjectChoice``
   to pick target creature on the battlefield; arms a CR 400.7 delayed death
   trigger for the rest of the turn.
2. ``ReincarnationReturnChoiceHandler`` — Prompts Reincarnation's controller
   via ``ObjectChoice`` to choose a creature card from the dead creature's
   owner's graveyard to return to the battlefield under that owner's control.
3. ``SereneMasterChoiceHandler`` — Prompts controller via ``ObjectChoice`` to
   pick target creature Serene Master is blocking to exchange powers until end
   of combat (CR 701.10 / CR 701.10a).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_54_runtime import (
    REINCARNATION_CAPABILITY,
    REINCARNATION_HANDLER_ID,
    REINCARNATION_NAME,
    REINCARNATION_OP,
    REINCARNATION_RETURN_HANDLER_ID,
    REINCARNATION_RETURN_OP,
    SERENE_MASTER_CAPABILITY,
    SERENE_MASTER_HANDLER_ID,
    SERENE_MASTER_NAME,
    SERENE_MASTER_OP,
    ReincarnationIntent,
    ReincarnationReturnIntent,
    SereneMasterIntent,
    _current_turn_sequence,
    legal_blocked_creatures_for_serene_master,
    legal_creatures_for_reincarnation,
    legal_graveyard_creatures_for_owner,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "card_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Reincarnation — choose target creature, arm delayed death trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ReincarnationChoiceHandler:
    operation: str = REINCARNATION_OP
    handler_id: str = REINCARNATION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.delayed_death_reanimate_owner_graveyard"
    rule_references: tuple[str, ...] = (
        "400.7",
        "603.7",
        "603.7c",
        "608.2b",
        "700.4",
    )
    capability_dependencies: tuple[str, ...] = (REINCARNATION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_54_version",
        "_actor",
        "_source_ref",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("state.annotations", "players.stats")
    replay_fixture: str = "reincarnation_arm_delayed_trigger"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_54_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_54_version for {REINCARNATION_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_creatures_for_reincarnation(context)

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature target for {REINCARNATION_NAME}: {target_ref}"
                )
            intent = ReincarnationIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": REINCARNATION_OP,
                        "p2_b4_54_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = ReincarnationIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": REINCARNATION_OP,
                        "p2_b4_54_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature for {REINCARNATION_NAME}.",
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
                    "card_name": REINCARNATION_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": REINCARNATION_OP,
                    "p2_b4_54_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_54_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_54_version for {REINCARNATION_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_creatures_for_reincarnation(context)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature target for {REINCARNATION_NAME}: {target_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = ReincarnationIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Reincarnation delayed trigger resolution — return creature from graveyard
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ReincarnationReturnChoiceHandler:
    operation: str = REINCARNATION_RETURN_OP
    handler_id: str = REINCARNATION_RETURN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.delayed.reincarnation_return"
    rule_references: tuple[str, ...] = (
        "400.7",
        "603.7",
        "608.2c",
    )
    capability_dependencies: tuple[str, ...] = (REINCARNATION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_54_version",
        "_actor",
        "_source_ref",
        "target_owner",
        "card_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_owner",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.graveyard",
        "players.zones.battlefield",
    )
    replay_fixture: str = "reincarnation_return_from_graveyard"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_54_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_54_version for {REINCARNATION_NAME} (return)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_owner = str(effect.get("target_owner") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_graveyard_creatures_for_owner(context, target_owner)

        if "card_ref" in effect:
            raw_card = effect.get("card_ref")
            card_ref = str(raw_card) if raw_card else None
            if card_ref is not None and card_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal graveyard creature card for {REINCARNATION_NAME}: {card_ref}"
                )
            intent = ReincarnationReturnIntent(
                actor=actor,
                source_ref=source_ref,
                target_owner=target_owner,
                card_ref=card_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": REINCARNATION_RETURN_OP,
                        "p2_b4_54_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_owner": target_owner,
                        "card_ref": card_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_graveyard_creature",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = ReincarnationReturnIntent(
                actor=actor,
                source_ref=source_ref,
                target_owner=target_owner,
                card_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": REINCARNATION_RETURN_OP,
                        "p2_b4_54_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_owner": target_owner,
                        "card_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_creature_cards_in_graveyard",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose a creature card from {target_owner}'s graveyard to return "
                f"to the battlefield under {target_owner}'s control ({REINCARNATION_NAME})."
            ),
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": REINCARNATION_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "target_owner": target_owner,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": REINCARNATION_RETURN_OP,
                    "p2_b4_54_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "target_owner": target_owner,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_54_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_54_version for {REINCARNATION_NAME} (return)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_owner = str(effect.get("target_owner") or "")
        legal = legal_graveyard_creatures_for_owner(context, target_owner)
        card_ref = _extract_optional_ref(response, "card_ref")
        if card_ref is None or card_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal graveyard creature card for {REINCARNATION_NAME}: {card_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = ReincarnationReturnIntent(
            actor=actor,
            source_ref=source_ref,
            target_owner=target_owner,
            card_ref=card_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Serene Master — blocks trigger, exchange power until end of combat
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SereneMasterChoiceHandler:
    operation: str = SERENE_MASTER_OP
    handler_id: str = SERENE_MASTER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.blocks.exchange_power"
    rule_references: tuple[str, ...] = (
        "400.7",
        "509.1",
        "603.2",
        "613.4b",
        "701.10",
        "701.10a",
    )
    capability_dependencies: tuple[str, ...] = (SERENE_MASTER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_54_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "blocking_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("state.annotations", "players.stats")
    replay_fixture: str = "serene_master_exchange_power"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_54_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_54_version for {SERENE_MASTER_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        raw_blocking = effect.get("blocking_refs")
        blocking_refs = (
            tuple(str(x) for x in raw_blocking)
            if isinstance(raw_blocking, (list, tuple, set, frozenset))
            else None
        )
        legal = legal_blocked_creatures_for_serene_master(
            context, source_ref, blocking_refs=blocking_refs
        )

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and legal and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal blocked target for {SERENE_MASTER_NAME}: {target_ref}"
                )
            intent = SereneMasterIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SERENE_MASTER_OP,
                        "p2_b4_54_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                        "blocking_refs": blocking_refs,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_blocked_target",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = SereneMasterIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SERENE_MASTER_OP,
                        "p2_b4_54_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                        "blocking_refs": blocking_refs,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_blocked_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose target creature {SERENE_MASTER_NAME} is blocking to exchange "
                f"power until end of combat."
            ),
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
                    "card_name": SERENE_MASTER_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": SERENE_MASTER_OP,
                    "p2_b4_54_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "blocking_refs": blocking_refs,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_54_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_54_version for {SERENE_MASTER_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        raw_blocking = effect.get("blocking_refs")
        blocking_refs = (
            tuple(str(x) for x in raw_blocking)
            if isinstance(raw_blocking, (list, tuple, set, frozenset))
            else None
        )
        legal = legal_blocked_creatures_for_serene_master(
            context, source_ref, blocking_refs=blocking_refs
        )
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or (legal and target_ref not in legal):
            raise SemanticChoiceError(
                f"Illegal blocked target for {SERENE_MASTER_NAME}: {target_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = SereneMasterIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_54_CHOICE_HANDLERS = (
    ReincarnationChoiceHandler(),
    ReincarnationReturnChoiceHandler(),
    SereneMasterChoiceHandler(),
)
