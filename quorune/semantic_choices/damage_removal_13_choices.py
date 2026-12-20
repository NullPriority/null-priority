"""Consolidated P2 Stage B choices module: damage_removal_13_choices.

Bundles: p2_b4_08_choices, p2_b5_26_choices, p2_b7_40_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.damage_removal_01_runtime import (
    DARK_SALVATION_CAPABILITY,
    DARK_SALVATION_HANDLER_ID,
    DARK_SALVATION_NAME,
    DARK_SALVATION_OP,
    EMPTY_THE_LABORATORY_CAPABILITY,
    EMPTY_THE_LABORATORY_HANDLER_ID,
    EMPTY_THE_LABORATORY_NAME,
    EMPTY_THE_LABORATORY_OP,
    DarkSalvationIntent,
    EmptyTheLaboratoryIntent,
    controlled_zombies,
    legal_battlefield_creatures,
    legal_players,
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
from ..semantic_runtime.damage_removal_06_runtime import (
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
from ..semantic_runtime.damage_removal_invoke_savra_runtime import (
    INVOKE_THE_FIREMIND_CAPABILITY,
    INVOKE_THE_FIREMIND_HANDLER_ID,
    INVOKE_THE_FIREMIND_MODE_DAMAGE,
    INVOKE_THE_FIREMIND_MODE_DRAW,
    INVOKE_THE_FIREMIND_NAME,
    INVOKE_THE_FIREMIND_OP,
    SAVRA_BLACK_CAPABILITY,
    SAVRA_BLACK_HANDLER_ID,
    SAVRA_BLACK_LIFE_COST,
    SAVRA_BLACK_OP,
    SAVRA_GREEN_CAPABILITY,
    SAVRA_GREEN_HANDLER_ID,
    SAVRA_GREEN_LIFE_GAIN,
    SAVRA_GREEN_OP,
    SAVRA_NAME,
    InvokeTheFiremindDamageIntent,
    InvokeTheFiremindDrawIntent,
    SavraBlackSacrificeIntent,
    SavraGreenSacrificeIntent,
    _card_has_color,
    _extract_sacrificed_card_info,
    _legal_any_targets,
    _normalize_opponent_choices,
    _resolve_invoke_mode,
    _resolve_state,
    _resolve_target_ref,
    _resolve_x_value,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# === p2_b4_08_choices ===
# ---------------------------------------------------------------------------
# 1. Dark Salvation — target player + up to one target creature
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DarkSalvationChoiceHandler:
    operation: str = DARK_SALVATION_OP
    handler_id: str = DARK_SALVATION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.create_tokens_and_debuff_each_subtype"
    rule_references: tuple[str, ...] = ("107.3", "111.1", "608.2c", "613.4c")
    capability_dependencies: tuple[str, ...] = (DARK_SALVATION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_08_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_x_value",
        "_target_player",
        "_target_creature_ref",
        "_target_creature_chosen",
        "_stage",
    )

    def _base_effect(self, effect: Mapping[str, Any], context: Any) -> dict[str, Any]:
        return {
            "op": DARK_SALVATION_OP,
            "p2_b4_08_version": int(effect.get("p2_b4_08_version", 1)),
            "_actor": str(effect.get("_actor") or getattr(context, "actor", "") or ""),
            "_source_ref": str(effect.get("_source_ref") or ""),
            "_stack_ref": str(effect.get("_stack_ref") or ""),
            "_x_value": int(effect.get("_x_value", 0) or 0),
        }

    def prepare(self, context: Any, effect: Mapping[str, Any], query: Any) -> SemanticChoicePreparation:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        target_player = str(effect.get("_target_player") or "")
        creature_chosen = bool(effect.get("_target_creature_chosen", False))
        players = legal_players(query)

        if not target_player:
            if not players:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="dark_salvation_no_players"),
                    continuation_effect=None,
                )
            base = self._base_effect(effect, context)
            base["_stage"] = "choose_player"
            request = SemanticChoiceRequest(
                prompt=f"{DARK_SALVATION_NAME}: Choose target player to create {base['_x_value']} 2/2 black Zombie token(s).",
                choice=ScalarChoice(
                    field_name="target_player",
                    legal_values=players,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": DARK_SALVATION_NAME,
                        "actor": actor,
                        "stage": "choose_player",
                        "x_value": base["_x_value"],
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(base),
            )

        if not creature_chosen:
            creatures = legal_battlefield_creatures(query)
            if not creatures:
                next_eff = self._base_effect(effect, context)
                next_eff["_target_player"] = target_player
                next_eff["_target_creature_ref"] = ""
                next_eff["_target_creature_chosen"] = True
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(
                        reason="dark_salvation_no_creatures",
                        prepend_effects=(FrozenMap(next_eff),),
                    ),
                    continuation_effect=None,
                )
            base = self._base_effect(effect, context)
            base["_target_player"] = target_player
            base["_stage"] = "choose_creature"
            legal_refs = tuple(c.ref for c in creatures)
            request = SemanticChoiceRequest(
                prompt=f"{DARK_SALVATION_NAME}: Choose up to one target creature to get -1/-1 for each Zombie {target_player} controls.",
                choice=ObjectChoice(
                    field_name="target_creature",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    visibility="public",
                    minimum=0,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": DARK_SALVATION_NAME,
                        "actor": actor,
                        "stage": "choose_creature",
                        "target_player": target_player,
                        "x_value": base["_x_value"],
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(base),
            )

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="dark_salvation_ready"),
            continuation_effect=None,
        )

    def complete(
        self,
        context: Any,
        effect: Mapping[str, Any],
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        stage = str(effect.get("_stage") or "")
        base = self._base_effect(effect, context)

        if stage == "choose_player":
            target_player = str(response.get("target_player") or "")
            if target_player not in legal_players(query):
                raise SemanticChoiceError(f"Illegal target player for {DARK_SALVATION_NAME}: {target_player!r}")
            base["_target_player"] = target_player
            base["_target_creature_chosen"] = False
            base["_target_creature_ref"] = ""
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap(base),),
            )

        if stage == "choose_creature":
            target_player = str(effect.get("_target_player") or "")
            raw_sel = response.get("target_creature", ())
            if isinstance(raw_sel, str):
                selected = (raw_sel,) if raw_sel else ()
            elif isinstance(raw_sel, (list, tuple)):
                selected = tuple(str(r) for r in raw_sel if r)
            else:
                selected = ()
            if len(selected) > 1:
                raise SemanticChoiceError(f"{DARK_SALVATION_NAME}: at most one target creature may be chosen")
            if selected:
                legal_refs = {c.ref for c in legal_battlefield_creatures(query)}
                if selected[0] not in legal_refs:
                    raise SemanticChoiceError(
                        f"Illegal target creature for {DARK_SALVATION_NAME}: {selected[0]!r}"
                    )
            base["_target_player"] = target_player
            base["_target_creature_ref"] = selected[0] if selected else ""
            base["_target_creature_chosen"] = True
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap(base),),
            )

        raise SemanticChoiceError(f"Unknown {DARK_SALVATION_NAME} choice stage: {stage!r}")

    def build_intent(self, context: Any, effect: Mapping[str, Any], query: Any) -> DarkSalvationIntent:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        return DarkSalvationIntent(
            actor=actor,
            stack_ref=str(effect.get("_stack_ref") or ""),
            source_ref=str(effect.get("_source_ref") or ""),
            target_player=str(effect.get("_target_player") or ""),
            target_creature_ref=str(effect.get("_target_creature_ref") or ""),
            x_value=int(effect.get("_x_value", 0) or 0),
            reason=DARK_SALVATION_NAME,
        )


# ---------------------------------------------------------------------------
# 2. Empty the Laboratory — sacrifice X Zombies, reveal that many
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EmptyTheLaboratoryChoiceHandler:
    operation: str = EMPTY_THE_LABORATORY_OP
    handler_id: str = EMPTY_THE_LABORATORY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.sacrifice_subtype_reveal_put_onto_battlefield"
    rule_references: tuple[str, ...] = ("107.3", "608.2c", "701.16", "701.17")
    capability_dependencies: tuple[str, ...] = (EMPTY_THE_LABORATORY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_08_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_x_value",
        "_sacrifice_refs",
        "_sacrifices_chosen",
    )

    def _base_effect(self, effect: Mapping[str, Any], context: Any) -> dict[str, Any]:
        return {
            "op": EMPTY_THE_LABORATORY_OP,
            "p2_b4_08_version": int(effect.get("p2_b4_08_version", 1)),
            "_actor": str(effect.get("_actor") or getattr(context, "actor", "") or ""),
            "_source_ref": str(effect.get("_source_ref") or ""),
            "_stack_ref": str(effect.get("_stack_ref") or ""),
            "_x_value": int(effect.get("_x_value", 0) or 0),
        }

    def prepare(self, context: Any, effect: Mapping[str, Any], query: Any) -> SemanticChoicePreparation:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        x_value = int(effect.get("_x_value", 0) or 0)
        chosen = bool(effect.get("_sacrifices_chosen", False))
        if chosen:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_the_laboratory_ready"),
                continuation_effect=None,
            )

        if x_value <= 0:
            next_eff = self._base_effect(effect, context)
            next_eff["_sacrifice_refs"] = ()
            next_eff["_sacrifices_chosen"] = True
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="empty_the_laboratory_x_zero",
                    prepend_effects=(FrozenMap(next_eff),),
                ),
                continuation_effect=None,
            )

        zombies = controlled_zombies(query, actor)
        if not zombies:
            next_eff = self._base_effect(effect, context)
            next_eff["_sacrifice_refs"] = ()
            next_eff["_sacrifices_chosen"] = True
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="empty_the_laboratory_no_zombies",
                    prepend_effects=(FrozenMap(next_eff),),
                ),
                continuation_effect=None,
            )

        required = min(x_value, len(zombies))
        if len(zombies) == required:
            next_eff = self._base_effect(effect, context)
            next_eff["_sacrifice_refs"] = tuple(c.ref for c in zombies)
            next_eff["_sacrifices_chosen"] = True
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="empty_the_laboratory_auto_all_zombies",
                    prepend_effects=(FrozenMap(next_eff),),
                ),
                continuation_effect=None,
            )

        base = self._base_effect(effect, context)
        legal_refs = tuple(c.ref for c in zombies)
        request = SemanticChoiceRequest(
            prompt=f"{EMPTY_THE_LABORATORY_NAME}: Choose {required} Zombie(s) to sacrifice.",
            choice=ObjectChoice(
                field_name="sacrifice_zombies",
                legal_refs=legal_refs,
                zones=("battlefield",),
                visibility="public",
                minimum=required,
                maximum=required,
            ),
            public_context=FrozenMap(
                {
                    "card_name": EMPTY_THE_LABORATORY_NAME,
                    "actor": actor,
                    "required": required,
                    "x_value": x_value,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(base),
        )

    def complete(
        self,
        context: Any,
        effect: Mapping[str, Any],
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        x_value = int(effect.get("_x_value", 0) or 0)
        zombies = controlled_zombies(query, actor)
        legal_refs = {c.ref for c in zombies}
        required = min(max(0, x_value), len(zombies))

        raw_sel = response.get("sacrifice_zombies", ())
        if isinstance(raw_sel, str):
            selected = (raw_sel,) if raw_sel else ()
        elif isinstance(raw_sel, (list, tuple)):
            selected = tuple(str(r) for r in raw_sel if r)
        else:
            selected = ()
        if len(selected) != len(set(selected)):
            raise SemanticChoiceError(f"{EMPTY_THE_LABORATORY_NAME}: duplicate Zombie selections")
        if len(selected) != required:
            raise SemanticChoiceError(
                f"{EMPTY_THE_LABORATORY_NAME}: must choose exactly {required} Zombie(s), got {len(selected)}"
            )
        for ref in selected:
            if ref not in legal_refs:
                raise SemanticChoiceError(f"Illegal Zombie sacrifice for {EMPTY_THE_LABORATORY_NAME}: {ref!r}")

        base = self._base_effect(effect, context)
        base["_sacrifice_refs"] = selected
        base["_sacrifices_chosen"] = True
        return SemanticChoiceCompletion(
            prepend_effects=(FrozenMap(base),),
        )

    def build_intent(self, context: Any, effect: Mapping[str, Any], query: Any) -> EmptyTheLaboratoryIntent:
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        raw_refs = effect.get("_sacrifice_refs", ())
        refs = tuple(str(r) for r in raw_refs if r)
        return EmptyTheLaboratoryIntent(
            actor=actor,
            stack_ref=str(effect.get("_stack_ref") or ""),
            source_ref=str(effect.get("_source_ref") or ""),
            sacrifice_refs=refs,
            x_value=int(effect.get("_x_value", 0) or 0),
            reason=EMPTY_THE_LABORATORY_NAME,
        )


P2_B4_08_CHOICE_HANDLERS: tuple[Any, ...] = (
    DarkSalvationChoiceHandler(),
    EmptyTheLaboratoryChoiceHandler(),
)


# === p2_b5_26_choices ===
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
                optional=True,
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


# === p2_b7_40_choices ===
def _extract_mode(response: Any) -> str:
    if isinstance(response, str):
        norm = response.strip().lower()
        if norm in (INVOKE_THE_FIREMIND_MODE_DRAW, "draw", "0", "mode_0"):
            return INVOKE_THE_FIREMIND_MODE_DRAW
        if norm in (INVOKE_THE_FIREMIND_MODE_DAMAGE, "damage", "deal_damage", "1", "mode_1"):
            return INVOKE_THE_FIREMIND_MODE_DAMAGE
    if isinstance(response, Mapping):
        for key in ("mode", "value", "choice", "selected"):
            if key in response:
                return _extract_mode(response.get(key))
    raise SemanticChoiceError(
        f"Expected mode '{INVOKE_THE_FIREMIND_MODE_DRAW}' or "
        f"'{INVOKE_THE_FIREMIND_MODE_DAMAGE}', got {response!r}"
    )


def _extract_string(response: Any, field_name: str) -> str:
    if isinstance(response, str) and response.strip():
        return response.strip()
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "selected", "ref"):
            if key in response:
                val = response.get(key)
                if isinstance(val, str) and val.strip():
                    return val.strip()
    raise SemanticChoiceError(
        f"Expected nonempty string for '{field_name}', got {response!r}"
    )


def _extract_yes_no(response: Any, field_name: str, *, true_token: str) -> bool:
    if isinstance(response, bool):
        return response
    if isinstance(response, str):
        norm = response.strip().lower()
        if norm in (true_token, "yes", "true", "1", "pay", "gain"):
            return True
        if norm in ("decline", "no", "false", "0"):
            return False
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "selected"):
            if key in response:
                return _extract_yes_no(response.get(key), field_name, true_token=true_token)
    raise SemanticChoiceError(
        f"Expected '{true_token}'/'decline' choice for '{field_name}', got {response!r}"
    )


class InvokeTheFiremindChoiceHandler:
    handler_id: str = INVOKE_THE_FIREMIND_HANDLER_ID
    operation: str = INVOKE_THE_FIREMIND_OP
    capability: str = INVOKE_THE_FIREMIND_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3a",
        "CR 120.3",
        "CR 121.1",
        "CR 608.2",
        "CR 700.2",
    )
    capability_dependencies: tuple[str, ...] = (INVOKE_THE_FIREMIND_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        x_value = _resolve_x_value(effect, item)
        mode = _resolve_invoke_mode(effect, item)
        target_ref = _resolve_target_ref(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["x_value"] = x_value
        if target_ref:
            cont["target_ref"] = target_ref

        if mode is None:
            request = SemanticChoiceRequest(
                prompt=f"{INVOKE_THE_FIREMIND_NAME}: choose one mode (X={x_value}).",
                choice=ScalarChoice(
                    field_name="mode",
                    legal_values=(INVOKE_THE_FIREMIND_MODE_DRAW, INVOKE_THE_FIREMIND_MODE_DAMAGE),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": INVOKE_THE_FIREMIND_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "x_value": x_value,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(cont),
            )

        cont["mode"] = mode
        if mode == INVOKE_THE_FIREMIND_MODE_DRAW:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="resolve_invoke_the_firemind_draw"),
                continuation_effect=FrozenMap(cont),
            )

        if target_ref:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="resolve_invoke_the_firemind_damage"),
                continuation_effect=FrozenMap(cont),
            )

        legal_targets = _legal_any_targets(host_or_query)
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap(cont),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{INVOKE_THE_FIREMIND_NAME}: choose any target to deal "
                f"{x_value} damage to."
            ),
            choice=ScalarChoice(
                field_name="target_ref",
                legal_values=legal_targets,
            ),
            public_context=FrozenMap(
                {
                    "card_name": INVOKE_THE_FIREMIND_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "mode": mode,
                    "x_value": x_value,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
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
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        x_value = _resolve_x_value(effect, item)
        mode = _resolve_invoke_mode(effect, item)

        if mode is None:
            mode = _extract_mode(response)
            if mode == INVOKE_THE_FIREMIND_MODE_DAMAGE and not _resolve_target_ref(effect, item):
                cont = dict(effect)
                cont["controller"] = controller
                cont["source_ref"] = source_ref
                if source_object_id:
                    cont["source_object_id"] = source_object_id
                cont["x_value"] = x_value
                cont["mode"] = mode
                return SemanticChoiceCompletion(intents=(), prepend_effects=(FrozenMap(cont),))

        if mode == INVOKE_THE_FIREMIND_MODE_DRAW:
            intent_draw = InvokeTheFiremindDrawIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                x_value=x_value,
            )
            return SemanticChoiceCompletion(intents=(intent_draw,))

        target_ref = _resolve_target_ref(effect, item)
        if not target_ref and response is not None:
            target_ref = _extract_string(response, "target_ref")
        intent_dmg = InvokeTheFiremindDamageIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            x_value=x_value,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent_dmg,))


class SavraBlackSacrificeChoiceHandler:
    handler_id: str = SAVRA_BLACK_HANDLER_ID
    operation: str = SAVRA_BLACK_OP
    capability: str = SAVRA_BLACK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 119.4",
        "CR 603.10a",
        "CR 608.2",
        "CR 701.17a",
    )
    capability_dependencies: tuple[str, ...] = (SAVRA_BLACK_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        sac_card, sac_ref, fallback_colors = _extract_sacrificed_card_info(host_or_query, effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        if sac_ref:
            cont["sacrificed_ref"] = sac_ref
        if fallback_colors:
            cont["sacrificed_colors"] = fallback_colors

        if not _card_has_color(host_or_query, sac_card, "B", fallback_colors=fallback_colors):
            cont["not_black"] = True
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="sacrificed_creature_not_black"),
                continuation_effect=FrozenMap(cont),
            )

        state = _resolve_state(host_or_query)
        pstate = (getattr(state, "players", None) or {}).get(controller)
        current_life = int(getattr(pstate, "life", 0)) if pstate is not None else 0
        if current_life < SAVRA_BLACK_LIFE_COST:
            cont["insufficient_life"] = True
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="insufficient_life_to_pay"),
                continuation_effect=FrozenMap(cont),
            )

        if "pay_life" in effect:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="pay_life_preset"),
                continuation_effect=FrozenMap(cont),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{SAVRA_NAME}: you sacrificed a black creature. You may pay "
                f"{SAVRA_BLACK_LIFE_COST} life so each other player sacrifices a creature."
            ),
            choice=ScalarChoice(
                field_name="pay_life",
                legal_values=("pay", "decline"),
            ),
            public_context=FrozenMap(
                {
                    "card_name": SAVRA_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "sacrificed_ref": sac_ref,
                    "life_cost": SAVRA_BLACK_LIFE_COST,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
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
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        sac_ref = str(effect.get("sacrificed_ref") or "")

        if effect.get("not_black") or effect.get("insufficient_life"):
            pay_life = False
        elif response is None:
            pay_life = bool(effect.get("pay_life", False))
        else:
            pay_life = _extract_yes_no(response, "pay_life", true_token="pay")

        raw_opp_choices = None
        if isinstance(response, Mapping):
            raw_opp_choices = response.get("opponent_choices") or response.get("opponent_sacrifice_refs")
        if raw_opp_choices is None:
            raw_opp_choices = effect.get("opponent_choices") or effect.get("opponent_sacrifice_refs")
        opponent_choices = _normalize_opponent_choices(raw_opp_choices)

        intent = SavraBlackSacrificeIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            sacrificed_ref=sac_ref,
            pay_life=pay_life,
            opponent_choices=opponent_choices,
        )
        return SemanticChoiceCompletion(intents=(intent,))


class SavraGreenSacrificeChoiceHandler:
    handler_id: str = SAVRA_GREEN_HANDLER_ID
    operation: str = SAVRA_GREEN_OP
    capability: str = SAVRA_GREEN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 119.1",
        "CR 603.10a",
        "CR 608.2",
    )
    capability_dependencies: tuple[str, ...] = (SAVRA_GREEN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        sac_card, sac_ref, fallback_colors = _extract_sacrificed_card_info(host_or_query, effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        if sac_ref:
            cont["sacrificed_ref"] = sac_ref
        if fallback_colors:
            cont["sacrificed_colors"] = fallback_colors

        if not _card_has_color(host_or_query, sac_card, "G", fallback_colors=fallback_colors):
            cont["not_green"] = True
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="sacrificed_creature_not_green"),
                continuation_effect=FrozenMap(cont),
            )

        if "gain_life" in effect:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="gain_life_preset"),
                continuation_effect=FrozenMap(cont),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{SAVRA_NAME}: you sacrificed a green creature. You may gain "
                f"{SAVRA_GREEN_LIFE_GAIN} life."
            ),
            choice=ScalarChoice(
                field_name="gain_life",
                legal_values=("gain", "decline"),
            ),
            public_context=FrozenMap(
                {
                    "card_name": SAVRA_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "sacrificed_ref": sac_ref,
                    "life_gain": SAVRA_GREEN_LIFE_GAIN,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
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
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        sac_ref = str(effect.get("sacrificed_ref") or "")

        if effect.get("not_green"):
            gain_life = False
        elif response is None:
            gain_life = bool(effect.get("gain_life", False))
        else:
            gain_life = _extract_yes_no(response, "gain_life", true_token="gain")

        intent = SavraGreenSacrificeIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            sacrificed_ref=sac_ref,
            gain_life=gain_life,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B7_40_CHOICE_HANDLERS: tuple[Any, ...] = (
    InvokeTheFiremindChoiceHandler(),
    SavraBlackSacrificeChoiceHandler(),
    SavraGreenSacrificeChoiceHandler(),
)


__all__ = [
    "DarkSalvationChoiceHandler",
    "EmptyTheLaboratoryChoiceHandler",
    "P2_B4_08_CHOICE_HANDLERS",
]
