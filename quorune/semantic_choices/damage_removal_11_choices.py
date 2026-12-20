"""Consolidated P2 Stage B choices module: damage_removal_11_choices.

Bundles: p2_b4_07_choices, p2_b5_21_choices, p2_b7_38_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.damage_removal_celebrate_celestial_runtime import (
    CELEBRATE_THE_HARVEST_CAPABILITY,
    CELEBRATE_THE_HARVEST_HANDLER_ID,
    CELEBRATE_THE_HARVEST_NAME,
    CELEBRATE_THE_HARVEST_OP,
    CELEBRATE_THE_HARVEST_SHUFFLE_OP,
    CELESTIAL_JUDGMENT_CAPABILITY,
    CELESTIAL_JUDGMENT_DESTROY_OP,
    CELESTIAL_JUDGMENT_HANDLER_ID,
    CELESTIAL_JUDGMENT_NAME,
    CELESTIAL_JUDGMENT_OP,
    CelebrateTheHarvestIntent,
    CelestialJudgmentDestroyIntent,
    creatures_grouped_by_power,
    distinct_powers_controlled,
    legal_basic_land_library_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.damage_removal_hulk_jessica_runtime import (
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
from ..semantic_runtime.damage_removal_rakdos_dovin_runtime import (
    DOVINS_DISMISSAL_CAPABILITY,
    DOVINS_DISMISSAL_HANDLER_ID,
    DOVINS_DISMISSAL_NAME,
    DOVINS_DISMISSAL_OP,
    DOVINS_DISMISSAL_SEARCH_NAME,
    RAKDOSS_RETURN_CAPABILITY,
    RAKDOSS_RETURN_HANDLER_ID,
    RAKDOSS_RETURN_NAME,
    RAKDOSS_RETURN_OP,
    DovinsDismissalIntent,
    RakdossReturnIntent,
    _hand_refs,
    _is_legal_tapped_creature_target,
    _matching_dovin_refs,
    _resolve_rakdos_target,
    _resolve_target_ref,
    _resolve_x_value,
)


# === p2_b4_07_choices ===
# ---------------------------------------------------------------------------
# 1. Celebrate the Harvest — search library for up to X basic lands
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CelebrateTheHarvestChoiceHandler:
    operation: str = CELEBRATE_THE_HARVEST_OP
    handler_id: str = CELEBRATE_THE_HARVEST_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.search_basic_lands_distinct_powers"
    rule_references: tuple[str, ...] = ("205.4c", "613.4", "701.23")
    capability_dependencies: tuple[str, ...] = (CELEBRATE_THE_HARVEST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_07_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_x",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ("legal_refs",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "distinct_power_count",
        "max_basic_lands",
    )
    mutation_path: tuple[str, ...] = ("zones.library", "zones.battlefield")
    replay_fixture: str = "celebrate-the-harvest-search"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_127",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_07_version") != 1:
            raise SemanticChoiceError("Celebrate the Harvest effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Celebrate the Harvest requires a valid actor")
        source_ref = str(effect.get("_source_ref") or getattr(context, "source_ref", "") or "")
        stack_ref = str(effect.get("_stack_ref") or getattr(context, "stack_ref", "") or source_ref)

        powers = distinct_powers_controlled(context, actor)
        x = len(powers)
        legal_refs = legal_basic_land_library_refs(context, actor)
        max_pick = min(x, len(legal_refs))

        if max_pick <= 0:
            return AutoContinue(
                reason=(
                    f"{CELEBRATE_THE_HARVEST_NAME}: X={x}, "
                    f"{len(legal_refs)} basic land(s) in library; shuffle only"
                ),
                prepend_effects=(
                    {
                        "op": CELEBRATE_THE_HARVEST_SHUFFLE_OP,
                        "p2_b4_07_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_stack_ref": stack_ref,
                        "_x": x,
                    },
                ),
            )

        continuation = FrozenMap(
            {
                "op": CELEBRATE_THE_HARVEST_OP,
                "p2_b4_07_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "_stack_ref": stack_ref,
                "_x": x,
                "_legal_refs": legal_refs,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{CELEBRATE_THE_HARVEST_NAME}: search your library for up to "
                    f"{max_pick} basic land card(s) ({x} different power(s) among "
                    f"creatures you control)."
                ),
                choice=ObjectChoice(
                    field_name="selected_refs",
                    legal_refs=legal_refs,
                    zones=("library",),
                    minimum=0,
                    maximum=max_pick,
                    optional=True,
                    distinct=True,
                    visibility="actor_private",
                    owner_relation="self",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": CELEBRATE_THE_HARVEST_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "distinct_power_count": x,
                        "max_basic_lands": max_pick,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Celebrate the Harvest response must be a mapping")
        raw_selected = response.get("selected_refs", ())
        if raw_selected is None:
            raw_selected = ()
        if isinstance(raw_selected, (str, bytes)):
            raise SemanticChoiceError("Celebrate the Harvest 'selected_refs' must be a sequence of card refs")
        selected = tuple(str(r) for r in raw_selected)

        legal_refs = tuple(continuation.get("_legal_refs") or ())
        legal_set = set(legal_refs)
        x = int(continuation.get("_x", 0))
        max_pick = min(x, len(legal_refs))

        if len(selected) > max_pick:
            raise SemanticChoiceError(
                f"Celebrate the Harvest allows at most {max_pick} basic land(s), got {len(selected)}"
            )
        if len(set(selected)) != len(selected):
            raise SemanticChoiceError("Celebrate the Harvest 'selected_refs' must be distinct")
        illegal = [r for r in selected if r not in legal_set]
        if illegal:
            raise SemanticChoiceError(
                f"Celebrate the Harvest received non-legal basic land ref(s): {illegal}"
            )

        actor = str(continuation["_actor"])
        source_ref = str(continuation.get("_source_ref") or "")
        stack_ref = str(continuation.get("_stack_ref") or source_ref)
        intent = CelebrateTheHarvestIntent(
            actor=actor,
            source_ref=source_ref,
            stack_ref=stack_ref,
            selected_refs=selected,
            distinct_power_count=x,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Celestial Judgment — choose one creature per power, destroy the rest
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CelestialJudgmentChoiceHandler:
    operation: str = CELESTIAL_JUDGMENT_OP
    handler_id: str = CELESTIAL_JUDGMENT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.choose_one_per_power_destroy_rest"
    rule_references: tuple[str, ...] = ("613.4", "701.7")
    capability_dependencies: tuple[str, ...] = (CELESTIAL_JUDGMENT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_07_version",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_current_power",
        "_legal_refs",
        "_chosen_refs",
        "_remaining_groups",
        "_all_creature_refs",
        "_distinct_powers",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "power",
        "chosen_refs",
        "remaining_powers",
    )
    mutation_path: tuple[str, ...] = ("zones.battlefield", "zones.graveyard")
    replay_fixture: str = "celestial-judgment-destroy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_127",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_07_version") != 1:
            raise SemanticChoiceError("Celestial Judgment effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Celestial Judgment requires a valid actor")
        source_ref = str(effect.get("_source_ref") or getattr(context, "source_ref", "") or "")
        stack_ref = str(effect.get("_stack_ref") or getattr(context, "stack_ref", "") or source_ref)

        if "_remaining_groups" in effect and effect.get("_remaining_groups") is not None:
            chosen_refs = list(str(r) for r in (effect.get("_chosen_refs") or ()))
            remaining_groups = [
                (int(item[0]), tuple(str(r) for r in item[1]))
                for item in effect["_remaining_groups"]
            ]
            all_creature_refs = tuple(str(r) for r in (effect.get("_all_creature_refs") or ()))
            distinct_powers = tuple(int(p) for p in (effect.get("_distinct_powers") or ()))
        else:
            groups = creatures_grouped_by_power(context)
            distinct_powers = tuple(sorted(groups.keys()))
            all_refs_list: list[str] = []
            chosen_refs = []
            remaining_groups = []
            for power in distinct_powers:
                refs = groups[power]
                all_refs_list.extend(refs)
                if len(refs) == 1:
                    chosen_refs.append(refs[0])
                elif len(refs) >= 2:
                    remaining_groups.append((power, refs))
            all_creature_refs = tuple(sorted(all_refs_list))

        if not remaining_groups:
            return AutoContinue(
                reason=(
                    f"{CELESTIAL_JUDGMENT_NAME}: no ambiguous power groups; "
                    f"auto-chosen {len(chosen_refs)} creature(s)"
                ),
                prepend_effects=(
                    {
                        "op": CELESTIAL_JUDGMENT_DESTROY_OP,
                        "p2_b4_07_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_stack_ref": stack_ref,
                        "_chosen_refs": chosen_refs,
                        "_all_creature_refs": list(all_creature_refs),
                        "_distinct_powers": list(distinct_powers),
                    },
                ),
            )

        current_power, legal_refs = remaining_groups[0]
        tail_groups = remaining_groups[1:]
        continuation = FrozenMap(
            {
                "op": CELESTIAL_JUDGMENT_OP,
                "p2_b4_07_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "_stack_ref": stack_ref,
                "_current_power": current_power,
                "_legal_refs": legal_refs,
                "_chosen_refs": tuple(chosen_refs),
                "_remaining_groups": tuple((p, refs) for p, refs in tail_groups),
                "_all_creature_refs": all_creature_refs,
                "_distinct_powers": distinct_powers,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{CELESTIAL_JUDGMENT_NAME}: choose a creature with power "
                    f"{current_power} to spare."
                ),
                choice=ObjectChoice(
                    field_name="chosen_ref",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    distinct=True,
                    visibility="public",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": CELESTIAL_JUDGMENT_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "power": current_power,
                        "chosen_refs": tuple(chosen_refs),
                        "remaining_powers": tuple(p for p, _ in tail_groups),
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        if not isinstance(response, Mapping) or "chosen_ref" not in response:
            raise SemanticChoiceError("Celestial Judgment requires a 'chosen_ref' response")
        raw = response["chosen_ref"]
        if isinstance(raw, str):
            chosen_ref = raw
        elif isinstance(raw, (list, tuple)) and len(raw) == 1 and isinstance(raw[0], str):
            chosen_ref = raw[0]
        else:
            raise SemanticChoiceError(
                f"Celestial Judgment 'chosen_ref' must be a single creature ref, got {raw!r}"
            )

        legal_refs = tuple(continuation.get("_legal_refs") or ())
        if chosen_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Celestial Judgment choice {chosen_ref!r} is not among legal power candidates {legal_refs!r}"
            )

        actor = str(continuation["_actor"])
        source_ref = str(continuation.get("_source_ref") or "")
        stack_ref = str(continuation.get("_stack_ref") or source_ref)
        chosen_refs = list(str(r) for r in (continuation.get("_chosen_refs") or ()))
        chosen_refs.append(chosen_ref)
        remaining_groups = tuple(continuation.get("_remaining_groups") or ())
        all_creature_refs = tuple(str(r) for r in (continuation.get("_all_creature_refs") or ()))
        distinct_powers = tuple(int(p) for p in (continuation.get("_distinct_powers") or ()))

        if remaining_groups:
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    {
                        "op": CELESTIAL_JUDGMENT_OP,
                        "p2_b4_07_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_stack_ref": stack_ref,
                        "_chosen_refs": chosen_refs,
                        "_remaining_groups": [
                            [int(p), list(refs)] for p, refs in remaining_groups
                        ],
                        "_all_creature_refs": list(all_creature_refs),
                        "_distinct_powers": list(distinct_powers),
                    },
                ),
            )

        intent = CelestialJudgmentDestroyIntent(
            actor=actor,
            source_ref=source_ref,
            stack_ref=stack_ref,
            chosen_refs=tuple(chosen_refs),
            all_creature_refs=all_creature_refs,
            distinct_powers=distinct_powers,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_07_CHOICE_HANDLERS: tuple[Any, ...] = (
    CelebrateTheHarvestChoiceHandler(),
    CelestialJudgmentChoiceHandler(),
)


# === p2_b5_21_choices ===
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


# === p2_b7_38_choices ===
_SEARCH_MODES = ("decline", "graveyard", "library", "both")


def _extract_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError(
                f"Expected string refs for '{field_name}', got {response!r}"
            )
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice"):
            if key in response:
                return _extract_ref_tuple(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected ref list response for '{field_name}', got {type(response).__name__}"
    )


def _extract_search_mode(response: Any) -> str:
    if response is None:
        return "decline"
    if isinstance(response, str):
        norm = response.strip().lower()
        if norm in _SEARCH_MODES:
            return norm
        if norm in ("no", "none", "false", "0"):
            return "decline"
    if isinstance(response, Mapping):
        for key in ("search_mode", "mode", "value", "choice", "selected"):
            if key in response:
                return _extract_search_mode(response.get(key))
    raise SemanticChoiceError(
        f"Expected search_mode in {_SEARCH_MODES}, got {response!r}"
    )


def _search_flags(mode: str) -> tuple[bool, bool]:
    if mode == "library":
        return True, False
    if mode == "graveyard":
        return False, True
    if mode == "both":
        return True, True
    return False, False


class RakdossReturnChoiceHandler:
    handler_id: str = RAKDOSS_RETURN_HANDLER_ID
    operation: str = RAKDOSS_RETURN_OP
    capability: str = RAKDOSS_RETURN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3a",
        "CR 120.3a",
        "CR 120.3c",
        "CR 608.2",
        "CR 701.8a",
    )
    capability_dependencies: tuple[str, ...] = (RAKDOSS_RETURN_CAPABILITY,)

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
        target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
        x_value = _resolve_x_value(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["target_ref"] = target_ref
        cont["x_value"] = x_value

        target_kind, discarding_seat, _card = _resolve_rakdos_target(
            host_or_query, controller, target_ref
        )
        if target_kind is None or discarding_seat is None:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_illegal"),
                continuation_effect=FrozenMap(cont),
            )
        cont["discarding_seat"] = discarding_seat
        cont["target_kind"] = target_kind

        if x_value <= 0:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="x_is_zero"),
                continuation_effect=FrozenMap(cont),
            )

        hand_refs = _hand_refs(host_or_query, discarding_seat)
        cont["hand_refs"] = hand_refs
        if not hand_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_cards_to_discard"),
                continuation_effect=FrozenMap(cont),
            )
        if len(hand_refs) <= x_value:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="must_discard_entire_hand"),
                continuation_effect=FrozenMap(cont),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{RAKDOSS_RETURN_NAME}: {discarding_seat} must discard "
                f"{x_value} card(s)."
            ),
            choice=ObjectChoice(
                field_name="discard_refs",
                zones=("hand",),
                legal_refs=hand_refs,
                minimum=x_value,
                maximum=min(x_value, len(hand_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": RAKDOSS_RETURN_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "discarding_seat": discarding_seat,
                    "target_ref": target_ref,
                    "target_kind": target_kind,
                    "source_ref": source_ref,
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
        target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
        x_value = _resolve_x_value(effect, item)

        target_kind, discarding_seat, _card = _resolve_rakdos_target(
            host_or_query, controller, target_ref
        )
        if target_kind is None or discarding_seat is None or x_value <= 0:
            intent = RakdossReturnIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_ref=target_ref,
                x_value=x_value,
                discard_refs=(),
            )
            return SemanticChoiceCompletion(intents=(intent,))

        hand_refs = tuple(effect.get("hand_refs") or _hand_refs(host_or_query, discarding_seat))
        if not hand_refs:
            discard_refs: tuple[str, ...] = ()
        elif len(hand_refs) <= x_value:
            discard_refs = hand_refs
        else:
            chosen = _extract_ref_tuple(response, "discard_refs")
            if len(chosen) != x_value:
                raise SemanticChoiceError(
                    f"{RAKDOSS_RETURN_NAME} requires discarding exactly {x_value} card(s), got {len(chosen)}"
                )
            hand_set = set(hand_refs)
            seen: set[str] = set()
            for ref in chosen:
                if ref not in hand_set:
                    raise SemanticChoiceError(
                        f"Card ref '{ref}' is not in {discarding_seat}'s hand"
                    )
                if ref in seen:
                    raise SemanticChoiceError(
                        f"Duplicate card ref '{ref}' in discard choice"
                    )
                seen.add(ref)
            discard_refs = chosen

        intent = RakdossReturnIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_ref=target_ref,
            x_value=x_value,
            discard_refs=discard_refs,
        )
        return SemanticChoiceCompletion(intents=(intent,))


class DovinsDismissalChoiceHandler:
    handler_id: str = DOVINS_DISMISSAL_HANDLER_ID
    operation: str = DOVINS_DISMISSAL_OP
    capability: str = DOVINS_DISMISSAL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 401.2",
        "CR 608.2",
        "CR 701.19a",
        "CR 701.20a",
    )
    capability_dependencies: tuple[str, ...] = (DOVINS_DISMISSAL_CAPABILITY,)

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
        target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
        stage = str(effect.get("stage") or "choose_search_zones")

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["target_ref"] = target_ref
        cont["stage"] = stage

        # CR 608.2b: if a target was chosen and is now illegal, fizzle entirely.
        if target_ref and _is_legal_tapped_creature_target(host_or_query, target_ref) is None:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_illegal"),
                continuation_effect=FrozenMap(cont),
            )

        if stage == "choose_card":
            search_library = bool(effect.get("search_library", False))
            search_graveyard = bool(effect.get("search_graveyard", False))
            legal_refs = tuple(
                effect.get("legal_refs")
                or _matching_dovin_refs(
                    host_or_query,
                    controller,
                    search_library=search_library,
                    search_graveyard=search_graveyard,
                )
            )
            cont["legal_refs"] = legal_refs
            if not legal_refs:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_matching_dovin"),
                    continuation_effect=FrozenMap(cont),
                )
            zones: list[str] = []
            if search_library:
                zones.append("library")
            if search_graveyard:
                zones.append("graveyard")
            request = SemanticChoiceRequest(
                prompt=(
                    f"{DOVINS_DISMISSAL_NAME}: choose up to one card named "
                    f"{DOVINS_DISMISSAL_SEARCH_NAME} to reveal and put into your hand."
                ),
                choice=ObjectChoice(
                    field_name="chosen_ref",
                    zones=tuple(zones),
                    legal_refs=legal_refs,
                    minimum=0,
                    maximum=min(1, len(legal_refs)),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": DOVINS_DISMISSAL_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "stage": "choose_card",
                        "search_library": search_library,
                        "search_graveyard": search_graveyard,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(cont),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{DOVINS_DISMISSAL_NAME}: you may search your library and/or graveyard "
                f"for a card named {DOVINS_DISMISSAL_SEARCH_NAME}."
            ),
            choice=ScalarChoice(
                field_name="search_mode",
                legal_values=_SEARCH_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": DOVINS_DISMISSAL_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "stage": "choose_search_zones",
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
        target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
        stage = str(effect.get("stage") or "choose_search_zones")

        if target_ref and _is_legal_tapped_creature_target(host_or_query, target_ref) is None:
            intent = DovinsDismissalIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_ref=target_ref,
                search_library=False,
                search_graveyard=False,
                chosen_ref="",
            )
            return SemanticChoiceCompletion(intents=(intent,))

        if stage == "choose_card":
            search_library = bool(effect.get("search_library", False))
            search_graveyard = bool(effect.get("search_graveyard", False))
            legal_refs = tuple(
                effect.get("legal_refs")
                or _matching_dovin_refs(
                    host_or_query,
                    controller,
                    search_library=search_library,
                    search_graveyard=search_graveyard,
                )
            )
            chosen_tuple = _extract_ref_tuple(response, "chosen_ref")
            if len(chosen_tuple) > 1:
                raise SemanticChoiceError(
                    f"{DOVINS_DISMISSAL_NAME} allows choosing at most one {DOVINS_DISMISSAL_SEARCH_NAME}"
                )
            chosen_ref = chosen_tuple[0] if chosen_tuple else ""
            if chosen_ref and chosen_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Card ref '{chosen_ref}' is not a legal {DOVINS_DISMISSAL_SEARCH_NAME} in searched zones"
                )
            intent = DovinsDismissalIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_ref=target_ref,
                search_library=search_library,
                search_graveyard=search_graveyard,
                chosen_ref=chosen_ref,
            )
            return SemanticChoiceCompletion(intents=(intent,))

        search_mode = _extract_search_mode(response)
        search_library, search_graveyard = _search_flags(search_mode)
        if not search_library and not search_graveyard:
            intent = DovinsDismissalIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_ref=target_ref,
                search_library=False,
                search_graveyard=False,
                chosen_ref="",
            )
            return SemanticChoiceCompletion(intents=(intent,))

        legal_refs = _matching_dovin_refs(
            host_or_query,
            controller,
            search_library=search_library,
            search_graveyard=search_graveyard,
        )
        # Allow combined single-call response with chosen_ref.
        if isinstance(response, Mapping) and ("chosen_ref" in response or "selected_ref" in response):
            raw_chosen = response.get("chosen_ref", response.get("selected_ref"))
            chosen_tuple = _extract_ref_tuple(raw_chosen, "chosen_ref")
            if len(chosen_tuple) > 1:
                raise SemanticChoiceError(
                    f"{DOVINS_DISMISSAL_NAME} allows choosing at most one {DOVINS_DISMISSAL_SEARCH_NAME}"
                )
            chosen_ref = chosen_tuple[0] if chosen_tuple else ""
            if chosen_ref and chosen_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Card ref '{chosen_ref}' is not a legal {DOVINS_DISMISSAL_SEARCH_NAME} in searched zones"
                )
            intent = DovinsDismissalIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_ref=target_ref,
                search_library=search_library,
                search_graveyard=search_graveyard,
                chosen_ref=chosen_ref,
            )
            return SemanticChoiceCompletion(intents=(intent,))

        if not legal_refs:
            intent = DovinsDismissalIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_ref=target_ref,
                search_library=search_library,
                search_graveyard=search_graveyard,
                chosen_ref="",
            )
            return SemanticChoiceCompletion(intents=(intent,))

        next_effect = dict(effect)
        next_effect["controller"] = controller
        next_effect["source_ref"] = source_ref
        if source_object_id:
            next_effect["source_object_id"] = source_object_id
        next_effect["target_ref"] = target_ref
        next_effect["stage"] = "choose_card"
        next_effect["search_library"] = search_library
        next_effect["search_graveyard"] = search_graveyard
        next_effect["legal_refs"] = legal_refs
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(FrozenMap(next_effect),),
        )


P2_B7_38_CHOICE_HANDLERS: tuple[Any, ...] = (
    RakdossReturnChoiceHandler(),
    DovinsDismissalChoiceHandler(),
)


__all__ = [
    "CelebrateTheHarvestChoiceHandler",
    "CelestialJudgmentChoiceHandler",
    "P2_B4_07_CHOICE_HANDLERS",
]
