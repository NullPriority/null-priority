"""Semantic choice handlers for Morgue Burst (choose target creature card from
your graveyard and any target for power-based damage) and Restore the Peace
(untargeted mass bounce of creatures that dealt damage this turn).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.graveyard_regrow_power_burn_and_combat_mass_bounce import (
    MORGUE_BURST_CAPABILITY,
    MORGUE_BURST_HANDLER_ID,
    MORGUE_BURST_NAME,
    MORGUE_BURST_OP,
    MorgueBurstIntent,
    RESTORE_THE_PEACE_CAPABILITY,
    RESTORE_THE_PEACE_HANDLER_ID,
    RESTORE_THE_PEACE_NAME,
    RESTORE_THE_PEACE_OP,
    RestoreThePeaceIntent,
    legal_morgue_burst_creature_targets,
    legal_morgue_burst_damage_targets,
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
from .semantic_choice_helpers_01 import (
    shared_extract_single_ref_da9b516e as _extract_single_ref,
)


def _extract_scalar_token(response: Any, field_name: str) -> str:
    if response is None:
        return ""
    if isinstance(response, Mapping):
        raw = response.get(field_name)
    else:
        raw = response
    if raw is None:
        return ""
    token = str(raw).strip()
    if not token:
        raise SemanticChoiceError(
            f"{MORGUE_BURST_NAME}: empty {field_name} selection"
        )
    return token


@dataclass(frozen=True)
class MorgueBurstChoiceHandler:
    handler_id: str = MORGUE_BURST_HANDLER_ID
    operation: str = MORGUE_BURST_OP
    capability: str = MORGUE_BURST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 120.3a",
        "CR 120.3e",
        "CR 404.1",
        "CR 608.2b",
        "CR 608.2h",
    )
    capability_dependencies: tuple[str, ...] = (MORGUE_BURST_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        creature_refs = legal_morgue_burst_creature_targets(host_or_query, controller)
        damage_targets = legal_morgue_burst_damage_targets(host_or_query, controller)
        creature_set = frozenset(creature_refs)
        damage_target_set = frozenset(damage_targets)

        stage = str(effect.get("stage") or "").strip()

        # Stage 2: creature target already chosen; prompt for any target.
        if stage == "damage_target" or (
            "creature_ref" in effect and "damage_target_ref" not in effect
        ):
            chosen_creature = str(effect.get("creature_ref") or "").strip()
            if not chosen_creature or chosen_creature not in creature_set:
                raise SemanticChoiceError(
                    f"{MORGUE_BURST_NAME}: illegal creature target {chosen_creature!r}"
                )
            if not damage_targets:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="morgue_burst_no_damage_targets"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        MorgueBurstIntent(
                            controller=controller,
                            source_ref=source_ref,
                            creature_ref=chosen_creature,
                            damage_target_ref="",
                        ),
                    ),
                )
            continuation = {
                "op": MORGUE_BURST_OP,
                "stage": "damage_target",
                "controller": controller,
                "source_ref": source_ref,
                "creature_ref": chosen_creature,
                "damage_targets": damage_targets,
            }
            request = SemanticChoiceRequest(
                prompt=(
                    f"{MORGUE_BURST_NAME}: Choose any target to deal damage equal "
                    f"to {chosen_creature}'s power."
                ),
                choice=ScalarChoice(
                    field_name="damage_target_ref",
                    legal_values=damage_targets,
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "controller": controller,
                        "source_ref": source_ref,
                        "creature_ref": chosen_creature,
                        "damage_targets": damage_targets,
                    }
                ),
                simultaneous_actors=(controller,),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
            )

        # Explicit full target specification: validate and auto-continue.
        if "creature_ref" in effect and "damage_target_ref" in effect:
            explicit_creature = str(effect.get("creature_ref") or "").strip()
            explicit_damage = str(effect.get("damage_target_ref") or "").strip()
            if explicit_creature and explicit_creature not in creature_set:
                raise SemanticChoiceError(
                    f"{MORGUE_BURST_NAME}: illegal creature target {explicit_creature!r}"
                )
            if explicit_damage and explicit_damage not in damage_target_set:
                raise SemanticChoiceError(
                    f"{MORGUE_BURST_NAME}: illegal damage target {explicit_damage!r}"
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="morgue_burst_explicit_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    MorgueBurstIntent(
                        controller=controller,
                        source_ref=source_ref,
                        creature_ref=explicit_creature,
                        damage_target_ref=explicit_damage,
                    ),
                ),
            )

        # No legal creature cards in controller's graveyard -> fizzle intent.
        if not creature_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="morgue_burst_no_legal_creatures"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    MorgueBurstIntent(
                        controller=controller,
                        source_ref=source_ref,
                        creature_ref="",
                        damage_target_ref="",
                    ),
                ),
            )

        # Stage 1: prompt for target creature card in controller's graveyard.
        preset_damage = str(effect.get("damage_target_ref") or "").strip()
        if preset_damage and preset_damage not in damage_target_set:
            raise SemanticChoiceError(
                f"{MORGUE_BURST_NAME}: illegal damage target {preset_damage!r}"
            )
        continuation = {
            "op": MORGUE_BURST_OP,
            "stage": "creature",
            "controller": controller,
            "source_ref": source_ref,
            "creature_refs": creature_refs,
            "damage_target_ref": preset_damage,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{MORGUE_BURST_NAME}: Choose target creature card in your "
                f"graveyard to return to your hand."
            ),
            choice=ObjectChoice(
                field_name="creature_ref",
                legal_refs=creature_refs,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "creature_refs": creature_refs,
                }
            ),
            simultaneous_actors=(controller,),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(
            continuation_effect.get("controller")
            or getattr(item, "controller", "")
            or ""
        )
        source_ref = str(
            continuation_effect.get("source_ref") or getattr(item, "ref", "") or ""
        )
        stage = str(continuation_effect.get("stage") or "creature").strip()

        if stage == "damage_target":
            chosen_creature = str(continuation_effect.get("creature_ref") or "").strip()
            allowed_damage = frozenset(
                str(t) for t in (continuation_effect.get("damage_targets") or ())
            )
            chosen_damage = _extract_scalar_token(response, "damage_target_ref")
            if chosen_damage not in allowed_damage:
                raise SemanticChoiceError(
                    f"{MORGUE_BURST_NAME}: illegal damage target {chosen_damage!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    MorgueBurstIntent(
                        controller=controller,
                        source_ref=source_ref,
                        creature_ref=chosen_creature,
                        damage_target_ref=chosen_damage,
                    ),
                ),
                prepend_effects=(),
                repeat_effect=None,
            )

        allowed_creatures = frozenset(
            str(r) for r in (continuation_effect.get("creature_refs") or ())
        )
        chosen_creature = _extract_single_ref(response, "creature_ref")
        if chosen_creature not in allowed_creatures:
            raise SemanticChoiceError(
                f"{MORGUE_BURST_NAME}: illegal creature target {chosen_creature!r}"
            )
        preset_damage = str(continuation_effect.get("damage_target_ref") or "").strip()
        if preset_damage:
            return SemanticChoiceCompletion(
                intents=(
                    MorgueBurstIntent(
                        controller=controller,
                        source_ref=source_ref,
                        creature_ref=chosen_creature,
                        damage_target_ref=preset_damage,
                    ),
                ),
                prepend_effects=(),
                repeat_effect=None,
            )

        next_effect = FrozenMap(
            {
                "op": MORGUE_BURST_OP,
                "stage": "damage_target",
                "controller": controller,
                "source_ref": source_ref,
                "creature_ref": chosen_creature,
            }
        )
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(next_effect,),
            repeat_effect=None,
        )


@dataclass(frozen=True)
class RestoreThePeaceChoiceHandler:
    handler_id: str = RESTORE_THE_PEACE_HANDLER_ID
    operation: str = RESTORE_THE_PEACE_OP
    capability: str = RESTORE_THE_PEACE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 400.7",
        "CR 510.2",
        "CR 701.1",
    )
    capability_dependencies: tuple[str, ...] = (RESTORE_THE_PEACE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="restore_the_peace_no_targets"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                RestoreThePeaceIntent(
                    controller=controller,
                    source_ref=source_ref,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            f"{RESTORE_THE_PEACE_NAME} has no interactive choice to complete"
        )


GRAVEYARD_REGROW_POWER_BURN_AND_COMBAT_MASS_BOUNCE_CHOICE_HANDLERS: tuple[
    Any, ...
] = (
    MorgueBurstChoiceHandler(),
    RestoreThePeaceChoiceHandler(),
)


def register_graveyard_regrow_power_burn_and_combat_mass_bounce_choices(
    registry: Any,
) -> None:
    """Register Morgue Burst and Restore the Peace choice handlers."""
    for handler in GRAVEYARD_REGROW_POWER_BURN_AND_COMBAT_MASS_BOUNCE_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "GRAVEYARD_REGROW_POWER_BURN_AND_COMBAT_MASS_BOUNCE_CHOICE_HANDLERS",
    "MorgueBurstChoiceHandler",
    "RestoreThePeaceChoiceHandler",
    "register_graveyard_regrow_power_burn_and_combat_mass_bounce_choices",
)
