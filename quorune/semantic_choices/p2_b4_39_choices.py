"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-159``
(``p2-b4-39``).

1. ``LeoninArbiterIgnoreChoiceHandler`` — Special action (CR 116.2) allowing
   any player to pay {2} to ignore one specific Leonin Arbiter instance
   (CR 400.7) until end of turn. Auto-continues when ``arbiter_ref`` is
   supplied or only one unpaid arbiter exists; prompts with ``ObjectChoice``
   when multiple unpaid arbiters exist and no choice was supplied.
2. ``MagusOfTheAbyssUpkeepChoiceHandler`` — Triggered ability controlled by
   Magus's controller at the beginning of each player's upkeep. The active
   player ("of their choice") chooses a legal target nonartifact creature they
   control (hexproof checked relative to Magus's controller; shroud always
   blocks; indestructible allowed).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_39_runtime import (
    LEONIN_ARBITER_CAPABILITY,
    LEONIN_ARBITER_HANDLER_ID,
    LEONIN_ARBITER_IGNORE_COST,
    LEONIN_ARBITER_NAME,
    LEONIN_ARBITER_OP,
    MAGUS_OF_THE_ABYSS_CAPABILITY,
    MAGUS_OF_THE_ABYSS_HANDLER_ID,
    MAGUS_OF_THE_ABYSS_NAME,
    MAGUS_OF_THE_ABYSS_OP,
    LeoninArbiterIgnoreIntent,
    MagusOfTheAbyssUpkeepIntent,
    _card_by_ref_or_id,
    _current_turn_sequence,
    _resolve_state,
    legal_magus_upkeep_targets,
    unpaid_leonin_arbiters_for_player,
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
            "chosen_ref",
            "target_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        if response.get("decline") is True or response.get("skip") is True:
            return None
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Leonin Arbiter — pay {2} special action to ignore one instance until EOT
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LeoninArbiterIgnoreChoiceHandler:
    operation: str = LEONIN_ARBITER_OP
    handler_id: str = LEONIN_ARBITER_HANDLER_ID
    schema_version: int = 1
    family: str = "static.library_search_prohibition_pay_ignore"
    rule_references: tuple[str, ...] = ("116.2", "400.7", "701.19")
    capability_dependencies: tuple[str, ...] = (LEONIN_ARBITER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_39_version",
        "payer",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "payer",
        "unpaid_refs",
    )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_39_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_39_version for {LEONIN_ARBITER_NAME}"
            )
        payer = str(
            effect.get("payer")
            or effect.get("player")
            or getattr(context, "actor", "")
            or ""
        )
        turn_seq = _current_turn_sequence(context)
        state = _resolve_state(context)
        explicit_ref = effect.get("arbiter_ref") or effect.get("arbiter_object_id")
        if explicit_ref:
            arb = _card_by_ref_or_id(state, str(explicit_ref))
            if arb is None:
                raise SemanticChoiceError(
                    f"Unknown {LEONIN_ARBITER_NAME} instance: {explicit_ref}"
                )
            intent = LeoninArbiterIgnoreIntent(
                payer=payer,
                arbiter_ref=str(getattr(arb, "ref", "") or explicit_ref),
                arbiter_object_id=str(getattr(arb, "object_id", "") or ""),
                mana_cost=LEONIN_ARBITER_IGNORE_COST,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LEONIN_ARBITER_OP,
                        "p2_b4_39_version": 1,
                        "payer": payer,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(reason="explicit_arbiter_ref"),
            )

        unpaid = unpaid_leonin_arbiters_for_player(
            context, payer, turn_sequence=turn_seq
        )
        if not unpaid:
            raise SemanticChoiceError(
                f"No unpaid {LEONIN_ARBITER_NAME} instances for {payer}"
            )
        if len(unpaid) == 1:
            arb = unpaid[0]
            intent = LeoninArbiterIgnoreIntent(
                payer=payer,
                arbiter_ref=str(getattr(arb, "ref", "") or ""),
                arbiter_object_id=str(getattr(arb, "object_id", "") or ""),
                mana_cost=LEONIN_ARBITER_IGNORE_COST,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LEONIN_ARBITER_OP,
                        "p2_b4_39_version": 1,
                        "payer": payer,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(reason="single_unpaid_arbiter"),
            )

        options = tuple(
            str(getattr(arb, "ref", "") or getattr(arb, "object_id", ""))
            for arb in unpaid
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose which {LEONIN_ARBITER_NAME} to pay {{{LEONIN_ARBITER_IGNORE_COST}}} to ignore until end of turn.",
            choice=ObjectChoice(
                field_name="arbiter_ref",
                legal_refs=options,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": LEONIN_ARBITER_NAME,
                    "payer": payer,
                    "unpaid_refs": options,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": LEONIN_ARBITER_OP,
                    "p2_b4_39_version": 1,
                    "payer": payer,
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
        if effect.get("p2_b4_39_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_39_version for {LEONIN_ARBITER_NAME}"
            )
        payer = str(
            effect.get("payer")
            or effect.get("player")
            or getattr(context, "actor", "")
            or ""
        )
        turn_seq = _current_turn_sequence(context)
        arb_ref = _extract_optional_ref(response, "arbiter_ref")
        if not arb_ref:
            raise SemanticChoiceError(
                f"Must select a {LEONIN_ARBITER_NAME} instance to pay for"
            )
        state = _resolve_state(context)
        arb = _card_by_ref_or_id(state, arb_ref)
        if arb is None:
            raise SemanticChoiceError(
                f"Unknown {LEONIN_ARBITER_NAME} instance: {arb_ref}"
            )
        intent = LeoninArbiterIgnoreIntent(
            payer=payer,
            arbiter_ref=str(getattr(arb, "ref", "") or arb_ref),
            arbiter_object_id=str(getattr(arb, "object_id", "") or ""),
            mana_cost=LEONIN_ARBITER_IGNORE_COST,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Magus of the Abyss — upkeep trigger, active player chooses target
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MagusOfTheAbyssUpkeepChoiceHandler:
    operation: str = MAGUS_OF_THE_ABYSS_OP
    handler_id: str = MAGUS_OF_THE_ABYSS_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep_destroy_nonartifact_of_their_choice"
    rule_references: tuple[str, ...] = ("115.1d", "503.1", "603.2", "701.7")
    capability_dependencies: tuple[str, ...] = (MAGUS_OF_THE_ABYSS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_39_version",
        "_controller",
        "_source_ref",
        "upkeep_player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "upkeep_player",
        "legal_refs",
    )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_39_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_39_version for {MAGUS_OF_THE_ABYSS_NAME}"
            )
        controller = str(
            effect.get("_controller")
            or effect.get("player")
            or getattr(context, "actor", "")
            or ""
        )
        state = _resolve_state(context)
        upkeep_player = str(
            effect.get("upkeep_player")
            or getattr(state, "active_player", "")
            or controller
        )
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_magus_upkeep_targets(context, upkeep_player, controller)

        if not legal:
            intent = MagusOfTheAbyssUpkeepIntent(
                controller=controller,
                upkeep_player=upkeep_player,
                source_ref=source_ref,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": MAGUS_OF_THE_ABYSS_OP,
                        "p2_b4_39_version": 1,
                        "_controller": controller,
                        "_source_ref": source_ref,
                        "upkeep_player": upkeep_player,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(reason="no_legal_target"),
            )

        if "target_ref" in effect and effect["target_ref"] is not None:
            target_ref = str(effect["target_ref"])
            if target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {MAGUS_OF_THE_ABYSS_NAME}: {target_ref}"
                )
            intent = MagusOfTheAbyssUpkeepIntent(
                controller=controller,
                upkeep_player=upkeep_player,
                source_ref=source_ref,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": MAGUS_OF_THE_ABYSS_OP,
                        "p2_b4_39_version": 1,
                        "_controller": controller,
                        "_source_ref": source_ref,
                        "upkeep_player": upkeep_player,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(reason="explicit_target_ref"),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a nonartifact creature you control to be destroyed by {MAGUS_OF_THE_ABYSS_NAME} (it can't be regenerated).",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MAGUS_OF_THE_ABYSS_NAME,
                    "source_ref": source_ref,
                    "controller": controller,
                    "upkeep_player": upkeep_player,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": MAGUS_OF_THE_ABYSS_OP,
                    "p2_b4_39_version": 1,
                    "_controller": controller,
                    "_source_ref": source_ref,
                    "upkeep_player": upkeep_player,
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
        if effect.get("p2_b4_39_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_39_version for {MAGUS_OF_THE_ABYSS_NAME}"
            )
        controller = str(
            effect.get("_controller")
            or effect.get("player")
            or getattr(context, "actor", "")
            or ""
        )
        state = _resolve_state(context)
        upkeep_player = str(
            effect.get("upkeep_player")
            or getattr(state, "active_player", "")
            or controller
        )
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_magus_upkeep_targets(context, upkeep_player, controller)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {MAGUS_OF_THE_ABYSS_NAME}: {target_ref}"
            )
        intent = MagusOfTheAbyssUpkeepIntent(
            controller=controller,
            upkeep_player=upkeep_player,
            source_ref=source_ref,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B4_39_CHOICE_HANDLERS = (
    LeoninArbiterIgnoreChoiceHandler(),
    MagusOfTheAbyssUpkeepChoiceHandler(),
)
