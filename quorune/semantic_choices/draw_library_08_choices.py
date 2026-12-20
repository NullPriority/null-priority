"""Consolidated P2 Stage B choices module: draw_library_08_choices.

Bundles: p2_b2_08_choices, p2_b2_16_choices, p2_b2_21_choices, p2_b2_37_choices, p2_b7_10_choices, p2_b7_12_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.draw_library_01_runtime import (
    CLAVILENO_ATTACK_HANDLER_ID,
    CLAVILENO_ATTACK_OP,
    CLAVILENO_RUNTIME_DEPS,
    ClavilenoGrantIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.draw_library_reverse_river_runtime import (
    DIARY_MINIMUM_EXILED,
    DIARY_UPKEEP_HANDLER_ID,
    DIARY_UPKEEP_OP,
    DIARY_UPKEEP_RUNTIME_DEPS,
    REVERSE_POLARITY_HANDLER_ID,
    REVERSE_POLARITY_MODES,
    REVERSE_POLARITY_OP,
    REVERSE_POLARITY_RUNTIME_DEPS,
    DiaryUpkeepCastIntent,
    ReverseThePolarityIntent,
)
from .model import (
    AutoContinue,
    CastOrDeclineChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.draw_library_03_runtime import (
    NYSSA_CHOOSE_TARGETS_HANDLER_ID,
    NYSSA_CHOOSE_TARGETS_OP,
    NYSSA_RUNTIME_DEPS,
    NYSSA_SACRIFICED_COUNT_CONTEXT,
    NYSSA_SACRIFICE_HANDLER_ID,
    NYSSA_SACRIFICE_OP,
    NyssaEnqueueReflexiveIntent,
    NyssaSacrificeArtifactsIntent,
)
from .model import (
    AutoContinue,
    ReferenceSetChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.draw_library_05_runtime import (
    MidnightCrusaderShuttleIntent,
    OPTION_GAIN_CONTROL,
    OPTION_SACRIFICE,
    SHUTTLE_CHOICE_OP,
    SHUTTLE_DEPS,
    SHUTTLE_HANDLER_ID,
    SHUTTLE_NAME,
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
from ..semantic_runtime.draw_library_emergent_exponential_runtime import (
    EMERGENT_SEQUENCE_CAPABILITY,
    EMERGENT_SEQUENCE_HANDLER_ID,
    EMERGENT_SEQUENCE_NAME,
    EMERGENT_SEQUENCE_OP,
    EXPONENTIAL_GROWTH_CAPABILITY,
    EXPONENTIAL_GROWTH_HANDLER_ID,
    EXPONENTIAL_GROWTH_NAME,
    EXPONENTIAL_GROWTH_OP,
    EmergentSequenceResolveIntent,
    ExponentialGrowthResolveIntent,
    _legal_basic_land_library_refs,
    _legal_creature_battlefield_refs,
)
from .semantic_choice_helpers_01 import shared_extract_single_ref_da9b516e as _extract_single_ref
from ..semantic_runtime.draw_library_graven_karfell_runtime import (
    GRAVEN_LORE_CAPABILITY,
    GRAVEN_LORE_HANDLER_ID,
    GRAVEN_LORE_NAME,
    GRAVEN_LORE_OP,
    KARFELL_HARBINGER_CAPABILITY,
    KARFELL_HARBINGER_HANDLER_ID,
    KARFELL_HARBINGER_NAME,
    KARFELL_HARBINGER_OP,
    GravenLoreResolveIntent,
    KarfellHarbingerManaIntent,
    _resolve_snow_mana_spent,
    _top_library_refs,
)


# === p2_b2_08_choices ===
def _is_legal_clavileno_row(row: Any, actor: str) -> bool:
    """Return True if ``row`` is a legal target: Vampire that isn't a Demon (not shrouded/hexproof)."""
    if row is None or row.phased_out:
        return False
    types = {str(t).casefold() for t in row.types}
    subtypes = {str(s).casefold() for s in row.subtypes}
    keywords = {str(k).casefold() for k in getattr(row, "keywords", ())}
    if "creature" not in types:
        return False
    if "vampire" not in subtypes or "demon" in subtypes:
        return False
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and row.controller != actor:
        return False
    return True


