"""Consolidated P2 Stage B choices module: mana_casting_06_choices.

Bundles: p2_b1_25_choices, p2_b2_15_choices, p2_b2_20_choices, p2_b2_34_choices, p2_b2_43_choices, p2_b3_10_choices, p2_b5_57_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..discover_model import discover_options_fingerprint
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import RevealLibraryCardsIntent
from ..semantic_runtime.mana_casting_02_runtime import (
    PERCEPTION_BOBBLEHEAD_HANDLER_ID,
    PERCEPTION_BOBBLEHEAD_MAX_MV,
    PERCEPTION_BOBBLEHEAD_OP,
    PERCEPTION_BOBBLEHEAD_RUNTIME_DEPS,
    PerceptionBobbleheadCastAndBottomIntent,
    PerceptionBobbleheadFinishIntent,
)
from .bounded_hand_cast import _submitted_cast
from .model import (
    AutoContinue,
    CastOrDeclineChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.mana_casting_06_runtime import (
    RENEGADE_SILENT_APPLY_OP,
    RENEGADE_SILENT_CHOICE_HANDLER_ID,
    RENEGADE_SILENT_END_STEP_OP,
    RENEGADE_SILENT_RUNTIME_DEPS,
    RenegadeSilentEndStepIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..replacement.immutable import FrozenMap, thaw_value
from ..semantic_runtime.mana_casting_07_runtime import (
    BILL_POTTS_HANDLER_ID,
    BILL_POTTS_OP,
    BILL_POTTS_RUNTIME_DEPS,
    BILL_POTTS_SNAPSHOT_CONTEXT,
    BillPottsCopyIntent,
    CLARA_OSWALD_HANDLER_ID,
    CLARA_OSWALD_OP,
    CLARA_OSWALD_RUNTIME_DEPS,
    VALID_COLORS,
    legal_retarget_candidates_for_snapshot,
)
from .model import (
    AutoContinue,
    ReferenceSetChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.mana_casting_02_runtime import (
    EXTERMINATE_REPLICATE_OP,
    EXTERMINATE_RETARGET_CHOICE_HANDLER_ID,
    EXTERMINATE_RUNTIME_DEPS,
    ExterminateReplicateCopiesIntent,
)
from ..rules.p2_common import PERMANENT_TYPES, is_permanent_type_line
from ..semantic_runtime.mana_casting_bygone_adipose_runtime import (
    BYGONE_DESCEND_COPY_DEPS,
    BYGONE_DESCEND_COPY_HANDLER_ID,
    BYGONE_DESCEND_COPY_OP,
    BYGONE_DESCEND_THRESHOLD,
    BYGONE_NAME,
    BYGONE_ORACLE_ID,
    BygoneMarvelsDescendCopyIntent,
)
from ..replacement.immutable import thaw_value
from ..semantic_runtime.mana_casting_hatchery_repeated_runtime import (
    REPEATED_REVERBERATION_COPY_COUNT,
    REPEATED_REVERBERATION_COPY_HANDLER_ID,
    REPEATED_REVERBERATION_COPY_OP,
    REPEATED_REVERBERATION_NAME,
    REPEATED_REVERBERATION_RUNTIME_DEPS,
    RepeatedReverberationCopyIntent,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.mana_casting_09_runtime import (
    VENGEFUL_VILLAGERS_CAPABILITY,
    VENGEFUL_VILLAGERS_HANDLER_ID,
    VENGEFUL_VILLAGERS_NAME,
    VENGEFUL_VILLAGERS_OP,
    VENGEFUL_VILLAGERS_SAC_HANDLER_ID,
    VENGEFUL_VILLAGERS_SAC_OP,
    VILLAGERS_OPTION_DECLINE,
    WATERBENDERS_RESTORATION_CAPABILITY,
    WATERBENDERS_RESTORATION_HANDLER_ID,
    WATERBENDERS_RESTORATION_NAME,
    WATERBENDERS_RESTORATION_OP,
    VengefulVillagersSacStunIntent,
    VengefulVillagersTapIntent,
    WaterbendersRestorationExileIntent,
    _current_turn_sequence,
    legal_opponent_creatures,
    legal_own_creatures,
    legal_sac_artifacts_or_creatures,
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


# === p2_b1_25_choices ===
def _looked_tuples(raw: Any) -> tuple[tuple[str, str, str], ...]:
    if not isinstance(raw, (list, tuple)):
        raise SemanticChoiceError("Perception Bobblehead looked entries are malformed")
    result: list[tuple[str, str, str]] = []
    for entry in raw:
        if not isinstance(entry, (list, tuple)) or len(entry) != 3:
            raise SemanticChoiceError("Perception Bobblehead looked entry must have 3 identities")
        oid, ref, logical_id = entry
        if any(type(v) is not str or not v for v in (oid, ref, logical_id)):
            raise SemanticChoiceError("Perception Bobblehead looked entry identities must be nonempty strings")
        result.append((oid, ref, logical_id))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class PerceptionBobbleheadChoiceHandler:
    operation: str = PERCEPTION_BOBBLEHEAD_OP
    handler_id: str = PERCEPTION_BOBBLEHEAD_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("118.9", "202.3e", "602.2", "608.2g", "608.2h", "701.20")
    capability_dependencies: tuple[str, ...] = PERCEPTION_BOBBLEHEAD_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_25_version",
        "player",
        "max_mana_value",
        "_looked_x",
        "_looked",
        "_choice_actor",
        "_stack_ref",
        "_options_fingerprint",
    )
    private_data: tuple[str, ...] = (
        "looked library cards",
        "eligible free-cast options from looked library cards",
    )
    projected_fields: tuple[str, ...] = (
        "prompt",
        "looked_cards",
        "cast_options",
        "legal_actions.choice_schema.legal_values",
        "legal_actions.choice_schema.cast_options",
        "legal_actions.choice_schema.cast_options_when",
    )
    mutation_path: tuple[str, ...] = (
        "RevealLibraryCardsIntent",
        "PerceptionBobbleheadCastAndBottomIntent",
        "PerceptionBobbleheadFinishIntent",
    )
    replay_fixture: str = "perception-bobblehead"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_15",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        max_mv = effect.get("max_mana_value", PERCEPTION_BOBBLEHEAD_MAX_MV)
        if (
            effect.get("op") != self.operation
            or effect.get("p2_b1_25_version") != 1
            or type(player) is not str
            or player != context.actor
            or player != context.stack_controller
            or player not in context.query.active_seats
            or type(max_mv) is not int
            or max_mv < 0
            or "_looked" not in effect
        ):
            raise SemanticChoiceError("Perception Bobblehead effect is malformed")

        looked = _looked_tuples(effect["_looked"])
        if not looked:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No cards to look at from Perception Bobblehead."),
            )

        top_refs = tuple(ref for _oid, ref, _logical in looked)
        private_reveal = (
            RevealLibraryCardsIntent(
                actor=context.stack_controller,
                player=player,
                viewer=player,
                refs_top_first=top_refs,
                reason=context.stack_label,
                public=False,
            ),
        )
        options = tuple(context.query.authorized_cast_options())
        if not options:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    *private_reveal,
                    PerceptionBobbleheadFinishIntent(
                        actor=player,
                        stack_ref=context.stack_ref,
                        looked_entries=looked,
                        reason=context.stack_label,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"No spell with mana value {max_mv} or less among the looked-at cards; putting them on the bottom in a random order.",
                ),
            )

        looked_rows = []
        for _oid, ref, _logical in looked:
            row = context.query.object(ref, zones=("library",))
            looked_rows.append({
                "id": ref,
                "name": row.printed_name if row is not None else ref,
            })

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"You may cast a spell with mana value {max_mv} or less from among "
                    f"the looked-at cards without paying its mana cost. The rest go to "
                    f"the bottom of your library in a random order."
                ),
                choice=CastOrDeclineChoice(options, allow_decline=True),
                public_context=FrozenMap({
                    "stack": context.stack_ref,
                    "operation": self.operation,
                    "max_mana_value": max_mv,
                    "looked_cards": looked_rows,
                    "cast_options": list(options),
                }),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "_choice_actor": player,
                "_stack_ref": context.stack_ref,
                "_options_fingerprint": discover_options_fingerprint(options),
            }),
            preparation_intents=private_reveal,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        max_mv = effect.get("max_mana_value", PERCEPTION_BOBBLEHEAD_MAX_MV)
        fingerprint = effect.get("_options_fingerprint")
        if (
            effect.get("op") != self.operation
            or effect.get("p2_b1_25_version") != 1
            or type(player) is not str
            or player != effect.get("_choice_actor")
            or player != continuation.semantic_frame.controller
            or player not in query.active_seats
            or effect.get("_stack_ref") != continuation.stack_ref
            or type(max_mv) is not int
            or max_mv < 0
            or type(fingerprint) is not str
            or not fingerprint
            or "_looked" not in effect
        ):
            raise SemanticChoiceError("Perception Bobblehead continuation is invalid")

        looked = _looked_tuples(effect["_looked"])
        options = tuple(query.authorized_cast_options())
        if discover_options_fingerprint(options) != fingerprint:
            raise SemanticChoiceError("Perception Bobblehead cast options changed")

        try:
            submitted = _submitted_cast(response)
        except SemanticChoiceError as exc:
            raise SemanticChoiceError("Choose one eligible spell to cast or decline") from exc

        reason = str(
            continuation.semantic_frame.label
            if hasattr(continuation.semantic_frame, "label")
            else "Perception Bobblehead"
        )
        if submitted is None:
            return SemanticChoiceCompletion(
                intents=(
                    PerceptionBobbleheadFinishIntent(
                        actor=player,
                        stack_ref=continuation.stack_ref,
                        looked_entries=looked,
                        reason=reason,
                    ),
                ),
            )

        return SemanticChoiceCompletion(
            intents=(
                PerceptionBobbleheadCastAndBottomIntent(
                    actor=player,
                    stack_ref=continuation.stack_ref,
                    looked_entries=looked,
                    max_mana_value=max_mv,
                    options_fingerprint=fingerprint,
                    response=submitted,
                    reason=reason,
                ),
            ),
        )


# === p2_b2_15_choices ===
def _is_legal_opponent_creature(row: Any, actor: str) -> bool:
    if row.phased_out or row.controller == actor:
        return False
    types = {str(t).casefold() for t in row.types}
    if "creature" not in types:
        return False
    keywords = {str(k).casefold() for k in row.keywords}
    if "shroud" in keywords or "hexproof" in keywords:
        return False
    return True


def _eligible_goad_targets(query: Any, actor: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",)):
        if _is_legal_opponent_creature(row, actor):
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class RenegadeSilentEndStepChoiceHandler:
    operation: str = RENEGADE_SILENT_END_STEP_OP
    handler_id: str = RENEGADE_SILENT_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1a", "603.2", "608.2b", "701.15", "702.26")
    capability_dependencies: tuple[str, ...] = RENEGADE_SILENT_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_15_version",
        "player",
        "source_object_id",
        "source_logical_object_id",
        "source_ref",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("_apply_goad", "PlaceCountersIntent", "phase_out_permanent")
    replay_fixture: str = "renegade-silent"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_30",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Renegade Silent end-step effect is malformed")
        candidates = _eligible_goad_targets(context.query, player)
        if not candidates:
            apply_effect = FrozenMap({
                "op": RENEGADE_SILENT_APPLY_OP,
                "p2_b2_15_version": 1,
                "source_object_id": effect.get("source_object_id"),
                "source_logical_object_id": effect.get("source_logical_object_id"),
                "source_ref": effect.get("source_ref"),
                "target_ref": None,
                "target_logical_object_id": None,
            })
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No legal creature you don't control to goad.",
                    prepend_effects=(apply_effect,),
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Goad up to one target creature you don't control. "
                    "Then put a +1/+1 counter on Renegade Silent and it phases out."
                ),
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("battlefield",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                ),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Renegade Silent continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose up to one creature you don't control")
        reason = str(
            continuation.semantic_frame.label
            if hasattr(continuation.semantic_frame, "label")
            else "Renegade Silent"
        )
        if not selected:
            intent = RenegadeSilentEndStepIntent(
                actor=player,
                stack_ref=continuation.stack_ref,
                source_object_id=effect.get("source_object_id"),
                source_logical_object_id=effect.get("source_logical_object_id"),
                source_ref=effect.get("source_ref"),
                target_ref=None,
                target_logical_object_id=None,
                reason=reason,
            )
            return SemanticChoiceCompletion(intents=(intent,))
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Renegade Silent goad target")
        expected_logical = candidates[ref]
        intent = RenegadeSilentEndStepIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_object_id=effect.get("source_object_id"),
            source_logical_object_id=effect.get("source_logical_object_id"),
            source_ref=effect.get("source_ref"),
            target_ref=ref,
            target_logical_object_id=expected_logical,
            reason=reason,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# === p2_b2_20_choices ===
@dataclass(frozen=True, slots=True)
class BillPottsCopyChoiceHandler:
    operation: str = BILL_POTTS_OP
    handler_id: str = BILL_POTTS_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("115.7d", "603.2i", "707.10")
    capability_dependencies: tuple[str, ...] = BILL_POTTS_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_20_version",
        "player",
        BILL_POTTS_SNAPSHOT_CONTEXT,
        "_legal_targets",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("execute_bill_potts_copy_intent",)
    replay_fixture: str = "bill_potts"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_35",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        snapshot = effect.get(BILL_POTTS_SNAPSHOT_CONTEXT)
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or not isinstance(snapshot, Mapping)
        ):
            raise SemanticChoiceError("Bill Potts copy effect is malformed")
        orig_targets = [str(t) for t in (snapshot.get("targets") or ())]
        candidates = legal_retarget_candidates_for_snapshot(context.query, snapshot, player)
        alternative_candidates = tuple(ref for ref in candidates if ref not in orig_targets)
        if len(orig_targets) != 1 or not alternative_candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "_legal_targets": candidates}),
                auto_continue=AutoContinue(
                    reason="No alternative legal targets; copy keeps original target(s).",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may choose a new target for the copy (leave empty to keep the original target).",
                choice=ReferenceSetChoice(
                    "new_targets",
                    candidates,
                    minimum=0,
                    maximum=1,
                    distinct=True,
                ),
                public_context=FrozenMap({
                    "source_stack": str(snapshot.get("stack_ref") or ""),
                    "original_targets": orig_targets,
                }),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_legal_targets": candidates}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        snapshot = effect.get(BILL_POTTS_SNAPSHOT_CONTEXT)
        legal_targets = effect.get("_legal_targets") or ()
        if (
            type(player) is not str
            or player not in query.active_seats
            or not isinstance(snapshot, Mapping)
        ):
            raise SemanticChoiceError("Bill Potts continuation is malformed")
        selected_raw = response.get("new_targets", ())
        if not isinstance(selected_raw, (list, tuple)):
            raise SemanticChoiceError("new_targets must be a sequence of target refs")
        if len(selected_raw) > 1:
            raise SemanticChoiceError("Bill Potts single-target copy accepts at most one replacement target")
        legal_set = {str(ref) for ref in legal_targets}
        new_targets: list[str] = []
        for ref in selected_raw:
            if type(ref) is not str or not ref:
                raise SemanticChoiceError("Replacement target ref must be a nonempty string")
            if ref not in legal_set:
                raise SemanticChoiceError(f"Illegal replacement target {ref!r} for Bill Potts copy")
            new_targets.append(ref)
        intent = BillPottsCopyIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            snapshot=FrozenMap(thaw_value(snapshot)),
            new_targets=tuple(new_targets),
            reason="Bill Potts copy trigger",
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class ClaraPreGameColorChoiceHandler:
    operation: str = CLARA_OSWALD_OP
    handler_id: str = CLARA_OSWALD_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("113.6", "204.3", "903.4")
    capability_dependencies: tuple[str, ...] = CLARA_OSWALD_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = ("p2_b2_20_version", "player")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("clara_choose_pregame_color",)
    replay_fixture: str = "clara_oswald"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_35",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose a color for Clara Oswald before the game begins.",
                choice=ScalarChoice("color", VALID_COLORS),
                public_context=FrozenMap({"source_stack": context.stack_ref}),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, query
        color = response.get("color")
        if type(color) is not str or color not in VALID_COLORS:
            raise SemanticChoiceError(f"Color must be one of {VALID_COLORS}, got {color!r}")
        return SemanticChoiceCompletion()


# === p2_b2_34_choices ===
def _legal_creature_refs(query: Any, actor: str) -> tuple[str, ...]:
    refs: list[str] = []
    for row in query.objects(zones=("battlefield",)):
        types = {str(t).casefold() for t in (getattr(row, "types", ()) or ())}
        if "creature" not in types:
            continue
        keywords = {str(k).casefold() for k in (getattr(row, "keywords", ()) or ())}
        if "shroud" in keywords:
            continue
        if "hexproof" in keywords and getattr(row, "controller", None) != actor:
            continue
        refs.append(row.ref)
    refs.sort()
    return tuple(refs)


@dataclass(frozen=True, slots=True)
class ExterminateReplicateRetargetChoiceHandler:
    operation: str = EXTERMINATE_REPLICATE_OP
    handler_id: str = EXTERMINATE_RETARGET_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("115.7d", "702.56a", "702.56b", "707.10")
    capability_dependencies: tuple[str, ...] = EXTERMINATE_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_34_version",
        "player",
        "copy_count",
        "original_targets",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ExterminateReplicateCopiesIntent",)
    replay_fixture: str = "exterminate-replicate-retarget"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_49",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = effect.get("player") or context.actor
        copy_count = effect.get("copy_count")
        original_targets = tuple(str(t) for t in (effect.get("original_targets") or ()))
        if (
            type(actor) is not str
            or actor != context.actor
            or actor not in context.query.active_seats
            or type(copy_count) is not int
            or copy_count < 1
        ):
            raise SemanticChoiceError("Exterminate! replicate retarget effect is malformed")

        legal_refs = _legal_creature_refs(context.query, actor)
        if not legal_refs and not original_targets:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No legal creature targets available for copies."),
            )

        candidates = tuple(dict.fromkeys([*legal_refs, *original_targets]))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"Choose new target creature(s) for up to {copy_count} Exterminate! copy(ies) "
                    "(leave empty to keep original target)."
                ),
                choice=ObjectChoice(
                    "targets",
                    candidates,
                    ("battlefield",),
                    minimum=0,
                    maximum=copy_count,
                    optional=True,
                ),
                public_context=FrozenMap({
                    "copy_count": copy_count,
                    "original_targets": original_targets,
                }),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "player": actor,
                "copy_count": copy_count,
                "original_targets": original_targets,
                "_legal_refs": legal_refs,
            }),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        actor = effect.get("player")
        copy_count = effect.get("copy_count")
        original_targets = tuple(effect.get("original_targets") or ())
        legal_refs = set(effect.get("_legal_refs") or ())
        if (
            type(actor) is not str
            or not actor
            or type(copy_count) is not int
            or copy_count < 1
        ):
            raise SemanticChoiceError("Exterminate! replicate retarget continuation is invalid")

        default_target = original_targets[0] if original_targets else None
        raw_selected = response.get("targets", ())
        if not isinstance(raw_selected, (list, tuple)):
            raise SemanticChoiceError("Exterminate! replicate targets response must be a sequence")
        if len(raw_selected) > copy_count:
            raise SemanticChoiceError(f"Choose at most {copy_count} target(s) for Exterminate! copies")

        chosen: list[str] = []
        allowed = legal_refs | set(original_targets)
        for ref in raw_selected:
            if type(ref) is not str or ref not in allowed:
                raise SemanticChoiceError(f"Target {ref!r} is not a legal Exterminate! copy target")
            chosen.append(ref)

        while len(chosen) < copy_count:
            if default_target is None:
                raise SemanticChoiceError("Missing target for Exterminate! replicate copy")
            chosen.append(default_target)

        return SemanticChoiceCompletion(
            intents=(
                ExterminateReplicateCopiesIntent(
                    actor=actor,
                    stack_ref=continuation.stack_ref,
                    copy_count=copy_count,
                    chosen_targets=tuple(chosen),
                    reason="replicate_copy",
                ),
            )
        )


P2_B2_34_CHOICE_HANDLERS: tuple[Any, ...] = (
    ExterminateReplicateRetargetChoiceHandler(),
)


# === p2_b2_43_choices ===
def _row_is_permanent_card(row: Any) -> bool:
    raw_types = getattr(row, "types", None)
    if raw_types:
        tokens = {str(t).strip().casefold() for t in raw_types if str(t).strip()}
        if tokens & PERMANENT_TYPES:
            return True
    type_line = getattr(row, "type_line", "") or ""
    if type_line and is_permanent_type_line(type_line):
        return True
    return False


def _legal_graveyard_permanent_refs(query: Any, controller: str) -> tuple[str, ...]:
    rows = query.objects(zones=("graveyard",), owner=controller)
    refs = sorted(r.ref for r in rows if _row_is_permanent_card(r))
    return tuple(refs)


def _build_copy_intent(effect: Mapping[str, Any], copy_targets: tuple[str, ...]) -> BygoneMarvelsDescendCopyIntent:
    orig_targets = tuple(str(t) for t in (effect.get("original_targets") or ()))
    return BygoneMarvelsDescendCopyIntent(
        actor=str(effect["controller"]),
        stack_ref=str(effect["stack_ref"]),
        source_stack_ref=str(effect.get("source_stack_ref") or ""),
        original_targets=orig_targets,
        copy_targets=copy_targets,
        original_oracle_id=str(effect.get("original_oracle_id") or BYGONE_ORACLE_ID),
        original_card_name=str(effect.get("original_card_name") or BYGONE_NAME),
        reason=BYGONE_NAME,
    )


@dataclass(frozen=True, slots=True)
class BygoneMarvelsCopyTargetsChoiceHandler:
    requires_round_responder: bool = False
    operation: str = BYGONE_DESCEND_COPY_OP
    handler_id: str = BYGONE_DESCEND_COPY_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("207.2c", "603.4", "608.2b", "608.2n", "707.10", "707.10c")
    capability_dependencies: tuple[str, ...] = BYGONE_DESCEND_COPY_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_43_version",
        "controller",
        "stack_ref",
        "source_stack_ref",
        "original_targets",
        "original_oracle_id",
        "original_card_name",
        "copy_index",
        "chosen_copy_targets",
        "_candidate_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("BygoneMarvelsDescendCopyIntent",)
    replay_fixture: str = "bygone-marvels-descend-copy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_55",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the trigger controller chooses Bygone Marvels copy targets")

        legal_refs = _legal_graveyard_permanent_refs(context.query, controller)
        base_effect = {
            **dict(effect),
            "controller": controller,
            "stack_ref": str(effect["stack_ref"]),
            "source_stack_ref": str(effect.get("source_stack_ref") or ""),
            "original_targets": tuple(str(t) for t in (effect.get("original_targets") or ())),
            "original_oracle_id": str(effect.get("original_oracle_id") or BYGONE_ORACLE_ID),
            "original_card_name": str(effect.get("original_card_name") or BYGONE_NAME),
        }

        # CR 603.4: intervening "if" clause checked again on resolution.
        if len(legal_refs) < BYGONE_DESCEND_THRESHOLD:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(base_effect),
                auto_continue=AutoContinue(reason="Descend 8 not met on resolution; no copies created."),
                preparation_intents=(_build_copy_intent(base_effect, ()),),
            )

        copy_index = int(effect.get("copy_index", 1))
        chosen = tuple(str(t) for t in (effect.get("chosen_copy_targets") or ()))
        if copy_index > 2:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(base_effect),
                auto_continue=AutoContinue(reason="Both Bygone Marvels copy targets selected."),
                preparation_intents=(_build_copy_intent(base_effect, chosen),),
            )

        cont = FrozenMap({
            "op": self.operation,
            "p2_b2_43_version": 1,
            "controller": controller,
            "stack_ref": base_effect["stack_ref"],
            "source_stack_ref": base_effect["source_stack_ref"],
            "original_targets": base_effect["original_targets"],
            "original_oracle_id": base_effect["original_oracle_id"],
            "original_card_name": base_effect["original_card_name"],
            "copy_index": copy_index,
            "chosen_copy_targets": chosen,
            "_candidate_refs": legal_refs,
        })
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{BYGONE_NAME}: Choose a new target permanent card in your graveyard for copy {copy_index} (optional; skip to keep original target).",
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("graveyard",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="public",
                    owner_relation="you",
                ),
            ),
            continuation_effect=cont,
        )

    def complete(
        self,
        continuation_effect: Mapping[str, Any],
        selected_value: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect["controller"])
        if context.actor != controller:
            raise SemanticChoiceError("Only the trigger controller may complete Bygone Marvels copy targets")

        legal = set(str(r) for r in (continuation_effect.get("_candidate_refs") or ()))
        orig_targets = tuple(str(t) for t in (continuation_effect.get("original_targets") or ()))
        fallback = orig_targets[0] if orig_targets else ""

        chosen_list = list(str(t) for t in (continuation_effect.get("chosen_copy_targets") or ()))
        picked = ""
        if isinstance(selected_value, (list, tuple)) and selected_value:
            candidate = str(selected_value[0])
            if candidate not in legal:
                raise SemanticChoiceError(f"Illegal Bygone Marvels copy target: {candidate!r}")
            picked = candidate
        elif isinstance(selected_value, str) and selected_value:
            if selected_value not in legal:
                raise SemanticChoiceError(f"Illegal Bygone Marvels copy target: {selected_value!r}")
            picked = selected_value
        chosen_list.append(picked or fallback)

        copy_index = int(continuation_effect.get("copy_index", 1))
        if copy_index < 2:
            next_effect = {
                **dict(continuation_effect),
                "copy_index": copy_index + 1,
                "chosen_copy_targets": tuple(chosen_list),
            }
            return SemanticChoiceCompletion(
                intents=(),
                next_effect=FrozenMap(next_effect),
            )

        intent = _build_copy_intent(continuation_effect, tuple(chosen_list))
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_43_CHOICE_HANDLERS = (
    BygoneMarvelsCopyTargetsChoiceHandler(),
)


# === p2_b3_10_choices ===
def _unpack_state(
    effect: Mapping[str, Any],
) -> tuple[str, str, int, dict[str, Any], tuple[str, ...], tuple[tuple[str, ...], ...]]:
    if effect.get("p2_b3_10_version") != 1:
        raise SemanticChoiceError("Repeated Reverberation copy effect version is invalid")
    actor = effect.get("_actor")
    stack_ref = effect.get("_stack_ref")
    copy_count = effect.get("_copy_count", REPEATED_REVERBERATION_COPY_COUNT)
    raw_snap = effect.get("_snapshot")
    if (
        type(actor) is not str
        or not actor
        or type(stack_ref) is not str
        or not stack_ref
        or type(copy_count) is not int
        or copy_count < 1
        or not isinstance(raw_snap, Mapping)
    ):
        raise SemanticChoiceError("Repeated Reverberation copy effect is malformed")
    snap = thaw_value(raw_snap)
    legal = tuple(str(x) for x in (effect.get("_legal_retargets") or ()))
    raw_chosen = effect.get("_chosen_retargets") or ()
    chosen: list[tuple[str, ...]] = []
    for entry in raw_chosen:
        if isinstance(entry, (list, tuple)):
            chosen.append(tuple(str(x) for x in entry))
        else:
            raise SemanticChoiceError("Repeated Reverberation chosen retarget entry is malformed")
    return actor, stack_ref, copy_count, snap, legal, tuple(chosen)


@dataclass(frozen=True, slots=True)
class RepeatedReverberationCopyChoiceHandler:
    operation: str = REPEATED_REVERBERATION_COPY_OP
    handler_id: str = REPEATED_REVERBERATION_COPY_HANDLER_ID
    schema_version: int = 1
    family: str = "stack.copy"
    event: str = "resolve"
    rule_references: tuple[str, ...] = ("115.7d", "603.7", "606", "707.10")
    capability_dependencies: tuple[str, ...] = REPEATED_REVERBERATION_RUNTIME_DEPS
    requires_round_responder: bool = False

    def prepare(
        self,
        effect: Mapping[str, Any],
        query: Any,
        context: Any,
    ) -> SemanticChoicePreparation:
        del query, context
        actor, stack_ref, copy_count, snap, legal, chosen = _unpack_state(effect)
        orig_targets = tuple(str(t) for t in (snap.get("targets") or ()))
        if len(orig_targets) != 1 or not legal or len(chosen) >= copy_count:
            return AutoContinue(reason="no_retarget_choice_needed")
        copy_index = len(chosen) + 1
        orig_target = orig_targets[0]
        options = [orig_target] + [cand for cand in legal if cand != orig_target]
        return SemanticChoiceRequest(
            prompt=(
                f"{REPEATED_REVERBERATION_NAME}: choose target for copy "
                f"{copy_index} of {copy_count} (default: {orig_target})."
            ),
            choice=ScalarChoice(
                field_name="target",
                legal_values=tuple(options),
                optional=True,
            ),
            public_context={
                "card_name": REPEATED_REVERBERATION_NAME,
                "stack_ref": stack_ref,
                "copy_index": copy_index,
                "copy_count": copy_count,
                "original_target": orig_target,
                "actor": actor,
            },
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Mapping[str, Any] | None,
        query: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        del query, context
        actor, stack_ref, copy_count, snap, legal, chosen = _unpack_state(effect)
        orig_targets = tuple(str(t) for t in (snap.get("targets") or ()))

        if len(orig_targets) != 1 or not legal or len(chosen) >= copy_count:
            return SemanticChoiceCompletion(
                intents=(
                    RepeatedReverberationCopyIntent(
                        actor=actor,
                        stack_ref=stack_ref,
                        snapshot=effect["_snapshot"],
                        copy_count=copy_count,
                        new_targets_list=chosen,
                    ),
                ),
            )

        orig_target = orig_targets[0]
        allowed = {orig_target, *legal}
        raw_choice = (response or {}).get("target", orig_target)
        chosen_target = str(raw_choice) if raw_choice is not None else orig_target
        if chosen_target not in allowed:
            raise SemanticChoiceError(
                f"Illegal target {chosen_target!r} selected for {REPEATED_REVERBERATION_NAME} copy"
            )
        updated = (*chosen, (chosen_target,))
        if len(updated) >= copy_count:
            return SemanticChoiceCompletion(
                intents=(
                    RepeatedReverberationCopyIntent(
                        actor=actor,
                        stack_ref=stack_ref,
                        snapshot=effect["_snapshot"],
                        copy_count=copy_count,
                        new_targets_list=updated,
                    ),
                ),
            )
        next_effect = dict(effect)
        next_effect["_chosen_retargets"] = [list(entry) for entry in updated]
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


P2_B3_10_CHOICE_HANDLERS: tuple[Any, ...] = (
    RepeatedReverberationCopyChoiceHandler(),
)


# === p2_b5_57_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_ref",
            "object_ref",
            "sacrifice_ref",
            "creature_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-ref response: {type(response).__name__}")


def _extract_multi_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError("Target list must contain only strings")
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_refs",
            "selected_refs",
            "creature_refs",
            "refs",
            "value",
            "choice",
            "targets",
        ):
            if key in response:
                return _extract_multi_refs(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported multi-ref response: {type(response).__name__}")


@dataclass(frozen=True)
class VengefulVillagersChoiceHandler:
    handler_id: str = VENGEFUL_VILLAGERS_HANDLER_ID
    operation: str = VENGEFUL_VILLAGERS_OP
    capability: str = VENGEFUL_VILLAGERS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 508.1m", "CR 603.2", "CR 608.2b")
    capability_dependencies: tuple[str, ...] = (VENGEFUL_VILLAGERS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        opp_refs = legal_opponent_creatures(host_or_query, controller)
        if not opp_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_opponent_creature"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=f"{VENGEFUL_VILLAGERS_NAME}: Choose target creature an opponent controls to tap.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=opp_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                controller_relation="opponent",
            ),
            public_context=FrozenMap(
                {
                    "card_name": VENGEFUL_VILLAGERS_NAME,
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
        target_ref = _extract_single_ref(response, "target_ref")
        legal = set(legal_opponent_creatures(host_or_query, controller))
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal opponent creature target for {VENGEFUL_VILLAGERS_NAME}: {target_ref}"
            )
        tap_intent = VengefulVillagersTapIntent(
            controller=controller,
            source_ref=source_ref,
            target_ref=target_ref,
        )
        sac_effect = FrozenMap(
            {
                "op": VENGEFUL_VILLAGERS_SAC_OP,
                "controller": controller,
                "source_ref": source_ref,
                "target_ref": target_ref,
            }
        )
        return SemanticChoiceCompletion(intents=(tap_intent,), prepend_effects=(sac_effect,))


@dataclass(frozen=True)
class VengefulVillagersSacChoiceHandler:
    handler_id: str = VENGEFUL_VILLAGERS_SAC_HANDLER_ID
    operation: str = VENGEFUL_VILLAGERS_SAC_OP
    capability: str = VENGEFUL_VILLAGERS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 608.2b", "CR 701.17")
    capability_dependencies: tuple[str, ...] = (VENGEFUL_VILLAGERS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        candidates = legal_sac_artifacts_or_creatures(host_or_query, controller)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_artifact_or_creature_to_sacrifice"),
                continuation_effect=None,
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{VENGEFUL_VILLAGERS_NAME}: You may sacrifice an artifact or creature "
                "to put a stun counter on the chosen creature."
            ),
            choice=ScalarChoice(
                field_name="sacrifice_ref",
                legal_values=(VILLAGERS_OPTION_DECLINE, *candidates),
            ),
            public_context=FrozenMap(
                {
                    "card_name": VENGEFUL_VILLAGERS_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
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
        target_ref = str(effect.get("target_ref") or "")
        raw_choice = _extract_single_ref(response, "sacrifice_ref")
        if raw_choice == VILLAGERS_OPTION_DECLINE or raw_choice == "":
            return SemanticChoiceCompletion(
                intents=(
                    VengefulVillagersSacStunIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        sacrifice_ref="",
                    ),
                )
            )
        legal = set(legal_sac_artifacts_or_creatures(host_or_query, controller))
        if raw_choice not in legal:
            raise SemanticChoiceError(
                f"Illegal sacrifice choice for {VENGEFUL_VILLAGERS_NAME}: {raw_choice}"
            )
        return SemanticChoiceCompletion(
            intents=(
                VengefulVillagersSacStunIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    sacrifice_ref=raw_choice,
                ),
            )
        )


@dataclass(frozen=True)
class WaterbendersRestorationChoiceHandler:
    handler_id: str = WATERBENDERS_RESTORATION_HANDLER_ID
    operation: str = WATERBENDERS_RESTORATION_OP
    capability: str = WATERBENDERS_RESTORATION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 400.7", "CR 603.7", "CR 608.2b", "CR 701.10", "CR 701.67")
    capability_dependencies: tuple[str, ...] = (WATERBENDERS_RESTORATION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        own_refs = legal_own_creatures(host_or_query, controller)
        raw_x = effect.get("x_value")
        if isinstance(raw_x, int) and not isinstance(raw_x, bool):
            x_value = raw_x
            if x_value <= 0:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="waterbend_x_zero"),
                    continuation_effect=None,
                )
            if not own_refs:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_legal_own_creatures"),
                    continuation_effect=None,
                )
            minimum = min(x_value, len(own_refs))
            maximum = min(x_value, len(own_refs))
        else:
            x_value = len(own_refs)
            if not own_refs:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_legal_own_creatures"),
                    continuation_effect=None,
                )
            minimum = 0
            maximum = len(own_refs)

        request = SemanticChoiceRequest(
            prompt=f"{WATERBENDERS_RESTORATION_NAME}: Choose {maximum} target creature(s) you control to exile.",
            choice=ObjectChoice(
                field_name="target_refs",
                legal_refs=own_refs,
                zones=("battlefield",),
                minimum=minimum,
                maximum=maximum,
                controller_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "card_name": WATERBENDERS_RESTORATION_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_value,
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
        selected = _extract_multi_refs(response, "target_refs")
        if len(set(selected)) != len(selected):
            raise SemanticChoiceError(
                f"Duplicate targets are not allowed for {WATERBENDERS_RESTORATION_NAME}"
            )
        legal = set(legal_own_creatures(host_or_query, controller))
        for ref in selected:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature target for {WATERBENDERS_RESTORATION_NAME}: {ref}"
                )
        raw_x = effect.get("x_value")
        if isinstance(raw_x, int) and not isinstance(raw_x, bool):
            expected = min(max(raw_x, 0), len(legal))
            if len(selected) != expected:
                raise SemanticChoiceError(
                    f"{WATERBENDERS_RESTORATION_NAME} requires {expected} target(s), got {len(selected)}"
                )
            x_value = raw_x
        else:
            x_value = len(selected)
        turn_seq = _current_turn_sequence(host_or_query)
        intent = WaterbendersRestorationExileIntent(
            controller=controller,
            source_ref=source_ref,
            target_refs=selected,
            x_value=x_value,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B5_57_CHOICE_HANDLERS: tuple[Any, ...] = (
    VengefulVillagersChoiceHandler(),
    VengefulVillagersSacChoiceHandler(),
    WaterbendersRestorationChoiceHandler(),
)


__all__ = [
    "PerceptionBobbleheadChoiceHandler",
    "RenegadeSilentEndStepChoiceHandler",
    "BillPottsCopyChoiceHandler",
    "ClaraPreGameColorChoiceHandler",
    "ExterminateReplicateRetargetChoiceHandler",
    "P2_B2_34_CHOICE_HANDLERS",
    "BygoneMarvelsCopyTargetsChoiceHandler",
    "P2_B2_43_CHOICE_HANDLERS",
    "P2_B3_10_CHOICE_HANDLERS",
    "RepeatedReverberationCopyChoiceHandler",
]
