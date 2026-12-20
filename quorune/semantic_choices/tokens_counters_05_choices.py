"""Consolidated P2 Stage B choices module: tokens_counters_05_choices.

Bundles: p2_b2_10_choices, p2_b2_17_choices, p2_b4_57_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.tokens_counters_02_runtime import (
    BLINK_CH13_HANDLER_ID,
    BLINK_CH13_OP,
    BLINK_CH13_RUNTIME_DEPS,
    BlinkShuffleInvestigateIntent,
    CRISIS_MODES,
    CRISIS_MODE_HANDLER_ID,
    CRISIS_MODE_OP,
    CRISIS_RUNTIME_DEPS,
    CrisisOfConscienceDestroyIntent,
    XOLATOYAC_FLOOD_HANDLER_ID,
    XOLATOYAC_FLOOD_OP,
    XOLATOYAC_FLOOD_RUNTIME_DEPS,
    XolatoyacFloodLandIntent,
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
from .semantic_choice_helpers_01 import shared_is_targetable_by_9f2f4d26 as _is_targetable_by
from ..semantic_runtime.tokens_counters_01_runtime import (
    CURSE_OF_FENRIC_CH1_HANDLER_ID,
    CURSE_OF_FENRIC_CH1_OP,
    CURSE_OF_FENRIC_CH1_RUNTIME_DEPS,
    CURSE_OF_FENRIC_CH2_HANDLER_ID,
    CURSE_OF_FENRIC_CH2_OP,
    CURSE_OF_FENRIC_CH2_RUNTIME_DEPS,
    CURSE_OF_FENRIC_CH3_HANDLER_ID,
    CURSE_OF_FENRIC_CH3_OP,
    CURSE_OF_FENRIC_CH3_RUNTIME_DEPS,
    CURSE_OF_FENRIC_NAME,
    CurseOfFenricCh1Intent,
    CurseOfFenricCh2Intent,
    CurseOfFenricCh3Intent,
    DAY_OF_DOCTOR_CH4_HANDLER_ID,
    DAY_OF_DOCTOR_CH4_OP,
    DAY_OF_DOCTOR_CH4_RUNTIME_DEPS,
    DAY_OF_DOCTOR_NAME,
    DayOfTheDoctorCh4Intent,
)
from ..semantic_runtime.tokens_counters_10_runtime import (
    ALLIANCE_OF_ARMS_CAPABILITY,
    ALLIANCE_OF_ARMS_HANDLER_ID,
    ALLIANCE_OF_ARMS_NAME,
    ALLIANCE_OF_ARMS_OP,
    AllianceOfArmsIntent,
    DEATH_MUTATION_CAPABILITY,
    DEATH_MUTATION_HANDLER_ID,
    DEATH_MUTATION_NAME,
    DEATH_MUTATION_OP,
    DeathMutationIntent,
    _available_mana_in_pool,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    join_forces_turn_order,
    legal_targets_for_death_mutation,
)
from .semantic_choice_helpers_01 import shared_resolve_actor_d65c6cbd as _resolve_actor


# === p2_b2_10_choices ===
def _has_type_row(row: Any, card_type: str) -> bool:
    return card_type.casefold() in {str(t).casefold() for t in row.types}




def _eligible_battlefield_targets(query: Any, actor: str, card_type: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",)):
        if row.phased_out or not _has_type_row(row, card_type) or not _is_targetable_by(row, actor):
            continue
        rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


def _reason(continuation: Any, default: str) -> str:
    frame = getattr(continuation, "semantic_frame", None)
    label = getattr(frame, "label", None)
    return str(label) if isinstance(label, str) and label else default


@dataclass(frozen=True, slots=True)
class XolatoyacFloodChoiceHandler:
    operation: str = XOLATOYAC_FLOOD_OP
    handler_id: str = XOLATOYAC_FLOOD_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1", "305.7", "603.2", "613.1d")
    capability_dependencies: tuple[str, ...] = XOLATOYAC_FLOOD_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_10_version",
        "player",
        "counter",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("CounterPlacementRequest(flood) + Layer 4 ContinuousEffect(Island)",)
    replay_fixture: str = "xolatoyac-the-smiling-flood"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_25",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        counter = str(effect.get("counter") or "flood")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or counter != "flood"
        ):
            raise SemanticChoiceError("Xolatoyac flood land effect is malformed")
        candidates = _eligible_battlefield_targets(context.query, player, "land")
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No legal land target for flood counter."),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Put a flood counter on target land. That land is an Island in addition to its other types while it has a flood counter on it.",
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({"counter": counter}),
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
        counter = str(effect.get("counter") or "flood")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or counter != "flood"
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Xolatoyac flood land continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one target land")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal target land")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("battlefield",))
        if (
            row is None
            or row.phased_out
            or row.logical_object_id != expected_logical
            or not _has_type_row(row, "land")
            or not _is_targetable_by(row, player)
        ):
            return SemanticChoiceCompletion()
        intent = XolatoyacFloodLandIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            target_ref=ref,
            expected_logical_object_id=expected_logical,
            counter=counter,
            reason=_reason(continuation, "Xolatoyac, the Smiling Flood"),
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class BlinkShuffleInvestigateChoiceHandler:
    operation: str = BLINK_CH13_OP
    handler_id: str = BLINK_CH13_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("608.2b", "701.16a", "701.20a", "714.2b")
    capability_dependencies: tuple[str, ...] = BLINK_CH13_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_10_version",
        "player",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("move_card(library) + shuffle_library(owner) + create_tokens(Clue, owner)",)
    replay_fixture: str = "blink-saga-chapters"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_25",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Blink chapter I/III effect is malformed")
        candidates = _eligible_battlefield_targets(context.query, player, "creature")
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No legal creature target to shuffle into its owner's library."),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose target creature. Its owner shuffles it into their library, then investigates.",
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
            raise SemanticChoiceError("Blink chapter I/III continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one target creature")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal target creature")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("battlefield",))
        if (
            row is None
            or row.phased_out
            or row.logical_object_id != expected_logical
            or not _has_type_row(row, "creature")
            or not _is_targetable_by(row, player)
        ):
            return SemanticChoiceCompletion()
        intent = BlinkShuffleInvestigateIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            target_ref=ref,
            expected_logical_object_id=expected_logical,
            reason=_reason(continuation, "Blink"),
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class CrisisOfConscienceModeChoiceHandler:
    operation: str = CRISIS_MODE_OP
    handler_id: str = CRISIS_MODE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("700.2", "701.8", "701.8b")
    capability_dependencies: tuple[str, ...] = CRISIS_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_10_version",
        "player",
        "modes",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("destroy_permanent_refs",)
    replay_fixture: str = "crisis-of-conscience"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_25",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Crisis of Conscience effect is malformed")
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose one — Destroy all tokens; or destroy all nonland, nontoken permanents.",
                choice=ScalarChoice("mode", legal_values=CRISIS_MODES),
                public_context=FrozenMap({"modes": CRISIS_MODES}),
            ),
            continuation_effect=FrozenMap({
                "op": CRISIS_MODE_OP,
                "p2_b2_10_version": 1,
                "player": player,
                "modes": list(CRISIS_MODES),
            }),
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
            raise SemanticChoiceError("Crisis of Conscience continuation is invalid")
        mode = response.get("mode")
        if type(mode) is not str or mode not in CRISIS_MODES:
            raise SemanticChoiceError(f"Invalid Crisis of Conscience mode {mode!r}")
        intent = CrisisOfConscienceDestroyIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            mode=mode,
            reason=_reason(continuation, "Crisis of Conscience"),
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_10_CHOICE_HANDLERS = (
    XolatoyacFloodChoiceHandler(),
    BlinkShuffleInvestigateChoiceHandler(),
    CrisisOfConscienceModeChoiceHandler(),
)


# === p2_b2_17_choices ===
def _label(continuation: Any, fallback: str) -> str:
    frame = getattr(continuation, "semantic_frame", None)
    if frame is not None and hasattr(frame, "label") and frame.label:
        return str(frame.label)
    return fallback


# ---------------------------------------------------------------------------
# 1. The Curse of Fenric — Chapter I
# ---------------------------------------------------------------------------


def _fenric_ch1_next_preparation(
    *,
    effect: Mapping[str, Any],
    remaining_seats: list[str],
    chosen: list[list[str]],
    seat_candidates: Mapping[str, Mapping[str, str]],
    actor: str,
    stack_ref: str,
    reason: str,
) -> SemanticChoicePreparation | SemanticChoiceCompletion:
    while remaining_seats:
        seat = remaining_seats[0]
        raw_cands = seat_candidates.get(seat) or {}
        if not raw_cands:
            remaining_seats = remaining_seats[1:]
            continue
        legal_refs = tuple(sorted(raw_cands))
        cont = FrozenMap({
            **dict(effect),
            "player": actor,
            "_current_seat": seat,
            "_remaining_seats": remaining_seats[1:],
            "_chosen": chosen,
        })
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{CURSE_OF_FENRIC_NAME} (I): Destroy up to one target creature controlled by {seat}.",
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                ),
                public_context=FrozenMap({"target_player": seat, "chapter": 1}),
            ),
            continuation_effect=cont,
        )
    intent = CurseOfFenricCh1Intent(
        actor=actor,
        stack_ref=stack_ref,
        targets=tuple((row[0], row[1], row[2]) for row in chosen),
        reason=reason,
    )
    return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class CurseOfFenricCh1ChoiceHandler:
    operation: str = CURSE_OF_FENRIC_CH1_OP
    handler_id: str = CURSE_OF_FENRIC_CH1_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("111.1", "701.8", "714.2")
    capability_dependencies: tuple[str, ...] = CURSE_OF_FENRIC_CH1_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_17_version",
        "player",
        "_seat_order",
        "_seat_candidates",
        "_current_seat",
        "_remaining_seats",
        "_chosen",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "target_player",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("CurseOfFenricCh1Intent",)
    replay_fixture: str = "the-curse-of-fenric"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_32",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = effect.get("player")
        seat_order = effect.get("_seat_order")
        seat_candidates = effect.get("_seat_candidates")
        if (
            type(actor) is not str
            or actor != context.actor
            or actor not in context.query.active_seats
            or not isinstance(seat_order, (list, tuple))
            or not isinstance(seat_candidates, Mapping)
        ):
            raise SemanticChoiceError("Curse of Fenric ch1 effect is malformed")
        if "_current_seat" in effect and effect.get("_current_seat"):
            remaining = [str(effect["_current_seat"]), *list(effect.get("_remaining_seats") or ())]
            chosen = [list(row) for row in (effect.get("_chosen") or ())]
        else:
            remaining = list(seat_order)
            chosen = []
        nxt = _fenric_ch1_next_preparation(
            effect=effect,
            remaining_seats=remaining,
            chosen=chosen,
            seat_candidates=seat_candidates,
            actor=actor,
            stack_ref=getattr(context, "stack_ref", ""),
            reason=CURSE_OF_FENRIC_NAME,
        )
        if isinstance(nxt, SemanticChoiceCompletion):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No legal target creatures to destroy for any player."),
            )
        return nxt

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        actor = effect.get("player")
        seat = effect.get("_current_seat")
        remaining = list(effect.get("_remaining_seats") or ())
        chosen = [list(row) for row in (effect.get("_chosen") or ())]
        seat_candidates = effect.get("_seat_candidates")
        if (
            type(actor) is not str
            or actor not in query.active_seats
            or type(seat) is not str
            or not isinstance(seat_candidates, Mapping)
        ):
            raise SemanticChoiceError("Curse of Fenric ch1 continuation is invalid")
        cands = seat_candidates.get(seat) or {}
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one creature for this player")
        if selected:
            ref = selected[0]
            if type(ref) is not str or ref not in cands:
                raise SemanticChoiceError(f"Card {ref!r} is not a legal target for {seat}")
            chosen.append([seat, ref, str(cands[ref])])

        nxt = _fenric_ch1_next_preparation(
            effect=effect,
            remaining_seats=remaining,
            chosen=chosen,
            seat_candidates=seat_candidates,
            actor=actor,
            stack_ref=continuation.stack_ref,
            reason=_label(continuation, CURSE_OF_FENRIC_NAME),
        )
        if isinstance(nxt, SemanticChoiceCompletion):
            return nxt
        return SemanticChoiceCompletion(prepend_effects=(nxt.continuation_effect,))


# ---------------------------------------------------------------------------
# 2. The Curse of Fenric — Chapter II
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CurseOfFenricCh2ChoiceHandler:
    operation: str = CURSE_OF_FENRIC_CH2_OP
    handler_id: str = CURSE_OF_FENRIC_CH2_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("205.1b", "613.1", "714.2")
    capability_dependencies: tuple[str, ...] = CURSE_OF_FENRIC_CH2_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_17_version",
        "player",
        "_candidates",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("CurseOfFenricCh2Intent",)
    replay_fixture: str = "the-curse-of-fenric"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_32",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = effect.get("player")
        candidates = effect.get("_candidates")
        if (
            type(actor) is not str
            or actor != context.actor
            or actor not in context.query.active_seats
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Curse of Fenric ch2 effect is malformed")
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No legal nontoken creature to become Fenric."),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{CURSE_OF_FENRIC_NAME} (II): Choose target nontoken creature to become a "
                    "6/6 legendary Horror creature named Fenric and lose all abilities."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({"chapter": 2}),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        actor = effect.get("player")
        candidates = effect.get("_candidates")
        if (
            type(actor) is not str
            or actor not in query.active_seats
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Curse of Fenric ch2 continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one nontoken creature")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal nontoken creature target")
        intent = CurseOfFenricCh2Intent(
            actor=actor,
            stack_ref=continuation.stack_ref,
            target_ref=ref,
            expected_logical_object_id=str(candidates[ref]),
            source_object_id=str(effect.get("_source_object_id") or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            reason=_label(continuation, CURSE_OF_FENRIC_NAME),
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 3. The Curse of Fenric — Chapter III
# ---------------------------------------------------------------------------


def _valid_mutant_choices(mutants: Mapping[str, str], fenrics: Mapping[str, str]) -> tuple[str, ...]:
    fenric_refs = set(fenrics)
    return tuple(sorted(m for m in mutants if any(f != m for f in fenric_refs)))


@dataclass(frozen=True, slots=True)
class CurseOfFenricCh3ChoiceHandler:
    operation: str = CURSE_OF_FENRIC_CH3_OP
    handler_id: str = CURSE_OF_FENRIC_CH3_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("701.12", "714.2")
    capability_dependencies: tuple[str, ...] = CURSE_OF_FENRIC_CH3_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_17_version",
        "player",
        "_mutant_candidates",
        "_fenric_candidates",
        "_chosen_mutant",
        "_step",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "step",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("CurseOfFenricCh3Intent",)
    replay_fixture: str = "the-curse-of-fenric"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_32",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = effect.get("player")
        mutants = effect.get("_mutant_candidates")
        fenrics = effect.get("_fenric_candidates")
        if (
            type(actor) is not str
            or actor != context.actor
            or actor not in context.query.active_seats
            or not isinstance(mutants, Mapping)
            or not isinstance(fenrics, Mapping)
        ):
            raise SemanticChoiceError("Curse of Fenric ch3 effect is malformed")
        step = str(effect.get("_step") or "mutant")
        if step == "fenric":
            chosen_mutant = effect.get("_chosen_mutant")
            if type(chosen_mutant) is not str or chosen_mutant not in mutants:
                raise SemanticChoiceError("Curse of Fenric ch3 fenric step missing chosen mutant")
            legal_fenrics = tuple(sorted(f for f in fenrics if f != chosen_mutant))
            if not legal_fenrics:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(reason="No distinct creature named Fenric to fight."),
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{CURSE_OF_FENRIC_NAME} (III): Choose another target creature named Fenric to fight.",
                    choice=ObjectChoice(
                        "cards",
                        legal_fenrics,
                        ("battlefield",),
                        minimum=1,
                        maximum=1,
                        optional=False,
                    ),
                    public_context=FrozenMap({"chapter": 3, "step": "fenric", "mutant": chosen_mutant}),
                ),
                continuation_effect=FrozenMap(dict(effect)),
            )

        legal_mutants = _valid_mutant_choices(mutants, fenrics)
        if not legal_mutants:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No legal pair of a Mutant and another creature named Fenric."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{CURSE_OF_FENRIC_NAME} (III): Choose target Mutant to fight another creature named Fenric.",
                choice=ObjectChoice(
                    "cards",
                    legal_mutants,
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({"chapter": 3, "step": "mutant"}),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_step": "mutant"}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        actor = effect.get("player")
        mutants = effect.get("_mutant_candidates")
        fenrics = effect.get("_fenric_candidates")
        if (
            type(actor) is not str
            or actor not in query.active_seats
            or not isinstance(mutants, Mapping)
            or not isinstance(fenrics, Mapping)
        ):
            raise SemanticChoiceError("Curse of Fenric ch3 continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one target creature")
        ref = selected[0]
        step = str(effect.get("_step") or "mutant")

        if step == "mutant":
            legal_mutants = set(_valid_mutant_choices(mutants, fenrics))
            if type(ref) is not str or ref not in legal_mutants:
                raise SemanticChoiceError(f"Card {ref!r} is not a legal Mutant with a distinct Fenric target")
            next_effect = FrozenMap({
                **dict(effect),
                "_step": "fenric",
                "_chosen_mutant": ref,
            })
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        chosen_mutant = effect.get("_chosen_mutant")
        if type(chosen_mutant) is not str or chosen_mutant not in mutants:
            raise SemanticChoiceError("Curse of Fenric ch3 missing chosen mutant")
        if type(ref) is not str or ref not in fenrics or ref == chosen_mutant:
            raise SemanticChoiceError(f"Card {ref!r} must be another target creature named Fenric")
        intent = CurseOfFenricCh3Intent(
            actor=actor,
            stack_ref=continuation.stack_ref,
            mutant_ref=chosen_mutant,
            mutant_logical_object_id=str(mutants[chosen_mutant]),
            fenric_ref=ref,
            fenric_logical_object_id=str(fenrics[ref]),
            reason=_label(continuation, CURSE_OF_FENRIC_NAME),
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 4. The Day of the Doctor — Chapter IV
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class DayOfTheDoctorCh4ChoiceHandler:
    operation: str = DAY_OF_DOCTOR_CH4_OP
    handler_id: str = DAY_OF_DOCTOR_CH4_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("120.3", "406.3", "714.2")
    capability_dependencies: tuple[str, ...] = DAY_OF_DOCTOR_CH4_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_17_version",
        "player",
        "_doctor_candidates",
        "_chosen_doctors",
        "_step",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "step",
        "legal_actions.choice_schema",
    )
    mutation_path: tuple[str, ...] = ("DayOfTheDoctorCh4Intent",)
    replay_fixture: str = "the-day-of-the-doctor"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_32",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = effect.get("player")
        doctors = effect.get("_doctor_candidates")
        if (
            type(actor) is not str
            or actor != context.actor
            or actor not in context.query.active_seats
            or not isinstance(doctors, Mapping)
        ):
            raise SemanticChoiceError("The Day of the Doctor ch4 effect is malformed")
        step = str(effect.get("_step") or ("doctors" if doctors else "confirm"))
        if step == "confirm":
            chosen = list(effect.get("_chosen_doctors") or ())
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{DAY_OF_DOCTOR_NAME} (IV): You may exile all other creatures. "
                        f"If you do, {DAY_OF_DOCTOR_NAME} deals 13 damage to you."
                    ),
                    choice=ScalarChoice("exile_others", legal_values=("yes", "no")),
                    public_context=FrozenMap({"chapter": 4, "step": "confirm", "chosen_doctors": len(chosen)}),
                ),
                continuation_effect=FrozenMap({**dict(effect), "_step": "confirm", "_chosen_doctors": chosen}),
            )

        legal_refs = tuple(sorted(doctors))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{DAY_OF_DOCTOR_NAME} (IV): Choose up to three Doctors.",
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=0,
                    maximum=min(3, len(legal_refs)),
                    optional=True,
                ),
                public_context=FrozenMap({"chapter": 4, "step": "doctors"}),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_step": "doctors"}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        actor = effect.get("player")
        doctors = effect.get("_doctor_candidates")
        if (
            type(actor) is not str
            or actor not in query.active_seats
            or not isinstance(doctors, Mapping)
        ):
            raise SemanticChoiceError("The Day of the Doctor ch4 continuation is invalid")
        step = str(effect.get("_step") or "confirm")

        if step == "doctors":
            selected = response.get("cards", ())
            if not isinstance(selected, (list, tuple)) or len(selected) > 3:
                raise SemanticChoiceError("Choose up to three Doctors")
            seen: set[str] = set()
            chosen: list[list[str]] = []
            for ref in selected:
                if type(ref) is not str or ref not in doctors:
                    raise SemanticChoiceError(f"Card {ref!r} is not an eligible Doctor creature")
                if ref in seen:
                    raise SemanticChoiceError(f"Duplicate Doctor choice {ref!r}")
                seen.add(ref)
                chosen.append([ref, str(doctors[ref])])
            next_effect = FrozenMap({
                **dict(effect),
                "_step": "confirm",
                "_chosen_doctors": chosen,
            })
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        choice = response.get("exile_others")
        if choice not in ("yes", "no"):
            raise SemanticChoiceError("Choose 'yes' or 'no' for exiling all other creatures")
        chosen_raw = effect.get("_chosen_doctors") or ()
        chosen_pairs = tuple((str(row[0]), str(row[1])) for row in chosen_raw)
        intent = DayOfTheDoctorCh4Intent(
            actor=actor,
            stack_ref=continuation.stack_ref,
            chosen_doctors=chosen_pairs,
            exile_others=(choice == "yes"),
            source_object_id=str(effect.get("_source_object_id") or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            reason=_label(continuation, DAY_OF_DOCTOR_NAME),
        )
        return SemanticChoiceCompletion(intents=(intent,))


# === p2_b4_57_choices ===
def _resolve_source_ids(effect: Mapping[str, Any], context: Any) -> tuple[str, str]:
    source_ref = str(effect.get("_source_ref") or "")
    source_oid = str(effect.get("_source_object_id") or "")
    if source_ref and not source_oid:
        card = _card_by_object_id_or_ref(context, source_ref)
        if card is not None:
            source_oid = str(getattr(card, "object_id", "") or "")
    elif source_oid and not source_ref:
        card = _card_by_object_id_or_ref(context, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    return source_oid, source_ref




def _extract_nonneg_int(response: Any, field_name: str = "amount") -> int:
    if response is None:
        return 0
    if isinstance(response, bool):
        raise SemanticChoiceError(f"Boolean is not a valid {field_name}")
    if isinstance(response, int):
        if response < 0:
            raise SemanticChoiceError(f"{field_name} must be non-negative")
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "mana", "paid"):
            if key in response:
                return _extract_nonneg_int(response[key], field_name)
        return 0
    raise SemanticChoiceError(
        f"Unsupported {field_name} response: {type(response).__name__}"
    )


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "chosen_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


def _normalize_payments_pairs(raw: Any) -> tuple[tuple[str, int], ...]:
    if raw is None:
        return ()
    if isinstance(raw, Mapping):
        return tuple((str(k), max(0, int(v))) for k, v in raw.items())
    if isinstance(raw, (list, tuple)):
        out: list[tuple[str, int]] = []
        for entry in raw:
            if isinstance(entry, (list, tuple)) and len(entry) == 2:
                out.append((str(entry[0]), max(0, int(entry[1]))))
            elif isinstance(entry, Mapping) and "player" in entry:
                out.append((str(entry["player"]), max(0, int(entry.get("amount", 0)))))
        return tuple(out)
    raise SemanticChoiceError(f"Unsupported payments format: {type(raw).__name__}")


# ---------------------------------------------------------------------------
# 1. Alliance of Arms — join forces sequential payment
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class AllianceOfArmsChoiceHandler:
    operation: str = ALLIANCE_OF_ARMS_OP
    handler_id: str = ALLIANCE_OF_ARMS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.join_forces_create_tokens"
    rule_references: tuple[str, ...] = (
        "101.4",
        "111.1",
        "207.2c",
        "608.2",
    )
    capability_dependencies: tuple[str, ...] = (ALLIANCE_OF_ARMS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_57_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "player",
        "join_forces_order",
        "join_forces_index",
        "paid_entries",
        "enforce_mana_pool",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "paying_player",
        "total_paid_so_far",
        "paid_entries",
    )
    mutation_path: tuple[str, ...] = (
        "cards",
        "players.zones.battlefield",
        "players.mana_pool",
        "players.stats",
    )
    replay_fixture: str = "alliance_of_arms_join_forces"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_177",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_57_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_57_version for {ALLIANCE_OF_ARMS_NAME}"
            )
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        turn_seq = _current_turn_sequence(context)
        enforce_pool = bool(effect.get("enforce_mana_pool", False))

        if "payments" in effect:
            pairs = _normalize_payments_pairs(effect.get("payments"))
            intent = AllianceOfArmsIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                payments=pairs,
                enforce_mana_pool=enforce_pool,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_join_forces_payments",
                    prepend_effects=(),
                ),
            )

        raw_order = effect.get("join_forces_order")
        if raw_order:
            order = tuple(str(s) for s in raw_order)
        else:
            order = join_forces_turn_order(context, actor)

        if not order:
            intent = AllianceOfArmsIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                payments=(),
                enforce_mana_pool=enforce_pool,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_in_game_players",
                    prepend_effects=(),
                ),
            )

        idx = int(effect.get("join_forces_index", 0) or 0)
        paid_entries = _normalize_payments_pairs(effect.get("paid_entries"))
        if idx >= len(order):
            intent = AllianceOfArmsIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                payments=paid_entries,
                enforce_mana_pool=enforce_pool,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="join_forces_complete",
                    prepend_effects=(),
                ),
            )

        paying_player = order[idx]
        state = getattr(context, "state", context)
        pstate = (getattr(state, "players", None) or {}).get(paying_player)
        avail = _available_mana_in_pool(pstate) if pstate is not None else None
        maximum = avail if (avail is not None and (avail > 0 or enforce_pool)) else 20
        total_so_far = sum(amt for _, amt in paid_entries)

        choice = ScalarChoice(
            field_name="amount",
            value_type="integer",
            minimum=0,
            maximum=max(0, maximum),
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{ALLIANCE_OF_ARMS_NAME} (Join forces): {paying_player} may "
                f"pay any amount of mana (total paid so far: {total_so_far})."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": ALLIANCE_OF_ARMS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "paying_player": paying_player,
                    "total_paid_so_far": total_so_far,
                    "paid_entries": tuple(
                        FrozenMap({"player": s, "amount": a})
                        for s, a in paid_entries
                    ),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ALLIANCE_OF_ARMS_OP,
                    "p2_b4_57_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                    "player": actor,
                    "join_forces_order": order,
                    "join_forces_index": idx,
                    "paid_entries": tuple(
                        FrozenMap({"player": s, "amount": a})
                        for s, a in paid_entries
                    ),
                    "enforce_mana_pool": enforce_pool,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        turn_seq = _current_turn_sequence(context)
        enforce_pool = bool(effect.get("enforce_mana_pool", False))
        order = tuple(str(s) for s in (effect.get("join_forces_order") or ()))
        idx = int(effect.get("join_forces_index", 0) or 0)
        paid_entries = list(_normalize_payments_pairs(effect.get("paid_entries")))

        amount = _extract_nonneg_int(response, "amount")
        if idx < len(order):
            paid_entries.append((order[idx], amount))
        next_idx = idx + 1

        if next_idx < len(order):
            next_effect = FrozenMap(
                {
                    "op": ALLIANCE_OF_ARMS_OP,
                    "p2_b4_57_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                    "player": actor,
                    "join_forces_order": order,
                    "join_forces_index": next_idx,
                    "paid_entries": tuple(
                        FrozenMap({"player": s, "amount": a})
                        for s, a in paid_entries
                    ),
                    "enforce_mana_pool": enforce_pool,
                }
            )
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(next_effect,),
            )

        intent = AllianceOfArmsIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            payments=tuple(paid_entries),
            enforce_mana_pool=enforce_pool,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Death Mutation — destroy nonblack creature (no regen), create Saprolings
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DeathMutationChoiceHandler:
    operation: str = DEATH_MUTATION_OP
    handler_id: str = DEATH_MUTATION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.destroy_nonblack_no_regen_create_tokens"
    rule_references: tuple[str, ...] = (
        "111.1",
        "115.1a",
        "202.3",
        "608.2b",
        "608.2h",
        "701.7",
        "701.15",
        "702.12b",
    )
    capability_dependencies: tuple[str, ...] = (DEATH_MUTATION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_57_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "target_ref",
        "target_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards",
        "cards.zone",
        "players.zones.battlefield",
        "players.zones.graveyard",
        "players.stats",
    )
    replay_fixture: str = "death_mutation_destroy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_177",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_57_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_57_version for {DEATH_MUTATION_NAME}"
            )
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        turn_seq = _current_turn_sequence(context)

        if (
            "target_ref" in effect
            or "target_object_id" in effect
            or "chosen_ref" in effect
        ):
            target_ref = str(
                effect.get("target_ref") or effect.get("chosen_ref") or ""
            )
            target_oid = str(effect.get("target_object_id") or "")
            if target_ref and not target_oid:
                tcard = _card_by_object_id_or_ref(context, target_ref)
                if tcard is not None:
                    target_oid = str(getattr(tcard, "object_id", "") or "")
            elif target_oid and not target_ref:
                tcard = _card_by_object_id_or_ref(context, target_oid)
                if tcard is not None:
                    target_ref = str(getattr(tcard, "ref", "") or "")
            intent = DeathMutationIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=target_ref,
                target_object_id=target_oid,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_death_mutation_target",
                    prepend_effects=(),
                ),
            )

        legal = legal_targets_for_death_mutation(context, actor)
        if not legal:
            intent = DeathMutationIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref="",
                target_object_id="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_nonblack_creatures",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="target_ref",
            legal_refs=legal,
            zones=("battlefield",),
            minimum=1,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{DEATH_MUTATION_NAME}: Choose target nonblack creature to "
                "destroy (it can't be regenerated)."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": DEATH_MUTATION_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": DEATH_MUTATION_OP,
                    "p2_b4_57_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        turn_seq = _current_turn_sequence(context)
        target_ref = _extract_optional_ref(response, "target_ref")
        if not target_ref:
            raise SemanticChoiceError(
                f"{DEATH_MUTATION_NAME} requires a target nonblack creature"
            )
        legal = legal_targets_for_death_mutation(context, actor)
        if target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {DEATH_MUTATION_NAME}: {target_ref}"
            )
        target_oid = ""
        tcard = _card_by_object_id_or_ref(context, target_ref)
        if tcard is not None:
            target_oid = str(getattr(tcard, "object_id", "") or "")
        intent = DeathMutationIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            target_ref=target_ref,
            target_object_id=target_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_57_CHOICE_HANDLERS = (
    AllianceOfArmsChoiceHandler(),
    DeathMutationChoiceHandler(),
)


__all__ = [
    "BlinkShuffleInvestigateChoiceHandler",
    "CrisisOfConscienceModeChoiceHandler",
    "P2_B2_10_CHOICE_HANDLERS",
    "XolatoyacFloodChoiceHandler",
    "CurseOfFenricCh1ChoiceHandler",
    "CurseOfFenricCh2ChoiceHandler",
    "CurseOfFenricCh3ChoiceHandler",
    "DayOfTheDoctorCh4ChoiceHandler",
    "AllianceOfArmsChoiceHandler",
    "DeathMutationChoiceHandler",
    "P2_B4_57_CHOICE_HANDLERS",
]
