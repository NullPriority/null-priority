"""Consolidated P2 Stage B choices module: damage_removal_08_choices.

Bundles: p2_b5_44_choices, p2_b6_39_choices, p2_b7_25_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.damage_removal_08_runtime import (
    BUMI_BASH_CAPABILITY,
    BUMI_BASH_HANDLER_ID,
    BUMI_BASH_MODE_DAMAGE,
    BUMI_BASH_MODE_DESTROY,
    BUMI_BASH_MODES,
    BUMI_BASH_NAME,
    BUMI_BASH_OP,
    BUMI_BASH_TARGET_HANDLER_ID,
    BUMI_BASH_TARGET_OP,
    RAZOR_RINGS_CAPABILITY,
    RAZOR_RINGS_DAMAGE,
    RAZOR_RINGS_HANDLER_ID,
    RAZOR_RINGS_NAME,
    RAZOR_RINGS_OP,
    BumiBashIntent,
    RazorRingsIntent,
    _current_turn_sequence,
    count_controlled_lands,
    legal_bumi_bash_modes,
    legal_bumi_bash_targets,
    legal_razor_rings_targets,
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
from .semantic_choice_helpers_01 import shared_extract_str_01e289f5 as _extract_str
from ..semantic_runtime.damage_removal_fertilid_sunder_runtime import (
    FERTILIDS_FAVOR_CAPABILITY,
    FERTILIDS_FAVOR_COUNTERS_HANDLER_ID,
    FERTILIDS_FAVOR_COUNTERS_OP,
    FERTILIDS_FAVOR_HANDLER_ID,
    FERTILIDS_FAVOR_LAND_HANDLER_ID,
    FERTILIDS_FAVOR_LAND_OP,
    FERTILIDS_FAVOR_NAME,
    FERTILIDS_FAVOR_OP,
    OPTION_DECLINE,
    SUNDER_DESTROY_HANDLER_ID,
    SUNDER_DESTROY_OP,
    SUNDER_MODE_DESTROY,
    SUNDER_MODE_TRANSFORM,
    SUNDER_THE_GATEWAY_CAPABILITY,
    SUNDER_THE_GATEWAY_HANDLER_ID,
    SUNDER_THE_GATEWAY_NAME,
    SUNDER_THE_GATEWAY_OP,
    SUNDER_TRANSFORM_HANDLER_ID,
    SUNDER_TRANSFORM_OP,
    FertilidsFavorIntent,
    SunderDestroyAndIncubateIntent,
    SunderIncubateIntent,
    SunderTransformIntent,
    legal_artifacts_or_creatures,
    legal_basic_lands_in_library,
    legal_in_game_players,
    legal_incubator_tokens,
    legal_sunder_destroy_targets,
    legal_sunder_modes,
)
from ..semantic_runtime.damage_removal_flames_homing_runtime import (
    FLAMES_OF_THE_RAZE_BOAR_CAPABILITY,
    FLAMES_OF_THE_RAZE_BOAR_HANDLER_ID,
    FLAMES_OF_THE_RAZE_BOAR_NAME,
    FLAMES_OF_THE_RAZE_BOAR_OP,
    HOMING_LIGHTNING_CAPABILITY,
    HOMING_LIGHTNING_HANDLER_ID,
    HOMING_LIGHTNING_NAME,
    HOMING_LIGHTNING_OP,
    FlamesOfTheRazeBoarResolveIntent,
    HomingLightningResolveIntent,
    _legal_creature_refs,
    _legal_opponent_creature_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# === p2_b5_44_choices ===
def _validate_bumi_bash_mode(value: str) -> str:
    normalized = value.strip().lower()
    if normalized not in BUMI_BASH_MODES:
        raise SemanticChoiceError(
            f"Illegal mode for {BUMI_BASH_NAME}: {value!r} "
            f"(expected one of {', '.join(BUMI_BASH_MODES)})"
        )
    return normalized


def _bumi_bash_target_followup(
    *,
    actor: str,
    source_ref: str,
    mode: str,
    target_ref: str | None = None,
) -> dict[str, Any]:
    followup: dict[str, Any] = {
        "op": BUMI_BASH_TARGET_OP,
        "p2_b5_44_version": 1,
        "_actor": actor,
        "_source_ref": source_ref,
        "mode": mode,
    }
    if target_ref is not None:
        followup["target_ref"] = target_ref
    return followup


# ---------------------------------------------------------------------------
# 1. Razor Rings — deal 4 damage to attacking/blocking creature, gain excess
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RazorRingsChoiceHandler:
    operation: str = RAZOR_RINGS_OP
    handler_id: str = RAZOR_RINGS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.damage_attacker_or_blocker_gain_excess_life"
    rule_references: tuple[str, ...] = ("115.1", "119.3", "120.3e", "120.4a", "608.2")
    capability_dependencies: tuple[str, ...] = (RAZOR_RINGS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_44_version",
        "_actor",
        "_source_ref",
        "damage",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "damage",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.marked_damage",
        "players.life",
    )
    replay_fixture: str = "razor_rings_resolve"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_44_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_44_version for {RAZOR_RINGS_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        damage = int(effect.get("damage", RAZOR_RINGS_DAMAGE))
        turn_seq = _current_turn_sequence(context)
        legal = legal_razor_rings_targets(context)

        if "target_ref" in effect:
            target_ref = _extract_str(effect, "target_ref")
            if target_ref and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {RAZOR_RINGS_NAME}: {target_ref}"
                )
            intent = RazorRingsIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                damage=damage,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": RAZOR_RINGS_OP,
                        "p2_b5_44_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "damage": damage,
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
            intent = RazorRingsIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref="",
                damage=damage,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": RAZOR_RINGS_OP,
                        "p2_b5_44_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "damage": damage,
                        "target_ref": "",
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
                f"Choose target attacking or blocking creature to deal {damage} damage "
                f"({RAZOR_RINGS_NAME})."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                optional=False,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": RAZOR_RINGS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "damage": damage,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": RAZOR_RINGS_OP,
                    "p2_b5_44_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "damage": damage,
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
        if effect.get("p2_b5_44_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_44_version for {RAZOR_RINGS_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        damage = int(effect.get("damage", RAZOR_RINGS_DAMAGE))
        turn_seq = _current_turn_sequence(context)
        legal = legal_razor_rings_targets(context)

        target_ref = _extract_str(response, "target_ref", "selected_refs", "refs")
        if not target_ref or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {RAZOR_RINGS_NAME}: {target_ref}"
            )
        intent = RazorRingsIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            damage=damage,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Bumi Bash — choose mode
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BumiBashChoiceHandler:
    operation: str = BUMI_BASH_OP
    handler_id: str = BUMI_BASH_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_land_count_damage_or_destroy_land_creature_nonbasic"
    rule_references: tuple[str, ...] = (
        "115.1",
        "120.3e",
        "205.4a",
        "608.2",
        "700.2",
        "701.7",
    )
    capability_dependencies: tuple[str, ...] = (BUMI_BASH_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_44_version",
        "_actor",
        "_source_ref",
        "mode",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_modes",
        "controlled_lands",
    )
    mutation_path: tuple[str, ...] = (
        "cards.marked_damage",
        "players.zones.battlefield",
        "players.zones.graveyard",
    )
    replay_fixture: str = "bumi_bash_select_mode"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_44_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_44_version for {BUMI_BASH_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        available_modes = legal_bumi_bash_modes(context)
        land_count = count_controlled_lands(context, actor)

        if "mode" in effect:
            mode = _validate_bumi_bash_mode(_extract_str(effect, "mode"))
            legal_targets = legal_bumi_bash_targets(context, mode)
            if "target_ref" in effect:
                target_ref = _extract_str(effect, "target_ref")
                if target_ref and target_ref not in legal_targets:
                    raise SemanticChoiceError(
                        f"Illegal target for {BUMI_BASH_NAME} ({mode}): {target_ref}"
                    )
                intent = BumiBashIntent(
                    actor=actor,
                    source_ref=source_ref,
                    mode=mode,
                    target_ref=target_ref,
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(
                        {
                            "op": BUMI_BASH_OP,
                            "p2_b5_44_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "mode": mode,
                            "target_ref": target_ref,
                        }
                    ),
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="presupplied_mode_and_target",
                        prepend_effects=(),
                    ),
                )
            followup = _bumi_bash_target_followup(
                actor=actor,
                source_ref=source_ref,
                mode=mode,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": BUMI_BASH_OP,
                        "p2_b5_44_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "mode": mode,
                    }
                ),
                auto_continue=AutoContinue(
                    reason="presupplied_mode",
                    prepend_effects=(followup,),
                ),
            )

        if not available_modes:
            intent = BumiBashIntent(
                actor=actor,
                source_ref=source_ref,
                mode="",
                target_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": BUMI_BASH_OP,
                        "p2_b5_44_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_modes",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose a mode for {BUMI_BASH_NAME}.",
            choice=ScalarChoice(
                field_name="mode",
                value_type="str",
                legal_values=available_modes,
            ),
            public_context=FrozenMap(
                {
                    "card_name": BUMI_BASH_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_modes": available_modes,
                    "controlled_lands": land_count,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": BUMI_BASH_OP,
                    "p2_b5_44_version": 1,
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
        if effect.get("p2_b5_44_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_44_version for {BUMI_BASH_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        available_modes = legal_bumi_bash_modes(context)

        mode = _validate_bumi_bash_mode(_extract_str(response, "mode", "value"))
        if mode not in available_modes:
            raise SemanticChoiceError(
                f"Mode {mode!r} has no legal targets for {BUMI_BASH_NAME}"
            )

        if isinstance(response, Mapping) and "target_ref" in response:
            target_ref = _extract_str(response, "target_ref")
            legal_targets = legal_bumi_bash_targets(context, mode)
            if not target_ref or target_ref not in legal_targets:
                raise SemanticChoiceError(
                    f"Illegal target for {BUMI_BASH_NAME} ({mode}): {target_ref}"
                )
            intent = BumiBashIntent(
                actor=actor,
                source_ref=source_ref,
                mode=mode,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        followup = _bumi_bash_target_followup(
            actor=actor,
            source_ref=source_ref,
            mode=mode,
        )
        return SemanticChoiceCompletion(intents=(), prepend_effects=(followup,))


# ---------------------------------------------------------------------------
# 3. Bumi Bash — choose target for selected mode
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BumiBashTargetChoiceHandler:
    operation: str = BUMI_BASH_TARGET_OP
    handler_id: str = BUMI_BASH_TARGET_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_land_count_damage_or_destroy_land_creature_nonbasic"
    rule_references: tuple[str, ...] = ("115.1", "120.3e", "205.4a", "608.2", "701.7")
    capability_dependencies: tuple[str, ...] = (BUMI_BASH_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_44_version",
        "_actor",
        "_source_ref",
        "mode",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "mode",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.marked_damage",
        "players.zones.battlefield",
        "players.zones.graveyard",
    )
    replay_fixture: str = "bumi_bash_select_target"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_44_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_44_version for {BUMI_BASH_NAME} (target)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        mode = _validate_bumi_bash_mode(_extract_str(effect, "mode"))
        turn_seq = _current_turn_sequence(context)
        legal = legal_bumi_bash_targets(context, mode)

        if "target_ref" in effect:
            target_ref = _extract_str(effect, "target_ref")
            if target_ref and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {BUMI_BASH_NAME} ({mode}): {target_ref}"
                )
            intent = BumiBashIntent(
                actor=actor,
                source_ref=source_ref,
                mode=mode,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": BUMI_BASH_TARGET_OP,
                        "p2_b5_44_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "mode": mode,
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
            intent = BumiBashIntent(
                actor=actor,
                source_ref=source_ref,
                mode=mode,
                target_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": BUMI_BASH_TARGET_OP,
                        "p2_b5_44_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "mode": mode,
                        "target_ref": "",
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        if mode == BUMI_BASH_MODE_DAMAGE:
            land_count = count_controlled_lands(context, actor)
            prompt = (
                f"Choose target creature to deal {land_count} damage ({BUMI_BASH_NAME})."
            )
        else:
            prompt = (
                f"Choose target land creature or nonbasic land to destroy ({BUMI_BASH_NAME})."
            )

        request = SemanticChoiceRequest(
            prompt=prompt,
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                optional=False,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": BUMI_BASH_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "mode": mode,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": BUMI_BASH_TARGET_OP,
                    "p2_b5_44_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "mode": mode,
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
        if effect.get("p2_b5_44_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_44_version for {BUMI_BASH_NAME} (target)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        mode = _validate_bumi_bash_mode(_extract_str(effect, "mode"))
        turn_seq = _current_turn_sequence(context)
        legal = legal_bumi_bash_targets(context, mode)

        target_ref = _extract_str(response, "target_ref", "selected_refs", "refs")
        if not target_ref or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {BUMI_BASH_NAME} ({mode}): {target_ref}"
            )
        intent = BumiBashIntent(
            actor=actor,
            source_ref=source_ref,
            mode=mode,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_44_CHOICE_HANDLERS = (
    RazorRingsChoiceHandler(),
    BumiBashChoiceHandler(),
    BumiBashTargetChoiceHandler(),
)


# === p2_b6_39_choices ===
def _extract_single_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_player",
            "counter_target_ref",
            "land_ref",
            "target_ref",
            "incubator_ref",
            "mode",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-value response: {type(response).__name__}")


@dataclass(frozen=True)
class FertilidsFavorChoiceHandler:
    handler_id: str = FERTILIDS_FAVOR_HANDLER_ID
    operation: str = FERTILIDS_FAVOR_OP
    capability: str = FERTILIDS_FAVOR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2", "CR 701.19", "CR 701.20")
    capability_dependencies: tuple[str, ...] = (FERTILIDS_FAVOR_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        players = legal_in_game_players(host_or_query)
        if not players:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_in_game_players"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{FERTILIDS_FAVOR_NAME}: Choose target player to search their library for a basic land card.",
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=players,
            ),
            public_context=FrozenMap(
                {
                    "card_name": FERTILIDS_FAVOR_NAME,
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
        target_player = _extract_single_value(response, "target_player")
        legal = set(legal_in_game_players(host_or_query))
        if target_player not in legal:
            raise SemanticChoiceError(f"Illegal target player for Fertilid's Favor: {target_player}")

        counter_targets = legal_artifacts_or_creatures(host_or_query)
        if counter_targets:
            next_effect = FrozenMap(
                {
                    "op": FERTILIDS_FAVOR_COUNTERS_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_player": target_player,
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        lands = legal_basic_lands_in_library(host_or_query, target_player)
        if lands:
            next_effect = FrozenMap(
                {
                    "op": FERTILIDS_FAVOR_LAND_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_player": target_player,
                    "counter_target_ref": "",
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        intent = FertilidsFavorIntent(
            controller=controller,
            source_ref=source_ref,
            target_player=target_player,
            land_ref="",
            counter_target_ref="",
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class FertilidsFavorCountersChoiceHandler:
    handler_id: str = FERTILIDS_FAVOR_COUNTERS_HANDLER_ID
    operation: str = FERTILIDS_FAVOR_COUNTERS_OP
    capability: str = FERTILIDS_FAVOR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1a", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (FERTILIDS_FAVOR_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_player = str(effect.get("target_player") or "")
        targets = legal_artifacts_or_creatures(host_or_query)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_artifact_or_creature"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{FERTILIDS_FAVOR_NAME}: Put two +1/+1 counters on up to one target artifact or creature.",
            choice=ScalarChoice(
                field_name="counter_target_ref",
                legal_values=(OPTION_DECLINE, *targets),
            ),
            public_context=FrozenMap(
                {
                    "card_name": FERTILIDS_FAVOR_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_player": target_player,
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
        target_player = str(effect.get("target_player") or "")
        chosen = _extract_single_value(response, "counter_target_ref")
        if chosen == OPTION_DECLINE or chosen == "":
            counter_target_ref = ""
        else:
            legal = set(legal_artifacts_or_creatures(host_or_query))
            if chosen not in legal:
                raise SemanticChoiceError(f"Illegal counter target for Fertilid's Favor: {chosen}")
            counter_target_ref = chosen

        lands = legal_basic_lands_in_library(host_or_query, target_player)
        if lands:
            next_effect = FrozenMap(
                {
                    "op": FERTILIDS_FAVOR_LAND_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_player": target_player,
                    "counter_target_ref": counter_target_ref,
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        intent = FertilidsFavorIntent(
            controller=controller,
            source_ref=source_ref,
            target_player=target_player,
            land_ref="",
            counter_target_ref=counter_target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class FertilidsFavorLandChoiceHandler:
    handler_id: str = FERTILIDS_FAVOR_LAND_HANDLER_ID
    operation: str = FERTILIDS_FAVOR_LAND_OP
    capability: str = FERTILIDS_FAVOR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.19", "CR 701.20")
    capability_dependencies: tuple[str, ...] = (FERTILIDS_FAVOR_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_player = str(effect.get("target_player") or "")
        counter_target_ref = str(effect.get("counter_target_ref") or "")
        lands = legal_basic_lands_in_library(host_or_query, target_player)
        if not lands:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_basic_land_in_library"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{FERTILIDS_FAVOR_NAME}: Choose a basic land card from {target_player}'s library (or fail to find).",
            choice=ScalarChoice(
                field_name="land_ref",
                legal_values=(OPTION_DECLINE, *lands),
            ),
            public_context=FrozenMap(
                {
                    "card_name": FERTILIDS_FAVOR_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_player": target_player,
                    "counter_target_ref": counter_target_ref,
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
        target_player = str(effect.get("target_player") or "")
        counter_target_ref = str(effect.get("counter_target_ref") or "")
        chosen = _extract_single_value(response, "land_ref")
        if chosen == OPTION_DECLINE or chosen == "":
            land_ref = ""
        else:
            legal = set(legal_basic_lands_in_library(host_or_query, target_player))
            if chosen not in legal:
                raise SemanticChoiceError(f"Illegal basic land selection for Fertilid's Favor: {chosen}")
            land_ref = chosen
        intent = FertilidsFavorIntent(
            controller=controller,
            source_ref=source_ref,
            target_player=target_player,
            land_ref=land_ref,
            counter_target_ref=counter_target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class SunderTheGatewayChoiceHandler:
    handler_id: str = SUNDER_THE_GATEWAY_HANDLER_ID
    operation: str = SUNDER_THE_GATEWAY_OP
    capability: str = SUNDER_THE_GATEWAY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 700.2", "CR 701.7", "CR 701.28", "CR 701.51")
    capability_dependencies: tuple[str, ...] = (SUNDER_THE_GATEWAY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        modes = legal_sunder_modes(host_or_query, controller)
        request = SemanticChoiceRequest(
            prompt=f"{SUNDER_THE_GATEWAY_NAME}: Choose one mode.",
            choice=ScalarChoice(
                field_name="mode",
                legal_values=modes,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SUNDER_THE_GATEWAY_NAME,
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
        mode = _extract_single_value(response, "mode")
        legal = set(legal_sunder_modes(host_or_query, controller))
        if mode not in legal:
            raise SemanticChoiceError(f"Illegal mode for Sunder the Gateway: {mode}")

        if mode == SUNDER_MODE_DESTROY:
            next_effect = FrozenMap(
                {
                    "op": SUNDER_DESTROY_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        incubate_intent = SunderIncubateIntent(
            controller=controller,
            source_ref=source_ref,
            incubate_amount=2,
        )
        transform_effect = FrozenMap(
            {
                "op": SUNDER_TRANSFORM_OP,
                "controller": controller,
                "source_ref": source_ref,
            }
        )
        return SemanticChoiceCompletion(
            intents=(incubate_intent,),
            prepend_effects=(transform_effect,),
        )


@dataclass(frozen=True)
class SunderDestroyChoiceHandler:
    handler_id: str = SUNDER_DESTROY_HANDLER_ID
    operation: str = SUNDER_DESTROY_OP
    capability: str = SUNDER_THE_GATEWAY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2b", "CR 701.7", "CR 701.51")
    capability_dependencies: tuple[str, ...] = (SUNDER_THE_GATEWAY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        targets = legal_sunder_destroy_targets(host_or_query, controller)
        if not targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_destroy_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{SUNDER_THE_GATEWAY_NAME}: Destroy target nontoken artifact or enchantment an opponent controls.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=targets,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                controller_relation="opponent",
            ),
            public_context=FrozenMap(
                {
                    "card_name": SUNDER_THE_GATEWAY_NAME,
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
        target_ref = _extract_single_value(response, "target_ref")
        legal = set(legal_sunder_destroy_targets(host_or_query, controller))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal destroy target for Sunder the Gateway: {target_ref}")
        intent = SunderDestroyAndIncubateIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
            incubate_amount=2,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True)
class SunderTransformChoiceHandler:
    handler_id: str = SUNDER_TRANSFORM_HANDLER_ID
    operation: str = SUNDER_TRANSFORM_OP
    capability: str = SUNDER_THE_GATEWAY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.28", "CR 701.51")
    capability_dependencies: tuple[str, ...] = (SUNDER_THE_GATEWAY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        incubators = legal_incubator_tokens(host_or_query, controller)
        if not incubators:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_untransformed_incubator_token"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{SUNDER_THE_GATEWAY_NAME}: Transform an Incubator token you control.",
            choice=ObjectChoice(
                field_name="incubator_ref",
                legal_refs=incubators,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": SUNDER_THE_GATEWAY_NAME,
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
        incubator_ref = _extract_single_value(response, "incubator_ref")
        legal = set(legal_incubator_tokens(host_or_query, controller))
        if incubator_ref not in legal:
            raise SemanticChoiceError(f"Illegal Incubator token for Sunder the Gateway: {incubator_ref}")
        intent = SunderTransformIntent(
            controller=controller,
            source_ref=source_ref,
            incubator_ref=incubator_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B6_39_CHOICE_HANDLERS: tuple[Any, ...] = (
    FertilidsFavorChoiceHandler(),
    FertilidsFavorCountersChoiceHandler(),
    FertilidsFavorLandChoiceHandler(),
    SunderTheGatewayChoiceHandler(),
    SunderDestroyChoiceHandler(),
    SunderTransformChoiceHandler(),
)


# === p2_b7_25_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        if len(response) != 1 or not isinstance(response[0], str):
            raise SemanticChoiceError(
                f"Expected single ref for '{field_name}', got {response!r}"
            )
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice"):
            if key in response:
                return _extract_single_ref(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected single ref response for '{field_name}', got {type(response).__name__}"
    )


class FlamesOfTheRazeBoarChoiceHandler:
    handler_id: str = FLAMES_OF_THE_RAZE_BOAR_HANDLER_ID
    operation: str = FLAMES_OF_THE_RAZE_BOAR_OP
    capability: str = FLAMES_OF_THE_RAZE_BOAR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1a", "CR 120.3", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (FLAMES_OF_THE_RAZE_BOAR_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = _legal_opponent_creature_refs(host_or_query, controller)
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref

        prebound = effect.get("target_ref")
        if isinstance(prebound, str) and prebound and prebound in legal_refs:
            cont["target_ref"] = prebound
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_prebound"),
                continuation_effect=FrozenMap(cont),
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target_creature"),
                continuation_effect=FrozenMap(cont),
            )

        request = SemanticChoiceRequest(
            prompt=f"{FLAMES_OF_THE_RAZE_BOAR_NAME}: choose target creature an opponent controls.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": FLAMES_OF_THE_RAZE_BOAR_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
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
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        if request is None:
            target_ref = str(effect.get("target_ref") or "")
            return SemanticChoiceCompletion(
                intents=(
                    FlamesOfTheRazeBoarResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                    ),
                ),
                prepend_effects=(),
            )
        legal_refs = tuple(request.choice.legal_refs)
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target ref for {FLAMES_OF_THE_RAZE_BOAR_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                FlamesOfTheRazeBoarResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
            prepend_effects=(),
        )


class HomingLightningChoiceHandler:
    handler_id: str = HOMING_LIGHTNING_HANDLER_ID
    operation: str = HOMING_LIGHTNING_OP
    capability: str = HOMING_LIGHTNING_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1a", "CR 120.3", "CR 201.2", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (HOMING_LIGHTNING_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = _legal_creature_refs(host_or_query, controller)
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref

        prebound = effect.get("target_ref")
        if isinstance(prebound, str) and prebound and prebound in legal_refs:
            cont["target_ref"] = prebound
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_prebound"),
                continuation_effect=FrozenMap(cont),
            )

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target_creature"),
                continuation_effect=FrozenMap(cont),
            )

        request = SemanticChoiceRequest(
            prompt=f"{HOMING_LIGHTNING_NAME}: choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": HOMING_LIGHTNING_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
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
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        if request is None:
            target_ref = str(effect.get("target_ref") or "")
            return SemanticChoiceCompletion(
                intents=(
                    HomingLightningResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                    ),
                ),
                prepend_effects=(),
            )
        legal_refs = tuple(request.choice.legal_refs)
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target ref for {HOMING_LIGHTNING_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                HomingLightningResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
            prepend_effects=(),
        )


P2_B7_25_CHOICE_HANDLERS: tuple[Any, ...] = (
    FlamesOfTheRazeBoarChoiceHandler(),
    HomingLightningChoiceHandler(),
)
