"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-206``
(``p2-b5-26``).

1. ``BobReluctantHydraAgentChoiceHandler`` — Triggered ability when Bob attacks
   alone: returns Bob to his owner's hand, and if returned, each opponent loses
   2 life and the controller gains 2 life.
2. ``CallDamageControlChoiceHandler`` — Modal sorcery choosing up to two
   distinct modes among ``artifact``, ``creature``, ``enchantment``, and
   ``land``.
3. ``CallDamageControlReturnChoiceHandler`` — Selects cards in the controller's
   graveyard matching the chosen modes to return to hand.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_26_runtime import (
    BOB_CAPABILITY,
    BOB_HANDLER_ID,
    BOB_NAME,
    BOB_OP,
    CALL_DAMAGE_CONTROL_CAPABILITY,
    CALL_DAMAGE_CONTROL_HANDLER_ID,
    CALL_DAMAGE_CONTROL_MAX_MODES,
    CALL_DAMAGE_CONTROL_MODES,
    CALL_DAMAGE_CONTROL_NAME,
    CALL_DAMAGE_CONTROL_OP,
    CALL_DAMAGE_CONTROL_RETURN_HANDLER_ID,
    CALL_DAMAGE_CONTROL_RETURN_OP,
    BobReluctantHydraAgentIntent,
    CallDamageControlIntent,
    CallDamageControlReturnIntent,
    _current_turn_sequence,
    legal_graveyard_cards_for_modes,
    validate_modes_and_cards,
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


def _extract_str_tuple(response: Any, *field_names: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(x) for x in response if x is not None and str(x))
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                return _extract_str_tuple(response[key], *field_names)
        return ()
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _call_damage_control_followup(
    *,
    actor: str,
    source_ref: str,
    modes: tuple[str, ...],
    card_refs: tuple[str, ...] | None = None,
) -> dict[str, Any]:
    followup: dict[str, Any] = {
        "op": CALL_DAMAGE_CONTROL_RETURN_OP,
        "p2_b5_26_version": 1,
        "_actor": actor,
        "_source_ref": source_ref,
        "modes": list(modes),
    }
    if card_refs is not None:
        followup["card_refs"] = list(card_refs)
    return followup


# ---------------------------------------------------------------------------
# 1. Bob, Reluctant HYDRA Agent — attacks alone trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BobReluctantHydraAgentChoiceHandler:
    operation: str = BOB_OP
    handler_id: str = BOB_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attacks_alone.bounce_self_drain_opponents"
    rule_references: tuple[str, ...] = ("400.7", "506.5", "508.1", "603.2", "608.2")
    capability_dependencies: tuple[str, ...] = (BOB_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_26_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.hand",
        "players.life",
    )
    replay_fixture: str = "bob_reluctant_hydra_agent_attacks_alone"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_26_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_26_version for {BOB_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = BobReluctantHydraAgentIntent(
            actor=actor,
            source_ref=source_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": BOB_OP,
                    "p2_b5_26_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="no_choice_required",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_26_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_26_version for {BOB_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = BobReluctantHydraAgentIntent(
            actor=actor,
            source_ref=source_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Call Damage Control — modal choice (up to two distinct modes)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CallDamageControlChoiceHandler:
    operation: str = CALL_DAMAGE_CONTROL_OP
    handler_id: str = CALL_DAMAGE_CONTROL_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_return_graveyard_cards"
    rule_references: tuple[str, ...] = ("115.1", "404.1", "608.2b", "700.2")
    capability_dependencies: tuple[str, ...] = (CALL_DAMAGE_CONTROL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_26_version",
        "_actor",
        "_source_ref",
        "modes",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_modes",
    )
    mutation_path: tuple[str, ...] = ("state.events",)
    replay_fixture: str = "call_damage_control_modal_choice"

    def _validate_modes(self, modes: tuple[str, ...]) -> None:
        if len(modes) > CALL_DAMAGE_CONTROL_MAX_MODES:
            raise SemanticChoiceError(
                f"Choose at most {CALL_DAMAGE_CONTROL_MAX_MODES} modes for {CALL_DAMAGE_CONTROL_NAME}"
            )
        if len(set(modes)) != len(modes):
            raise SemanticChoiceError(
                f"Modes must be distinct for {CALL_DAMAGE_CONTROL_NAME}"
            )
        for mode in modes:
            if mode not in CALL_DAMAGE_CONTROL_MODES:
                raise SemanticChoiceError(
                    f"Illegal mode for {CALL_DAMAGE_CONTROL_NAME}: {mode}"
                )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_26_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_26_version for {CALL_DAMAGE_CONTROL_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if "modes" in effect:
            modes = _extract_str_tuple(effect.get("modes"), "modes")
            self._validate_modes(modes)
            has_refs = "card_refs" in effect or "target_refs" in effect
            card_refs: tuple[str, ...] | None = None
            if has_refs:
                card_refs = _extract_str_tuple(
                    effect.get("card_refs") if "card_refs" in effect else effect.get("target_refs"),
                    "card_refs",
                    "target_refs",
                )
                ok, reason = validate_modes_and_cards(context, actor, modes, card_refs)
                if not ok:
                    raise SemanticChoiceError(reason)
            prepend: tuple[dict[str, Any], ...] = (
                (
                    _call_damage_control_followup(
                        actor=actor,
                        source_ref=source_ref,
                        modes=modes,
                        card_refs=card_refs,
                    ),
                )
                if modes
                else ()
            )
            intent = CallDamageControlIntent(
                actor=actor,
                source_ref=source_ref,
                modes=modes,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CALL_DAMAGE_CONTROL_OP,
                        "p2_b5_26_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "modes": modes,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_modes",
                    prepend_effects=prepend,
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose up to {CALL_DAMAGE_CONTROL_MAX_MODES} distinct modes for "
                f"{CALL_DAMAGE_CONTROL_NAME}: {', '.join(CALL_DAMAGE_CONTROL_MODES)}."
            ),
            choice=ScalarChoice(
                field_name="modes",
                legal_values=CALL_DAMAGE_CONTROL_MODES,
                minimum=0,
                maximum=CALL_DAMAGE_CONTROL_MAX_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CALL_DAMAGE_CONTROL_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_modes": CALL_DAMAGE_CONTROL_MODES,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CALL_DAMAGE_CONTROL_OP,
                    "p2_b5_26_version": 1,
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
        if effect.get("p2_b5_26_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_26_version for {CALL_DAMAGE_CONTROL_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        modes = _extract_str_tuple(response, "modes", "mode")
        self._validate_modes(modes)

        card_refs: tuple[str, ...] | None = None
        if isinstance(response, Mapping) and ("card_refs" in response or "target_refs" in response):
            card_refs = _extract_str_tuple(
                response.get("card_refs") if "card_refs" in response else response.get("target_refs"),
                "card_refs",
                "target_refs",
            )
            ok, reason = validate_modes_and_cards(context, actor, modes, card_refs)
            if not ok:
                raise SemanticChoiceError(reason)

        prepend: tuple[dict[str, Any], ...] = (
            (
                _call_damage_control_followup(
                    actor=actor,
                    source_ref=source_ref,
                    modes=modes,
                    card_refs=card_refs,
                ),
            )
            if modes
            else ()
        )
        intent = CallDamageControlIntent(
            actor=actor,
            source_ref=source_ref,
            modes=modes,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=prepend)


# ---------------------------------------------------------------------------
# 3. Call Damage Control — return chosen graveyard cards to hand
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CallDamageControlReturnChoiceHandler:
    operation: str = CALL_DAMAGE_CONTROL_RETURN_OP
    handler_id: str = CALL_DAMAGE_CONTROL_RETURN_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.return_graveyard_cards_by_type"
    rule_references: tuple[str, ...] = ("115.1", "404.1", "608.2b", "700.2")
    capability_dependencies: tuple[str, ...] = (CALL_DAMAGE_CONTROL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_26_version",
        "_actor",
        "_source_ref",
        "modes",
        "card_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "modes",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.graveyard",
        "players.zones.hand",
    )
    replay_fixture: str = "call_damage_control_return_graveyard"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_26_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_26_version for {CALL_DAMAGE_CONTROL_NAME} (return)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        modes = _extract_str_tuple(effect.get("modes"), "modes")
        legal = legal_graveyard_cards_for_modes(context, actor, modes)

        if "card_refs" in effect or "target_refs" in effect:
            card_refs = _extract_str_tuple(
                effect.get("card_refs") if "card_refs" in effect else effect.get("target_refs"),
                "card_refs",
                "target_refs",
            )
            ok, reason = validate_modes_and_cards(context, actor, modes, card_refs)
            if not ok:
                raise SemanticChoiceError(reason)
            intent = CallDamageControlReturnIntent(
                actor=actor,
                source_ref=source_ref,
                modes=modes,
                card_refs=card_refs,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CALL_DAMAGE_CONTROL_RETURN_OP,
                        "p2_b5_26_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "modes": modes,
                        "card_refs": card_refs,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_cards",
                    prepend_effects=(),
                ),
            )

        if not modes or not legal:
            intent = CallDamageControlReturnIntent(
                actor=actor,
                source_ref=source_ref,
                modes=modes,
                card_refs=(),
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CALL_DAMAGE_CONTROL_RETURN_OP,
                        "p2_b5_26_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "modes": modes,
                        "card_refs": (),
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose up to {len(modes)} card(s) from your graveyard matching "
                f"{', '.join(modes)} to return to your hand ({CALL_DAMAGE_CONTROL_NAME})."
            ),
            choice=ObjectChoice(
                field_name="card_refs",
                legal_refs=legal,
                zones=("graveyard",),
                minimum=0,
                maximum=min(len(modes), len(legal)),
                optional=True,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CALL_DAMAGE_CONTROL_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "modes": modes,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CALL_DAMAGE_CONTROL_RETURN_OP,
                    "p2_b5_26_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "modes": modes,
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
        if effect.get("p2_b5_26_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_26_version for {CALL_DAMAGE_CONTROL_NAME} (return)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        modes = _extract_str_tuple(effect.get("modes"), "modes")
        card_refs = _extract_str_tuple(
            response, "card_refs", "target_refs", "selected_refs", "refs"
        )
        ok, reason = validate_modes_and_cards(context, actor, modes, card_refs)
        if not ok:
            raise SemanticChoiceError(reason)
        intent = CallDamageControlReturnIntent(
            actor=actor,
            source_ref=source_ref,
            modes=modes,
            card_refs=card_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_26_CHOICE_HANDLERS = (
    BobReluctantHydraAgentChoiceHandler(),
    CallDamageControlChoiceHandler(),
    CallDamageControlReturnChoiceHandler(),
)
