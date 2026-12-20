"""Consolidated P2 Stage B choices module: tokens_counters_08_choices.

Bundles: p2_b2_18_choices, p2_b3_42_choices, p2_b4_56_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.tokens_counters_girl_master_runtime import (
    BODY_THIEF_HANDLER_ID,
    BODY_THIEF_OP,
    BODY_THIEF_RUNTIME_DEPS,
    MAKE_THEM_PAY_HANDLER_ID,
    MAKE_THEM_PAY_OP,
    MAKE_THEM_PAY_OPPONENT_HANDLER_ID,
    MAKE_THEM_PAY_OPPONENT_OP,
    MAKE_THEM_PAY_RUNTIME_DEPS,
    MAKE_THEM_PAY_VILLAINOUS_HANDLER_ID,
    MAKE_THEM_PAY_VILLAINOUS_OP,
    MasterFormedAnewBodyThiefIntent,
    MasterGallifreyExileIntent,
    MasterGallifreyTokenCopyIntent,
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
from ..semantic_runtime.tokens_counters_11_runtime import (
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
from ..semantic_runtime.tokens_counters_tempt_widespread_runtime import (
    TEMPT_WITH_REFLECTIONS_CAPABILITY,
    TEMPT_WITH_REFLECTIONS_HANDLER_ID,
    TEMPT_WITH_REFLECTIONS_NAME,
    TEMPT_WITH_REFLECTIONS_OP,
    WIDESPREAD_PANIC_CAPABILITY,
    WIDESPREAD_PANIC_HANDLER_ID,
    WIDESPREAD_PANIC_NAME,
    WIDESPREAD_PANIC_OP,
    TemptWithReflectionsIntent,
    WidespreadPanicIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    legal_cards_for_widespread_panic,
    ordered_opponents_for_tempt_with_reflections,
)
from .semantic_choice_helpers_01 import shared_resolve_actor_d65c6cbd as _resolve_actor


# === p2_b2_18_choices ===
def _eligible_body_thief_creatures(query: Any, player: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",), controller=player):
        if row.phased_out:
            continue
        types = {str(t).casefold() for t in row.types}
        if "creature" in types:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class MasterFormedAnewBodyThiefChoiceHandler:
    operation: str = BODY_THIEF_OP
    handler_id: str = BODY_THIEF_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("406.1", "603.2", "608.2h")
    capability_dependencies: tuple[str, ...] = BODY_THIEF_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_18_version",
        "player",
        "optional",
        "counter",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent(exile) with EffectEntryCounter(takeover)",)
    replay_fixture: str = "the-master-formed-anew"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_33",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        counter = str(effect.get("counter") or "takeover")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or counter != "takeover"
        ):
            raise SemanticChoiceError("Body Thief effect is malformed")
        candidates = _eligible_body_thief_creatures(context.query, player)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No creature you control to exile with a takeover counter."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Body Thief — You may exile a creature you control and put a takeover counter on it.",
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
        counter = str(effect.get("counter") or "takeover")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or counter != "takeover"
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Body Thief continuation is invalid")
        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) > 1:
            raise SemanticChoiceError("Choose at most one creature you control")
        if not selected:
            return SemanticChoiceCompletion()
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Body Thief creature")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("battlefield",))
        if (
            row is None
            or row.phased_out
            or row.controller != player
            or row.logical_object_id != expected_logical
            or "creature" not in {str(t).casefold() for t in row.types}
        ):
            return SemanticChoiceCompletion()
        intent = MasterFormedAnewBodyThiefIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            card_ref=ref,
            expected_logical_object_id=expected_logical,
            counter=counter,
            reason="The Master, Formed Anew — Body Thief",
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# The Master, Gallifrey's End — Make Them Pay
# ---------------------------------------------------------------------------


def _highest_life_opponents(query: Any, controller: str) -> tuple[str, ...]:
    opponents = [seat for seat in query.active_seats if seat != controller]
    if not opponents:
        return ()
    life_by_seat = {seat: query.player_life(seat) for seat in opponents}
    max_life = max(life_by_seat.values())
    return tuple(sorted(seat for seat, life in life_by_seat.items() if life == max_life))


@dataclass(frozen=True, slots=True)
class MasterGallifreyExileChoiceHandler:
    operation: str = MAKE_THEM_PAY_OP
    handler_id: str = MAKE_THEM_PAY_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.2", "608.2h", "701.55")
    capability_dependencies: tuple[str, ...] = MAKE_THEM_PAY_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_18_version",
        "player",
        "dying_card_ref",
        "dying_logical_object_id",
        "dying_zone_change_counter",
        "life_loss",
        "optional",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("ZoneMoveIntent(exile)", "villainous_choice")
    replay_fixture: str = "the-master-gallifreys-end"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_33",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        dying_ref = str(effect.get("dying_card_ref") or "")
        if type(player) is not str or player != context.actor or player not in context.query.active_seats:
            raise SemanticChoiceError("Make Them Pay effect is malformed")
        row = context.query.object(dying_ref, zones=("graveyard",)) if dying_ref else None
        if row is None or not getattr(row, "physical_card", True) or row.token:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="The artifact creature card is no longer in the graveyard."),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Make Them Pay — You may exile the artifact creature card from your graveyard.",
                choice=ScalarChoice("value", ("exile", "decline")),
                public_context=FrozenMap({"card": dying_ref}),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "dying_logical_object_id": row.logical_object_id,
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
        choice = response.get("value")
        if choice not in ("exile", "decline"):
            raise SemanticChoiceError("Choose 'exile' or 'decline'")
        if choice == "decline":
            return SemanticChoiceCompletion()
        dying_ref = str(effect.get("dying_card_ref") or "")
        dying_logical = str(effect.get("dying_logical_object_id") or "")
        dying_zcc = effect.get("dying_zone_change_counter")
        row = query.object(dying_ref, zones=("graveyard",)) if dying_ref else None
        if row is None or row.logical_object_id != dying_logical:
            return SemanticChoiceCompletion()
        exile_intent = MasterGallifreyExileIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            card_ref=dying_ref,
            expected_logical_object_id=dying_logical,
            expected_zone_change_counter=dying_zcc if type(dying_zcc) is int else None,
            reason="The Master, Gallifrey's End — Make Them Pay",
        )
        # Note: ZoneMoveIntent increments logical_object_id generation by 1 when moving graveyard -> exile
        physical, sep, gen_str = dying_logical.rpartition("@")
        exiled_logical = f"{physical}@{int(gen_str) + 1}" if (sep and gen_str.isdigit()) else dying_logical
        tied = _highest_life_opponents(query, player)
        if not tied:
            return SemanticChoiceCompletion(intents=(exile_intent,))
        life_loss = int(effect.get("life_loss", 4))
        if len(tied) == 1:
            next_effect = FrozenMap({
                "op": MAKE_THEM_PAY_VILLAINOUS_OP,
                "p2_b2_18_version": 1,
                "controller": player,
                "player": tied[0],
                "exiled_card_ref": dying_ref,
                "exiled_logical_object_id": exiled_logical,
                "life_loss": life_loss,
                "stack_ref": continuation.stack_ref,
            })
        else:
            next_effect = FrozenMap({
                "op": MAKE_THEM_PAY_OPPONENT_OP,
                "p2_b2_18_version": 1,
                "player": player,
                "candidates": tied,
                "exiled_card_ref": dying_ref,
                "exiled_logical_object_id": exiled_logical,
                "life_loss": life_loss,
                "stack_ref": continuation.stack_ref,
            })
        return SemanticChoiceCompletion(intents=(exile_intent,), prepend_effects=(next_effect,))


@dataclass(frozen=True, slots=True)
class MasterGallifreyOpponentSelectChoiceHandler:
    operation: str = MAKE_THEM_PAY_OPPONENT_OP
    handler_id: str = MAKE_THEM_PAY_OPPONENT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("603.2", "701.55")
    capability_dependencies: tuple[str, ...] = MAKE_THEM_PAY_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_18_version",
        "player",
        "candidates",
        "exiled_card_ref",
        "exiled_logical_object_id",
        "life_loss",
        "stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("select_opponent",)
    replay_fixture: str = "the-master-gallifreys-end"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_33",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        candidates = tuple(effect.get("candidates") or ())
        if type(player) is not str or player != context.actor or not candidates:
            raise SemanticChoiceError("Make Them Pay opponent selection is malformed")
        active_candidates = tuple(seat for seat in candidates if seat in context.query.active_seats)
        if not active_candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No eligible opponent remains."),
            )
        if len(active_candidates) == 1:
            next_effect = FrozenMap({
                "op": MAKE_THEM_PAY_VILLAINOUS_OP,
                "p2_b2_18_version": 1,
                "controller": player,
                "player": active_candidates[0],
                "exiled_card_ref": effect["exiled_card_ref"],
                "exiled_logical_object_id": effect["exiled_logical_object_id"],
                "life_loss": int(effect.get("life_loss", 4)),
                "stack_ref": effect["stack_ref"],
            })
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=f"Only {active_candidates[0]} has the most life.",
                    prepend_effects=(next_effect,),
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose an opponent with the most life among your opponents to face a villainous choice.",
                choice=ScalarChoice("value", active_candidates),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        candidates = tuple(effect.get("candidates") or ())
        chosen = response.get("value")
        if chosen not in candidates:
            raise SemanticChoiceError(f"Opponent {chosen!r} is not tied for the most life")
        next_effect = FrozenMap({
            "op": MAKE_THEM_PAY_VILLAINOUS_OP,
            "p2_b2_18_version": 1,
            "controller": effect["player"],
            "player": chosen,
            "exiled_card_ref": effect["exiled_card_ref"],
            "exiled_logical_object_id": effect["exiled_logical_object_id"],
            "life_loss": int(effect.get("life_loss", 4)),
            "stack_ref": effect["stack_ref"],
        })
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True, slots=True)
class MasterGallifreyVillainousChoiceHandler:
    requires_round_responder: bool = True
    operation: str = MAKE_THEM_PAY_VILLAINOUS_OP
    handler_id: str = MAKE_THEM_PAY_VILLAINOUS_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("701.55a", "701.55b", "707.2")
    capability_dependencies: tuple[str, ...] = MAKE_THEM_PAY_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_18_version",
        "controller",
        "player",
        "exiled_card_ref",
        "exiled_logical_object_id",
        "life_loss",
        "stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("life_loss_4", "create_token_copy")
    replay_fixture: str = "the-master-gallifreys-end"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_33",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        opponent = effect.get("player")
        controller = effect.get("controller")
        if (
            type(opponent) is not str
            or opponent != context.actor
            or opponent not in context.query.active_seats
            or type(controller) is not str
        ):
            raise SemanticChoiceError("Wrong responder for Make Them Pay villainous choice")
        life_loss = int(effect.get("life_loss", 4))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"Face a villainous choice: lose {life_loss} life, "
                    f"or {controller} creates a token that's a copy of the exiled artifact creature."
                ),
                choice=ScalarChoice("value", ("lose_4_life", "create_token_copy")),
                public_context=FrozenMap({
                    "controller": controller,
                    "exiled_card_ref": effect["exiled_card_ref"],
                    "life_loss": life_loss,
                }),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        opponent = effect["player"]
        controller = effect["controller"]
        life_loss = int(effect.get("life_loss", 4))
        choice = response.get("value")
        if choice == "lose_4_life":
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap({"op": "life", "player": opponent, "delta": -life_loss}),
                ),
            )
        if choice == "create_token_copy":
            intent = MasterGallifreyTokenCopyIntent(
                actor=controller,
                stack_ref=effect["stack_ref"],
                card_ref=effect["exiled_card_ref"],
                expected_logical_object_id=effect["exiled_logical_object_id"],
                reason="The Master, Gallifrey's End — Make Them Pay",
            )
            return SemanticChoiceCompletion(intents=(intent,))
        raise SemanticChoiceError("Choose 'lose_4_life' or 'create_token_copy'")


P2_B2_18_CHOICE_HANDLERS = (
    MasterFormedAnewBodyThiefChoiceHandler(),
    MasterGallifreyExileChoiceHandler(),
    MasterGallifreyOpponentSelectChoiceHandler(),
    MasterGallifreyVillainousChoiceHandler(),
)


# === p2_b3_42_choices ===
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


# === p2_b4_56_choices ===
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




def _extract_yes_no(response: Any) -> bool:
    if isinstance(response, bool):
        return response
    if isinstance(response, str):
        val = response.strip().lower()
        if val in ("yes", "true", "accept", "1"):
            return True
        if val in ("no", "false", "decline", "0"):
            return False
    if isinstance(response, Mapping):
        for key in ("accept", "accepted", "value", "choice", "decision"):
            if key in response:
                return _extract_yes_no(response[key])
    raise SemanticChoiceError(f"Unsupported yes/no choice response: {response!r}")


def _extract_required_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str) and response:
        return response
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_required_ref(response[key], field_name)
    raise SemanticChoiceError(f"Missing required ref response: {response!r}")


# ---------------------------------------------------------------------------
# 1. Tempt with Reflections — tempting offer token copy
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TemptWithReflectionsChoiceHandler:
    operation: str = TEMPT_WITH_REFLECTIONS_OP
    handler_id: str = TEMPT_WITH_REFLECTIONS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.tempting_offer_token_copy"
    rule_references: tuple[str, ...] = (
        "101.4",
        "111.1",
        "400.7",
        "608.2b",
        "707.2",
    )
    capability_dependencies: tuple[str, ...] = (TEMPT_WITH_REFLECTIONS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_56_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "target_object_id",
        "target_ref",
        "_pending_opponents",
        "_accepted_opponents",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_ref",
        "deciding_player",
    )
    mutation_path: tuple[str, ...] = ("cards", "players.zones", "players.stats")
    replay_fixture: str = "tempt_with_reflections"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_176",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_56_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_56_version for Tempt with Reflections")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        target_oid = str(effect.get("target_object_id") or "")
        target_ref = str(effect.get("target_ref") or "")
        if target_ref and not target_oid:
            card = _card_by_object_id_or_ref(context, target_ref)
            if card is not None:
                target_oid = str(getattr(card, "object_id", "") or "")
        elif target_oid and not target_ref:
            card = _card_by_object_id_or_ref(context, target_oid)
            if card is not None:
                target_ref = str(getattr(card, "ref", "") or "")
        turn_seq = _current_turn_sequence(context)

        # Fast-path: pre-supplied opponent_decisions or accepted_opponents
        if "opponent_decisions" in effect or "accepted_opponents" in effect:
            if "accepted_opponents" in effect and effect.get("accepted_opponents") is not None:
                accepted = tuple(str(p) for p in effect["accepted_opponents"])
            else:
                decs = effect.get("opponent_decisions") or {}
                accepted = tuple(
                    opp
                    for opp in ordered_opponents_for_tempt_with_reflections(context, actor)
                    if bool(decs.get(opp, False))
                )
            intent = TemptWithReflectionsIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=target_ref,
                target_object_id=target_oid,
                accepted_opponents=accepted,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_tempt_decisions",
                    prepend_effects=(),
                ),
            )

        if "_pending_opponents" in effect:
            pending = tuple(str(p) for p in (effect.get("_pending_opponents") or ()))
            accepted = tuple(str(p) for p in (effect.get("_accepted_opponents") or ()))
        else:
            pending = ordered_opponents_for_tempt_with_reflections(context, actor)
            accepted = ()

        if not pending:
            intent = TemptWithReflectionsIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=target_ref,
                target_object_id=target_oid,
                accepted_opponents=accepted,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_pending_opponents",
                    prepend_effects=(),
                ),
            )

        deciding = pending[0]
        choice = ScalarChoice(
            field_name="accept",
            legal_values=("yes", "no"),
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{TEMPT_WITH_REFLECTIONS_NAME}: {deciding}, may you create a "
                "token that's a copy of the targeted creature?"
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": TEMPT_WITH_REFLECTIONS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "target_ref": target_ref,
                    "deciding_player": deciding,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": TEMPT_WITH_REFLECTIONS_OP,
                    "p2_b4_56_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                    "target_object_id": target_oid,
                    "target_ref": target_ref,
                    "_pending_opponents": pending,
                    "_accepted_opponents": accepted,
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
        target_oid = str(effect.get("target_object_id") or "")
        target_ref = str(effect.get("target_ref") or "")
        pending = tuple(str(p) for p in (effect.get("_pending_opponents") or ()))
        accepted = list(str(p) for p in (effect.get("_accepted_opponents") or ()))
        turn_seq = _current_turn_sequence(context)

        if not pending:
            intent = TemptWithReflectionsIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=target_ref,
                target_object_id=target_oid,
                accepted_opponents=tuple(accepted),
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        deciding = pending[0]
        remaining = pending[1:]
        if _extract_yes_no(response):
            accepted.append(deciding)

        if remaining:
            next_effect = FrozenMap(
                {
                    "op": TEMPT_WITH_REFLECTIONS_OP,
                    "p2_b4_56_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                    "target_object_id": target_oid,
                    "target_ref": target_ref,
                    "_pending_opponents": remaining,
                    "_accepted_opponents": tuple(accepted),
                }
            )
            return SemanticChoiceCompletion(intents=(), prepend_effects=(next_effect,))

        intent = TemptWithReflectionsIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            target_ref=target_ref,
            target_object_id=target_oid,
            accepted_opponents=tuple(accepted),
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Widespread Panic — shuffle trigger, put card from hand on top
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WidespreadPanicChoiceHandler:
    operation: str = WIDESPREAD_PANIC_OP
    handler_id: str = WIDESPREAD_PANIC_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.shuffle_hand_to_top"
    rule_references: tuple[str, ...] = ("400.7", "603.2", "701.20")
    capability_dependencies: tuple[str, ...] = (WIDESPREAD_PANIC_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_56_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "shuffling_player",
        "chosen_ref",
    )
    private_data: tuple[str, ...] = ("hand",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "shuffling_player",
    )
    mutation_path: tuple[str, ...] = ("cards.zone", "players.zones", "players.stats")
    replay_fixture: str = "widespread_panic"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_176",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_56_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_56_version for Widespread Panic")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        shuffling_player = str(effect.get("shuffling_player") or actor)
        turn_seq = _current_turn_sequence(context)
        hand_refs = legal_cards_for_widespread_panic(context, shuffling_player)

        if not hand_refs:
            intent = WidespreadPanicIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                shuffling_player=shuffling_player,
                chosen_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="empty_hand",
                    prepend_effects=(),
                ),
            )

        if "chosen_ref" in effect:
            chosen_ref = str(effect.get("chosen_ref") or "")
            if chosen_ref not in hand_refs:
                raise SemanticChoiceError(
                    f"Illegal card choice for {WIDESPREAD_PANIC_NAME}: {chosen_ref}"
                )
            intent = WidespreadPanicIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                shuffling_player=shuffling_player,
                chosen_ref=chosen_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_hand_card",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="chosen_ref",
            legal_refs=hand_refs,
            zones=("hand",),
            minimum=1,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{WIDESPREAD_PANIC_NAME}: {shuffling_player}, choose a card "
                "from your hand to put on top of your library."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": WIDESPREAD_PANIC_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "shuffling_player": shuffling_player,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": WIDESPREAD_PANIC_OP,
                    "p2_b4_56_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                    "shuffling_player": shuffling_player,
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
        shuffling_player = str(effect.get("shuffling_player") or actor)
        turn_seq = _current_turn_sequence(context)
        hand_refs = legal_cards_for_widespread_panic(context, shuffling_player)
        chosen_ref = _extract_required_ref(response, "chosen_ref")
        if chosen_ref not in hand_refs:
            raise SemanticChoiceError(
                f"Illegal card choice for {WIDESPREAD_PANIC_NAME}: {chosen_ref}"
            )
        intent = WidespreadPanicIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            shuffling_player=shuffling_player,
            chosen_ref=chosen_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B4_56_CHOICE_HANDLERS = (
    TemptWithReflectionsChoiceHandler(),
    WidespreadPanicChoiceHandler(),
)


__all__ = [
    "MasterFormedAnewBodyThiefChoiceHandler",
    "MasterGallifreyExileChoiceHandler",
    "MasterGallifreyOpponentSelectChoiceHandler",
    "MasterGallifreyVillainousChoiceHandler",
    "P2_B2_18_CHOICE_HANDLERS",
    "BessAttackPumpChoiceHandler",
    "BessEtbCounterChoiceHandler",
    "ChangeOfPlansChoiceHandler",
    "P2_B3_42_CHOICE_HANDLERS",
    "TemptWithReflectionsChoiceHandler",
    "WidespreadPanicChoiceHandler",
    "P2_B4_56_CHOICE_HANDLERS",
]