def _eligible_clavileno_candidates(
    query: Any,
    actor: str,
    attacker_refs: tuple[str, ...],
) -> FrozenMap:
    rows: dict[str, str] = {}
    for ref in attacker_refs:
        row = query.object(ref, zones=("battlefield",))
        if row is not None and _is_legal_clavileno_row(row, actor):
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class ClavilenoAttackChoiceHandler:
    operation: str = CLAVILENO_ATTACK_OP
    handler_id: str = CLAVILENO_ATTACK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.3d", "603.2", "613.1d", "613.1f")
    capability_dependencies: tuple[str, ...] = CLAVILENO_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_08_version",
        "player",
        "attacker_refs",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "ContinuousEffect(Layer.TYPE add Demon)",
        "ContinuousEffect(Layer.ABILITY add GrantedTriggeredAbilitySpec)",
    )
    replay_fixture: str = "clavileno-first-of-the-blessed"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_23",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        raw_refs = effect.get("attacker_refs")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or not isinstance(raw_refs, (list, tuple))
        ):
            raise SemanticChoiceError("Clavileño attack effect is malformed")
        attacker_refs = tuple(str(r) for r in raw_refs if type(r) is str and r)
        candidates = _eligible_clavileno_candidates(context.query, player, attacker_refs)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No attacking Vampire that isn't a Demon to target.",
                ),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose target attacking Vampire that isn't a Demon. "
                    "It becomes a Demon in addition to its other types and gains "
                    "\"When this creature dies, draw a card and create a tapped "
                    "4/3 white and black Vampire Demon creature token with flying.\""
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({}),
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
            raise SemanticChoiceError("Clavileño attack continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one attacking Vampire that isn't a Demon")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(
                f"Card {ref!r} is not a legal Clavileño attacking Vampire target"
            )
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("battlefield",))
        if (
            row is None
            or row.logical_object_id != expected_logical
            or not _is_legal_clavileno_row(row, player)
        ):
            return SemanticChoiceCompletion()
        intent = ClavilenoGrantIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            target_ref=ref,
            expected_logical_object_id=expected_logical,
            reason=str(
                continuation.semantic_frame.label
                if hasattr(continuation.semantic_frame, "label")
                else "Clavileño, First of the Blessed"
            ),
        )
        return SemanticChoiceCompletion(intents=(intent,))


