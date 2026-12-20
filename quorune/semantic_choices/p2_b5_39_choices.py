"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-219``
(``p2-b5-39``).

1. ``DonnieAprilChoiceHandler`` — Modal ETB trigger choosing one or both modes
   targeting different players (``draw_two`` and ``return_card``).
2. ``DonnieAprilReturnChoiceHandler`` — Target player chooses an artifact,
   instant, or sorcery card from their graveyard to return to their hand.
3. ``LeosGuidanceChoiceHandler`` — Targets up to three distinct creatures to
   receive a ``+1/+1`` counter and untap.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_39_runtime import (
    DONNIE_APRIL_CAPABILITY,
    DONNIE_APRIL_HANDLER_ID,
    DONNIE_APRIL_MODE_DRAW,
    DONNIE_APRIL_MODE_RETURN,
    DONNIE_APRIL_MODES,
    DONNIE_APRIL_NAME,
    DONNIE_APRIL_OP,
    DONNIE_APRIL_RETURN_HANDLER_ID,
    DONNIE_APRIL_RETURN_OP,
    LEOS_GUIDANCE_CAPABILITY,
    LEOS_GUIDANCE_HANDLER_ID,
    LEOS_GUIDANCE_MAX_TARGETS,
    LEOS_GUIDANCE_NAME,
    LEOS_GUIDANCE_OP,
    DonnieAprilDrawIntent,
    DonnieAprilReturnIntent,
    LeosGuidanceIntent,
    _current_turn_sequence,
    legal_creature_refs,
    legal_player_seats,
    legal_returnable_graveyard_refs,
    validate_donnie_april_modes,
    validate_leos_guidance_targets,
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


def _extract_optional_str(response: Any, *field_names: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response if response else None
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                val = response[key]
                return str(val) if val is not None and str(val) else None
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _donnie_april_return_followup(
    *,
    actor: str,
    source_ref: str,
    target_player: str,
    return_card_ref: str | None = None,
) -> dict[str, Any]:
    followup: dict[str, Any] = {
        "op": DONNIE_APRIL_RETURN_OP,
        "p2_b5_39_version": 1,
        "_actor": target_player,
        "_source_ref": source_ref,
        "target_player": target_player,
    }
    if return_card_ref is not None:
        followup["return_card_ref"] = return_card_ref
    return followup


# ---------------------------------------------------------------------------
# 1. Donnie & April, Adorkable Duo — modal ETB trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DonnieAprilChoiceHandler:
    operation: str = DONNIE_APRIL_OP
    handler_id: str = DONNIE_APRIL_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb.modal_different_players"
    rule_references: tuple[str, ...] = ("115.1", "121.1", "404.1", "603.2", "608.2b", "700.2")
    capability_dependencies: tuple[str, ...] = (DONNIE_APRIL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_39_version",
        "_actor",
        "_source_ref",
        "modes",
        "draw_target",
        "return_target",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_modes",
        "legal_players",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
    )
    replay_fixture: str = "donnie_april_etb_modal_choice"

    def _build_resolution(
        self,
        *,
        context: Any,
        actor: str,
        source_ref: str,
        modes: tuple[str, ...],
        draw_target: str | None,
        return_target: str | None,
        return_card_ref: str | None,
    ) -> tuple[tuple[Any, ...], tuple[dict[str, Any], ...]]:
        ok, reason = validate_donnie_april_modes(context, modes, draw_target, return_target)
        if not ok:
            raise SemanticChoiceError(reason)

        turn_seq = _current_turn_sequence(context)
        intents: list[Any] = []
        if DONNIE_APRIL_MODE_DRAW in modes and draw_target:
            intents.append(
                DonnieAprilDrawIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_player=draw_target,
                    modes=modes,
                    turn_sequence=turn_seq,
                )
            )
        prepend: tuple[dict[str, Any], ...] = ()
        if DONNIE_APRIL_MODE_RETURN in modes and return_target:
            prepend = (
                _donnie_april_return_followup(
                    actor=actor,
                    source_ref=source_ref,
                    target_player=return_target,
                    return_card_ref=return_card_ref,
                ),
            )
        return tuple(intents), prepend

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_39_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_39_version for {DONNIE_APRIL_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")

        if "modes" in effect:
            modes = _extract_str_tuple(effect.get("modes"), "modes")
            draw_target = _extract_optional_str(effect.get("draw_target"), "draw_target")
            return_target = _extract_optional_str(effect.get("return_target"), "return_target")
            return_card_ref = _extract_optional_str(effect.get("return_card_ref"), "return_card_ref")
            intents, prepend = self._build_resolution(
                context=context,
                actor=actor,
                source_ref=source_ref,
                modes=modes,
                draw_target=draw_target,
                return_target=return_target,
                return_card_ref=return_card_ref,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DONNIE_APRIL_OP,
                        "p2_b5_39_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "modes": modes,
                        "draw_target": draw_target,
                        "return_target": return_target,
                    }
                ),
                preparation_intents=intents,
                auto_continue=AutoContinue(
                    reason="presupplied_modes",
                    prepend_effects=prepend,
                ),
            )

        seats = legal_player_seats(context)
        request = SemanticChoiceRequest(
            prompt=(
                f"Choose one or both modes for {DONNIE_APRIL_NAME} "
                f"({', '.join(DONNIE_APRIL_MODES)}). Each mode must target a different player."
            ),
            choice=ScalarChoice(
                field_name="modes",
                legal_values=DONNIE_APRIL_MODES,
                optional=False,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DONNIE_APRIL_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_modes": DONNIE_APRIL_MODES,
                    "legal_players": seats,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": DONNIE_APRIL_OP,
                    "p2_b5_39_version": 1,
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
        if effect.get("p2_b5_39_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_39_version for {DONNIE_APRIL_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")

        modes = _extract_str_tuple(response, "modes", "mode")
        draw_target = _extract_optional_str(response, "draw_target")
        return_target = _extract_optional_str(response, "return_target")
        return_card_ref = _extract_optional_str(response, "return_card_ref")
        intents, prepend = self._build_resolution(
            context=context,
            actor=actor,
            source_ref=source_ref,
            modes=modes,
            draw_target=draw_target,
            return_target=return_target,
            return_card_ref=return_card_ref,
        )
        return SemanticChoiceCompletion(intents=intents, prepend_effects=prepend)


# ---------------------------------------------------------------------------
# 2. Donnie & April — target player returns artifact/instant/sorcery from graveyard
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DonnieAprilReturnChoiceHandler:
    operation: str = DONNIE_APRIL_RETURN_OP
    handler_id: str = DONNIE_APRIL_RETURN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb.target_player_return_graveyard_card"
    rule_references: tuple[str, ...] = ("115.1", "404.1", "608.2b")
    capability_dependencies: tuple[str, ...] = (DONNIE_APRIL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_39_version",
        "_actor",
        "_source_ref",
        "target_player",
        "return_card_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "target_player",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.graveyard",
        "players.zones.hand",
    )
    replay_fixture: str = "donnie_april_return_graveyard_card"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_39_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_39_version for {DONNIE_APRIL_NAME} (return)"
            )
        target_player = str(
            effect.get("target_player")
            or effect.get("_actor")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_returnable_graveyard_refs(context, target_player)

        if "return_card_ref" in effect:
            card_ref = _extract_optional_str(effect.get("return_card_ref"), "return_card_ref")
            if card_ref is not None and card_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal graveyard card ref for {DONNIE_APRIL_NAME}: {card_ref}"
                )
            intent = DonnieAprilReturnIntent(
                actor=target_player,
                source_ref=source_ref,
                target_player=target_player,
                card_ref=card_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DONNIE_APRIL_RETURN_OP,
                        "p2_b5_39_version": 1,
                        "_actor": target_player,
                        "_source_ref": source_ref,
                        "target_player": target_player,
                        "return_card_ref": card_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_card",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = DonnieAprilReturnIntent(
                actor=target_player,
                source_ref=source_ref,
                target_player=target_player,
                card_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": DONNIE_APRIL_RETURN_OP,
                        "p2_b5_39_version": 1,
                        "_actor": target_player,
                        "_source_ref": source_ref,
                        "target_player": target_player,
                        "return_card_ref": None,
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
                f"Return an artifact, instant, or sorcery card from your graveyard "
                f"to your hand ({DONNIE_APRIL_NAME})."
            ),
            choice=ObjectChoice(
                field_name="return_card_ref",
                legal_refs=legal,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
                optional=False,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DONNIE_APRIL_NAME,
                    "source_ref": source_ref,
                    "target_player": target_player,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": DONNIE_APRIL_RETURN_OP,
                    "p2_b5_39_version": 1,
                    "_actor": target_player,
                    "_source_ref": source_ref,
                    "target_player": target_player,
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
        if effect.get("p2_b5_39_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_39_version for {DONNIE_APRIL_NAME} (return)"
            )
        target_player = str(
            effect.get("target_player")
            or effect.get("_actor")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_returnable_graveyard_refs(context, target_player)
        card_ref = _extract_optional_str(
            response, "return_card_ref", "card_ref", "target_ref", "selected_ref"
        )
        if not card_ref or card_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal graveyard card ref for {DONNIE_APRIL_NAME}: {card_ref!r}"
            )
        intent = DonnieAprilReturnIntent(
            actor=target_player,
            source_ref=source_ref,
            target_player=target_player,
            card_ref=card_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 3. Leo's Guidance — +1/+1 counter and untap up to three target creatures
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LeosGuidanceChoiceHandler:
    operation: str = LEOS_GUIDANCE_OP
    handler_id: str = LEOS_GUIDANCE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.counters_and_untap_up_to_three"
    rule_references: tuple[str, ...] = ("115.1", "122.1a", "608.2b", "701.21b")
    capability_dependencies: tuple[str, ...] = (LEOS_GUIDANCE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_39_version",
        "_actor",
        "_source_ref",
        "target_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.counters",
        "cards.tapped",
    )
    replay_fixture: str = "leos_guidance_counters_and_untap"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_39_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_39_version for {LEOS_GUIDANCE_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal = legal_creature_refs(context)

        if "target_refs" in effect:
            target_refs = _extract_str_tuple(effect.get("target_refs"), "target_refs")
            ok, reason = validate_leos_guidance_targets(context, target_refs)
            if not ok:
                raise SemanticChoiceError(reason)
            intent = LeosGuidanceIntent(
                actor=actor,
                source_ref=source_ref,
                target_refs=target_refs,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LEOS_GUIDANCE_OP,
                        "p2_b5_39_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_refs": target_refs,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_targets",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = LeosGuidanceIntent(
                actor=actor,
                source_ref=source_ref,
                target_refs=(),
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": LEOS_GUIDANCE_OP,
                        "p2_b5_39_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_refs": (),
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
                f"Choose up to {LEOS_GUIDANCE_MAX_TARGETS} target creatures to put "
                f"a +1/+1 counter on and untap ({LEOS_GUIDANCE_NAME})."
            ),
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=0,
                maximum=min(LEOS_GUIDANCE_MAX_TARGETS, len(legal)),
                optional=True,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": LEOS_GUIDANCE_NAME,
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
                    "op": LEOS_GUIDANCE_OP,
                    "p2_b5_39_version": 1,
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
        if effect.get("p2_b5_39_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_39_version for {LEOS_GUIDANCE_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        target_refs = _extract_str_tuple(
            response, "target_refs", "selected_refs", "refs"
        )
        ok, reason = validate_leos_guidance_targets(context, target_refs)
        if not ok:
            raise SemanticChoiceError(reason)
        intent = LeosGuidanceIntent(
            actor=actor,
            source_ref=source_ref,
            target_refs=target_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_39_CHOICE_HANDLERS = (
    DonnieAprilChoiceHandler(),
    DonnieAprilReturnChoiceHandler(),
    LeosGuidanceChoiceHandler(),
)
