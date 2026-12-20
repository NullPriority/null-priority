"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-201``
(``p2-b5-21``).

1. ``HulkSmashChoiceHandler`` — Instant with ``Teamwork 4``. If cast using
   teamwork, chooses both modes (destroy target noncreature artifact AND bite
   damage). Otherwise chooses one mode.
2. ``JessicaJonesImpulseChoiceHandler`` — Activated ability ``{T}, Put a stun
   counter on Jessica Jones: Exile the top X cards of your library, where X is
   Jessica Jones's power. You may play those cards this turn.``
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_21_runtime import (
    HULK_SMASH_CAPABILITY,
    HULK_SMASH_HANDLER_ID,
    HULK_SMASH_MODE_BITE_DAMAGE,
    HULK_SMASH_MODE_BOTH,
    HULK_SMASH_MODE_DESTROY_ARTIFACT,
    HULK_SMASH_NAME,
    HULK_SMASH_OP,
    HULK_SMASH_SINGLE_MODES,
    JESSICA_JONES_CAPABILITY,
    JESSICA_JONES_HANDLER_ID,
    JESSICA_JONES_NAME,
    JESSICA_JONES_OP,
    HulkSmashIntent,
    JessicaJonesImpulseIntent,
    _current_turn_sequence,
    _normalize_hulk_smash_mode,
    legal_hulk_smash_artifact_targets,
    legal_hulk_smash_opponent_creatures,
    legal_hulk_smash_source_creatures,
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


def _extract_single_ref(response: Any, field_name: str = "target_ref") -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, (list, tuple)):
        for item in response:
            val = _extract_single_ref(item, field_name)
            if val:
                return val
        return ""
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "selected_ref",
            "chosen_ref",
            "ref",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
        for key in ("target_refs", "selected_refs", "chosen_refs", "refs"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
        if response.get("decline") is True or response.get("skip") is True:
            return ""
        return ""
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


# ---------------------------------------------------------------------------
# 1. HULK SMASH!
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HulkSmashChoiceHandler:
    operation: str = HULK_SMASH_OP
    handler_id: str = HULK_SMASH_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.teamwork_modal_destroy_artifact_or_bite"
    face_names: frozenset[str] = frozenset({HULK_SMASH_NAME})
    rule_references: tuple[str, ...] = (
        "115.1",
        "118.8",
        "120.3",
        "601.2b",
        "601.2h",
        "608.2b",
        "700.2",
        "701.7a",
    )
    capability_dependencies: tuple[str, ...] = (HULK_SMASH_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_21_version",
        "_actor",
        "_source_ref",
        "teamwork_used",
        "mode",
        "artifact_target_ref",
        "source_creature_ref",
        "target_creature_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "teamwork_used",
        "mode",
        "legal_modes",
        "legal_artifacts",
        "legal_source_creatures",
        "legal_opponent_creatures",
    )
    mutation_path: tuple[str, ...] = (
        "cards.zone",
        "cards.marked_damage",
        "cards.tapped",
    )
    replay_fixture: str = "hulk_smash_teamwork_modal_removal"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_201",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_21_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_21_version for HULK SMASH!"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        teamwork_used = bool(effect.get("teamwork_used", False))
        turn_seq = _current_turn_sequence(context)

        legal_artifacts = legal_hulk_smash_artifact_targets(context, actor)
        legal_src = legal_hulk_smash_source_creatures(context, actor)
        legal_opp = legal_hulk_smash_opponent_creatures(context, actor)

        mode = HULK_SMASH_MODE_BOTH if teamwork_used else _normalize_hulk_smash_mode(effect.get("mode"))

        if not mode:
            choice = ScalarChoice(
                field_name="mode",
                legal_values=HULK_SMASH_SINGLE_MODES,
                nonempty=True,
            )
            request = SemanticChoiceRequest(
                prompt=f"Choose a mode for {HULK_SMASH_NAME}.",
                choice=choice,
                public_context=FrozenMap(
                    {
                        "card_name": HULK_SMASH_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "teamwork_used": teamwork_used,
                        "legal_modes": HULK_SMASH_SINGLE_MODES,
                        "legal_artifacts": legal_artifacts,
                        "legal_source_creatures": legal_src,
                        "legal_opponent_creatures": legal_opp,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": HULK_SMASH_OP,
                        "p2_b5_21_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "teamwork_used": teamwork_used,
                    }
                ),
                auto_continue=None,
            )

        need_artifact = mode in (HULK_SMASH_MODE_DESTROY_ARTIFACT, HULK_SMASH_MODE_BOTH)
        need_bite = mode in (HULK_SMASH_MODE_BITE_DAMAGE, HULK_SMASH_MODE_BOTH)

        artifact_ref = str(effect.get("artifact_target_ref") or "")
        src_ref = str(effect.get("source_creature_ref") or "")
        opp_ref = str(effect.get("target_creature_ref") or "")

        if artifact_ref and artifact_ref not in legal_artifacts:
            raise SemanticChoiceError(
                f"Illegal noncreature artifact target for {HULK_SMASH_NAME}: {artifact_ref}"
            )
        if src_ref and src_ref not in legal_src:
            raise SemanticChoiceError(
                f"Illegal source creature for {HULK_SMASH_NAME}: {src_ref}"
            )
        if opp_ref and opp_ref not in legal_opp:
            raise SemanticChoiceError(
                f"Illegal opponent creature target for {HULK_SMASH_NAME}: {opp_ref}"
            )

        if need_artifact and not artifact_ref and legal_artifacts:
            request = SemanticChoiceRequest(
                prompt=f"Choose target noncreature artifact to destroy for {HULK_SMASH_NAME}.",
                choice=ObjectChoice(
                    field_name="artifact_target_ref",
                    legal_refs=legal_artifacts,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                    distinct=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": HULK_SMASH_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "teamwork_used": teamwork_used,
                        "mode": mode,
                        "legal_artifacts": legal_artifacts,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": HULK_SMASH_OP,
                        "p2_b5_21_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "teamwork_used": teamwork_used,
                        "mode": mode,
                        "source_creature_ref": src_ref,
                        "target_creature_ref": opp_ref,
                    }
                ),
                auto_continue=None,
            )

        if need_bite and not src_ref and legal_src:
            request = SemanticChoiceRequest(
                prompt=f"Choose target creature you control for {HULK_SMASH_NAME}.",
                choice=ObjectChoice(
                    field_name="source_creature_ref",
                    legal_refs=legal_src,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                    distinct=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": HULK_SMASH_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "teamwork_used": teamwork_used,
                        "mode": mode,
                        "legal_source_creatures": legal_src,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": HULK_SMASH_OP,
                        "p2_b5_21_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "teamwork_used": teamwork_used,
                        "mode": mode,
                        "artifact_target_ref": artifact_ref,
                        "target_creature_ref": opp_ref,
                    }
                ),
                auto_continue=None,
            )

        if need_bite and not opp_ref and legal_opp:
            request = SemanticChoiceRequest(
                prompt=f"Choose target creature an opponent controls for {HULK_SMASH_NAME}.",
                choice=ObjectChoice(
                    field_name="target_creature_ref",
                    legal_refs=legal_opp,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                    distinct=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": HULK_SMASH_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "teamwork_used": teamwork_used,
                        "mode": mode,
                        "legal_opponent_creatures": legal_opp,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": HULK_SMASH_OP,
                        "p2_b5_21_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "teamwork_used": teamwork_used,
                        "mode": mode,
                        "artifact_target_ref": artifact_ref,
                        "source_creature_ref": src_ref,
                    }
                ),
                auto_continue=None,
            )

        intent = HulkSmashIntent(
            actor=actor,
            source_ref=source_ref,
            teamwork_used=teamwork_used,
            mode=mode,
            artifact_target_ref=artifact_ref,
            source_creature_ref=src_ref,
            target_creature_ref=opp_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": HULK_SMASH_OP,
                    "p2_b5_21_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "teamwork_used": teamwork_used,
                    "mode": mode,
                    "artifact_target_ref": artifact_ref,
                    "source_creature_ref": src_ref,
                    "target_creature_ref": opp_ref,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="targets_bound",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_21_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_21_version for HULK SMASH!"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        teamwork_used = bool(effect.get("teamwork_used", False))
        turn_seq = _current_turn_sequence(context)

        legal_artifacts = legal_hulk_smash_artifact_targets(context, actor)
        legal_src = legal_hulk_smash_source_creatures(context, actor)
        legal_opp = legal_hulk_smash_opponent_creatures(context, actor)

        mode = HULK_SMASH_MODE_BOTH if teamwork_used else _normalize_hulk_smash_mode(effect.get("mode"))
        if not mode and isinstance(response, Mapping):
            mode = _normalize_hulk_smash_mode(response.get("mode"))
        if not mode and isinstance(response, (str, int)):
            mode = _normalize_hulk_smash_mode(response)
        if not mode:
            raise SemanticChoiceError(f"Illegal or missing mode for {HULK_SMASH_NAME}")

        artifact_ref = str(effect.get("artifact_target_ref") or "")
        src_ref = str(effect.get("source_creature_ref") or "")
        opp_ref = str(effect.get("target_creature_ref") or "")

        if isinstance(response, Mapping):
            if not artifact_ref and response.get("artifact_target_ref"):
                artifact_ref = _extract_single_ref(response, "artifact_target_ref")
            if not src_ref and response.get("source_creature_ref"):
                src_ref = _extract_single_ref(response, "source_creature_ref")
            if not opp_ref and response.get("target_creature_ref"):
                opp_ref = _extract_single_ref(response, "target_creature_ref")
        elif isinstance(response, str) and response != mode:
            if mode == HULK_SMASH_MODE_DESTROY_ARTIFACT and not artifact_ref:
                artifact_ref = response.strip()
            elif mode == HULK_SMASH_MODE_BITE_DAMAGE:
                if not src_ref:
                    src_ref = response.strip()
                elif not opp_ref:
                    opp_ref = response.strip()

        if artifact_ref and artifact_ref not in legal_artifacts:
            raise SemanticChoiceError(
                f"Illegal noncreature artifact target for {HULK_SMASH_NAME}: {artifact_ref}"
            )
        if src_ref and src_ref not in legal_src:
            raise SemanticChoiceError(
                f"Illegal source creature for {HULK_SMASH_NAME}: {src_ref}"
            )
        if opp_ref and opp_ref not in legal_opp:
            raise SemanticChoiceError(
                f"Illegal opponent creature target for {HULK_SMASH_NAME}: {opp_ref}"
            )

        intent = HulkSmashIntent(
            actor=actor,
            source_ref=source_ref,
            teamwork_used=teamwork_used,
            mode=mode,
            artifact_target_ref=artifact_ref,
            source_creature_ref=src_ref,
            target_creature_ref=opp_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Jessica Jones, Private Eye
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class JessicaJonesImpulseChoiceHandler:
    operation: str = JESSICA_JONES_OP
    handler_id: str = JESSICA_JONES_HANDLER_ID
    schema_version: int = 1
    family: str = "activation.tap_stun_impulse_exile_power"
    face_names: frozenset[str] = frozenset({JESSICA_JONES_NAME})
    rule_references: tuple[str, ...] = (
        "118.4",
        "122.1d",
        "400.7",
        "514.2",
        "602.2b",
        "608.2h",
        "613.4c",
    )
    capability_dependencies: tuple[str, ...] = (JESSICA_JONES_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_21_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "lki_power",
        "cost_already_paid",
        "ignore_summoning_sickness",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "lki_power",
    )
    mutation_path: tuple[str, ...] = (
        "cards.tapped",
        "cards.counters",
        "cards.zone",
        "players.stats",
    )
    replay_fixture: str = "jessica_jones_stun_impulse_exile"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_201",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_21_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_21_version for Jessica Jones, Private Eye"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "")
        lki_power = effect.get("lki_power")
        cost_already_paid = bool(effect.get("cost_already_paid", False))
        ignore_ss = bool(effect.get("ignore_summoning_sickness", False))
        turn_seq = _current_turn_sequence(context)

        intent = JessicaJonesImpulseIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            lki_power=int(lki_power) if lki_power is not None else None,
            cost_already_paid=cost_already_paid,
            ignore_summoning_sickness=ignore_ss,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": JESSICA_JONES_OP,
                    "p2_b5_21_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                    "lki_power": int(lki_power) if lki_power is not None else None,
                    "cost_already_paid": cost_already_paid,
                    "ignore_summoning_sickness": ignore_ss,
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
        if effect.get("p2_b5_21_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_21_version for Jessica Jones, Private Eye"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "")
        lki_power = effect.get("lki_power")
        cost_already_paid = bool(effect.get("cost_already_paid", False))
        ignore_ss = bool(effect.get("ignore_summoning_sickness", False))
        turn_seq = _current_turn_sequence(context)

        intent = JessicaJonesImpulseIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            lki_power=int(lki_power) if lki_power is not None else None,
            cost_already_paid=cost_already_paid,
            ignore_summoning_sickness=ignore_ss,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_21_CHOICE_HANDLERS = (
    HulkSmashChoiceHandler(),
    JessicaJonesImpulseChoiceHandler(),
)