# === p2_b2_16_choices ===
@dataclass(frozen=True, slots=True)
class ReverseThePolarityModeChoiceHandler:
    operation: str = REVERSE_POLARITY_OP
    handler_id: str = REVERSE_POLARITY_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("509.1b", "611.2c", "613.4d", "700.2", "701.5")
    capability_dependencies: tuple[str, ...] = REVERSE_POLARITY_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_16_version",
        "modes",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("ReverseThePolarityIntent",)
    replay_fixture: str = "reverse-the-polarity"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_31",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        modes = effect.get("modes") or REVERSE_POLARITY_MODES
        if tuple(modes) != REVERSE_POLARITY_MODES:
            raise SemanticChoiceError("Reverse the Polarity mode list is invalid")
        source_obj = context.source.object_id if context.source is not None else ""
        source_log = context.source.logical_object_id if context.source is not None else ""
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose one — Counter all other spells; "
                    "Switch each creature's power and toughness until end of turn; "
                    "or Creatures can't be blocked this turn."
                ),
                choice=ScalarChoice("mode", legal_values=REVERSE_POLARITY_MODES),
                public_context=FrozenMap({"modes": list(REVERSE_POLARITY_MODES)}),
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "modes": list(REVERSE_POLARITY_MODES),
                    "_source_object_id": source_obj or "",
                    "_source_logical_object_id": source_log or "",
                }
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        mode = response.get("mode")
        if type(mode) is not str or mode not in REVERSE_POLARITY_MODES:
            raise SemanticChoiceError(f"Choose one valid Reverse the Polarity mode, got {mode!r}")
        effect = continuation.effect
        actor = continuation.semantic_frame.controller
        source_obj = str(effect.get("_source_object_id") or "") or None
        source_log = str(effect.get("_source_logical_object_id") or "") or None
        intent = ReverseThePolarityIntent(
            actor=actor,
            stack_ref=continuation.stack_ref,
            mode=mode,
            source_object_id=source_obj,
            source_logical_object_id=source_log,
            reason="Reverse the Polarity",
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class RiverSongsDiaryUpkeepCastChoiceHandler:
    operation: str = DIARY_UPKEEP_OP
    handler_id: str = DIARY_UPKEEP_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("118.9", "603.4", "607.2a")
    capability_dependencies: tuple[str, ...] = DIARY_UPKEEP_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_16_version",
        "minimum_exiled",
        "optional",
        "_diary_object_id",
        "_diary_logical_object_id",
        "_exiled_refs",
        "_chosen_ref",
        "_chosen_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "card",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("DiaryUpkeepCastIntent",)
    replay_fixture: str = "river-songs-diary"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_31",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        exiled_refs = tuple(effect.get("_exiled_refs") or ())
        chosen_ref = effect.get("_chosen_ref")
        chosen_logical_id = effect.get("_chosen_logical_object_id")
        if (
            len(exiled_refs) < DIARY_MINIMUM_EXILED
            or type(chosen_ref) is not str
            or not chosen_ref
            or type(chosen_logical_id) is not str
            or not chosen_logical_id
        ):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Fewer than four cards remain exiled with River Song's Diary.",
                ),
            )
        option = FrozenMap(
            {
                "id": f"diary_free:{chosen_ref}",
                "card": chosen_ref,
                "from": "exile",
                "without_paying_mana_cost": True,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"River Song's Diary chose {chosen_ref} at random. "
                    f"You may cast it without paying its mana cost."
                ),
                choice=CastOrDeclineChoice((option,), allow_decline=True),
                public_context=FrozenMap({"card": chosen_ref, "exiled_count": len(exiled_refs)}),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        choice = response.get("choice")
        if choice not in {"cast", "decline"}:
            raise SemanticChoiceError("Choose 'cast' or 'decline' for River Song's Diary")
        if choice == "decline":
            return SemanticChoiceCompletion()
        effect = continuation.effect
        chosen_ref = effect.get("_chosen_ref")
        chosen_logical_id = effect.get("_chosen_logical_object_id")
        if type(chosen_ref) is not str or not chosen_ref or type(chosen_logical_id) is not str or not chosen_logical_id:
            return SemanticChoiceCompletion()
        row = query.object(chosen_ref, zones=("exile",))
        if row is None or row.logical_object_id != chosen_logical_id:
            return SemanticChoiceCompletion()
        cast_payload = response.get("cast")
        if cast_payload is not None and not isinstance(cast_payload, Mapping):
            raise SemanticChoiceError("Cast parameters must be a mapping")
        intent = DiaryUpkeepCastIntent(
            actor=continuation.semantic_frame.controller,
            stack_ref=continuation.stack_ref,
            card_ref=chosen_ref,
            expected_logical_object_id=chosen_logical_id,
            response=FrozenMap(dict(cast_payload or {})),
            reason="River Song's Diary",
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_16_CHOICE_HANDLERS = (
    ReverseThePolarityModeChoiceHandler(),
    RiverSongsDiaryUpkeepCastChoiceHandler(),
)


# === p2_b2_21_choices ===
def _logical_pairs_from_map(raw_map: Any, chosen: tuple[str, ...]) -> tuple[tuple[str, str], ...]:
    if not isinstance(raw_map, Mapping):
        return ()
    pairs: list[tuple[str, str]] = []
    for ref in chosen:
        if ref in raw_map:
            pairs.append((ref, str(raw_map[ref])))
    pairs.sort()
    return tuple(pairs)


@dataclass(frozen=True, slots=True)
class NyssaSacrificeArtifactsChoiceHandler:
    operation: str = NYSSA_SACRIFICE_OP
    handler_id: str = NYSSA_SACRIFICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.1", "603.12", "701.17a")
    capability_dependencies: tuple[str, ...] = NYSSA_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_21_version",
        "player",
        "_source_object_id",
        "_source_logical_object_id",
        "_legal_artifacts",
        "_artifact_logical_ids",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("execute_nyssa_sacrifice_artifacts_intent",)
    replay_fixture: str = "nyssa_of_traken"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_37",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("Nyssa artifact sacrifice effect is malformed")
        legal = tuple(str(r) for r in (effect.get("_legal_artifacts") or ()))
        logical_map = dict(effect.get("_artifact_logical_ids") or {})
        continuation = FrozenMap({
            **dict(effect),
            "_legal_artifacts": legal,
            "_artifact_logical_ids": FrozenMap(logical_map),
        })
        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                auto_continue=AutoContinue(reason="No controlled artifacts to sacrifice."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Sacrifice any number of artifacts you control.",
                choice=ReferenceSetChoice(
                    "artifacts",
                    legal,
                    minimum=0,
                    maximum=len(legal),
                    distinct=True,
                ),
                public_context=FrozenMap({"source": "Nyssa of Traken", "max_artifacts": len(legal)}),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        if type(player) is not str or player not in query.active_seats:
            raise SemanticChoiceError("Nyssa artifact sacrifice continuation is malformed")
        legal = tuple(str(r) for r in (effect.get("_legal_artifacts") or ()))
        legal_set = set(legal)
        raw = response.get("artifacts", ()) if response else ()
        if not isinstance(raw, (list, tuple)):
            raise SemanticChoiceError("Nyssa artifact sacrifice selection must be a list of refs")
        chosen = tuple(str(r) for r in raw)
        if len(set(chosen)) != len(chosen) or any(r not in legal_set for r in chosen):
            raise SemanticChoiceError("Selected artifacts must be distinct controlled artifacts")
        intent = NyssaSacrificeArtifactsIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            artifact_refs=chosen,
            expected_logical_ids=_logical_pairs_from_map(effect.get("_artifact_logical_ids"), chosen),
            reason="Nyssa of Traken Sonic Booster",
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class NyssaReflexiveTargetChoiceHandler:
    operation: str = NYSSA_CHOOSE_TARGETS_OP
    handler_id: str = NYSSA_CHOOSE_TARGETS_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("115.1d", "603.12", "608.2b", "701.26a")
    capability_dependencies: tuple[str, ...] = NYSSA_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_21_version",
        "player",
        "_source_object_id",
        "_source_logical_object_id",
        NYSSA_SACRIFICED_COUNT_CONTEXT,
        "_legal_targets",
        "_target_logical_ids",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("execute_nyssa_enqueue_reflexive_intent",)
    replay_fixture: str = "nyssa_of_traken"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_37",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("Nyssa reflexive target effect is malformed")
        count = int(effect.get(NYSSA_SACRIFICED_COUNT_CONTEXT, 0))
        if count <= 0:
            continuation = FrozenMap({
                **dict(effect),
                "_legal_targets": (),
                "_target_logical_ids": FrozenMap({}),
            })
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                auto_continue=AutoContinue(reason="No artifacts sacrificed; reflexive ability does not trigger."),
            )
        legal = tuple(str(r) for r in (effect.get("_legal_targets") or ()))
        logical_map = dict(effect.get("_target_logical_ids") or {})
        continuation = FrozenMap({
            **dict(effect),
            "_legal_targets": legal,
            "_target_logical_ids": FrozenMap(logical_map),
        })
        if not legal:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                auto_continue=AutoContinue(
                    reason="No legal creature targets; reflexive trigger draws without targets.",
                ),
            )
        max_targets = min(count, len(legal))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"Choose up to {max_targets} target creature(s) to tap (you still draw {count} card(s)).",
                choice=ReferenceSetChoice(
                    "targets",
                    legal,
                    minimum=0,
                    maximum=max_targets,
                    distinct=True,
                ),
                public_context=FrozenMap({
                    "source": "Nyssa of Traken",
                    "sacrificed_count": count,
                    "max_targets": max_targets,
                }),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        if type(player) is not str or player not in query.active_seats:
            raise SemanticChoiceError("Nyssa reflexive target continuation is malformed")
        count = int(effect.get(NYSSA_SACRIFICED_COUNT_CONTEXT, 0))
        if count <= 0:
            return SemanticChoiceCompletion(intents=())
        legal = tuple(str(r) for r in (effect.get("_legal_targets") or ()))
        legal_set = set(legal)
        raw = response.get("targets", ()) if response else ()
        if not isinstance(raw, (list, tuple)):
            raise SemanticChoiceError("Nyssa reflexive target selection must be a list of refs")
        chosen = tuple(str(r) for r in raw)
        if len(set(chosen)) != len(chosen) or any(r not in legal_set for r in chosen):
            raise SemanticChoiceError("Selected targets must be distinct legal creatures")
        if len(chosen) > count:
            raise SemanticChoiceError("Cannot choose more targets than artifacts sacrificed")
        intent = NyssaEnqueueReflexiveIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_object_id=str(effect.get("_source_object_id") or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            sacrificed_count=count,
            target_refs=chosen,
            target_logical_ids=_logical_pairs_from_map(effect.get("_target_logical_ids"), chosen),
            reason="Nyssa of Traken Sonic Booster",
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_21_CHOICE_HANDLERS: tuple[Any, ...] = (
    NyssaSacrificeArtifactsChoiceHandler(),
    NyssaReflexiveTargetChoiceHandler(),
)


# === p2_b2_37_choices ===
def _legal_creatures_controlled_by(query: Any, player: str) -> list[Any]:
    rows = query.objects(zones=("battlefield",), controller=player)
    legal: list[Any] = []
    for row in rows:
        if getattr(row, "phased_out", False):
            continue
        types = {str(t).casefold() for t in (getattr(row, "types", ()) or ())}
        if "creature" not in types:
            continue
        legal.append(row)
    return sorted(legal, key=lambda r: r.ref)


def _build_intent(
    effect: Mapping[str, Any],
    *,
    choice: str,
    selected_ref: str = "",
    selected_logical_id: str = "",
) -> MidnightCrusaderShuttleIntent:
    return MidnightCrusaderShuttleIntent(
        actor=str(effect["controller"]),
        stack_ref=str(effect["stack_ref"]),
        defending_player=str(effect["defending_player"]),
        choice=choice,
        selected_ref=selected_ref,
        selected_logical_id=selected_logical_id,
        source_object_id=str(effect.get("source_object_id") or ""),
        source_logical_object_id=str(effect.get("source_logical_object_id") or ""),
        reason=SHUTTLE_NAME,
    )


@dataclass(frozen=True, slots=True)
class MidnightCrusaderShuttleVillainousChoiceHandler:
    requires_round_responder: bool = True
    operation: str = SHUTTLE_CHOICE_OP
    handler_id: str = SHUTTLE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.4", "508.4c", "603.2", "608.2b", "701.17a", "701.55a", "701.55b")
    capability_dependencies: tuple[str, ...] = SHUTTLE_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_37_version",
        "controller",
        "stack_ref",
        "defending_player",
        "source_object_id",
        "source_logical_object_id",
        "chosen_option",
        "step",
        "_candidate_pairs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("MidnightCrusaderShuttleIntent",)
    replay_fixture: str = "midnight-crusader-shuttle-villainous"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_52",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        defending = str(effect.get("defending_player") or "")
        if not defending or defending not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                auto_continue=AutoContinue(reason="Defending player is no longer in the game."),
                preparation_intents=(),
            )

        step = str(effect.get("step") or "villainous_option")
        chosen_option = str(effect.get("chosen_option") or "")

        if step == "villainous_option":
            # Ruling 2023-10-13: defending player can ALWAYS choose either option.
            base = {
                **dict(effect),
                "controller": controller,
                "defending_player": defending,
                "step": "villainous_option",
            }
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{SHUTTLE_NAME}: Face a villainous choice — "
                        "sacrifice a creature of your choice, or your opponent gains control "
                        "of a creature of their choice you control until end of turn, taps it, "
                        "and it's attacking you."
                    ),
                    choice=ScalarChoice(
                        field_name="option",
                        legal_values=(OPTION_SACRIFICE, OPTION_GAIN_CONTROL),
                    ),
                    public_context=FrozenMap({
                        "defending_player": defending,
                        "controller": controller,
                        "step": "villainous_option",
                    }),
                ),
                continuation_effect=FrozenMap(base),
            )

        # Step 2: select creature based on chosen_option.
        creatures = _legal_creatures_controlled_by(context.query, defending)
        if not creatures:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "controller": controller}),
                auto_continue=AutoContinue(
                    reason=f"{defending} controls no creatures; villainous choice {chosen_option} is a no-op."
                ),
                preparation_intents=(_build_intent(effect, choice=chosen_option),),
            )

        refs = tuple(r.ref for r in creatures)
        pairs = tuple((r.ref, str(r.logical_object_id)) for r in creatures)
        prompt = (
            f"{SHUTTLE_NAME}: Sacrifice a creature you control."
            if chosen_option == OPTION_SACRIFICE
            else f"{SHUTTLE_NAME}: Choose a creature {defending} controls to gain control of until end of turn, tap, and put attacking {defending}."
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=prompt,
                choice=ObjectChoice(
                    field_name="creature",
                    legal_refs=refs,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                    controller_relation="self" if chosen_option == OPTION_SACRIFICE else "opponent",
                ),
                public_context=FrozenMap({
                    "defending_player": defending,
                    "controller": controller,
                    "chosen_option": chosen_option,
                    "step": "select_creature",
                }),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "controller": controller,
                "defending_player": defending,
                "chosen_option": chosen_option,
                "step": "select_creature",
                "_candidate_pairs": pairs,
            }),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], context: Any) -> SemanticChoiceCompletion:
        effect = continuation.effect
        step = str(effect.get("step") or "villainous_option")
        controller = str(effect.get("controller") or context.stack_controller)
        defending = str(effect.get("defending_player") or "")

        if step == "villainous_option":
            chosen_raw = response.get("option") if isinstance(response, Mapping) else response
            chosen_option = str(chosen_raw or "")
            if chosen_option not in (OPTION_SACRIFICE, OPTION_GAIN_CONTROL):
                raise SemanticChoiceError(
                    f"Must choose exactly one of {OPTION_SACRIFICE!r} or {OPTION_GAIN_CONTROL!r}"
                )
            creatures = _legal_creatures_controlled_by(context.query, defending)
            if not creatures:
                return SemanticChoiceCompletion(
                    intents=(_build_intent(effect, choice=chosen_option),),
                )
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap({
                        "op": self.operation,
                        "p2_b2_37_version": 1,
                        "controller": controller,
                        "stack_ref": str(effect["stack_ref"]),
                        "defending_player": defending,
                        "source_object_id": str(effect.get("source_object_id") or ""),
                        "source_logical_object_id": str(effect.get("source_logical_object_id") or ""),
                        "chosen_option": chosen_option,
                        "step": "select_creature",
                    }),
                ),
            )

        # step == "select_creature"
        chosen_option = str(effect.get("chosen_option") or "")
        chosen_raw = response.get("creature") if isinstance(response, Mapping) else response
        if isinstance(chosen_raw, (list, tuple)):
            if len(chosen_raw) != 1:
                raise SemanticChoiceError("Must choose exactly one creature")
            ref = str(chosen_raw[0])
        else:
            ref = str(chosen_raw or "")
        pairs = {str(p[0]): str(p[1]) for p in (effect.get("_candidate_pairs") or ())}
        if ref not in pairs:
            raise SemanticChoiceError(f"Chosen creature {ref!r} is not legal for {SHUTTLE_NAME}")
        return SemanticChoiceCompletion(
            intents=(
                _build_intent(
                    effect,
                    choice=chosen_option,
                    selected_ref=ref,
                    selected_logical_id=pairs[ref],
                ),
            ),
        )


