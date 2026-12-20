"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-224``
(``p2-b5-44``).

1. ``RazorRingsChoiceHandler`` — Deals 4 damage to target attacking or blocking
   creature; controller gains life equal to the excess damage dealt.
2. ``BumiBashChoiceHandler`` — Selects the mode for Bumi Bash.
3. ``BumiBashTargetChoiceHandler`` — Selects the legal target for the chosen
   Bumi Bash mode and emits ``BumiBashIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_44_runtime import (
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


def _extract_str(response: Any, *field_names: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        return str(response[0]) if response else ""
    if isinstance(response, Mapping):
        for key in field_names:
            if key in response:
                val = response[key]
                if val is None:
                    return ""
                if isinstance(val, (list, tuple)):
                    return str(val[0]) if val else ""
                return str(val)
        return ""
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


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
