"""Semantic choice handlers for Mark for Death (target creature an opponent
controls blocks this turn if able; untap it; other creatures that player
controls can't block this turn) and Structural Collapse (target player
sacrifices an artifact and a land of their choice; deals 2 damage to that
player).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.opponent_cant_block_and_artifact_land_sacrifice_burn import (
    MARK_FOR_DEATH_CAPABILITY,
    MARK_FOR_DEATH_HANDLER_ID,
    MARK_FOR_DEATH_NAME,
    MARK_FOR_DEATH_OP,
    STRUCTURAL_COLLAPSE_CAPABILITY,
    STRUCTURAL_COLLAPSE_DAMAGE,
    STRUCTURAL_COLLAPSE_HANDLER_ID,
    STRUCTURAL_COLLAPSE_NAME,
    STRUCTURAL_COLLAPSE_OP,
    MarkForDeathIntent,
    StructuralCollapseIntent,
    eligible_artifact_refs_for_distinct_pair,
    is_valid_sacrifice_selection,
    legal_opponent_creature_refs,
    legal_target_player_seats,
    player_controlled_artifact_and_land_refs,
    sacrifice_plan_for,
)
from .model import (
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
    automatic_preparation,
    choice_source_binding,
    intent_completion,
)
from .response_extraction import (
    shared_extract_single_ref_refs_choices as _extract_single_ref,
    shared_extract_str_01e289f5 as _extract_str,
    shared_optional_int as _optional_int,
)




# ---------------------------------------------------------------------------
# Mark for Death
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MarkForDeathChoiceHandler:
    handler_id: str = MARK_FOR_DEATH_HANDLER_ID
    operation: str = MARK_FOR_DEATH_OP
    capability: str = MARK_FOR_DEATH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 101.2",
        "CR 115.1a",
        "CR 509.1b",
        "CR 509.1c",
        "CR 509.1d",
        "CR 509.1e",
        "CR 514.2",
        "CR 608.2b",
    )
    capability_dependencies: tuple[str, ...] = (MARK_FOR_DEATH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller, source_ref = choice_source_binding(effect, item)
        turn_seq = _optional_int(effect.get("turn_sequence"))
        legal_refs = legal_opponent_creature_refs(host_or_query, controller)

        explicit_target = str(effect.get("target_ref") or "")
        if not explicit_target:
            targets = getattr(item, "targets", ()) or ()
            if targets:
                explicit_target = str(targets[0])

        if explicit_target:
            return automatic_preparation(
                reason="mark_for_death_explicit_target",
                intent=MarkForDeathIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=explicit_target,
                    turn_sequence=turn_seq,
                ),
            )

        if not legal_refs:
            return automatic_preparation(
                reason="mark_for_death_no_legal_targets",
                intent=MarkForDeathIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref="",
                    turn_sequence=turn_seq,
                ),
            )

        continuation: dict[str, Any] = {
            "op": MARK_FOR_DEATH_OP,
            "controller": controller,
            "source_ref": source_ref,
            "legal_refs": legal_refs,
            "turn_sequence": turn_seq,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{MARK_FOR_DEATH_NAME}: Choose target creature an opponent controls. "
                "It blocks this turn if able and untaps; other creatures that player "
                "controls can't block this turn."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_refs,
                zones=("battlefield",),
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
            simultaneous_actors=(controller,),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        legal_refs = tuple(
            str(r) for r in (continuation_effect.get("legal_refs") or ()) if str(r)
        )
        turn_seq = _optional_int(continuation_effect.get("turn_sequence"))

        chosen = _extract_single_ref(response, "target_ref")
        if not chosen or chosen not in legal_refs:
            raise SemanticChoiceError(
                f"{MARK_FOR_DEATH_NAME}: illegal target creature {chosen!r}"
            )

        return intent_completion(
            intent=MarkForDeathIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=chosen,
                turn_sequence=turn_seq,
            ),
        )


# ---------------------------------------------------------------------------
# Structural Collapse
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class StructuralCollapseChoiceHandler:
    handler_id: str = STRUCTURAL_COLLAPSE_HANDLER_ID
    operation: str = STRUCTURAL_COLLAPSE_OP
    capability: str = STRUCTURAL_COLLAPSE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 120.1",
        "CR 120.3a",
        "CR 608.2b",
        "CR 608.2c",
        "CR 609.3",
        "CR 701.17a",
        "CR 701.21a",
        "CR 702.11b",
        "CR 702.11c",
    )
    capability_dependencies: tuple[str, ...] = (STRUCTURAL_COLLAPSE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller, source_ref = choice_source_binding(effect, item)
        turn_seq = _optional_int(effect.get("turn_sequence"))
        damage_amount = int(effect.get("damage_amount", STRUCTURAL_COLLAPSE_DAMAGE))
        stage = str(effect.get("stage") or "")

        target_player = str(effect.get("target_player") or "")
        if not target_player:
            targets = getattr(item, "targets", ()) or ()
            if targets:
                target_player = str(targets[0])

        # Stage 1: choose target player if not yet selected.
        if not target_player:
            return self._prepare_target_player(
                host_or_query, controller, source_ref, damage_amount, turn_seq
            )

        # Stage 2: target player is known; determine sacrifice plan per Ruling 70306.
        artifact_refs, land_refs = player_controlled_artifact_and_land_refs(
            host_or_query, target_player
        )
        plan = sacrifice_plan_for(artifact_refs, land_refs)

        explicit_artifact = str(effect.get("artifact_ref") or "")
        explicit_land = str(effect.get("land_ref") or "")

        # Fully explicit choice passed in.
        if (
            ("artifact_ref" in effect and "land_ref" in effect)
            or (explicit_artifact and explicit_land)
        ):
            if not is_valid_sacrifice_selection(
                explicit_artifact, explicit_land, artifact_refs, land_refs
            ):
                raise SemanticChoiceError(
                    f"{STRUCTURAL_COLLAPSE_NAME}: illegal explicit sacrifice selection "
                    f"(artifact_ref={explicit_artifact!r}, land_ref={explicit_land!r}) "
                    f"for plan={plan!r}"
                )
            return automatic_preparation(
                reason="structural_collapse_explicit_sacrifices",
                intent=StructuralCollapseIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                    artifact_ref=explicit_artifact,
                    land_ref=explicit_land,
                    damage_amount=damage_amount,
                    turn_sequence=turn_seq,
                ),
            )

        # Ruling 70305: controls neither artifact nor land -> still deals 2 damage.
        if plan == "none":
            return automatic_preparation(
                reason="structural_collapse_no_permanents",
                intent=StructuralCollapseIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                    artifact_ref="",
                    land_ref="",
                    damage_amount=damage_amount,
                    turn_sequence=turn_seq,
                ),
            )

        # Ruling 70306: single artifact land is the only artifact AND the only land.
        if plan == "single_shared":
            only_ref = next(iter(set(artifact_refs) & set(land_refs)))
            return automatic_preparation(
                reason="structural_collapse_single_artifact_land",
                intent=StructuralCollapseIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                    artifact_ref=only_ref,
                    land_ref="",
                    damage_amount=damage_amount,
                    turn_sequence=turn_seq,
                ),
            )

        if plan == "artifact_only":
            return self._prepare_single_type_sacrifice(
                kind="artifact",
                explicit_ref=explicit_artifact,
                legal_refs=artifact_refs,
                controller=controller,
                source_ref=source_ref,
                target_player=target_player,
                plan=plan,
                damage_amount=damage_amount,
                turn_seq=turn_seq,
            )

        if plan == "land_only":
            return self._prepare_single_type_sacrifice(
                kind="land",
                explicit_ref=explicit_land,
                legal_refs=land_refs,
                controller=controller,
                source_ref=source_ref,
                target_player=target_player,
                plan=plan,
                damage_amount=damage_amount,
                turn_seq=turn_seq,
            )

        return self._prepare_distinct_pair(
            stage=stage,
            explicit_artifact=explicit_artifact,
            artifact_refs=artifact_refs,
            land_refs=land_refs,
            controller=controller,
            source_ref=source_ref,
            target_player=target_player,
            plan=plan,
            damage_amount=damage_amount,
            turn_seq=turn_seq,
        )

    def _prepare_target_player(
        self,
        host_or_query: Any,
        controller: str,
        source_ref: str,
        damage_amount: int,
        turn_seq: int | None,
    ) -> SemanticChoicePreparation:
        legal_players = legal_target_player_seats(host_or_query, controller)
        if not legal_players:
            raise SemanticChoiceError(
                f"{STRUCTURAL_COLLAPSE_NAME}: no legal target players available"
            )
        continuation = {
            "op": STRUCTURAL_COLLAPSE_OP,
            "stage": "target_player",
            "controller": controller,
            "source_ref": source_ref,
            "legal_players": legal_players,
            "damage_amount": damage_amount,
            "turn_sequence": turn_seq,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{STRUCTURAL_COLLAPSE_NAME}: Choose target player. That player "
                "sacrifices an artifact and a land of their choice, and "
                f"{STRUCTURAL_COLLAPSE_NAME} deals {damage_amount} damage to them."
            ),
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=legal_players,
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "damage_amount": damage_amount,
                }
            ),
            simultaneous_actors=(controller,),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def _prepare_single_type_sacrifice(
        self,
        *,
        kind: str,
        explicit_ref: str,
        legal_refs: tuple[str, ...],
        controller: str,
        source_ref: str,
        target_player: str,
        plan: str,
        damage_amount: int,
        turn_seq: int | None,
    ) -> SemanticChoicePreparation:
        is_artifact = kind == "artifact"
        field_name = "artifact_ref" if is_artifact else "land_ref"
        if explicit_ref:
            if explicit_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{STRUCTURAL_COLLAPSE_NAME}: illegal {kind} {explicit_ref!r}"
                )
            return automatic_preparation(
                reason=f"structural_collapse_explicit_{kind}",
                intent=StructuralCollapseIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                    artifact_ref=explicit_ref if is_artifact else "",
                    land_ref="" if is_artifact else explicit_ref,
                    damage_amount=damage_amount,
                    turn_sequence=turn_seq,
                ),
            )
        prompt = (
            f"{STRUCTURAL_COLLAPSE_NAME}: Choose an artifact you control to sacrifice."
            if is_artifact
            else f"{STRUCTURAL_COLLAPSE_NAME}: Choose a land you control to sacrifice."
        )
        continuation = {
            "op": STRUCTURAL_COLLAPSE_OP,
            "stage": f"{kind}_only",
            "controller": controller,
            "source_ref": source_ref,
            "target_player": target_player,
            "legal_refs": legal_refs,
            "damage_amount": damage_amount,
            "turn_sequence": turn_seq,
        }
        request = SemanticChoiceRequest(
            prompt=prompt,
            choice=ObjectChoice(
                field_name=field_name,
                legal_refs=legal_refs,
                zones=("battlefield",),
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "target_player": target_player,
                    "plan": plan,
                }
            ),
            simultaneous_actors=(target_player,),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def _prepare_distinct_pair(
        self,
        *,
        stage: str,
        explicit_artifact: str,
        artifact_refs: tuple[str, ...],
        land_refs: tuple[str, ...],
        controller: str,
        source_ref: str,
        target_player: str,
        plan: str,
        damage_amount: int,
        turn_seq: int | None,
    ) -> SemanticChoicePreparation:
        # plan == "distinct_pair": enforce distinct choices even with artifact lands.
        if stage == "land" and explicit_artifact:
            legal_lands = tuple(l for l in land_refs if l != explicit_artifact)
            if not legal_lands:
                raise SemanticChoiceError(
                    f"{STRUCTURAL_COLLAPSE_NAME}: chosen artifact {explicit_artifact!r} "
                    "leaves no distinct land to sacrifice"
                )
            continuation = {
                "op": STRUCTURAL_COLLAPSE_OP,
                "stage": "land",
                "controller": controller,
                "source_ref": source_ref,
                "target_player": target_player,
                "artifact_ref": explicit_artifact,
                "legal_refs": legal_lands,
                "damage_amount": damage_amount,
                "turn_sequence": turn_seq,
            }
            request = SemanticChoiceRequest(
                prompt=(
                    f"{STRUCTURAL_COLLAPSE_NAME}: Choose a different land you control "
                    "to sacrifice."
                ),
                choice=ObjectChoice(
                    field_name="land_ref",
                    legal_refs=legal_lands,
                    zones=("battlefield",),
                ),
                public_context=FrozenMap(
                    {
                        "controller": controller,
                        "target_player": target_player,
                        "chosen_artifact_ref": explicit_artifact,
                        "plan": plan,
                    }
                ),
                simultaneous_actors=(target_player,),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(continuation),
            )

        # Default substage for distinct_pair: choose an artifact that leaves >= 1 distinct land.
        eligible_artifacts = eligible_artifact_refs_for_distinct_pair(
            artifact_refs, land_refs
        )
        if not eligible_artifacts:
            raise SemanticChoiceError(
                f"{STRUCTURAL_COLLAPSE_NAME}: no eligible artifact leaves a distinct land"
            )
        continuation = {
            "op": STRUCTURAL_COLLAPSE_OP,
            "stage": "artifact",
            "controller": controller,
            "source_ref": source_ref,
            "target_player": target_player,
            "legal_refs": eligible_artifacts,
            "damage_amount": damage_amount,
            "turn_sequence": turn_seq,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{STRUCTURAL_COLLAPSE_NAME}: Choose an artifact you control to sacrifice "
                "(must allow sacrificing a different land)."
            ),
            choice=ObjectChoice(
                field_name="artifact_ref",
                legal_refs=eligible_artifacts,
                zones=("battlefield",),
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "target_player": target_player,
                    "plan": plan,
                }
            ),
            simultaneous_actors=(target_player,),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        stage = str(continuation_effect.get("stage") or "")
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        damage_amount = int(
            continuation_effect.get("damage_amount", STRUCTURAL_COLLAPSE_DAMAGE)
        )
        turn_seq = _optional_int(continuation_effect.get("turn_sequence"))

        if stage == "target_player":
            legal_players = tuple(
                str(p) for p in (continuation_effect.get("legal_players") or ()) if str(p)
            )
            chosen_player = _extract_str(response, "target_player", "value", "choice")
            if not chosen_player or chosen_player not in legal_players:
                raise SemanticChoiceError(
                    f"{STRUCTURAL_COLLAPSE_NAME}: illegal target player {chosen_player!r}"
                )
            next_effect = FrozenMap(
                {
                    "op": STRUCTURAL_COLLAPSE_OP,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_player": chosen_player,
                    "damage_amount": damage_amount,
                    "turn_sequence": turn_seq,
                }
            )
            return SemanticChoiceCompletion(
                prepend_effects=(next_effect,),
            )

        target_player = str(continuation_effect.get("target_player") or "")
        legal_refs = tuple(
            str(r) for r in (continuation_effect.get("legal_refs") or ()) if str(r)
        )

        if stage == "artifact_only":
            chosen_artifact = _extract_single_ref(response, "artifact_ref")
            if not chosen_artifact or chosen_artifact not in legal_refs:
                raise SemanticChoiceError(
                    f"{STRUCTURAL_COLLAPSE_NAME}: illegal artifact choice {chosen_artifact!r}"
                )
            return intent_completion(
                intent=StructuralCollapseIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                    artifact_ref=chosen_artifact,
                    land_ref="",
                    damage_amount=damage_amount,
                    turn_sequence=turn_seq,
                ),
            )

        if stage == "land_only":
            chosen_land = _extract_single_ref(response, "land_ref")
            if not chosen_land or chosen_land not in legal_refs:
                raise SemanticChoiceError(
                    f"{STRUCTURAL_COLLAPSE_NAME}: illegal land choice {chosen_land!r}"
                )
            return intent_completion(
                intent=StructuralCollapseIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                    artifact_ref="",
                    land_ref=chosen_land,
                    damage_amount=damage_amount,
                    turn_sequence=turn_seq,
                ),
            )

        if stage == "artifact":
            chosen_artifact = _extract_single_ref(response, "artifact_ref")
            if not chosen_artifact or chosen_artifact not in legal_refs:
                raise SemanticChoiceError(
                    f"{STRUCTURAL_COLLAPSE_NAME}: illegal artifact choice {chosen_artifact!r}"
                )
            next_effect = FrozenMap(
                {
                    "op": STRUCTURAL_COLLAPSE_OP,
                    "stage": "land",
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_player": target_player,
                    "artifact_ref": chosen_artifact,
                    "damage_amount": damage_amount,
                    "turn_sequence": turn_seq,
                }
            )
            return SemanticChoiceCompletion(
                prepend_effects=(next_effect,),
            )

        if stage == "land":
            chosen_artifact = str(continuation_effect.get("artifact_ref") or "")
            chosen_land = _extract_single_ref(response, "land_ref")
            if (
                not chosen_land
                or chosen_land not in legal_refs
                or chosen_land == chosen_artifact
            ):
                raise SemanticChoiceError(
                    f"{STRUCTURAL_COLLAPSE_NAME}: illegal land choice {chosen_land!r} "
                    f"(must be distinct from artifact {chosen_artifact!r})"
                )
            return intent_completion(
                intent=StructuralCollapseIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                    artifact_ref=chosen_artifact,
                    land_ref=chosen_land,
                    damage_amount=damage_amount,
                    turn_sequence=turn_seq,
                ),
            )

        raise SemanticChoiceError(
            f"{STRUCTURAL_COLLAPSE_NAME}: unexpected stage {stage!r}"
        )


OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_CHOICE_HANDLERS: tuple[Any, ...] = (
    MarkForDeathChoiceHandler(),
    StructuralCollapseChoiceHandler(),
)

__all__ = [
    "OPPONENT_CANT_BLOCK_AND_ARTIFACT_LAND_SACRIFICE_BURN_CHOICE_HANDLERS",
    "MarkForDeathChoiceHandler",
    "StructuralCollapseChoiceHandler",
]