P2_B2_37_CHOICE_HANDLERS = (
    MidnightCrusaderShuttleVillainousChoiceHandler(),
)


# === p2_b7_10_choices ===
def _extract_optional_single_ref(response: Any, field_name: str) -> str | None:
    if response is None or response == "" or response == [] or response == ():
        return None
    if isinstance(response, Mapping):
        for key in (field_name, "selected_ref", "target_ref", "ref", "value", "choice"):
            if key in response:
                val = response[key]
                if val is None or val == "" or val == [] or val == ():
                    return None
                if isinstance(val, str):
                    return val
                if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                    return val[0]
        return None
    return _extract_single_ref(response, field_name)


def _resolve_x_value(item: Any, effect: Mapping[str, Any]) -> int:
    for candidate in (
        effect.get("x_value"),
        getattr(item, "x_value", None),
        (getattr(item, "context", None) or {}).get("x_value")
        if isinstance(getattr(item, "context", None), Mapping)
        else None,
    ):
        if isinstance(candidate, int) and not isinstance(candidate, bool):
            return max(0, candidate)
    return 0


class EmergentSequenceChoiceHandler:
    handler_id: str = EMERGENT_SEQUENCE_HANDLER_ID
    operation: str = EMERGENT_SEQUENCE_OP
    capability: str = EMERGENT_SEQUENCE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1",
        "CR 205.1b",
        "CR 208.3",
        "CR 400.7",
        "CR 608.2",
        "CR 701.19",
        "CR 701.20",
    )
    capability_dependencies: tuple[str, ...] = (EMERGENT_SEQUENCE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = _legal_basic_land_library_refs(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_basic_land_in_library"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    EmergentSequenceResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        selected_ref=None,
                    ),
                ),
            )
        request = SemanticChoiceRequest(
            prompt=f"{EMERGENT_SEQUENCE_NAME}: choose up to one basic land card from your library.",
            choice=ObjectChoice(
                field_name="selected_ref",
                zones=("library",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": EMERGENT_SEQUENCE_NAME,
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
        selected_ref = _extract_optional_single_ref(response, "selected_ref")
        if selected_ref is not None and selected_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal basic land selection for {EMERGENT_SEQUENCE_NAME}: {selected_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                EmergentSequenceResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    selected_ref=selected_ref,
                ),
            ),
        )


class ExponentialGrowthChoiceHandler:
    handler_id: str = EXPONENTIAL_GROWTH_HANDLER_ID
    operation: str = EXPONENTIAL_GROWTH_OP
    capability: str = EXPONENTIAL_GROWTH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3a",
        "CR 115.1",
        "CR 400.7",
        "CR 608.2",
        "CR 613.4c",
    )
    capability_dependencies: tuple[str, ...] = (EXPONENTIAL_GROWTH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = _resolve_x_value(item, effect)
        legal_refs = _legal_creature_battlefield_refs(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{EXPONENTIAL_GROWTH_NAME}: choose target creature (X={x_value}).",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": EXPONENTIAL_GROWTH_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_value,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap({**dict(effect), "x_value": x_value}),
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
        x_value = _resolve_x_value(item, effect)
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {EXPONENTIAL_GROWTH_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                ExponentialGrowthResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    x_value=x_value,
                ),
            ),
        )


