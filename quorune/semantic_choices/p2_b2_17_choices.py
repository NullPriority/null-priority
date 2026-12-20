"""Stage B semantic choice handlers for P2 Bundle ``p2-b2-17`` (``p2-sb-32``).

Handlers:
1. ``CurseOfFenricCh1ChoiceHandler`` — sequential per-player choice of up to one
   target creature controlled by each active player.
2. ``CurseOfFenricCh2ChoiceHandler`` — target nontoken creature to become Fenric.
3. ``CurseOfFenricCh3ChoiceHandler`` — target Mutant, then another target creature
   named Fenric.
4. ``DayOfTheDoctorCh4ChoiceHandler`` — choose up to three Doctors (non-targeting),
   then choose whether to exile all other creatures (and take 13 damage).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b2_17_runtime import (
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
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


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


__all__ = [
    "CurseOfFenricCh1ChoiceHandler",
    "CurseOfFenricCh2ChoiceHandler",
    "CurseOfFenricCh3ChoiceHandler",
    "DayOfTheDoctorCh4ChoiceHandler",
]
