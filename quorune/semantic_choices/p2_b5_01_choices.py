"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-181``
(``p2-b5-01``).

1. ``ScatteringStrokeChoiceHandler`` — Prompts controller via ``ObjectChoice``
   to pick target spell on the stack; resolves counter + clash with an opponent
   and arms a CR 400.7 delayed main-phase mana trigger if controller wins.
2. ``ScatteringStrokeManaChoiceHandler`` — Optional delayed trigger handler to
   add ``amount`` of ``{C}`` at the beginning of controller's next main phase.
3. ``VengefulRebirthChoiceHandler`` — Prompts controller via ``ObjectChoice``
   to choose target card in their graveyard to return to hand; deals damage
   equal to its mana value to any target if nonland; exiles Vengeful Rebirth.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_01_runtime import (
    SCATTERING_STROKE_CAPABILITY,
    SCATTERING_STROKE_HANDLER_ID,
    SCATTERING_STROKE_MANA_HANDLER_ID,
    SCATTERING_STROKE_MANA_OP,
    SCATTERING_STROKE_NAME,
    SCATTERING_STROKE_OP,
    VENGEFUL_REBIRTH_CAPABILITY,
    VENGEFUL_REBIRTH_HANDLER_ID,
    VENGEFUL_REBIRTH_NAME,
    VENGEFUL_REBIRTH_OP,
    ScatteringStrokeIntent,
    ScatteringStrokeManaIntent,
    VengefulRebirthIntent,
    _current_turn_sequence,
    legal_damage_targets,
    legal_graveyard_cards_for_controller,
    legal_opponents,
    legal_spells_on_stack,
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
            "target_stack_id",
            "graveyard_card_ref",
            "damage_target_ref",
            "card_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_bool(response: Any, field_name: str, default: bool = False) -> bool:
    if response is None:
        return default
    if isinstance(response, bool):
        return response
    if isinstance(response, str):
        val = response.strip().lower()
        if val in ("yes", "true", "1", "accept"):
            return True
        if val in ("no", "false", "0", "decline"):
            return False
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "accepted"):
            if key in response:
                return _extract_bool(response[key], field_name, default=default)
    raise SemanticChoiceError(f"Unsupported boolean choice response: {response!r}")