P2_B7_10_CHOICE_HANDLERS: tuple[Any, ...] = (
    EmergentSequenceChoiceHandler(),
    ExponentialGrowthChoiceHandler(),
)


# === p2_b7_12_choices ===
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


class GravenLoreChoiceHandler:
    handler_id: str = GRAVEN_LORE_HANDLER_ID
    operation: str = GRAVEN_LORE_OP
    capability: str = GRAVEN_LORE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 107.4h", "CR 121.1", "CR 608.2", "CR 701.18")
    capability_dependencies: tuple[str, ...] = (GRAVEN_LORE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        scry_count = _resolve_snow_mana_spent(effect, item)
        legal_refs = _top_library_refs(host_or_query, controller, scry_count)
        if not legal_refs:
            cont = dict(effect)
            cont["controller"] = controller
            cont["source_ref"] = source_ref
            cont["snow_mana_spent"] = scry_count
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_cards_to_scry"),
                continuation_effect=FrozenMap(cont),
            )
        request = SemanticChoiceRequest(
            prompt=(
                f"{GRAVEN_LORE_NAME}: scry {len(legal_refs)} — choose any number "
                "of cards to put on the bottom of your library."
            ),
            choice=ObjectChoice(
                field_name="bottom_refs",
                zones=("library",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(len(legal_refs), len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": GRAVEN_LORE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "scry_count": scry_count,
                }
            ),
        )
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        cont["snow_mana_spent"] = scry_count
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
        scry_count = _resolve_snow_mana_spent(effect, item)
        if request is None:
            return SemanticChoiceCompletion(
                intents=(
                    GravenLoreResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        scry_count=scry_count,
                        top_refs=(),
                        bottom_refs=(),
                    ),
                ),
                prepend_effects=(),
            )
        legal_refs = tuple(request.choice.legal_refs)
        bottom_refs = _extract_ref_tuple(response, "bottom_refs")
        if len(set(bottom_refs)) != len(bottom_refs):
            raise SemanticChoiceError(
                f"Duplicate card refs in {GRAVEN_LORE_NAME} scry selection: {bottom_refs!r}"
            )
        for ref in bottom_refs:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal card ref for {GRAVEN_LORE_NAME} scry: {ref!r}"
                )
        bottom_set = set(bottom_refs)
        top_refs = tuple(r for r in legal_refs if r not in bottom_set)
        return SemanticChoiceCompletion(
            intents=(
                GravenLoreResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    scry_count=scry_count,
                    top_refs=top_refs,
                    bottom_refs=bottom_refs,
                ),
            ),
            prepend_effects=(),
        )


