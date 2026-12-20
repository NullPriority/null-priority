"""Consolidated P2 Stage B choices module: damage_removal_18_choices.

Bundles: p2_b4_39_choices, p2_b6_04_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.damage_removal_leonin_magus_runtime import (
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
from ..semantic_runtime.damage_removal_dragon_pigment_runtime import (
    DRAGONS_FIRE_CAPABILITY,
    DRAGONS_FIRE_HANDLER_ID,
    DRAGONS_FIRE_NAME,
    DRAGONS_FIRE_OP,
    DRAGONS_FIRE_OPTION_NONE,
    DRAGONS_FIRE_TARGET_HANDLER_ID,
    DRAGONS_FIRE_TARGET_OP,
    PIGMENT_STORM_BASE_DAMAGE,
    PIGMENT_STORM_CAPABILITY,
    PIGMENT_STORM_HANDLER_ID,
    PIGMENT_STORM_NAME,
    PIGMENT_STORM_OP,
    DragonsFireIntent,
    PigmentStormIntent,
    legal_dragons_fire_dragon_options,
    legal_dragons_fire_targets,
    legal_pigment_storm_targets,
    parse_dragons_fire_dragon_choice,
    record_dragons_fire_rider,
    snapshot_dragon_power,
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


# === p2_b4_39_choices ===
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


# === p2_b6_04_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "dragon_choice",
            "target_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


@dataclass(frozen=True)
class DragonsFireDragonChoiceHandler:
    handler_id: str = DRAGONS_FIRE_HANDLER_ID
    operation: str = DRAGONS_FIRE_OP
    capability: str = DRAGONS_FIRE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 118.8", "CR 120.3", "CR 608.2b", "CR 608.2h")
    capability_dependencies: tuple[str, ...] = (DRAGONS_FIRE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_dragons_fire_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=None,
            )
        options = legal_dragons_fire_dragon_options(host_or_query, controller)
        request = SemanticChoiceRequest(
            prompt=f"{DRAGONS_FIRE_NAME}: Optionally reveal a Dragon card from your hand or choose a Dragon you control.",
            choice=ScalarChoice(
                field_name="dragon_choice",
                legal_values=options,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DRAGONS_FIRE_NAME,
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
        raw_choice = _extract_single_ref(response, "dragon_choice")
        legal = set(legal_dragons_fire_dragon_options(host_or_query, controller))
        if raw_choice not in legal:
            raise SemanticChoiceError(f"Illegal Dragon's Fire additional-cost choice: {raw_choice}")
        dragon_kind, dragon_ref = parse_dragons_fire_dragon_choice(raw_choice)
        recorded_power = snapshot_dragon_power(host_or_query, dragon_kind, dragon_ref)
        if dragon_kind != DRAGONS_FIRE_OPTION_NONE:
            record_dragons_fire_rider(
                host_or_query,
                controller,
                source_ref,
                dragon_kind,
                dragon_ref,
                recorded_power,
            )
        next_effect_dict: dict[str, Any] = {
            "op": DRAGONS_FIRE_TARGET_OP,
            "controller": controller,
            "source_ref": source_ref,
            "dragon_kind": dragon_kind,
            "dragon_ref": dragon_ref,
        }
        if recorded_power is not None:
            next_effect_dict["recorded_power"] = recorded_power
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap(next_effect_dict),))


@dataclass(frozen=True)
class DragonsFireTargetChoiceHandler:
    handler_id: str = DRAGONS_FIRE_TARGET_HANDLER_ID
    operation: str = DRAGONS_FIRE_TARGET_OP
    capability: str = DRAGONS_FIRE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3", "CR 608.2b", "CR 608.2h")
    capability_dependencies: tuple[str, ...] = (DRAGONS_FIRE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_dragons_fire_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{DRAGONS_FIRE_NAME}: Choose target creature or planeswalker.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=targets,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DRAGONS_FIRE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "dragon_kind": str(effect.get("dragon_kind") or DRAGONS_FIRE_OPTION_NONE),
                    "dragon_ref": str(effect.get("dragon_ref") or ""),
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
        legal = set(legal_dragons_fire_targets(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal target for Dragon's Fire: {target_ref}")
        dragon_kind = str(effect.get("dragon_kind") or DRAGONS_FIRE_OPTION_NONE)
        dragon_ref = str(effect.get("dragon_ref") or "")
        raw_power = effect.get("recorded_power")
        recorded_power = raw_power if isinstance(raw_power, int) and not isinstance(raw_power, bool) else None
        intent = DragonsFireIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            dragon_kind=dragon_kind,
            dragon_ref=dragon_ref,
            recorded_power=recorded_power,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class PigmentStormChoiceHandler:
    handler_id: str = PIGMENT_STORM_HANDLER_ID
    operation: str = PIGMENT_STORM_OP
    capability: str = PIGMENT_STORM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.4a", "CR 608.2b", "CR 614.15")
    capability_dependencies: tuple[str, ...] = (PIGMENT_STORM_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_pigment_storm_targets(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{PIGMENT_STORM_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=targets,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": PIGMENT_STORM_NAME,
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
        legal = set(legal_pigment_storm_targets(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal target for Pigment Storm: {target_ref}")
        intent = PigmentStormIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            total_damage=PIGMENT_STORM_BASE_DAMAGE,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_04_CHOICE_HANDLERS: tuple[Any, ...] = (
    DragonsFireDragonChoiceHandler(),
    DragonsFireTargetChoiceHandler(),
    PigmentStormChoiceHandler(),
)
