"""Semantic choice handlers for Slavering Nulls (combat-damage-to-player
trigger with intervening-if Swamp check, optional controller decision, and
private damaged-player discard choice) and Arbalest Elite (target attacking or
blocking creature for 3 damage and one-shot skip-next-untap effect).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.swamp_combat_discard_and_attacker_blocker_burn_freeze import (
    ARBALEST_ELITE_CAPABILITY,
    ARBALEST_ELITE_DAMAGE,
    ARBALEST_ELITE_HANDLER_ID,
    ARBALEST_ELITE_NAME,
    ARBALEST_ELITE_OP,
    ArbalestEliteBurnFreezeIntent,
    SLAVERING_NULLS_CAPABILITY,
    SLAVERING_NULLS_HANDLER_ID,
    SLAVERING_NULLS_NAME,
    SLAVERING_NULLS_OP,
    SlaveringNullsCombatDiscardIntent,
    controller_controls_swamp,
    hand_refs_for,
    is_legal_attacking_or_blocking_creature,
    legal_attacking_or_blocking_creature_refs,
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
    shared_extract_str_01e289f5 as _extract_str,
)


# ---------------------------------------------------------------------------
# Slavering Nulls (triggered ability)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SlaveringNullsCombatDiscardChoiceHandler:
    handler_id: str = SLAVERING_NULLS_HANDLER_ID
    operation: str = SLAVERING_NULLS_OP
    capability: str = SLAVERING_NULLS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 305.6",
        "CR 510.2",
        "CR 603.2",
        "CR 603.4",
        "CR 701.8",
    )
    capability_dependencies: tuple[str, ...] = (SLAVERING_NULLS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        damaged_player = str(effect.get("damaged_player") or "")
        is_combat_damage = bool(effect.get("is_combat_damage", True))
        target_kind = str(effect.get("target_kind") or "player")
        swamp_at_trigger = bool(effect.get("swamp_controlled_at_trigger", True))

        # Trigger-time intervening-if guard (CR 603.4).
        if (
            not is_combat_damage
            or target_kind.lower() != "player"
            or not damaged_player
            or not swamp_at_trigger
        ):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="slavering_nulls_trigger_condition_not_met"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SlaveringNullsCombatDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        damaged_player=damaged_player,
                        may_discard=False,
                        discard_ref="",
                        is_combat_damage=is_combat_damage,
                        target_kind=target_kind,
                        swamp_controlled_at_trigger=swamp_at_trigger,
                    ),
                ),
            )

        # Resolution-time intervening-if recheck (CR 603.4).
        if not controller_controls_swamp(host_or_query, controller):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="slavering_nulls_no_swamp_on_resolution"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SlaveringNullsCombatDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        damaged_player=damaged_player,
                        may_discard=False,
                        discard_ref="",
                        is_combat_damage=is_combat_damage,
                        target_kind=target_kind,
                        swamp_controlled_at_trigger=swamp_at_trigger,
                    ),
                ),
            )

        # Phase 1: controller decides whether to have that player discard ("you may").
        if "may_discard" not in effect:
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{SLAVERING_NULLS_NAME}: Have {damaged_player} discard a card?"
                    ),
                    choice=ScalarChoice(
                        field_name="may_discard",
                        legal_values=("yes", "no"),
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card": SLAVERING_NULLS_NAME,
                            "controller": controller,
                            "source_ref": source_ref,
                            "damaged_player": damaged_player,
                            "phase": "may_discard",
                        }
                    ),
                ),
                continuation_effect=FrozenMap(
                    {
                        "op": SLAVERING_NULLS_OP,
                        "phase": "may_discard",
                        "controller": controller,
                        "source_ref": source_ref,
                        "damaged_player": damaged_player,
                        "is_combat_damage": is_combat_damage,
                        "target_kind": target_kind,
                        "swamp_controlled_at_trigger": swamp_at_trigger,
                    }
                ),
            )

        may_discard = bool(effect.get("may_discard"))
        if not may_discard:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="slavering_nulls_controller_declined"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SlaveringNullsCombatDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        damaged_player=damaged_player,
                        may_discard=False,
                        discard_ref="",
                        is_combat_damage=is_combat_damage,
                        target_kind=target_kind,
                        swamp_controlled_at_trigger=swamp_at_trigger,
                    ),
                ),
            )

        # Phase 2: damaged player privately chooses a card from their hand to discard.
        legal_hand = hand_refs_for(host_or_query, damaged_player)
        if not legal_hand:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="slavering_nulls_empty_hand"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    SlaveringNullsCombatDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        damaged_player=damaged_player,
                        may_discard=True,
                        discard_ref="",
                        is_combat_damage=is_combat_damage,
                        target_kind=target_kind,
                        swamp_controlled_at_trigger=swamp_at_trigger,
                    ),
                ),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{SLAVERING_NULLS_NAME}: {damaged_player}, choose a card to discard."
                ),
                choice=ObjectChoice(
                    field_name="discard_ref",
                    legal_refs=legal_hand,
                    zones=("hand",),
                    minimum=1,
                    maximum=1,
                    visibility="actor_private",
                ),
                public_context=FrozenMap(
                    {
                        "card": SLAVERING_NULLS_NAME,
                        "controller": controller,
                        "source_ref": source_ref,
                        "damaged_player": damaged_player,
                        "choosing_player": damaged_player,
                        "phase": "choose_discard",
                    }
                ),
            ),
            continuation_effect=FrozenMap(
                {
                    "op": SLAVERING_NULLS_OP,
                    "phase": "choose_discard",
                    "controller": controller,
                    "source_ref": source_ref,
                    "damaged_player": damaged_player,
                    "is_combat_damage": is_combat_damage,
                    "target_kind": target_kind,
                    "swamp_controlled_at_trigger": swamp_at_trigger,
                    "legal_hand_refs": legal_hand,
                }
            ),
        )

    def complete(
        self,
        continuation_effect: Mapping[str, Any],
        payload: Mapping[str, Any],
    ) -> SemanticChoiceCompletion:
        phase = str(continuation_effect.get("phase") or "")
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        damaged_player = str(continuation_effect.get("damaged_player") or "")
        is_combat_damage = bool(continuation_effect.get("is_combat_damage", True))
        target_kind = str(continuation_effect.get("target_kind") or "player")
        swamp_at_trigger = bool(
            continuation_effect.get("swamp_controlled_at_trigger", True)
        )

        if phase == "may_discard":
            choice_str = _extract_str(payload, "may_discard").lower()
            if choice_str not in ("yes", "no"):
                raise SemanticChoiceError(
                    f"{SLAVERING_NULLS_NAME}: may_discard must be 'yes' or 'no', "
                    f"got {choice_str!r}"
                )
            if choice_str == "no":
                return SemanticChoiceCompletion(
                    intents=(
                        SlaveringNullsCombatDiscardIntent(
                            controller=controller,
                            source_ref=source_ref,
                            damaged_player=damaged_player,
                            may_discard=False,
                            discard_ref="",
                            is_combat_damage=is_combat_damage,
                            target_kind=target_kind,
                            swamp_controlled_at_trigger=swamp_at_trigger,
                        ),
                    ),
                    prepend_effects=(),
                )
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": SLAVERING_NULLS_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "damaged_player": damaged_player,
                            "is_combat_damage": is_combat_damage,
                            "target_kind": target_kind,
                            "swamp_controlled_at_trigger": swamp_at_trigger,
                            "may_discard": True,
                        }
                    ),
                ),
            )

        if phase == "choose_discard":
            legal_hand = set(continuation_effect.get("legal_hand_refs") or ())
            chosen_ref = _extract_single_ref(payload, "discard_ref")
            if not chosen_ref:
                raise SemanticChoiceError(
                    f"{SLAVERING_NULLS_NAME}: discard_ref must not be empty"
                )
            if legal_hand and chosen_ref not in legal_hand:
                raise SemanticChoiceError(
                    f"{SLAVERING_NULLS_NAME}: illegal discard ref {chosen_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    SlaveringNullsCombatDiscardIntent(
                        controller=controller,
                        source_ref=source_ref,
                        damaged_player=damaged_player,
                        may_discard=True,
                        discard_ref=chosen_ref,
                        is_combat_damage=is_combat_damage,
                        target_kind=target_kind,
                        swamp_controlled_at_trigger=swamp_at_trigger,
                    ),
                ),
                prepend_effects=(),
            )

        raise SemanticChoiceError(
            f"{SLAVERING_NULLS_NAME}: unknown choice phase {phase!r}"
        )


# ---------------------------------------------------------------------------
# Arbalest Elite (activated ability)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ArbalestEliteBurnFreezeChoiceHandler:
    handler_id: str = ARBALEST_ELITE_HANDLER_ID
    operation: str = ARBALEST_ELITE_OP
    capability: str = ARBALEST_ELITE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 120.1",
        "CR 502.3",
        "CR 602.2",
        "CR 608.2b",
    )
    capability_dependencies: tuple[str, ...] = (ARBALEST_ELITE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        damage_amount = int(effect.get("damage_amount", ARBALEST_ELITE_DAMAGE))
        target_ref = str(effect.get("target_ref") or "")
        had_target = bool(effect.get("had_target", True))
        target_illegal = bool(effect.get("target_illegal", False))

        # If target was already locked on activation, validate on resolution (CR 608.2b).
        if target_ref or not had_target or target_illegal:
            is_illegal = (
                target_illegal
                or not had_target
                or not target_ref
                or not is_legal_attacking_or_blocking_creature(
                    host_or_query, target_ref
                )
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=(
                        "arbalest_elite_target_illegal_fizzle"
                        if is_illegal
                        else "arbalest_elite_target_locked"
                    )
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    ArbalestEliteBurnFreezeIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        damage_amount=damage_amount,
                        had_target=had_target,
                        target_illegal=is_illegal,
                    ),
                ),
            )

        # Otherwise prompt to choose target attacking or blocking creature.
        legal_targets = legal_attacking_or_blocking_creature_refs(host_or_query)
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="arbalest_elite_no_legal_combat_creature"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    ArbalestEliteBurnFreezeIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref="",
                        damage_amount=damage_amount,
                        had_target=False,
                        target_illegal=True,
                    ),
                ),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{ARBALEST_ELITE_NAME}: Choose target attacking or blocking "
                    f"creature to deal {damage_amount} damage to."
                ),
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal_targets,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                    visibility="public",
                ),
                public_context=FrozenMap(
                    {
                        "card": ARBALEST_ELITE_NAME,
                        "controller": controller,
                        "source_ref": source_ref,
                        "damage_amount": damage_amount,
                        "phase": "choose_target",
                    }
                ),
            ),
            continuation_effect=FrozenMap(
                {
                    "op": ARBALEST_ELITE_OP,
                    "phase": "choose_target",
                    "controller": controller,
                    "source_ref": source_ref,
                    "damage_amount": damage_amount,
                    "legal_target_refs": legal_targets,
                }
            ),
        )

    def complete(
        self,
        continuation_effect: Mapping[str, Any],
        payload: Mapping[str, Any],
    ) -> SemanticChoiceCompletion:
        phase = str(continuation_effect.get("phase") or "")
        if phase != "choose_target":
            raise SemanticChoiceError(
                f"{ARBALEST_ELITE_NAME}: unknown choice phase {phase!r}"
            )
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        damage_amount = int(
            continuation_effect.get("damage_amount", ARBALEST_ELITE_DAMAGE)
        )
        legal_targets = set(continuation_effect.get("legal_target_refs") or ())
        chosen_ref = _extract_single_ref(payload, "target_ref")
        if not chosen_ref:
            raise SemanticChoiceError(
                f"{ARBALEST_ELITE_NAME}: target_ref must not be empty"
            )
        if legal_targets and chosen_ref not in legal_targets:
            raise SemanticChoiceError(
                f"{ARBALEST_ELITE_NAME}: illegal target ref {chosen_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                ArbalestEliteBurnFreezeIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=chosen_ref,
                    damage_amount=damage_amount,
                    had_target=True,
                    target_illegal=False,
                ),
            ),
            prepend_effects=(),
        )


SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_CHOICE_HANDLERS: tuple[
    Any, ...
] = (
    SlaveringNullsCombatDiscardChoiceHandler(),
    ArbalestEliteBurnFreezeChoiceHandler(),
)

__all__: Sequence[str] = (
    "ArbalestEliteBurnFreezeChoiceHandler",
    "SWAMP_COMBAT_DISCARD_AND_ATTACKER_BLOCKER_BURN_FREEZE_CHOICE_HANDLERS",
    "SlaveringNullsCombatDiscardChoiceHandler",
)