class KarfellHarbingerChoiceHandler:
    handler_id: str = KARFELL_HARBINGER_HANDLER_ID
    operation: str = KARFELL_HARBINGER_OP
    capability: str = KARFELL_HARBINGER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 106.6", "CR 602.2", "CR 605.1", "CR 702.143")
    capability_dependencies: tuple[str, ...] = (KARFELL_HARBINGER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="mana_ability_auto_resolve"),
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
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        return SemanticChoiceCompletion(
            intents=(
                KarfellHarbingerManaIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                ),
            ),
            prepend_effects=(),
        )


P2_B7_12_CHOICE_HANDLERS: tuple[Any, ...] = (
    GravenLoreChoiceHandler(),
    KarfellHarbingerChoiceHandler(),
)


__all__ = [
    "ClavilenoAttackChoiceHandler",
    "P2_B2_16_CHOICE_HANDLERS",
    "ReverseThePolarityModeChoiceHandler",
    "RiverSongsDiaryUpkeepCastChoiceHandler",
    "NyssaReflexiveTargetChoiceHandler",
    "NyssaSacrificeArtifactsChoiceHandler",
    "P2_B2_21_CHOICE_HANDLERS",
    "MidnightCrusaderShuttleVillainousChoiceHandler",
    "P2_B2_37_CHOICE_HANDLERS",
]
