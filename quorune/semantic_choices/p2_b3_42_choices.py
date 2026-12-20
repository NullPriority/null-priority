"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-102``
(``p2-b3-42``).

1. ``BessEtbCounterChoiceHandler`` — When one or more other creatures you
   control with base power and toughness 1/1 enter, auto-continues with
   ``BessEtbCounterIntent`` to put a single +1/+1 counter on Bess.
2. ``BessAttackPumpChoiceHandler`` — When Bess attacks, auto-continues with
   ``BessAttackPumpIntent`` to give each other creature you control with base
   power and toughness 1/1 +X/+X until end of turn, where X is the number of
   +1/+1 counters on Bess.
3. ``ChangeOfPlansChoiceHandler`` — Resolves Change of Plans in CR 701.50a /
   CR 702.26 order: for each still-legal target creature you control, draws a
   card, prompts ``actor_private`` discard choice (putting a +1/+1 counter on
   the creature if the discarded card is nonland), then prompts ``actor`` to
   choose any number of those connived creatures still on the battlefield to
   phase out.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_42_runtime import (
    BESS_ATTACK_CAPABILITY,
    BESS_ATTACK_HANDLER_ID,
    BESS_ATTACK_OP,
    BESS_ETB_CAPABILITY,
    BESS_ETB_HANDLER_ID,
    BESS_ETB_OP,
    BESS_NAME,
    CHANGE_OF_PLANS_CAPABILITY,
    CHANGE_OF_PLANS_HANDLER_ID,
    CHANGE_OF_PLANS_NAME,
    CHANGE_OF_PLANS_OP,
    BessAttackPumpIntent,
    BessEtbCounterIntent,
    ChangeOfPlansDiscardIntent,
    ChangeOfPlansDrawIntent,
    ChangeOfPlansPhaseOutIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _hand_refs(query: Any, actor: str) -> tuple[str, ...]:
    rows = query.objects(zones=("hand",))
    refs = [
        str(row.ref)
        for row in rows
        if getattr(row, "zone", None) == "hand"
        and getattr(row, "owner", None) == actor
    ]
    return tuple(sorted(refs))


def _battlefield_row_by_ref(query: Any, ref: str, *, actor: str) -> Any | None:
    rows = query.objects(zones=("battlefield",), controller=actor)
    for row in rows:
        if getattr(row, "ref", None) == ref and getattr(row, "controller", None) == actor:
            if not getattr(row, "phased_out", False):
                return row
    return None


def _is_creature_row(row: Any) -> bool:
    types = {str(t).casefold() for t in (getattr(row, "types", None) or ())}
    if "creature" in types:
        return True
    tl = str(getattr(row, "type_line", "") or "").casefold()
    return "creature" in tl


def _next_effect_dict(effect: Mapping[str, Any], **updates: Any) -> dict[str, Any]:
    return {**dict(effect), **updates}


# ---------------------------------------------------------------------------
# 1. Bess, Soul Nourisher — ETB trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BessEtbCounterChoiceHandler:
    operation: str = BESS_ETB_OP
    handler_id: str = BESS_ETB_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.etb_base_1_1_counter"
    rule_references: tuple[str, ...] = ("122.1a", "208", "603.2c")
    capability_dependencies: tuple[str, ...] = (BESS_ETB_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_42_version",
        "_actor",
        "_source_object_id",
        "_source_logical_object_id",
        "_entering_refs",
        "_batch_key",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name",)
    mutation_path: tuple[str, ...] = ("counters",)
    replay_fixture: str = "bess-soul-nourisher-etb"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_102",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_42_version") != 1:
            raise SemanticChoiceError("Bess ETB effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Bess ETB requires a valid actor")
        entering_refs = tuple(str(r) for r in (effect.get("_entering_refs") or ()) if r)
        intent = BessEtbCounterIntent(
            actor=actor,
            source_object_id=effect.get("_source_object_id"),
            source_logical_object_id=effect.get("_source_logical_object_id"),
            entering_refs=entering_refs,
            batch_key=effect.get("_batch_key"),
            reason=BESS_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{BESS_NAME}: check entering base 1/1 creatures and put a +1/+1 counter on Bess."
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError("Bess ETB trigger does not accept a player choice")


# ---------------------------------------------------------------------------
# 2. Bess, Soul Nourisher — Attack trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BessAttackPumpChoiceHandler:
    operation: str = BESS_ATTACK_OP
    handler_id: str = BESS_ATTACK_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack_base_1_1_pump"
    rule_references: tuple[str, ...] = ("122.1a", "208", "603.2", "613.4c")
    capability_dependencies: tuple[str, ...] = (BESS_ATTACK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_42_version",
        "_actor",
        "_source_object_id",
        "_source_logical_object_id",
        "_lki_plus_one_counters",
        "_stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name",)
    mutation_path: tuple[str, ...] = ("continuous_effects",)
    replay_fixture: str = "bess-soul-nourisher-attack"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_102",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_42_version") != 1:
            raise SemanticChoiceError("Bess attack effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Bess attack requires a valid actor")
        intent = BessAttackPumpIntent(
            actor=actor,
            source_object_id=effect.get("_source_object_id"),
            source_logical_object_id=effect.get("_source_logical_object_id"),
            lki_plus_one_counters=int(effect.get("_lki_plus_one_counters", 0) or 0),
            stack_ref=effect.get("_stack_ref"),
            reason=BESS_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{BESS_NAME}: give each other base 1/1 creature you control +X/+X until end of turn."
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError("Bess attack trigger does not accept a player choice")


# ---------------------------------------------------------------------------
# 3. Change of Plans
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ChangeOfPlansChoiceHandler:
    operation: str = CHANGE_OF_PLANS_OP
    handler_id: str = CHANGE_OF_PLANS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.x_targets_connive_and_phase_out"
    rule_references: tuple[str, ...] = ("107.3", "608.2b", "701.50", "702.26")
    capability_dependencies: tuple[str, ...] = (CHANGE_OF_PLANS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_42_version",
        "player",
        "_actor",
        "_phase",
        "_subphase",
        "_target_refs",
        "_target_logical_ids",
        "_legal_refs",
        "_target_index",
        "_discard_candidates",
        "_phase_out_candidates",
        "_current_target_ref",
        "_current_target_logical_id",
    )
    private_data: tuple[str, ...] = ("_discard_candidates",)
    projected_fields: tuple[str, ...] = ("card_name", "phase", "current_target_ref")
    mutation_path: tuple[str, ...] = ("draw", "move_card", "counters", "phase_out")
    replay_fixture: str = "change-of-plans"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_102",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_42_version") != 1:
            raise SemanticChoiceError("Change of Plans effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Change of Plans requires a valid actor")

        phase = str(effect.get("_phase") or "connive")
        target_refs = tuple(str(r) for r in (effect.get("_target_refs") or ()))
        target_logical_ids = tuple(str(lid) for lid in (effect.get("_target_logical_ids") or ()))
        legal_refs = tuple(str(r) for r in (effect.get("_legal_refs") or ()))
        idx = int(effect.get("_target_index", 0) or 0)

        if phase == "connive":
            subphase = str(effect.get("_subphase") or "draw")
            if subphase == "draw":
                # Advance past any illegal targets
                while idx < len(target_refs):
                    ref = target_refs[idx]
                    expected_lid = target_logical_ids[idx] if idx < len(target_logical_ids) else ""
                    row = _battlefield_row_by_ref(context.query, ref, actor=actor)
                    if (
                        row is not None
                        and _is_creature_row(row)
                        and (not expected_lid or getattr(row, "logical_object_id", "") == expected_lid)
                    ):
                        updated_legal = (*legal_refs, ref)
                        next_effect = _next_effect_dict(
                            effect,
                            _actor=actor,
                            _phase="connive",
                            _subphase="discard",
                            _legal_refs=updated_legal,
                            _target_index=idx,
                            _current_target_ref=ref,
                            _current_target_logical_id=expected_lid,
                        )
                        return SemanticChoicePreparation(
                            request=None,
                            continuation_effect=FrozenMap(next_effect),
                            preparation_intents=(
                                ChangeOfPlansDrawIntent(
                                    actor=actor,
                                    target_ref=ref,
                                    reason=CHANGE_OF_PLANS_NAME,
                                ),
                            ),
                            auto_continue=AutoContinue(
                                reason=f"{CHANGE_OF_PLANS_NAME}: draw a card for {ref} conniving.",
                                prepend_effects=(FrozenMap(next_effect),),
                            ),
                        )
                    idx += 1

                # All targets finished conniving -> move to phase_out step
                phase = "phase_out"
                effect = _next_effect_dict(
                    effect,
                    _actor=actor,
                    _phase="phase_out",
                    _legal_refs=legal_refs,
                    _target_index=idx,
                )

            elif subphase == "discard":
                current_ref = str(effect.get("_current_target_ref") or "")
                current_lid = str(effect.get("_current_target_logical_id") or "")
                candidates = _hand_refs(context.query, actor)
                if not candidates:
                    # CR 701.50a: if player has no cards to discard, no counter is placed.
                    next_effect = _next_effect_dict(
                        effect,
                        _actor=actor,
                        _phase="connive",
                        _subphase="draw",
                        _target_index=idx + 1,
                    )
                    return SemanticChoicePreparation(
                        request=None,
                        continuation_effect=FrozenMap(next_effect),
                        auto_continue=AutoContinue(
                            reason=f"{CHANGE_OF_PLANS_NAME}: no card in hand to discard for {current_ref}.",
                            prepend_effects=(FrozenMap(next_effect),),
                        ),
                    )
                continuation = FrozenMap(
                    _next_effect_dict(
                        effect,
                        _actor=actor,
                        _phase="connive",
                        _subphase="discard",
                        _discard_candidates=candidates,
                        _current_target_ref=current_ref,
                        _current_target_logical_id=current_lid,
                    )
                )
                return SemanticChoicePreparation(
                    request=SemanticChoiceRequest(
                        prompt=(
                            f"{CHANGE_OF_PLANS_NAME}: Choose a card to discard for {current_ref} conniving."
                        ),
                        choice=ObjectChoice(
                            "discard",
                            candidates,
                            ("hand",),
                            minimum=1,
                            maximum=1,
                            optional=False,
                            visibility="actor_private",
                        ),
                        public_context=FrozenMap(
                            {
                                "card_name": CHANGE_OF_PLANS_NAME,
                                "phase": "connive_discard",
                                "current_target_ref": current_ref,
                            }
                        ),
                    ),
                    continuation_effect=continuation,
                )

        # Phase: phase_out
        phase_out_candidates = tuple(
            sorted(
                ref
                for ref in legal_refs
                if _battlefield_row_by_ref(context.query, ref, actor=actor) is not None
            )
        )
        if not phase_out_candidates:
            intent = ChangeOfPlansPhaseOutIntent(
                actor=actor,
                phase_out_refs=(),
                legal_refs=legal_refs,
                reason=CHANGE_OF_PLANS_NAME,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{CHANGE_OF_PLANS_NAME}: no creatures remain to phase out."
                ),
            )

        continuation = FrozenMap(
            _next_effect_dict(
                effect,
                _actor=actor,
                _phase="phase_out",
                _legal_refs=legal_refs,
                _phase_out_candidates=phase_out_candidates,
            )
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{CHANGE_OF_PLANS_NAME}: You may choose any number of connived creatures to phase out."
                ),
                choice=ObjectChoice(
                    "phase_out",
                    phase_out_candidates,
                    ("battlefield",),
                    minimum=0,
                    maximum=len(phase_out_candidates),
                    optional=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": CHANGE_OF_PLANS_NAME,
                        "phase": "phase_out",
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
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        if effect.get("p2_b3_42_version") != 1 or type(actor) is not str or not actor:
            raise SemanticChoiceError("Change of Plans continuation is invalid")

        phase = str(effect.get("_phase") or "")
        if phase == "connive" and str(effect.get("_subphase") or "") == "discard":
            candidates = tuple(effect.get("_discard_candidates") or ())
            raw_selected = response.get("discard", ())
            if not isinstance(raw_selected, (list, tuple)) or len(raw_selected) != 1:
                raise SemanticChoiceError("Choose exactly one card to discard for connive")
            chosen = raw_selected[0]
            if type(chosen) is not str or chosen not in candidates:
                raise SemanticChoiceError(f"Object {chosen!r} is not an eligible card in hand")
            current_ref = str(effect.get("_current_target_ref") or "")
            current_lid = effect.get("_current_target_logical_id") or None
            idx = int(effect.get("_target_index", 0) or 0)
            next_effect = _next_effect_dict(
                effect,
                _actor=actor,
                _phase="connive",
                _subphase="draw",
                _target_index=idx + 1,
            )
            return SemanticChoiceCompletion(
                intents=(
                    ChangeOfPlansDiscardIntent(
                        actor=actor,
                        target_ref=current_ref,
                        expected_target_logical_id=current_lid,
                        discard_ref=chosen,
                        reason=CHANGE_OF_PLANS_NAME,
                    ),
                ),
                prepend_effects=(FrozenMap(next_effect),),
            )

        if phase == "phase_out":
            candidates = tuple(effect.get("_phase_out_candidates") or ())
            legal_refs = tuple(effect.get("_legal_refs") or ())
            raw_selected = response.get("phase_out", ())
            if raw_selected is None:
                raw_selected = ()
            if not isinstance(raw_selected, (list, tuple)):
                raise SemanticChoiceError("phase_out choice must be a list of creature refs")
            chosen_refs: list[str] = []
            seen: set[str] = set()
            for entry in raw_selected:
                if type(entry) is not str or entry not in candidates:
                    raise SemanticChoiceError(f"Object {entry!r} is not eligible to phase out")
                if entry in seen:
                    raise SemanticChoiceError(f"Duplicate phase_out selection {entry!r}")
                seen.add(entry)
                chosen_refs.append(entry)
            return SemanticChoiceCompletion(
                intents=(
                    ChangeOfPlansPhaseOutIntent(
                        actor=actor,
                        phase_out_refs=tuple(chosen_refs),
                        legal_refs=legal_refs,
                        reason=CHANGE_OF_PLANS_NAME,
                    ),
                ),
            )

        raise SemanticChoiceError(f"Invalid Change of Plans continuation phase: {phase!r}")


P2_B3_42_CHOICE_HANDLERS = (
    BessEtbCounterChoiceHandler(),
    BessAttackPumpChoiceHandler(),
    ChangeOfPlansChoiceHandler(),
)

__all__ = [
    "BessAttackPumpChoiceHandler",
    "BessEtbCounterChoiceHandler",
    "ChangeOfPlansChoiceHandler",
    "P2_B3_42_CHOICE_HANDLERS",
]
