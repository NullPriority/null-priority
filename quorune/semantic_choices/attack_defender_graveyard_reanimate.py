"""Semantic choice handler for attack-triggered reanimation from the defending
player's graveyard (Rakshasa Debaser).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.attack_defender_graveyard_reanimate import (
    ATTACK_DEFENDER_GY_REANIMATE_CAPABILITY,
    ATTACK_DEFENDER_GY_REANIMATE_HANDLER_ID,
    ATTACK_DEFENDER_GY_REANIMATE_OP,
    RAKSHASA_DEBASER_NAME,
    AttackDefenderGraveyardReanimateIntent,
    card_zone_change_counter,
    is_legal_defender_graveyard_creature_target,
    legal_defender_graveyard_creature_targets,
    legal_opponent_seats,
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


def _optional_int(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


@dataclass(frozen=True)
class AttackDefenderGraveyardReanimateChoiceHandler:
    handler_id: str = ATTACK_DEFENDER_GY_REANIMATE_HANDLER_ID
    operation: str = ATTACK_DEFENDER_GY_REANIMATE_OP
    capability: str = ATTACK_DEFENDER_GY_REANIMATE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1d",
        "CR 400.7",
        "CR 508.1",
        "CR 508.4",
        "CR 603.2",
        "CR 608.2b",
        "CR 608.2h",
        "CR 800.4a",
    )
    capability_dependencies: tuple[str, ...] = (
        ATTACK_DEFENDER_GY_REANIMATE_CAPABILITY,
    )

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
        defending_player = str(effect.get("defending_player") or "")
        target_ref = str(effect.get("target_card_ref") or "")
        target_zcc = _optional_int(effect.get("target_zone_change_counter"))
        had_target = bool(effect.get("had_target", True))
        target_illegal = bool(effect.get("target_illegal", False))
        turn_sequence = _optional_int(effect.get("turn_sequence"))
        combat_id = str(effect.get("combat_id") or "")

        if not had_target or target_illegal:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="attack_defender_gy_reanimate_target_illegal"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    AttackDefenderGraveyardReanimateIntent(
                        controller=controller,
                        source_ref=source_ref,
                        defending_player=defending_player,
                        target_card_ref=target_ref,
                        target_zone_change_counter=target_zcc,
                        had_target=had_target,
                        target_illegal=True,
                        turn_sequence=turn_sequence,
                        combat_id=combat_id,
                    ),
                ),
            )

        # Step 1: bind defending player if not already supplied.
        if not defending_player:
            opponents = legal_opponent_seats(host_or_query, controller)
            if not opponents:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(
                        reason="attack_defender_gy_reanimate_no_defending_player"
                    ),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        AttackDefenderGraveyardReanimateIntent(
                            controller=controller,
                            source_ref=source_ref,
                            defending_player="",
                            target_card_ref="",
                            had_target=False,
                            target_illegal=True,
                            turn_sequence=turn_sequence,
                            combat_id=combat_id,
                        ),
                    ),
                )
            if len(opponents) == 1:
                defending_player = opponents[0]
            else:
                continuation = {
                    "op": ATTACK_DEFENDER_GY_REANIMATE_OP,
                    "phase": "choose_defending_player",
                    "controller": controller,
                    "source_ref": source_ref,
                    "legal_opponents": opponents,
                    "turn_sequence": turn_sequence,
                    "combat_id": combat_id,
                }
                request = SemanticChoiceRequest(
                    prompt=(
                        f"{RAKSHASA_DEBASER_NAME}: Choose the defending player "
                        "for this attack trigger."
                    ),
                    choice=ScalarChoice(
                        field_name="defending_player",
                        legal_values=opponents,
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "controller": controller,
                            "source_ref": source_ref,
                            "phase": "choose_defending_player",
                        }
                    ),
                )
                return SemanticChoicePreparation(
                    request=request,
                    auto_continue=None,
                    continuation_effect=FrozenMap(continuation),
                    preparation_intents=(),
                )

        # Step 2: if target is already bound, revalidate legality (CR 400.7/608.2b).
        if target_ref:
            still_legal = is_legal_defender_graveyard_creature_target(
                host_or_query,
                controller=controller,
                defending_player=defending_player,
                target_ref=target_ref,
                expected_zone_change_counter=target_zcc,
            )
            if not still_legal:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(
                        reason="attack_defender_gy_reanimate_target_no_longer_legal"
                    ),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        AttackDefenderGraveyardReanimateIntent(
                            controller=controller,
                            source_ref=source_ref,
                            defending_player=defending_player,
                            target_card_ref=target_ref,
                            target_zone_change_counter=target_zcc,
                            had_target=had_target,
                            target_illegal=True,
                            turn_sequence=turn_sequence,
                            combat_id=combat_id,
                        ),
                    ),
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="attack_defender_gy_reanimate_target_bound"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    AttackDefenderGraveyardReanimateIntent(
                        controller=controller,
                        source_ref=source_ref,
                        defending_player=defending_player,
                        target_card_ref=target_ref,
                        target_zone_change_counter=target_zcc,
                        had_target=True,
                        target_illegal=False,
                        turn_sequence=turn_sequence,
                        combat_id=combat_id,
                    ),
                ),
            )

        return self._prepare_target_choice(
            host_or_query, controller=controller, source_ref=source_ref,
            defending_player=defending_player, turn_sequence=turn_sequence,
            combat_id=combat_id,
        )

    @staticmethod
    def _prepare_target_choice(
        host_or_query: Any, *, controller: str, source_ref: str,
        defending_player: str, turn_sequence: int | None, combat_id: str,
    ) -> SemanticChoicePreparation:
        # Step 3: choose target creature card in defending player's graveyard.
        legal_refs = legal_defender_graveyard_creature_targets(
            host_or_query,
            controller=controller,
            defending_player=defending_player,
        )
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="attack_defender_gy_reanimate_no_legal_target"
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    AttackDefenderGraveyardReanimateIntent(
                        controller=controller,
                        source_ref=source_ref,
                        defending_player=defending_player,
                        target_card_ref="",
                        had_target=False,
                        target_illegal=True,
                        turn_sequence=turn_sequence,
                        combat_id=combat_id,
                    ),
                ),
            )

        continuation = {
            "op": ATTACK_DEFENDER_GY_REANIMATE_OP,
            "phase": "choose_target_card",
            "controller": controller,
            "source_ref": source_ref,
            "defending_player": defending_player,
            "legal_refs": legal_refs,
            "turn_sequence": turn_sequence,
            "combat_id": combat_id,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{RAKSHASA_DEBASER_NAME}: Choose target creature card in "
                f"{defending_player}'s graveyard to put onto the battlefield "
                "under your control."
            ),
            choice=ObjectChoice(
                field_name="target_card_ref",
                legal_refs=legal_refs,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "defending_player": defending_player,
                    "phase": "choose_target_card",
                }
            ),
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
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        phase = str(continuation_effect.get("phase") or "")
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        turn_sequence = _optional_int(continuation_effect.get("turn_sequence"))
        combat_id = str(continuation_effect.get("combat_id") or "")

        if phase == "choose_defending_player":
            legal_opponents = tuple(
                str(p) for p in (continuation_effect.get("legal_opponents") or ())
            )
            chosen_player = _extract_str(response, "defending_player")
            if chosen_player not in legal_opponents:
                raise SemanticChoiceError(
                    f"{RAKSHASA_DEBASER_NAME}: illegal defending player {chosen_player!r}"
                )
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": ATTACK_DEFENDER_GY_REANIMATE_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "defending_player": chosen_player,
                            "turn_sequence": turn_sequence,
                            "combat_id": combat_id,
                        }
                    ),
                ),
            )

        if phase == "choose_target_card":
            defending_player = str(continuation_effect.get("defending_player") or "")
            legal_refs = tuple(
                str(r) for r in (continuation_effect.get("legal_refs") or ())
            )
            chosen_ref = _extract_single_ref(response, "target_card_ref")
            if chosen_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{RAKSHASA_DEBASER_NAME}: illegal target card ref {chosen_ref!r}"
                )
            zcc = card_zone_change_counter(host_or_query, chosen_ref)
            return SemanticChoiceCompletion(
                intents=(
                    AttackDefenderGraveyardReanimateIntent(
                        controller=controller,
                        source_ref=source_ref,
                        defending_player=defending_player,
                        target_card_ref=chosen_ref,
                        target_zone_change_counter=zcc,
                        had_target=True,
                        target_illegal=False,
                        turn_sequence=turn_sequence,
                        combat_id=combat_id,
                    ),
                ),
            )

        raise SemanticChoiceError(
            f"{RAKSHASA_DEBASER_NAME}: unknown continuation phase {phase!r}"
        )


ATTACK_DEFENDER_GY_REANIMATE_CHOICE_HANDLERS: tuple[Any, ...] = (
    AttackDefenderGraveyardReanimateChoiceHandler(),
)


def register_attack_defender_graveyard_reanimate_choices(registry: Any) -> None:
    """Register attack-defender-graveyard-reanimate choice handler."""
    for handler in ATTACK_DEFENDER_GY_REANIMATE_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "ATTACK_DEFENDER_GY_REANIMATE_CHOICE_HANDLERS",
    "AttackDefenderGraveyardReanimateChoiceHandler",
    "register_attack_defender_graveyard_reanimate_choices",
)
