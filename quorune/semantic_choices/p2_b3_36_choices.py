"""Stage B semantic choice handlers for P2 Bundle ``p2-b3-36`` (``p2-sb-96``).

1. ``HorusHeresyChapter1ChoiceHandler`` — For each active opponent (in APNAP
   order starting after the controller) who controls at least one nonlegendary
   creature, prompts the Saga's controller via ``ObjectChoice(minimum=0,
   maximum=1)`` to target up to one nonlegendary creature that opponent
   controls. When all opponents have been decided, emits
   ``p2_b3_36_horus_heresy_ch1`` with the recorded selections.
2. ``HorusHeresyChapter3ChoiceHandler`` — Starting with the Saga's controller,
   each active player in APNAP order chooses a creature on the battlefield
   via ``ObjectChoice(minimum=1, maximum=1)``. Choices are accumulated without
   destroying anything until the final player has chosen; then emits
   ``p2_b3_36_horus_heresy_ch3`` with all chosen creature refs.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..rules.p2_common import apnap_order
from ..semantic_runtime.p2_b3_36_runtime import (
    HORUS_HERESY_CH1_CAPABILITY,
    HORUS_HERESY_CH1_HANDLER_ID,
    HORUS_HERESY_CH1_OP,
    HORUS_HERESY_CH3_CAPABILITY,
    HORUS_HERESY_CH3_HANDLER_ID,
    HORUS_HERESY_CH3_OP,
    is_creature_row,
    is_nonlegendary_creature_row,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _active_seat_order(context: Any, start_actor: str) -> tuple[str, ...]:
    players = getattr(context, "players", None)
    if players is None:
        state = getattr(context, "state", None)
        players = tuple((getattr(state, "players", {}) or {}).keys()) if state is not None else ()
    seat_tuple = tuple(str(s) for s in players if s)
    if not seat_tuple:
        return (start_actor,)
    if start_actor in seat_tuple:
        return apnap_order(seat_tuple, start_actor)
    return seat_tuple


def _nonlegendary_creatures_for_opponent(query: Any, opponent: str) -> tuple[tuple[str, str], ...]:
    rows = query.objects(zones=("battlefield",), controller=opponent)
    items = [
        (str(row.ref), str(getattr(row, "logical_object_id", "") or ""))
        for row in rows
        if getattr(row, "controller", None) == opponent
        and not getattr(row, "phased_out", False)
        and is_nonlegendary_creature_row(row)
    ]
    items.sort(key=lambda pair: pair[0])
    return tuple(items)


def _all_battlefield_creatures(query: Any) -> tuple[str, ...]:
    rows = query.objects(zones=("battlefield",))
    refs = [
        str(row.ref)
        for row in rows
        if not getattr(row, "phased_out", False) and is_creature_row(row)
    ]
    return tuple(sorted(refs))


# ---------------------------------------------------------------------------
# 1. The Horus Heresy — Chapter I
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HorusHeresyChapter1ChoiceHandler:
    operation: str = HORUS_HERESY_CH1_OP
    handler_id: str = HORUS_HERESY_CH1_HANDLER_ID
    schema_version: int = 1
    family: str = "saga.gain_control_per_opponent"
    rule_references: tuple[str, ...] = ("714.2b", "611.2b", "613.1b")
    capability_dependencies: tuple[str, ...] = (HORUS_HERESY_CH1_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_36_version",
        "_actor",
        "_source_object_id",
        "_source_logical_object_id",
        "_remaining_opponents",
        "_current_opponent",
        "_candidates",
        "_selections",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("current_opponent",)
    mutation_path: tuple[str, ...] = ("continuous_effects",)
    replay_fixture: str = "the-horus-heresy-ch1"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_96",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_36_version") != 1:
            raise SemanticChoiceError("The Horus Heresy Chapter I version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("The Horus Heresy Chapter I requires a valid actor")

        selections = tuple(effect.get("_selections") or ())
        if "_remaining_opponents" in effect:
            remaining = tuple(str(s) for s in (effect.get("_remaining_opponents") or ()) if s)
        else:
            order = _active_seat_order(context, actor)
            remaining = tuple(s for s in order if s != actor)

        idx = 0
        while idx < len(remaining):
            opp = remaining[idx]
            candidates = _nonlegendary_creatures_for_opponent(context.query, opp)
            if candidates:
                cand_refs = tuple(ref for ref, _ in candidates)
                cand_lids = {ref: lid for ref, lid in candidates}
                continuation = FrozenMap({
                    **dict(effect),
                    "_actor": actor,
                    "_remaining_opponents": remaining[idx + 1:],
                    "_current_opponent": opp,
                    "_candidates": tuple((ref, cand_lids[ref]) for ref in cand_refs),
                    "_selections": selections,
                })
                return SemanticChoicePreparation(
                    request=SemanticChoiceRequest(
                        prompt=(
                            f"The Horus Heresy (I): Choose up to one nonlegendary creature "
                            f"controlled by {opp} to gain control of."
                        ),
                        choice=ObjectChoice(
                            field_name="target_ref",
                            legal_refs=cand_refs,
                            zones=("battlefield",),
                            minimum=0,
                            maximum=1,
                            visibility="public",
                        ),
                        public_context=FrozenMap({
                            "actor": actor,
                            "current_opponent": opp,
                        }),
                    ),
                    continuation_effect=continuation,
                )
            idx += 1

        # No more opponents with eligible nonlegendary creatures
        final_effect = FrozenMap({
            **dict(effect),
            "op": HORUS_HERESY_CH1_OP,
            "p2_b3_36_version": 1,
            "_actor": actor,
            "_remaining_opponents": (),
            "_selections": selections,
        })
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=final_effect,
            auto_continue=AutoContinue(
                reason="no_more_eligible_opponents",
                prepend_effects=(final_effect,),
            ),
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        selection: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = str(continuation["_actor"])
        opp = str(continuation["_current_opponent"])
        candidates = {str(ref): str(lid) for ref, lid in (continuation.get("_candidates") or ())}
        selections = list(continuation.get("_selections") or ())

        chosen_refs = tuple(str(r) for r in (selection or ()) if r)
        if len(chosen_refs) > 1:
            raise SemanticChoiceError("May choose at most one nonlegendary creature per opponent")
        for ref in chosen_refs:
            if ref not in candidates:
                raise SemanticChoiceError(f"Chosen creature {ref!r} is not an eligible target for {opp}")
            selections.append({
                "opponent": opp,
                "ref": ref,
                "logical_object_id": candidates[ref],
            })

        next_effect = FrozenMap({
            **dict(continuation),
            "_actor": actor,
            "_remaining_opponents": tuple(continuation.get("_remaining_opponents") or ()),
            "_current_opponent": None,
            "_candidates": (),
            "_selections": tuple(selections),
        })
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


# ---------------------------------------------------------------------------
# 2. The Horus Heresy — Chapter III
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HorusHeresyChapter3ChoiceHandler:
    operation: str = HORUS_HERESY_CH3_OP
    handler_id: str = HORUS_HERESY_CH3_HANDLER_ID
    schema_version: int = 1
    family: str = "saga.each_player_chooses_destroy"
    rule_references: tuple[str, ...] = ("714.2b", "101.4", "701.7a")
    capability_dependencies: tuple[str, ...] = (HORUS_HERESY_CH3_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_36_version",
        "_actor",
        "_source_object_id",
        "_source_logical_object_id",
        "_remaining_players",
        "_current_player",
        "_candidates",
        "_chosen_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("current_player",)
    mutation_path: tuple[str, ...] = ("destroy",)
    replay_fixture: str = "the-horus-heresy-ch3"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_96",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_36_version") != 1:
            raise SemanticChoiceError("The Horus Heresy Chapter III version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("The Horus Heresy Chapter III requires a valid actor")

        chosen_refs = tuple(str(r) for r in (effect.get("_chosen_refs") or ()) if r)
        if "_remaining_players" in effect:
            remaining = tuple(str(s) for s in (effect.get("_remaining_players") or ()) if s)
        else:
            remaining = _active_seat_order(context, actor)

        creatures = _all_battlefield_creatures(context.query)
        if remaining and creatures:
            current_player = remaining[0]
            continuation = FrozenMap({
                **dict(effect),
                "_actor": actor,
                "_remaining_players": remaining[1:],
                "_current_player": current_player,
                "_candidates": creatures,
                "_chosen_refs": chosen_refs,
            })
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"The Horus Heresy (III): {current_player}, choose a creature to be destroyed."
                    ),
                    choice=ObjectChoice(
                        field_name="creature_ref",
                        legal_refs=creatures,
                        zones=("battlefield",),
                        minimum=1,
                        maximum=1,
                        visibility="public",
                    ),
                    public_context=FrozenMap({
                        "actor": actor,
                        "current_player": current_player,
                    }),
                ),
                continuation_effect=continuation,
            )

        final_effect = FrozenMap({
            **dict(effect),
            "op": HORUS_HERESY_CH3_OP,
            "p2_b3_36_version": 1,
            "_actor": actor,
            "_remaining_players": (),
            "_chosen_refs": chosen_refs,
        })
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=final_effect,
            auto_continue=AutoContinue(
                reason="all_players_chosen",
                prepend_effects=(final_effect,),
            ),
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        selection: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        candidates = set(continuation.get("_candidates") or ())
        chosen_refs = list(continuation.get("_chosen_refs") or ())
        picked = tuple(str(r) for r in (selection or ()) if r)
        if len(picked) != 1:
            raise SemanticChoiceError("Must choose exactly one creature")
        ref = picked[0]
        if ref not in candidates:
            raise SemanticChoiceError(f"Chosen object {ref!r} is not an eligible creature")
        chosen_refs.append(ref)

        next_effect = FrozenMap({
            **dict(continuation),
            "_remaining_players": tuple(continuation.get("_remaining_players") or ()),
            "_current_player": None,
            "_candidates": (),
            "_chosen_refs": tuple(chosen_refs),
        })
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


P2_B3_36_CHOICE_HANDLERS: tuple[Any, ...] = (
    HorusHeresyChapter1ChoiceHandler(),
    HorusHeresyChapter3ChoiceHandler(),
)
