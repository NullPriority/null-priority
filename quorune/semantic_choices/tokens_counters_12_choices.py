"""Consolidated P2 Stage B choices module: tokens_counters_12_choices.

Bundles: p2_b3_36_choices, p2_b4_48_choices, p2_b6_32_choices, p2_b7_27_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..rules.p2_common import apnap_order
from ..semantic_runtime.tokens_counters_11_runtime import (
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
from ..semantic_runtime.tokens_counters_lorthos_promise_runtime import (
    LORTHOS_CAPABILITY,
    LORTHOS_HANDLER_ID,
    LORTHOS_MANA_COST,
    LORTHOS_MAX_TARGETS,
    LORTHOS_NAME,
    LORTHOS_OP,
    PROMISE_CAPABILITY,
    PROMISE_HANDLER_ID,
    PROMISE_LEGAL_MODES,
    PROMISE_MODE_BOTH,
    PROMISE_MODE_DRAW,
    PROMISE_NAME,
    PROMISE_OP,
    LorthosAttacksIntent,
    PromiseOfPowerIntent,
    available_mana_total,
    legal_permanent_refs,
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
from .semantic_choice_helpers_01 import shared_extract_mode_c8f0ab1d as _extract_mode
from ..semantic_runtime.tokens_counters_nimble_pippin_runtime import (
    NIMBLE_HOBBIT_CAPABILITY,
    NIMBLE_HOBBIT_HANDLER_ID,
    NIMBLE_HOBBIT_NAME,
    NIMBLE_HOBBIT_OP,
    NIMBLE_HOBBIT_TAP_HANDLER_ID,
    NIMBLE_HOBBIT_TAP_OP,
    OPTION_DECLINE,
    OPTION_PAY_MANA,
    PIPPINS_BRAVERY_CAPABILITY,
    PIPPINS_BRAVERY_FOOD_HANDLER_ID,
    PIPPINS_BRAVERY_FOOD_OP,
    PIPPINS_BRAVERY_HANDLER_ID,
    PIPPINS_BRAVERY_NAME,
    PIPPINS_BRAVERY_OP,
    SACRIFICE_FOOD_PREFIX,
    NimbleHobbitCostIntent,
    NimbleHobbitTapIntent,
    PippinsBraveryIntent,
    _current_turn_sequence,
    legal_battlefield_creatures,
    legal_controlled_foods,
    legal_nimble_hobbit_options,
    legal_opponent_creatures,
)
from ..semantic_runtime.tokens_counters_keral_liliana_runtime import (
    KERAL_KEEP_DISCIPLES_CAPABILITY,
    KERAL_KEEP_DISCIPLES_DAMAGE,
    KERAL_KEEP_DISCIPLES_HANDLER_ID,
    KERAL_KEEP_DISCIPLES_NAME,
    KERAL_KEEP_DISCIPLES_OP,
    LILIANAS_SCROUNGER_CAPABILITY,
    LILIANAS_SCROUNGER_HANDLER_ID,
    LILIANAS_SCROUNGER_NAME,
    LILIANAS_SCROUNGER_OP,
    KeralKeepDisciplesDamageIntent,
    LilianasScroungerCounterIntent,
    _active_opponent_seats,
    _keral_keep_disciples_skip_reason,
    _liliana_planeswalker_refs,
    creature_died_this_turn,
)


# === p2_b3_36_choices ===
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


# === p2_b4_48_choices ===
def _extract_bool(response: Any) -> bool:
    if isinstance(response, Mapping):
        for key in ("pay_mana", "pay", "value", "choice"):
            if key in response:
                val = response[key]
                if isinstance(val, bool):
                    return val
                if isinstance(val, str):
                    return val.strip().lower() in ("yes", "true", "1", "pay")
        return False
    if isinstance(response, bool):
        return response
    if isinstance(response, str):
        return response.strip().lower() in ("yes", "true", "1", "pay")
    if response is None:
        return False
    raise SemanticChoiceError(f"Unsupported boolean response: {type(response).__name__}")


def _extract_ref_tuple(response: Any, legal_set: set[str]) -> tuple[str, ...]:
    if response is None:
        return ()
    raw: Any = response
    if isinstance(response, Mapping):
        for key in ("target_refs", "selected_refs", "refs", "object_refs"):
            if key in response:
                raw = response[key]
                break
        else:
            raw = ()
    if isinstance(raw, str):
        items = [raw] if raw else []
    elif isinstance(raw, (list, tuple)):
        items = list(raw)
    else:
        raise SemanticChoiceError(f"target_refs must be a sequence of refs, got {type(raw).__name__}")
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if type(item) is not str or not item:
            raise SemanticChoiceError("target_refs entries must be non-empty strings")
        if item not in legal_set:
            raise SemanticChoiceError(f"Illegal target permanent ref {item!r}")
        if item in seen:
            raise SemanticChoiceError(f"Duplicate target permanent ref {item!r}")
        seen.add(item)
        result.append(item)
    if len(result) > LORTHOS_MAX_TARGETS:
        raise SemanticChoiceError(
            f"{LORTHOS_NAME} allows at most {LORTHOS_MAX_TARGETS} targets, got {len(result)}"
        )
    return tuple(result)




# ---------------------------------------------------------------------------
# 1. Lorthos, the Tidemaker
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LorthosAttacksChoiceHandler:
    operation: str = LORTHOS_OP
    handler_id: str = LORTHOS_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attacks_pay_mana_tap_freeze_permanents"
    rule_references: tuple[str, ...] = ("508.1m", "603.2", "603.3d", "603.5", "611.2a", "701.21")
    capability_dependencies: tuple[str, ...] = (LORTHOS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_48_version",
        "_actor",
        "_source_ref",
        "pay_mana",
        "target_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "pay_mana",
        "candidate_refs",
        "max_targets",
    )
    mutation_path: tuple[str, ...] = ("players.mana_pool", "battlefield.tapped", "battlefield.annotations")
    replay_fixture: str = "lorthos_the_tidemaker_attacks"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_168",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_48_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b4_48_version for {LORTHOS_NAME}")

        actor = str(effect.get("_actor") or effect.get("player") or "")
        source_ref = str(effect.get("_source_ref") or "")
        pay_mana = effect.get("pay_mana")
        target_refs = effect.get("target_refs")

        if pay_mana is False:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="declined_pay"),
                continuation_effect=None,
            )

        if pay_mana is None:
            if available_mana_total(context, actor) < LORTHOS_MANA_COST:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="insufficient_mana"),
                    continuation_effect=None,
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{LORTHOS_NAME}: You may pay {{{LORTHOS_MANA_COST}}}.",
                    choice=ScalarChoice(
                        field_name="pay_mana",
                        legal_values=("yes", "no"),
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": LORTHOS_NAME,
                            "source_ref": source_ref,
                            "controller": actor,
                            "mana_cost": LORTHOS_MANA_COST,
                        }
                    ),
                ),
                auto_continue=None,
                continuation_effect=FrozenMap({**effect, "_actor": actor, "_source_ref": source_ref}),
            )

        if pay_mana is True and target_refs is None:
            candidates = legal_permanent_refs(context)
            if not candidates:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_legal_targets"),
                    continuation_effect=None,
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{LORTHOS_NAME}: Tap up to {LORTHOS_MAX_TARGETS} target permanents.",
                    choice=ObjectChoice(
                        field_name="target_refs",
                        legal_refs=candidates,
                        zones=("battlefield",),
                        minimum=0,
                        maximum=min(LORTHOS_MAX_TARGETS, len(candidates)),
                        optional=True,
                        distinct=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": LORTHOS_NAME,
                            "source_ref": source_ref,
                            "controller": actor,
                            "pay_mana": True,
                            "candidate_refs": list(candidates),
                            "max_targets": LORTHOS_MAX_TARGETS,
                        }
                    ),
                ),
                auto_continue=None,
                continuation_effect=FrozenMap({**effect, "_actor": actor, "_source_ref": source_ref, "pay_mana": True}),
            )

        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="prepared_targets"),
            continuation_effect=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_48_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b4_48_version for {LORTHOS_NAME}")

        actor = str(effect.get("_actor") or effect.get("player") or "")
        source_ref = str(effect.get("_source_ref") or "")

        pay_mana_val = effect.get("pay_mana")
        if pay_mana_val is None:
            pay_mana_val = _extract_bool(response)

        if not pay_mana_val:
            return SemanticChoiceCompletion(
                intents=(
                    LorthosAttacksIntent(
                        actor=actor,
                        source_ref=source_ref,
                        pay_mana=False,
                        target_refs=(),
                    ),
                )
            )

        if available_mana_total(context, actor) < LORTHOS_MANA_COST:
            raise SemanticChoiceError(
                f"{actor!r} cannot pay {{{LORTHOS_MANA_COST}}} for {LORTHOS_NAME}"
            )

        candidates = legal_permanent_refs(context)
        legal_set = set(candidates)
        raw_targets = effect.get("target_refs")
        if raw_targets is None:
            raw_targets = response
        target_refs = _extract_ref_tuple(raw_targets, legal_set)

        return SemanticChoiceCompletion(
            intents=(
                LorthosAttacksIntent(
                    actor=actor,
                    source_ref=source_ref,
                    pay_mana=True,
                    target_refs=target_refs,
                ),
            )
        )


# ---------------------------------------------------------------------------
# 2. Promise of Power
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PromiseOfPowerChoiceHandler:
    operation: str = PROMISE_OP
    handler_id: str = PROMISE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_entwine_draw_life_or_demon_token"
    rule_references: tuple[str, ...] = ("608.2c", "700.2", "702.42")
    capability_dependencies: tuple[str, ...] = (PROMISE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_48_version",
        "_actor",
        "_source_ref",
        "mode",
        "entwined",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "mode",
        "entwined",
    )
    mutation_path: tuple[str, ...] = ("zones.library", "zones.hand", "players.life", "zones.battlefield")
    replay_fixture: str = "promise_of_power_modal_entwine"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_168",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_48_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b4_48_version for {PROMISE_NAME}")

        actor = str(effect.get("_actor") or effect.get("player") or "")
        source_ref = str(effect.get("_source_ref") or "")
        mode = effect.get("mode")
        entwined = bool(effect.get("entwined") or mode == PROMISE_MODE_BOTH)

        if entwined or mode in PROMISE_LEGAL_MODES:
            resolved_mode = PROMISE_MODE_BOTH if entwined else str(mode)
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason=f"mode_preselected:{resolved_mode}"),
                continuation_effect=None,
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{PROMISE_NAME}: Choose one (or both if entwined).",
                choice=ScalarChoice(
                    field_name="mode",
                    legal_values=PROMISE_LEGAL_MODES,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": PROMISE_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "entwined": False,
                    }
                ),
            ),
            auto_continue=None,
            continuation_effect=FrozenMap({**effect, "_actor": actor, "_source_ref": source_ref}),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_48_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b4_48_version for {PROMISE_NAME}")

        actor = str(effect.get("_actor") or effect.get("player") or "")
        source_ref = str(effect.get("_source_ref") or "")

        raw_mode = effect.get("mode") or _extract_mode(response) or PROMISE_MODE_DRAW
        entwined = bool(effect.get("entwined") or raw_mode == PROMISE_MODE_BOTH)
        if isinstance(response, Mapping) and "entwined" in response:
            entwined = bool(response["entwined"] or entwined)

        if raw_mode not in PROMISE_LEGAL_MODES:
            raise SemanticChoiceError(f"Illegal mode {raw_mode!r} for {PROMISE_NAME}")

        return SemanticChoiceCompletion(
            intents=(
                PromiseOfPowerIntent(
                    actor=actor,
                    source_ref=source_ref,
                    mode=PROMISE_MODE_BOTH if entwined else raw_mode,
                    entwined=entwined,
                ),
            )
        )


P2_B4_48_CHOICE_HANDLERS = (
    LorthosAttacksChoiceHandler(),
    PromiseOfPowerChoiceHandler(),
)


# === p2_b6_32_choices ===
def _extract_single_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "cost_choice",
            "food_choice",
            "target_ref",
            "object_ref",
            "selected_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
            "target",
        ):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported single-value response: {type(response).__name__}")


@dataclass(frozen=True)
class NimbleHobbitChoiceHandler:
    handler_id: str = NIMBLE_HOBBIT_HANDLER_ID
    operation: str = NIMBLE_HOBBIT_OP
    capability: str = NIMBLE_HOBBIT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.10b", "CR 400.7", "CR 603.12", "CR 701.17")
    capability_dependencies: tuple[str, ...] = (NIMBLE_HOBBIT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        options = legal_nimble_hobbit_options(host_or_query, controller)
        if len(options) <= 1:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_food_or_mana_to_pay"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{NIMBLE_HOBBIT_NAME}: You may sacrifice a Food or pay {{2}}{{W}}.",
            choice=ScalarChoice(
                field_name="cost_choice",
                legal_values=options,
            ),
            public_context=FrozenMap(
                {
                    "card_name": NIMBLE_HOBBIT_NAME,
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
        raw_choice = _extract_single_value(response, "cost_choice")
        legal = set(legal_nimble_hobbit_options(host_or_query, controller))
        if raw_choice not in legal:
            raise SemanticChoiceError(f"Illegal Nimble Hobbit choice: {raw_choice}")
        if raw_choice == OPTION_DECLINE:
            return SemanticChoiceCompletion(
                intents=(
                    NimbleHobbitCostIntent(
                        controller=controller,
                        source_ref=source_ref,
                        mode=OPTION_DECLINE,
                    ),
                )
            )
        if raw_choice == OPTION_PAY_MANA:
            cost_intent = NimbleHobbitCostIntent(
                controller=controller,
                source_ref=source_ref,
                mode=OPTION_PAY_MANA,
            )
        else:
            food_ref = raw_choice[len(SACRIFICE_FOOD_PREFIX):]
            cost_intent = NimbleHobbitCostIntent(
                controller=controller,
                source_ref=source_ref,
                mode="sacrifice_food",
                food_ref=food_ref,
            )
        tap_effect = FrozenMap(
            {
                "op": NIMBLE_HOBBIT_TAP_OP,
                "controller": controller,
                "source_ref": source_ref,
            }
        )
        return SemanticChoiceCompletion(
            intents=(cost_intent,),
            prepend_effects=(tap_effect,),
        )


@dataclass(frozen=True)
class NimbleHobbitTapChoiceHandler:
    handler_id: str = NIMBLE_HOBBIT_TAP_HANDLER_ID
    operation: str = NIMBLE_HOBBIT_TAP_OP
    capability: str = NIMBLE_HOBBIT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 603.12", "CR 608.2b", "CR 701.21")
    capability_dependencies: tuple[str, ...] = (NIMBLE_HOBBIT_CAPABILITY,)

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
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{NIMBLE_HOBBIT_NAME}: Tap target creature an opponent controls.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=opp_refs,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(opp_refs)),
                controller_relation="opponent",
            ),
            public_context=FrozenMap(
                {
                    "card_name": NIMBLE_HOBBIT_NAME,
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
        target_ref = _extract_single_value(response, "target_ref")
        legal = set(legal_opponent_creatures(host_or_query, controller))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal opponent creature target for Nimble Hobbit: {target_ref}")
        return SemanticChoiceCompletion(
            intents=(
                NimbleHobbitTapIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            )
        )


@dataclass(frozen=True)
class PippinsBraveryChoiceHandler:
    handler_id: str = PIPPINS_BRAVERY_HANDLER_ID
    operation: str = PIPPINS_BRAVERY_OP
    capability: str = PIPPINS_BRAVERY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2", "CR 613.4c")
    capability_dependencies: tuple[str, ...] = (PIPPINS_BRAVERY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        creatures = legal_battlefield_creatures(host_or_query)
        if not creatures:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{PIPPINS_BRAVERY_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=creatures,
                zones=("battlefield",),
                minimum=1,
                maximum=min(1, len(creatures)),
                controller_relation="any",
            ),
            public_context=FrozenMap(
                {
                    "card_name": PIPPINS_BRAVERY_NAME,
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
        target_ref = _extract_single_value(response, "target_ref")
        legal = set(legal_battlefield_creatures(host_or_query))
        if target_ref not in legal:
            raise SemanticChoiceError(f"Illegal creature target for Pippin's Bravery: {target_ref}")
        foods = legal_controlled_foods(host_or_query, controller)
        if not foods:
            return SemanticChoiceCompletion(
                intents=(
                    PippinsBraveryIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        food_ref="",
                        turn_sequence=_current_turn_sequence(host_or_query),
                    ),
                )
            )
        next_effect = FrozenMap(
            {
                "op": PIPPINS_BRAVERY_FOOD_OP,
                "controller": controller,
                "source_ref": source_ref,
                "target_ref": target_ref,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True)
class PippinsBraveryFoodChoiceHandler:
    handler_id: str = PIPPINS_BRAVERY_FOOD_HANDLER_ID
    operation: str = PIPPINS_BRAVERY_FOOD_OP
    capability: str = PIPPINS_BRAVERY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.10b", "CR 400.7", "CR 608.2", "CR 613.4c", "CR 701.17")
    capability_dependencies: tuple[str, ...] = (PIPPINS_BRAVERY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        foods = legal_controlled_foods(host_or_query, controller)
        options = (OPTION_DECLINE, *foods)
        request = SemanticChoiceRequest(
            prompt=f"{PIPPINS_BRAVERY_NAME}: You may sacrifice a Food for +4/+4 (otherwise +2/+2).",
            choice=ScalarChoice(
                field_name="food_choice",
                legal_values=options,
            ),
            public_context=FrozenMap(
                {
                    "card_name": PIPPINS_BRAVERY_NAME,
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
        raw_choice = _extract_single_value(response, "food_choice")
        if raw_choice == OPTION_DECLINE or raw_choice == "":
            return SemanticChoiceCompletion(
                intents=(
                    PippinsBraveryIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        food_ref="",
                        turn_sequence=_current_turn_sequence(host_or_query),
                    ),
                )
            )
        legal_foods = set(legal_controlled_foods(host_or_query, controller))
        if raw_choice not in legal_foods:
            raise SemanticChoiceError(f"Illegal Food sacrifice choice for Pippin's Bravery: {raw_choice}")
        return SemanticChoiceCompletion(
            intents=(
                PippinsBraveryIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    food_ref=raw_choice,
                    turn_sequence=_current_turn_sequence(host_or_query),
                ),
            )
        )


P2_B6_32_CHOICE_HANDLERS: tuple[Any, ...] = (
    NimbleHobbitChoiceHandler(),
    NimbleHobbitTapChoiceHandler(),
    PippinsBraveryChoiceHandler(),
    PippinsBraveryFoodChoiceHandler(),
)


# === p2_b7_27_choices ===
def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response if response else None
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError(
                f"Expected string refs for '{field_name}', got {response!r}"
            )
        if len(set(response)) != len(response):
            raise SemanticChoiceError(
                f"Duplicate refs for '{field_name}': {response!r}"
            )
        if len(response) > 1:
            raise SemanticChoiceError(
                f"Expected at most 1 ref for '{field_name}', got {len(response)}"
            )
        return response[0] if response else None
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice"):
            if key in response:
                return _extract_optional_ref(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected optional ref response for '{field_name}', got {type(response).__name__}"
    )


class KeralKeepDisciplesChoiceHandler:
    handler_id: str = KERAL_KEEP_DISCIPLES_HANDLER_ID
    operation: str = KERAL_KEEP_DISCIPLES_OP
    capability: str = KERAL_KEEP_DISCIPLES_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3", "CR 603.2", "CR 606.2")
    capability_dependencies: tuple[str, ...] = (KERAL_KEEP_DISCIPLES_CAPABILITY,)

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
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        skip_reason = _keral_keep_disciples_skip_reason(
            host_or_query, effect, item, controller
        )
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        if skip_reason is not None:
            cont["skip_reason"] = skip_reason
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason=skip_reason),
                continuation_effect=FrozenMap(cont),
            )
        opponents = _active_opponent_seats(host_or_query, controller)
        if not opponents:
            cont["skip_reason"] = "no_opponents"
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_opponents"),
                continuation_effect=FrozenMap(cont),
            )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="triggered_damage_auto_resolve"),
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        skip_reason = effect.get("skip_reason")
        if skip_reason is None:
            skip_reason = _keral_keep_disciples_skip_reason(
                host_or_query, effect, item, controller
            )
        opponents = (
            ()
            if skip_reason is not None
            else _active_opponent_seats(host_or_query, controller)
        )
        return SemanticChoiceCompletion(
            intents=(
                KeralKeepDisciplesDamageIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    opponents=opponents,
                    damage=KERAL_KEEP_DISCIPLES_DAMAGE,
                    skip_reason=str(skip_reason) if skip_reason is not None else None,
                ),
            ),
            prepend_effects=(),
        )


class LilianasScroungerChoiceHandler:
    handler_id: str = LILIANAS_SCROUNGER_HANDLER_ID
    operation: str = LILIANAS_SCROUNGER_OP
    capability: str = LILIANAS_SCROUNGER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 122.1", "CR 306.5b", "CR 603.4", "CR 608.2")
    capability_dependencies: tuple[str, ...] = (LILIANAS_SCROUNGER_CAPABILITY,)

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

        died = creature_died_this_turn(host_or_query, effect, item)
        cont["creature_died_this_turn"] = died
        if not died:
            cont["skip_reason"] = "no_creature_died_this_turn"
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_creature_died_this_turn"),
                continuation_effect=FrozenMap(cont),
            )

        legal_refs = _liliana_planeswalker_refs(host_or_query, controller)
        if not legal_refs:
            cont["skip_reason"] = "no_liliana_planeswalker_controlled"
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_liliana_planeswalker_controlled"),
                continuation_effect=FrozenMap(cont),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{LILIANAS_SCROUNGER_NAME}: you may put a loyalty counter on a "
                "Liliana planeswalker you control."
            ),
            choice=ObjectChoice(
                field_name="liliana_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": LILIANAS_SCROUNGER_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "creature_died_this_turn": True,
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
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        if request is None:
            reason = str(effect.get("skip_reason") or "no_creature_died_this_turn")
            return SemanticChoiceCompletion(
                intents=(
                    LilianasScroungerCounterIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        target_ref=None,
                        applied=False,
                        reason=reason,
                    ),
                ),
                prepend_effects=(),
            )

        legal_refs = tuple(request.choice.legal_refs)
        chosen = _extract_optional_ref(response, "liliana_ref")
        if chosen is None:
            return SemanticChoiceCompletion(
                intents=(
                    LilianasScroungerCounterIntent(
                        controller=controller,
                        source_ref=source_ref,
                        source_object_id=source_object_id,
                        target_ref=None,
                        applied=False,
                        reason="declined",
                    ),
                ),
                prepend_effects=(),
            )
        if chosen not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal Liliana planeswalker ref for {LILIANAS_SCROUNGER_NAME}: {chosen!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                LilianasScroungerCounterIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                    target_ref=chosen,
                    applied=True,
                    reason="added_loyalty_counter",
                ),
            ),
            prepend_effects=(),
        )


P2_B7_27_CHOICE_HANDLERS: tuple[Any, ...] = (
    KeralKeepDisciplesChoiceHandler(),
    LilianasScroungerChoiceHandler(),
)


__all__ = [
    "LorthosAttacksChoiceHandler",
    "P2_B4_48_CHOICE_HANDLERS",
    "PromiseOfPowerChoiceHandler",
]