# ---------------------------------------------------------------------------
# 1. Scattering Stroke — counter target spell, clash, arm delayed mana trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ScatteringStrokeChoiceHandler:
    operation: str = SCATTERING_STROKE_OP
    handler_id: str = SCATTERING_STROKE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.counter_clash_delayed_mana"
    rule_references: tuple[str, ...] = (
        "400.7",
        "603.7",
        "608.2b",
        "701.5",
        "701.23",
    )
    capability_dependencies: tuple[str, ...] = (SCATTERING_STROKE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_01_version",
        "_actor",
        "_source_ref",
        "target_stack_id",
        "opponent_seat",
        "actor_placement",
        "opponent_placement",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "state.stack",
        "players.zones.graveyard",
        "players.zones.library",
        "players.stats",
        "state.annotations",
    )
    replay_fixture: str = "scattering_stroke_counter_clash"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_01_version for {SCATTERING_STROKE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        opps = legal_opponents(context, actor)
        opponent_seat = str(effect.get("opponent_seat") or (opps[0] if opps else "") or "") or None
        actor_placement = str(effect.get("actor_placement") or "top")
        opponent_placement = str(effect.get("opponent_placement") or "top")
        legal = legal_spells_on_stack(context, exclude_ref=source_ref)

        if "target_stack_id" in effect:
            raw_target = effect.get("target_stack_id")
            target_stack_id = str(raw_target) if raw_target else None
            if target_stack_id is not None and legal and target_stack_id not in legal:
                raise SemanticChoiceError(
                    f"Illegal spell target for {SCATTERING_STROKE_NAME}: {target_stack_id}"
                )
            intent = ScatteringStrokeIntent(
                actor=actor,
                source_ref=source_ref,
                target_stack_id=target_stack_id,
                opponent_seat=opponent_seat,
                actor_placement=actor_placement,
                opponent_placement=opponent_placement,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SCATTERING_STROKE_OP,
                        "p2_b5_01_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_stack_id": target_stack_id,
                        "opponent_seat": opponent_seat,
                        "actor_placement": actor_placement,
                        "opponent_placement": opponent_placement,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_spell_target",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = ScatteringStrokeIntent(
                actor=actor,
                source_ref=source_ref,
                target_stack_id=None,
                opponent_seat=opponent_seat,
                actor_placement=actor_placement,
                opponent_placement=opponent_placement,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SCATTERING_STROKE_OP,
                        "p2_b5_01_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_stack_id": None,
                        "opponent_seat": opponent_seat,
                        "actor_placement": actor_placement,
                        "opponent_placement": opponent_placement,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_spell_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target spell for {SCATTERING_STROKE_NAME}.",
            choice=ObjectChoice(
                field_name="target_stack_id",
                legal_refs=legal,
                zones=("stack",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SCATTERING_STROKE_NAME,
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
                    "op": SCATTERING_STROKE_OP,
                    "p2_b5_01_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "opponent_seat": opponent_seat,
                    "actor_placement": actor_placement,
                    "opponent_placement": opponent_placement,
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
        if effect.get("p2_b5_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_01_version for {SCATTERING_STROKE_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        opps = legal_opponents(context, actor)
        opponent_seat = str(effect.get("opponent_seat") or (opps[0] if opps else "") or "") or None
        actor_placement = str(effect.get("actor_placement") or "top")
        opponent_placement = str(effect.get("opponent_placement") or "top")
        legal = legal_spells_on_stack(context, exclude_ref=source_ref)
        target_stack_id = _extract_optional_ref(response, "target_stack_id")
        if target_stack_id is None or (legal and target_stack_id not in legal):
            raise SemanticChoiceError(
                f"Illegal spell target for {SCATTERING_STROKE_NAME}: {target_stack_id}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = ScatteringStrokeIntent(
            actor=actor,
            source_ref=source_ref,
            target_stack_id=target_stack_id,
            opponent_seat=opponent_seat,
            actor_placement=actor_placement,
            opponent_placement=opponent_placement,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Scattering Stroke delayed main-phase mana trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ScatteringStrokeManaChoiceHandler:
    operation: str = SCATTERING_STROKE_MANA_OP
    handler_id: str = SCATTERING_STROKE_MANA_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.delayed.scattering_stroke_mana"
    rule_references: tuple[str, ...] = (
        "400.7",
        "603.7",
    )
    capability_dependencies: tuple[str, ...] = (SCATTERING_STROKE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_01_version",
        "_actor",
        "_source_ref",
        "amount",
        "add_mana",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "amount",
    )
    mutation_path: tuple[str, ...] = ("players.mana_pool",)
    replay_fixture: str = "scattering_stroke_delayed_mana"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_01_version for {SCATTERING_STROKE_NAME} (mana)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        amount = max(0, int(effect.get("amount", 0) or 0))
        turn_seq = _current_turn_sequence(context)

        if "add_mana" in effect:
            add_mana = bool(effect.get("add_mana"))
            intent = ScatteringStrokeManaIntent(
                actor=actor,
                source_ref=source_ref,
                amount=amount,
                add_mana=add_mana,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SCATTERING_STROKE_MANA_OP,
                        "p2_b5_01_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "amount": amount,
                        "add_mana": add_mana,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_mana_choice",
                    prepend_effects=(),
                ),
            )

        if amount <= 0:
            intent = ScatteringStrokeManaIntent(
                actor=actor,
                source_ref=source_ref,
                amount=0,
                add_mana=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": SCATTERING_STROKE_MANA_OP,
                        "p2_b5_01_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "amount": 0,
                        "add_mana": False,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="zero_mana_to_add",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Add {amount} {{C}} from {SCATTERING_STROKE_NAME}?",
            choice=ScalarChoice(field_name="add_mana", legal_values=(True, False)),
            public_context=FrozenMap(
                {
                    "card_name": SCATTERING_STROKE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "amount": amount,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": SCATTERING_STROKE_MANA_OP,
                    "p2_b5_01_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "amount": amount,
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
        if effect.get("p2_b5_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_01_version for {SCATTERING_STROKE_NAME} (mana)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        amount = max(0, int(effect.get("amount", 0) or 0))
        add_mana = _extract_bool(response, "add_mana")
        turn_seq = _current_turn_sequence(context)
        intent = ScatteringStrokeManaIntent(
            actor=actor,
            source_ref=source_ref,
            amount=amount,
            add_mana=add_mana,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Vengeful Rebirth — regrowth, conditional damage to any target, self-exile
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class VengefulRebirthChoiceHandler:
    operation: str = VENGEFUL_REBIRTH_OP
    handler_id: str = VENGEFUL_REBIRTH_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.regrowth_damage_self_exile"
    rule_references: tuple[str, ...] = (
        "120.3",
        "400.7",
        "608.2b",
        "608.2c",
    )
    capability_dependencies: tuple[str, ...] = (VENGEFUL_REBIRTH_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_01_version",
        "_actor",
        "_source_ref",
        "graveyard_card_ref",
        "damage_target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.graveyard",
        "players.zones.hand",
        "players.zones.exile",
        "players.life",
        "cards.marked_damage",
    )
    replay_fixture: str = "vengeful_rebirth_regrowth_damage"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_01_version for {VENGEFUL_REBIRTH_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_gy = legal_graveyard_cards_for_controller(context, actor)
        damage_target_ref = (
            str(effect["damage_target_ref"])
            if effect.get("damage_target_ref")
            else None
        )
        if damage_target_ref is not None:
            legal_dmg = legal_damage_targets(context)
            if legal_dmg and damage_target_ref not in legal_dmg:
                raise SemanticChoiceError(
                    f"Illegal damage target for {VENGEFUL_REBIRTH_NAME}: {damage_target_ref}"
                )

        if "graveyard_card_ref" in effect:
            raw_gy = effect.get("graveyard_card_ref")
            gy_ref = str(raw_gy) if raw_gy else None
            if gy_ref is not None and gy_ref not in legal_gy:
                raise SemanticChoiceError(
                    f"Illegal graveyard target for {VENGEFUL_REBIRTH_NAME}: {gy_ref}"
                )
            intent = VengefulRebirthIntent(
                actor=actor,
                source_ref=source_ref,
                graveyard_card_ref=gy_ref,
                damage_target_ref=damage_target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": VENGEFUL_REBIRTH_OP,
                        "p2_b5_01_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "graveyard_card_ref": gy_ref,
                        "damage_target_ref": damage_target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_graveyard_target",
                    prepend_effects=(),
                ),
            )

        if not legal_gy:
            intent = VengefulRebirthIntent(
                actor=actor,
                source_ref=source_ref,
                graveyard_card_ref=None,
                damage_target_ref=damage_target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": VENGEFUL_REBIRTH_OP,
                        "p2_b5_01_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "graveyard_card_ref": None,
                        "damage_target_ref": damage_target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_graveyard_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target card in your graveyard to return to your hand ({VENGEFUL_REBIRTH_NAME}).",
            choice=ObjectChoice(
                field_name="graveyard_card_ref",
                legal_refs=legal_gy,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": VENGEFUL_REBIRTH_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal_gy,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": VENGEFUL_REBIRTH_OP,
                    "p2_b5_01_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "damage_target_ref": damage_target_ref,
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
        if effect.get("p2_b5_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_01_version for {VENGEFUL_REBIRTH_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        damage_target_ref = (
            str(effect["damage_target_ref"])
            if effect.get("damage_target_ref")
            else None
        )
        legal_gy = legal_graveyard_cards_for_controller(context, actor)
        gy_ref = _extract_optional_ref(response, "graveyard_card_ref")
        if gy_ref is None or gy_ref not in legal_gy:
            raise SemanticChoiceError(
                f"Illegal graveyard target for {VENGEFUL_REBIRTH_NAME}: {gy_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = VengefulRebirthIntent(
            actor=actor,
            source_ref=source_ref,
            graveyard_card_ref=gy_ref,
            damage_target_ref=damage_target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B5_01_CHOICE_HANDLERS = (
    ScatteringStrokeChoiceHandler(),
    ScatteringStrokeManaChoiceHandler(),
    VengefulRebirthChoiceHandler(),
)
