"""Consolidated P2 Stage B choices module: reanimate_graveyard_01_choices.

Bundles: p2_b4_54_choices, p2_b6_60_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.reanimate_graveyard_reincarnation_serene_runtime import (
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
from ..semantic_runtime.reanimate_graveyard_scrap_soul_runtime import (
    SCRAP_WELDER_CAPABILITY,
    SCRAP_WELDER_HANDLER_ID,
    SCRAP_WELDER_OP,
    SCRAP_WELDER_TARGET_HANDLER_ID,
    SCRAP_WELDER_TARGET_OP,
    SOUL_TRANSFER_CAPABILITY,
    SOUL_TRANSFER_EXILE_TARGET_HANDLER_ID,
    SOUL_TRANSFER_EXILE_TARGET_OP,
    SOUL_TRANSFER_HANDLER_ID,
    SOUL_TRANSFER_MODE_BOTH,
    SOUL_TRANSFER_MODE_EXILE,
    SOUL_TRANSFER_MODE_RETURN,
    SOUL_TRANSFER_OP,
    SOUL_TRANSFER_RETURN_TARGET_HANDLER_ID,
    SOUL_TRANSFER_RETURN_TARGET_OP,
    ScrapWelderSacrificeAndReturnIntent,
    SoulTransferIntent,
    _card_by_object_id,
    _card_by_ref,
    _card_mana_value,
    controls_artifact_and_enchantment,
    legal_scrap_welder_sacrifice_refs,
    legal_scrap_welder_target_refs,
    legal_soul_transfer_exile_refs,
    legal_soul_transfer_return_refs,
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
from .semantic_choice_helpers_01 import shared_extract_ref_a51c3ee8 as _extract_ref


# === p2_b4_54_choices ===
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


# === p2_b6_60_choices ===
def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "mode", "selected"):
            val = response.get(key)
            if isinstance(val, str):
                return val
    raise SemanticChoiceError(
        f"Expected scalar string response for '{field_name}', got {type(response).__name__}"
    )




# ---------------------------------------------------------------------------
# Scrap Welder
# ---------------------------------------------------------------------------

class ScrapWelderChoiceHandler:
    handler_id: str = SCRAP_WELDER_HANDLER_ID
    operation: str = SCRAP_WELDER_OP
    capability: str = SCRAP_WELDER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 202.3", "CR 400.7", "CR 602.2", "CR 608.2", "CR 701.17", "CR 702.10")
    capability_dependencies: tuple[str, ...] = (SCRAP_WELDER_CAPABILITY,)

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
        legal_refs = legal_scrap_welder_sacrifice_refs(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_sacrifice_and_target_pair"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )
        request = SemanticChoiceRequest(
            prompt="Scrap Welder: Choose an artifact with mana value X to sacrifice.",
            choice=ObjectChoice(
                field_name="sacrifice_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "operation": SCRAP_WELDER_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": SCRAP_WELDER_OP,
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
        stack_ref = str(getattr(item, "ref", "") or "")
        legal_sac_refs = legal_scrap_welder_sacrifice_refs(host_or_query, controller)
        sac_ref = _extract_ref(response, "sacrifice_ref")
        if sac_ref not in legal_sac_refs:
            raise SemanticChoiceError(
                f"Illegal Scrap Welder sacrifice ref {sac_ref!r}; legal={legal_sac_refs}"
            )
        sac_card = _card_by_ref(host_or_query, sac_ref)
        if sac_card is None:
            raise SemanticChoiceError(f"Sacrifice artifact {sac_ref!r} not found")
        sac_mv = _card_mana_value(host_or_query, sac_card)
        legal_tgt_refs = legal_scrap_welder_target_refs(host_or_query, controller, sac_mv)
        if not legal_tgt_refs:
            raise SemanticChoiceError(
                f"No legal artifact targets with mana value less than {sac_mv} in {controller!r}'s graveyard"
            )

        if isinstance(response, Mapping) and "target_ref" in response:
            tgt_ref = _extract_ref(response["target_ref"], "target_ref")
            if tgt_ref not in legal_tgt_refs:
                raise SemanticChoiceError(
                    f"Illegal Scrap Welder target ref {tgt_ref!r}; legal={legal_tgt_refs}"
                )
            tgt_card = _card_by_ref(host_or_query, tgt_ref)
            if tgt_card is None:
                raise SemanticChoiceError(f"Target artifact {tgt_ref!r} not found")
            return SemanticChoiceCompletion(
                intents=(
                    ScrapWelderSacrificeAndReturnIntent(
                        actor=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        sacrifice_object_id=sac_card.object_id,
                        sacrifice_ref=sac_ref,
                        sacrificed_mana_value=sac_mv,
                        target_object_id=tgt_card.object_id,
                        target_ref=tgt_ref,
                        stack_ref=stack_ref,
                    ),
                ),
                prepend_effects=(),
            )

        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(
                FrozenMap(
                    {
                        "op": SCRAP_WELDER_TARGET_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "source_object_id": source_object_id,
                        "sacrifice_object_id": sac_card.object_id,
                        "sacrifice_ref": sac_ref,
                        "sacrificed_mana_value": sac_mv,
                    }
                ),
            ),
        )


class ScrapWelderTargetChoiceHandler:
    handler_id: str = SCRAP_WELDER_TARGET_HANDLER_ID
    operation: str = SCRAP_WELDER_TARGET_OP
    capability: str = SCRAP_WELDER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 202.3", "CR 400.7", "CR 608.2", "CR 702.10")
    capability_dependencies: tuple[str, ...] = (SCRAP_WELDER_CAPABILITY,)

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
        sac_oid = str(effect.get("sacrifice_object_id") or "")
        sac_ref = str(effect.get("sacrifice_ref") or "")
        sac_mv = int(effect.get("sacrificed_mana_value") or 0)
        legal_refs = legal_scrap_welder_target_refs(host_or_query, controller, sac_mv)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_graveyard_artifact_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )
        request = SemanticChoiceRequest(
            prompt=f"Scrap Welder: Choose target artifact card with mana value less than {sac_mv} in your graveyard.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "operation": SCRAP_WELDER_TARGET_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "sacrifice_ref": sac_ref,
                    "sacrificed_mana_value": sac_mv,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": SCRAP_WELDER_TARGET_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "sacrifice_object_id": sac_oid,
                    "sacrifice_ref": sac_ref,
                    "sacrificed_mana_value": sac_mv,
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
        stack_ref = str(getattr(item, "ref", "") or "")
        sac_oid = str(effect.get("sacrifice_object_id") or "")
        sac_ref = str(effect.get("sacrifice_ref") or "")
        sac_mv = int(effect.get("sacrificed_mana_value") or 0)
        legal_refs = legal_scrap_welder_target_refs(host_or_query, controller, sac_mv)
        tgt_ref = _extract_ref(response, "target_ref")
        if tgt_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal Scrap Welder target ref {tgt_ref!r}; legal={legal_refs}"
            )
        tgt_card = _card_by_ref(host_or_query, tgt_ref)
        if tgt_card is None:
            raise SemanticChoiceError(f"Target artifact {tgt_ref!r} not found")
        return SemanticChoiceCompletion(
            intents=(
                ScrapWelderSacrificeAndReturnIntent(
                    actor=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    sacrifice_object_id=sac_oid,
                    sacrifice_ref=sac_ref,
                    sacrificed_mana_value=sac_mv,
                    target_object_id=tgt_card.object_id,
                    target_ref=tgt_ref,
                    stack_ref=stack_ref,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# Soul Transfer
# ---------------------------------------------------------------------------

def _soul_transfer_legal_modes(
    host_or_query: Any,
    controller: str,
    effect: Mapping[str, Any],
) -> tuple[bool, tuple[str, ...]]:
    raw_unlock = effect.get("both_modes_unlocked")
    if isinstance(raw_unlock, bool):
        unlocked_both = raw_unlock
    else:
        unlocked_both = controls_artifact_and_enchantment(host_or_query, controller)
    exile_refs = legal_soul_transfer_exile_refs(host_or_query)
    return_refs = legal_soul_transfer_return_refs(host_or_query, controller)
    modes: list[str] = []
    if exile_refs:
        modes.append(SOUL_TRANSFER_MODE_EXILE)
    if return_refs:
        modes.append(SOUL_TRANSFER_MODE_RETURN)
    if unlocked_both and exile_refs and return_refs:
        modes.append(SOUL_TRANSFER_MODE_BOTH)
    return unlocked_both, tuple(modes)


class SoulTransferModeChoiceHandler:
    handler_id: str = SOUL_TRANSFER_HANDLER_ID
    operation: str = SOUL_TRANSFER_OP
    capability: str = SOUL_TRANSFER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2", "CR 700.2")
    capability_dependencies: tuple[str, ...] = (SOUL_TRANSFER_CAPABILITY,)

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
        unlocked_both, legal_modes = _soul_transfer_legal_modes(
            host_or_query, controller, effect
        )
        if not legal_modes:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_modes"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )
        request = SemanticChoiceRequest(
            prompt="Soul Transfer: Choose a mode.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=legal_modes,
            ),
            public_context=FrozenMap(
                {
                    "operation": SOUL_TRANSFER_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "both_modes_unlocked": unlocked_both,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": SOUL_TRANSFER_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "both_modes_unlocked": unlocked_both,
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
        stack_ref = str(getattr(item, "ref", "") or "")
        unlocked_both, legal_modes = _soul_transfer_legal_modes(
            host_or_query, controller, effect
        )
        mode = _extract_scalar(response, "mode")
        if mode not in legal_modes:
            raise SemanticChoiceError(
                f"Illegal Soul Transfer mode {mode!r}; legal={legal_modes}"
            )

        if mode == SOUL_TRANSFER_MODE_EXILE:
            if isinstance(response, Mapping) and "exile_target_ref" in response:
                ex_ref = _extract_ref(response["exile_target_ref"], "exile_target_ref")
                legal_ex = legal_soul_transfer_exile_refs(host_or_query)
                if ex_ref not in legal_ex:
                    raise SemanticChoiceError(f"Illegal exile target {ex_ref!r}; legal={legal_ex}")
                ex_card = _card_by_ref(host_or_query, ex_ref)
                return SemanticChoiceCompletion(
                    intents=(
                        SoulTransferIntent(
                            actor=controller,
                            source_ref=source_ref,
                            source_object_id=source_object_id,
                            modes=(SOUL_TRANSFER_MODE_EXILE,),
                            exile_target_object_id=ex_card.object_id if ex_card else "",
                            exile_target_ref=ex_ref,
                            unlocked_both=unlocked_both,
                            stack_ref=stack_ref,
                        ),
                    ),
                    prepend_effects=(),
                )
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": SOUL_TRANSFER_EXILE_TARGET_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "source_object_id": source_object_id,
                            "mode": mode,
                            "unlocked_both": unlocked_both,
                        }
                    ),
                ),
            )

        if mode == SOUL_TRANSFER_MODE_RETURN:
            if isinstance(response, Mapping) and "return_target_ref" in response:
                ret_ref = _extract_ref(response["return_target_ref"], "return_target_ref")
                legal_ret = legal_soul_transfer_return_refs(host_or_query, controller)
                if ret_ref not in legal_ret:
                    raise SemanticChoiceError(f"Illegal return target {ret_ref!r}; legal={legal_ret}")
                ret_card = _card_by_ref(host_or_query, ret_ref)
                return SemanticChoiceCompletion(
                    intents=(
                        SoulTransferIntent(
                            actor=controller,
                            source_ref=source_ref,
                            source_object_id=source_object_id,
                            modes=(SOUL_TRANSFER_MODE_RETURN,),
                            return_target_object_id=ret_card.object_id if ret_card else "",
                            return_target_ref=ret_ref,
                            unlocked_both=unlocked_both,
                            stack_ref=stack_ref,
                        ),
                    ),
                    prepend_effects=(),
                )
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": SOUL_TRANSFER_RETURN_TARGET_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "source_object_id": source_object_id,
                            "mode": mode,
                            "unlocked_both": unlocked_both,
                        }
                    ),
                ),
            )

        # mode == "both"
        if (
            isinstance(response, Mapping)
            and "exile_target_ref" in response
            and "return_target_ref" in response
        ):
            ex_ref = _extract_ref(response["exile_target_ref"], "exile_target_ref")
            ret_ref = _extract_ref(response["return_target_ref"], "return_target_ref")
            legal_ex = legal_soul_transfer_exile_refs(host_or_query)
            legal_ret = legal_soul_transfer_return_refs(host_or_query, controller)
            if ex_ref not in legal_ex:
                raise SemanticChoiceError(f"Illegal exile target {ex_ref!r}; legal={legal_ex}")
            if ret_ref not in legal_ret:
                raise SemanticChoiceError(f"Illegal return target {ret_ref!r}; legal={legal_ret}")
            ex_card = _card_by_ref(host_or_query, ex_ref)
            ret_card = _card_by_ref(host_or_query, ret_ref)
            return SemanticChoiceCompletion(
                intents=(
                    SoulTransferIntent(
                        actor=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        modes=(SOUL_TRANSFER_MODE_EXILE, SOUL_TRANSFER_MODE_RETURN),
                        exile_target_object_id=ex_card.object_id if ex_card else "",
                        exile_target_ref=ex_ref,
                        return_target_object_id=ret_card.object_id if ret_card else "",
                        return_target_ref=ret_ref,
                        unlocked_both=unlocked_both,
                        stack_ref=stack_ref,
                    ),
                ),
                prepend_effects=(),
            )
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(
                FrozenMap(
                    {
                        "op": SOUL_TRANSFER_EXILE_TARGET_OP,
                        "controller": controller,
                        "source_ref": source_ref,
                        "source_object_id": source_object_id,
                        "mode": SOUL_TRANSFER_MODE_BOTH,
                        "unlocked_both": unlocked_both,
                    }
                ),
            ),
        )


class SoulTransferExileTargetHandler:
    handler_id: str = SOUL_TRANSFER_EXILE_TARGET_HANDLER_ID
    operation: str = SOUL_TRANSFER_EXILE_TARGET_OP
    capability: str = SOUL_TRANSFER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2", "CR 700.2")
    capability_dependencies: tuple[str, ...] = (SOUL_TRANSFER_CAPABILITY,)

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
        mode = str(effect.get("mode") or SOUL_TRANSFER_MODE_EXILE)
        unlocked_both = bool(effect.get("unlocked_both", False))
        legal_refs = legal_soul_transfer_exile_refs(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_exile_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )
        request = SemanticChoiceRequest(
            prompt="Soul Transfer: Choose target creature or planeswalker to exile.",
            choice=ObjectChoice(
                field_name="exile_target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "operation": SOUL_TRANSFER_EXILE_TARGET_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "mode": mode,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": SOUL_TRANSFER_EXILE_TARGET_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "mode": mode,
                    "unlocked_both": unlocked_both,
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
        stack_ref = str(getattr(item, "ref", "") or "")
        mode = str(effect.get("mode") or SOUL_TRANSFER_MODE_EXILE)
        unlocked_both = bool(effect.get("unlocked_both", False))
        legal_refs = legal_soul_transfer_exile_refs(host_or_query)
        ex_ref = _extract_ref(response, "exile_target_ref")
        if ex_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal Soul Transfer exile target {ex_ref!r}; legal={legal_refs}"
            )
        ex_card = _card_by_ref(host_or_query, ex_ref)
        if ex_card is None:
            raise SemanticChoiceError(f"Exile target {ex_ref!r} not found")

        if mode == SOUL_TRANSFER_MODE_BOTH:
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": SOUL_TRANSFER_RETURN_TARGET_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "source_object_id": source_object_id,
                            "mode": SOUL_TRANSFER_MODE_BOTH,
                            "unlocked_both": unlocked_both,
                            "exile_target_object_id": ex_card.object_id,
                            "exile_target_ref": ex_ref,
                        }
                    ),
                ),
            )

        return SemanticChoiceCompletion(
            intents=(
                SoulTransferIntent(
                    actor=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    modes=(SOUL_TRANSFER_MODE_EXILE,),
                    exile_target_object_id=ex_card.object_id,
                    exile_target_ref=ex_ref,
                    unlocked_both=unlocked_both,
                    stack_ref=stack_ref,
                ),
            ),
            prepend_effects=(),
        )


class SoulTransferReturnTargetHandler:
    handler_id: str = SOUL_TRANSFER_RETURN_TARGET_HANDLER_ID
    operation: str = SOUL_TRANSFER_RETURN_TARGET_OP
    capability: str = SOUL_TRANSFER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 608.2", "CR 700.2")
    capability_dependencies: tuple[str, ...] = (SOUL_TRANSFER_CAPABILITY,)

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
        mode = str(effect.get("mode") or SOUL_TRANSFER_MODE_RETURN)
        unlocked_both = bool(effect.get("unlocked_both", False))
        ex_oid = str(effect.get("exile_target_object_id") or "")
        ex_ref = str(effect.get("exile_target_ref") or "")
        legal_refs = legal_soul_transfer_return_refs(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_return_target"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )
        request = SemanticChoiceRequest(
            prompt="Soul Transfer: Choose target creature or planeswalker card in your graveyard to return to your hand.",
            choice=ObjectChoice(
                field_name="return_target_ref",
                legal_refs=legal_refs,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "operation": SOUL_TRANSFER_RETURN_TARGET_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "mode": mode,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": SOUL_TRANSFER_RETURN_TARGET_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "source_object_id": source_object_id,
                    "mode": mode,
                    "unlocked_both": unlocked_both,
                    "exile_target_object_id": ex_oid,
                    "exile_target_ref": ex_ref,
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
        stack_ref = str(getattr(item, "ref", "") or "")
        mode = str(effect.get("mode") or SOUL_TRANSFER_MODE_RETURN)
        unlocked_both = bool(effect.get("unlocked_both", False))
        ex_oid = str(effect.get("exile_target_object_id") or "")
        ex_ref = str(effect.get("exile_target_ref") or "")
        legal_refs = legal_soul_transfer_return_refs(host_or_query, controller)
        ret_ref = _extract_ref(response, "return_target_ref")
        if ret_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal Soul Transfer return target {ret_ref!r}; legal={legal_refs}"
            )
        ret_card = _card_by_ref(host_or_query, ret_ref)
        if ret_card is None:
            raise SemanticChoiceError(f"Return target {ret_ref!r} not found")

        modes = (
            (SOUL_TRANSFER_MODE_EXILE, SOUL_TRANSFER_MODE_RETURN)
            if mode == SOUL_TRANSFER_MODE_BOTH
            else (SOUL_TRANSFER_MODE_RETURN,)
        )
        return SemanticChoiceCompletion(
            intents=(
                SoulTransferIntent(
                    actor=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    modes=modes,
                    exile_target_object_id=ex_oid,
                    exile_target_ref=ex_ref,
                    return_target_object_id=ret_card.object_id,
                    return_target_ref=ret_ref,
                    unlocked_both=unlocked_both,
                    stack_ref=stack_ref,
                ),
            ),
            prepend_effects=(),
        )


P2_B6_60_CHOICE_HANDLERS: tuple[Any, ...] = (
    ScrapWelderChoiceHandler(),
    ScrapWelderTargetChoiceHandler(),
    SoulTransferModeChoiceHandler(),
    SoulTransferExileTargetHandler(),
    SoulTransferReturnTargetHandler(),
)
