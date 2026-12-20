"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-217``
(``p2-b5-37``).

1. ``DaysUndoingChoiceHandler`` — Each player shuffles their hand and graveyard
   into their library, then draws seven cards. If it's the controller's turn,
   end the turn.
2. ``MetamorphoseChoiceHandler`` — Choose target permanent an opponent controls
   to put on top of its owner's library, then prepend the opponent's optional
   put-from-hand continuation.
3. ``MetamorphosePutChoiceHandler`` — That opponent may put an artifact,
   creature, enchantment, or land card from their hand onto the battlefield.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_static_control_12_runtime import (
    DAYS_UNDOING_CAPABILITY,
    DAYS_UNDOING_HANDLER_ID,
    DAYS_UNDOING_NAME,
    DAYS_UNDOING_OP,
    METAMORPHOSE_CAPABILITY,
    METAMORPHOSE_HANDLER_ID,
    METAMORPHOSE_NAME,
    METAMORPHOSE_OP,
    METAMORPHOSE_PUT_HANDLER_ID,
    METAMORPHOSE_PUT_OP,
    DaysUndoingIntent,
    MetamorphoseIntent,
    MetamorphosePutIntent,
    _card_by_object_id_or_ref,
    _card_controller,
    _current_turn_sequence,
    _on_battlefield,
    legal_metamorphose_put_cards,
    legal_metamorphose_targets,
    was_metamorphose_target_tucked,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_single_ref(response: Any, *field_names: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        return str(response[0]) if response else ""
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                return _extract_single_ref(response[key], *field_names)
        return ""
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _metamorphose_put_followup(
    *,
    caster: str,
    opponent: str,
    source_ref: str,
    target_ref: str,
    card_ref: str | None = None,
) -> dict[str, Any]:
    followup: dict[str, Any] = {
        "op": METAMORPHOSE_PUT_OP,
        "p2_b5_37_version": 1,
        "_actor": opponent,
        "_source_ref": source_ref,
        "caster": caster,
        "opponent": opponent,
        "target_ref": target_ref,
    }
    if card_ref is not None:
        followup["card_ref"] = card_ref
    return followup


# ---------------------------------------------------------------------------
# 1. Day's Undoing
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DaysUndoingChoiceHandler:
    operation: str = DAYS_UNDOING_OP
    handler_id: str = DAYS_UNDOING_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.days_undoing.wheel_seven_end_turn_if_yours"
    rule_references: tuple[str, ...] = ("121.1", "514.1", "608.2", "701.20", "721.1")
    capability_dependencies: tuple[str, ...] = (DAYS_UNDOING_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_37_version",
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
        "players.zones.hand",
        "players.zones.graveyard",
        "players.zones.library",
        "players.zones.exile",
        "stack",
        "phase",
        "step",
    )
    replay_fixture: str = "days_undoing_wheel_end_turn"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        actor = str(effect.get("_actor") or effect.get("player") or "")
        source_ref = str(effect.get("_source_ref") or "")
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason=f"{DAYS_UNDOING_NAME} resolves with no player choice required",
                prepend_effects=(
                    {
                        "op": DAYS_UNDOING_OP,
                        "p2_b5_37_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                    },
                ),
            ),
            continuation_effect=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any = None,
    ) -> SemanticChoiceCompletion:
        actor = str(effect.get("_actor") or effect.get("player") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError(f"{DAYS_UNDOING_NAME} requires an actor")
        state = getattr(context, "state", context)
        intent = DaysUndoingIntent(
            actor=actor,
            source_ref=source_ref,
            turn_sequence=_current_turn_sequence(state),
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Metamorphose — target opponent's permanent and tuck on top of library
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MetamorphoseChoiceHandler:
    operation: str = METAMORPHOSE_OP
    handler_id: str = METAMORPHOSE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.metamorphose.tuck_opponent_permanent_may_put_card"
    rule_references: tuple[str, ...] = ("115.1", "401.2", "603.5", "608.2b")
    capability_dependencies: tuple[str, ...] = (METAMORPHOSE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_37_version",
        "_actor",
        "_source_ref",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_ref",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.library",
        "players.stats",
    )
    replay_fixture: str = "metamorphose_tuck_opponent_permanent"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        actor = str(effect.get("_actor") or effect.get("player") or "")
        source_ref = str(effect.get("_source_ref") or "")
        preset_target = str(effect.get("target_ref") or "")
        if preset_target:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=f"{METAMORPHOSE_NAME} target already selected",
                    prepend_effects=(),
                ),
                continuation_effect=None,
            )

        legal = legal_metamorphose_targets(context, actor)
        if not legal:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=f"{METAMORPHOSE_NAME} has no legal opponent permanent target",
                    prepend_effects=(),
                ),
                continuation_effect=None,
            )

        legal_refs = tuple(str(getattr(c, "ref", "")) for c in legal)
        request = SemanticChoiceRequest(
            prompt=f"{METAMORPHOSE_NAME}: choose target permanent an opponent controls",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                optional=False,
                visibility="public",
                controller_relation="opponent",
            ),
            public_context=FrozenMap(
                {
                    "card_name": METAMORPHOSE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any = None,
    ) -> SemanticChoiceCompletion:
        actor = str(effect.get("_actor") or effect.get("player") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError(f"{METAMORPHOSE_NAME} requires an actor")

        target_ref = str(effect.get("target_ref") or "")
        if not target_ref:
            target_ref = _extract_single_ref(response, "target_ref", "selected", "value")
        if not target_ref:
            raise SemanticChoiceError(f"{METAMORPHOSE_NAME} requires a target permanent")

        state = getattr(context, "state", context)
        card = _card_by_object_id_or_ref(state, target_ref)
        if card is None or not _on_battlefield(card):
            # CR 608.2b: target is no longer legal on resolution.
            intent = MetamorphoseIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                opponent="",
                turn_sequence=_current_turn_sequence(state),
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        opponent = _card_controller(card)
        if not opponent or opponent == actor:
            raise SemanticChoiceError(
                f"{METAMORPHOSE_NAME} target must be controlled by an opponent"
            )

        canonical_ref = str(getattr(card, "ref", target_ref))
        intent = MetamorphoseIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=canonical_ref,
            opponent=opponent,
            turn_sequence=_current_turn_sequence(state),
        )
        followup = _metamorphose_put_followup(
            caster=actor,
            opponent=opponent,
            source_ref=source_ref,
            target_ref=canonical_ref,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(followup,),
        )


# ---------------------------------------------------------------------------
# 3. Metamorphose — opponent may put artifact/creature/enchantment/land card
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MetamorphosePutChoiceHandler:
    operation: str = METAMORPHOSE_PUT_OP
    handler_id: str = METAMORPHOSE_PUT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.metamorphose.tuck_opponent_permanent_may_put_card"
    rule_references: tuple[str, ...] = ("603.5", "608.2b")
    capability_dependencies: tuple[str, ...] = (METAMORPHOSE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_37_version",
        "_actor",
        "_source_ref",
        "caster",
        "opponent",
        "target_ref",
        "card_ref",
    )
    private_data: tuple[str, ...] = ("hand",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "opponent",
        "card_ref",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.hand",
        "players.zones.battlefield",
    )
    replay_fixture: str = "metamorphose_opponent_put_from_hand"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        opponent = str(effect.get("_actor") or effect.get("opponent") or "")
        caster = str(effect.get("caster") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = str(effect.get("target_ref") or "")

        if caster and source_ref and target_ref:
            tucked = was_metamorphose_target_tucked(context, caster, source_ref, target_ref)
            if tucked is False:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(
                        reason=f"{METAMORPHOSE_NAME} target was not tucked; skip hand put",
                        prepend_effects=(),
                    ),
                    continuation_effect=None,
                )

        if "card_ref" in effect:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=f"{METAMORPHOSE_NAME} opponent choice already selected",
                    prepend_effects=(),
                ),
                continuation_effect=None,
            )

        legal = legal_metamorphose_put_cards(context, opponent)
        if not legal:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=f"{opponent} has no eligible artifact, creature, enchantment, or land card in hand",
                    prepend_effects=(),
                ),
                continuation_effect=None,
            )

        legal_refs = tuple(str(getattr(c, "ref", "")) for c in legal)
        request = SemanticChoiceRequest(
            prompt=(
                f"{METAMORPHOSE_NAME}: you may put an artifact, creature, enchantment, "
                "or land card from your hand onto the battlefield"
            ),
            choice=ObjectChoice(
                field_name="card_ref",
                legal_refs=legal_refs,
                zones=("hand",),
                minimum=0,
                maximum=1,
                optional=True,
                visibility="actor_private",
                owner_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": METAMORPHOSE_NAME,
                    "source_ref": source_ref,
                    "opponent": opponent,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any = None,
    ) -> SemanticChoiceCompletion:
        opponent = str(effect.get("_actor") or effect.get("opponent") or "")
        caster = str(effect.get("caster") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = str(effect.get("target_ref") or "")
        if not opponent:
            raise SemanticChoiceError(f"{METAMORPHOSE_NAME} put requires an opponent actor")

        state = getattr(context, "state", context)
        if caster and source_ref and target_ref:
            tucked = was_metamorphose_target_tucked(context, caster, source_ref, target_ref)
            if tucked is False:
                return SemanticChoiceCompletion(intents=(), prepend_effects=())

        if "card_ref" in effect:
            card_ref = str(effect.get("card_ref") or "")
        else:
            card_ref = _extract_single_ref(response, "card_ref", "selected", "value")

        if card_ref:
            legal_refs = {
                str(getattr(c, "ref", ""))
                for c in legal_metamorphose_put_cards(context, opponent)
            }
            if card_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{card_ref} is not an eligible artifact, creature, enchantment, "
                    f"or land card in {opponent}'s hand"
                )

        intent = MetamorphosePutIntent(
            actor=opponent,
            source_ref=source_ref,
            caster=caster,
            card_ref=card_ref,
            turn_sequence=_current_turn_sequence(state),
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B5_37_CHOICE_HANDLERS: tuple[Any, ...] = (
    DaysUndoingChoiceHandler(),
    MetamorphoseChoiceHandler(),
    MetamorphosePutChoiceHandler(),
)
