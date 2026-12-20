"""Consolidated P2 Stage B choices module: tokens_counters_03_choices.

Bundles: p2_b2_03_choices, p2_b3_21_choices, p2_b5_20_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..discover_model import discover_options_fingerprint
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import CounterStackIntent
from ..semantic_runtime.tokens_counters_04_runtime import (
    COUNTERPOINT_DEPS,
    COUNTERPOINT_HANDLER_ID,
    COUNTERPOINT_NAME,
    COUNTERPOINT_OP,
    VAULT_112_CH3_DEPS,
    VAULT_112_CH3_HANDLER_ID,
    VAULT_112_NAME,
    VAULT_112_CH3_OP,
    VAULT_11_NAME,
    VAULT_11_VOTE_DEPS,
    VAULT_11_VOTE_HANDLER_ID,
    VAULT_11_VOTE_OP,
    CounterpointCastGraveyardFreeIntent,
    Vault112PayShuffleExileIntent,
    Vault112PlayExiledFreeIntent,
    Vault11RevealVotesIntent,
    _normalize_entries,
)
from .bounded_hand_cast import _submitted_cast
from .model import (
    AutoContinue,
    CastOrDeclineChoice,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.tokens_counters_10_runtime import (
    EMERGENT_WOODWURM_NAME,
    WOODWURM_ATTACK_CHOICE_HANDLER_ID,
    WOODWURM_ATTACK_DEPS,
    WOODWURM_ATTACK_OP,
    WoodwurmAttackCommitIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.tokens_counters_claim_crossover_runtime import (
    CLAIM_THE_KINGDOM_FOURTH_PLAN_CAPABILITY,
    CLAIM_THE_KINGDOM_FOURTH_PLAN_HANDLER_ID,
    CLAIM_THE_KINGDOM_FOURTH_PLAN_OP,
    CLAIM_THE_KINGDOM_LANDFALL_CAPABILITY,
    CLAIM_THE_KINGDOM_LANDFALL_HANDLER_ID,
    CLAIM_THE_KINGDOM_LANDFALL_OP,
    CLAIM_THE_KINGDOM_NAME,
    CROSSOVER_COLLABORATION_CAPABILITY,
    CROSSOVER_COLLABORATION_HANDLER_ID,
    CROSSOVER_COLLABORATION_NAME,
    CROSSOVER_COLLABORATION_OP,
    CROSSOVER_TEAMWORK_THRESHOLD,
    FOURTH_PLAN_THRESHOLD,
    PLAN_COUNTER_KEY,
    ClaimTheKingdomFourthPlanIntent,
    ClaimTheKingdomLandfallIntent,
    CrossoverCollaborationIntent,
    _card_by_object_id_or_ref,
    _card_by_ref,
    _current_turn_sequence,
    build_teamwork_declaration,
    legal_controlled_creatures,
    validate_and_pay_teamwork,
)


# === p2_b2_03_choices ===
def _frame_label(continuation: Any, fallback: str) -> str:
    frame = getattr(continuation, "semantic_frame", None)
    label = getattr(frame, "label", None) if frame is not None else None
    return str(label) if label else fallback


def _submitted_play(response: Mapping[str, Any]) -> FrozenMap | None:
    choice = response.get("choice")
    nested = response.get("play") if "play" in response else response.get("cast")
    flat = {
        key: value
        for key, value in response.items()
        if key not in {"action", "action_id", "cast", "play", "choice", "choice_schema"}
    }
    if choice == "decline" and nested is None and not flat:
        return None
    if (
        choice != "play"
        or (nested is not None and not isinstance(nested, Mapping))
        or (nested is not None and nested.keys() & flat.keys())
    ):
        raise SemanticChoiceError("Choose one eligible exiled card to play or decline")
    return FrozenMap({**(nested or {}), **flat})


# ---------------------------------------------------------------------------
# 1. Vault 112: Sadistic Simulation — Chapter III
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class Vault112Chapter3ChoiceHandler:
    operation: str = VAULT_112_CH3_OP
    handler_id: str = VAULT_112_CH3_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("118.9", "305.2", "608.2g", "701.20", "714.2b")
    capability_dependencies: tuple[str, ...] = VAULT_112_CH3_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_03_version",
        "player",
        "stage",
        "_energy_available",
        "_paid_energy",
        "_exiled",
        "_choice_actor",
        "_stack_ref",
        "_options_fingerprint",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "stage",
        "energy_available",
        "exiled_cards",
        "cast_options",
        "legal_actions.choice_schema",
    )
    mutation_path: tuple[str, ...] = (
        "Vault112PayShuffleExileIntent",
        "Vault112PlayExiledFreeIntent",
    )
    replay_fixture: str = "vault-112-sadistic-simulation"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_18",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        stage = str(effect.get("stage") or "pay")
        if (
            effect.get("op") != self.operation
            or effect.get("p2_b2_03_version") != 1
            or type(player) is not str
            or player != context.actor
            or player != context.stack_controller
            or player not in context.query.active_seats
            or stage not in {"pay", "play"}
        ):
            raise SemanticChoiceError("Vault 112 chapter III effect is malformed")

        if stage == "pay":
            energy = context.query.player_counter(player, "energy")
            if energy <= 0:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap({**dict(effect), "stage": "pay", "_energy_available": 0}),
                    auto_continue=AutoContinue(reason="You have 0 energy; no energy can be paid for Vault 112 chapter III."),
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"Pay any amount of {{E}} (0 to {energy}). If you pay 1 or more, "
                        f"shuffle your library and exile that many cards from the top, then you may "
                        f"play one without paying its mana cost."
                    ),
                    choice=ScalarChoice(
                        "amount",
                        value_type="integer",
                        minimum=0,
                        maximum=energy,
                    ),
                    public_context=FrozenMap({
                        "stack": context.stack_ref,
                        "stage": "pay",
                        "energy_available": energy,
                    }),
                ),
                continuation_effect=FrozenMap({
                    **dict(effect),
                    "stage": "pay",
                    "_energy_available": energy,
                    "_choice_actor": player,
                    "_stack_ref": context.stack_ref,
                }),
            )

        # stage == "play"
        try:
            exiled = _normalize_entries(effect.get("_exiled", ()), VAULT_112_NAME)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        options = tuple(context.query.authorized_cast_options())
        if not exiled or not options:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="No playable cards among those exiled by Vault 112 chapter III."),
            )
        exiled_rows = []
        for _oid, ref, _logical in exiled:
            row = context.query.object(ref, zones=("exile",))
            exiled_rows.append({"id": ref, "name": row.printed_name if row is not None else ref})
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="You may play one of the cards exiled with Vault 112 without paying its mana cost.",
                choice=CastOrDeclineChoice(options, allow_decline=True, selection="play"),
                public_context=FrozenMap({
                    "stack": context.stack_ref,
                    "stage": "play",
                    "exiled_cards": exiled_rows,
                    "cast_options": list(options),
                }),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "stage": "play",
                "_choice_actor": player,
                "_stack_ref": context.stack_ref,
                "_options_fingerprint": discover_options_fingerprint(options),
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
        stage = str(effect.get("stage") or "pay")
        if (
            effect.get("op") != self.operation
            or effect.get("p2_b2_03_version") != 1
            or type(player) is not str
            or player != effect.get("_choice_actor")
            or player != continuation.semantic_frame.controller
            or player not in query.active_seats
            or effect.get("_stack_ref") != continuation.stack_ref
            or stage not in {"pay", "play"}
        ):
            raise SemanticChoiceError("Vault 112 chapter III continuation is invalid")

        reason = _frame_label(continuation, VAULT_112_NAME)
        if stage == "pay":
            max_energy = effect.get("_energy_available")
            amount = response.get("amount")
            if type(max_energy) is not int or max_energy < 1:
                raise SemanticChoiceError("Vault 112 chapter III energy bound is invalid")
            if type(amount) is not int or isinstance(amount, bool) or amount < 0 or amount > max_energy:
                raise SemanticChoiceError(f"Choose an integer energy amount between 0 and {max_energy}")
            if amount == 0:
                return SemanticChoiceCompletion()
            return SemanticChoiceCompletion(
                intents=(
                    Vault112PayShuffleExileIntent(
                        actor=player,
                        stack_ref=continuation.stack_ref,
                        amount=amount,
                        reason=reason,
                    ),
                ),
            )

        # stage == "play"
        fingerprint = effect.get("_options_fingerprint")
        if type(fingerprint) is not str or not fingerprint:
            raise SemanticChoiceError("Vault 112 play continuation missing options fingerprint")
        try:
            exiled = _normalize_entries(effect.get("_exiled", ()), VAULT_112_NAME)
        except ValueError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        options = tuple(query.authorized_cast_options())
        if discover_options_fingerprint(options) != fingerprint:
            raise SemanticChoiceError("Vault 112 exiled play options changed")
        submitted = _submitted_play(response)
        if submitted is None:
            return SemanticChoiceCompletion()
        return SemanticChoiceCompletion(
            intents=(
                Vault112PlayExiledFreeIntent(
                    actor=player,
                    stack_ref=continuation.stack_ref,
                    exiled_entries=exiled,
                    options_fingerprint=fingerprint,
                    response=submitted,
                    reason=reason,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 2. Vault 11: Voter's Dilemma — Secret Vote (II, III)
# ---------------------------------------------------------------------------

def _eligible_vault11_creatures(query: Any) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",)):
        if row.phased_out:
            continue
        types = {str(t).casefold() for t in row.types}
        if "creature" in types:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class Vault11SecretVoteChoiceHandler:
    operation: str = VAULT_11_VOTE_OP
    handler_id: str = VAULT_11_VOTE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("701.38a", "701.38b", "701.38c", "714.2b")
    capability_dependencies: tuple[str, ...] = VAULT_11_VOTE_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_03_version",
        "controller",
        "player",
        "_order",
        "_candidates",
        "_stack_ref",
    )
    private_data: tuple[str, ...] = ("unrevealed secret ballots",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = ("Vault11RevealVotesIntent", "draw", "destroy")
    replay_fixture: str = "vault-11-voters-dilemma"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_18",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = effect.get("controller") or effect.get("player")
        if (
            effect.get("op") != self.operation
            or effect.get("p2_b2_03_version") != 1
            or type(controller) is not str
            or controller != context.stack_controller
            or controller not in context.query.active_seats
        ):
            raise SemanticChoiceError("Vault 11 secret vote effect is malformed")
        order = tuple(context.query.apnap_order)
        if not order or set(order) != set(context.query.active_seats):
            raise SemanticChoiceError("Vault 11 secret vote requires current APNAP order")
        candidates = _eligible_vault11_creatures(context.query)
        if not candidates:
            # No creatures exist, so no creature can receive votes -> each player draws a card.
            draw_effects = tuple(
                FrozenMap({"op": "draw", "player": seat, "count": 1}) for seat in order
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    **dict(effect),
                    "controller": controller,
                    "player": controller,
                    "_order": order,
                    "_candidates": FrozenMap({}),
                    "_stack_ref": context.stack_ref,
                }),
                preparation_intents=(
                    Vault11RevealVotesIntent(
                        actor=controller,
                        stack_ref=context.stack_ref,
                        ballots=tuple((seat, None) for seat in order),
                        winners=(),
                        outcome="draw_all",
                        reason=context.stack_label,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="No creatures on the battlefield; no creature got votes, so each player draws a card.",
                    prepend_effects=draw_effects,
                ),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Secretly vote for up to one creature on the battlefield.",
                choice=ObjectChoice(
                    "creature",
                    legal_refs,
                    ("battlefield",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                ),
                public_context=FrozenMap({
                    "stack": context.stack_ref,
                    "secret_vote": True,
                }),
                simultaneous_actors=order,
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "controller": controller,
                "player": controller,
                "_order": order,
                "_candidates": candidates,
                "_stack_ref": context.stack_ref,
            }),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        controller = effect.get("controller")
        order = effect.get("_order")
        candidates = effect.get("_candidates")
        if (
            effect.get("op") != self.operation
            or effect.get("p2_b2_03_version") != 1
            or type(controller) is not str
            or controller != continuation.semantic_frame.controller
            or effect.get("_stack_ref") != continuation.stack_ref
            or not isinstance(order, (list, tuple))
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Vault 11 secret vote continuation is invalid")

        raw_ballots = response.get("secret_ballots")
        if not isinstance(raw_ballots, (list, tuple)) or len(raw_ballots) != len(order):
            raise SemanticChoiceError("Every active player must submit a secret ballot before reveal")
        ballots_by_seat: dict[str, str | None] = {}
        for entry in raw_ballots:
            if not isinstance(entry, (list, tuple)) or len(entry) != 2:
                raise SemanticChoiceError("Malformed secret ballot entry")
            seat, ref = entry
            if type(seat) is not str or seat not in order or seat in ballots_by_seat:
                raise SemanticChoiceError("Duplicate or unknown voter in secret ballots")
            if ref is not None and (type(ref) is not str or ref not in candidates):
                raise SemanticChoiceError(f"Voted creature {ref!r} is not a legal candidate")
            ballots_by_seat[seat] = ref

        ordered_ballots = tuple((seat, ballots_by_seat[seat]) for seat in order)
        tally: dict[str, int] = {}
        for _seat, ref in ordered_ballots:
            if ref is None:
                continue
            expected_logical = candidates[ref]
            row = query.object(ref, zones=("battlefield",))
            if row is not None and not row.phased_out and row.logical_object_id == expected_logical:
                tally[ref] = tally.get(ref, 0) + 1
            else:
                # Vote was cast for a creature that is no longer the same object; still counts as a vote received.
                tally[ref] = tally.get(ref, 0) + 1

        reason = _frame_label(continuation, VAULT_11_NAME)
        if not tally:
            draw_effects = tuple(
                FrozenMap({"op": "draw", "player": seat, "count": 1})
                for seat in order
                if seat in query.active_seats
            )
            return SemanticChoiceCompletion(
                intents=(
                    Vault11RevealVotesIntent(
                        actor=controller,
                        stack_ref=continuation.stack_ref,
                        ballots=ordered_ballots,
                        winners=(),
                        outcome="draw_all",
                        reason=reason,
                    ),
                ),
                prepend_effects=draw_effects,
            )

        max_votes = max(tally.values())
        winners = tuple(sorted(ref for ref, count in tally.items() if count == max_votes))
        destroy_effects = tuple(
            FrozenMap({"op": "destroy", "card": ref})
            for ref in winners
            if (row := query.object(ref, zones=("battlefield",))) is not None
            and not row.phased_out
            and row.logical_object_id == candidates[ref]
        )
        return SemanticChoiceCompletion(
            intents=(
                Vault11RevealVotesIntent(
                    actor=controller,
                    stack_ref=continuation.stack_ref,
                    ballots=ordered_ballots,
                    winners=winners,
                    outcome="destroy_winners",
                    reason=reason,
                ),
            ),
            prepend_effects=destroy_effects,
        )


# ---------------------------------------------------------------------------
# 3. Counterpoint
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CounterpointChoiceHandler:
    operation: str = COUNTERPOINT_OP
    handler_id: str = COUNTERPOINT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("118.9", "202.3e", "608.2b", "608.2c", "701.6")
    capability_dependencies: tuple[str, ...] = COUNTERPOINT_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_03_version",
        "player",
        "stage",
        "stack",
        "_target_stack_ref",
        "_target_stack_mv",
        "_choice_actor",
        "_stack_ref",
        "_options_fingerprint",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "stage",
        "max_mana_value",
        "cast_options",
        "legal_actions.choice_schema",
    )
    mutation_path: tuple[str, ...] = (
        "CounterStackIntent",
        "CounterpointCastGraveyardFreeIntent",
    )
    replay_fixture: str = "counterpoint"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_18",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        stage = str(effect.get("stage") or "counter")
        target_mv = effect.get("_target_stack_mv")
        if (
            effect.get("op") != self.operation
            or effect.get("p2_b2_03_version") != 1
            or type(player) is not str
            or player != context.actor
            or player != context.stack_controller
            or player not in context.query.active_seats
            or stage not in {"counter", "cast"}
            or type(target_mv) is not int
            or target_mv < 0
        ):
            raise SemanticChoiceError("Counterpoint effect is malformed")

        if stage == "counter":
            target_ref = effect.get("_target_stack_ref")
            if type(target_ref) is not str or not target_ref:
                raise SemanticChoiceError("Counterpoint missing bound target spell ref")
            cast_stage = FrozenMap({
                "op": COUNTERPOINT_OP,
                "p2_b2_03_version": 1,
                "player": player,
                "stage": "cast",
                "_target_stack_ref": target_ref,
                "_target_stack_mv": target_mv,
            })
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    CounterStackIntent(
                        actor=player,
                        stack_ref=target_ref,
                        reason=context.stack_label,
                        countered_by=player,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="Countered target spell; checking graveyard for eligible spells to cast free.",
                    prepend_effects=(cast_stage,),
                ),
            )

        # stage == "cast"
        options = tuple(context.query.authorized_cast_options())
        if not options:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=f"No eligible creature, instant, sorcery, or planeswalker card with mana value {target_mv} or less in graveyard.",
                ),
            )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"You may cast a creature, instant, sorcery, or planeswalker spell from your "
                    f"graveyard with mana value {target_mv} or less without paying its mana cost."
                ),
                choice=CastOrDeclineChoice(options, allow_decline=True),
                public_context=FrozenMap({
                    "stack": context.stack_ref,
                    "stage": "cast",
                    "max_mana_value": target_mv,
                    "cast_options": list(options),
                }),
            ),
            continuation_effect=FrozenMap({
                **dict(effect),
                "stage": "cast",
                "_choice_actor": player,
                "_stack_ref": context.stack_ref,
                "_options_fingerprint": discover_options_fingerprint(options),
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
        stage = str(effect.get("stage") or "cast")
        target_mv = effect.get("_target_stack_mv")
        fingerprint = effect.get("_options_fingerprint")
        if (
            effect.get("op") != self.operation
            or effect.get("p2_b2_03_version") != 1
            or stage != "cast"
            or type(player) is not str
            or player != effect.get("_choice_actor")
            or player != continuation.semantic_frame.controller
            or player not in query.active_seats
            or effect.get("_stack_ref") != continuation.stack_ref
            or type(target_mv) is not int
            or target_mv < 0
            or type(fingerprint) is not str
            or not fingerprint
        ):
            raise SemanticChoiceError("Counterpoint continuation is invalid")
        options = tuple(query.authorized_cast_options())
        if discover_options_fingerprint(options) != fingerprint:
            raise SemanticChoiceError("Counterpoint graveyard cast options changed")
        submitted = _submitted_cast(response)
        if submitted is None:
            return SemanticChoiceCompletion()
        return SemanticChoiceCompletion(
            intents=(
                CounterpointCastGraveyardFreeIntent(
                    actor=player,
                    stack_ref=continuation.stack_ref,
                    max_mana_value=target_mv,
                    options_fingerprint=fingerprint,
                    response=submitted,
                    reason=_frame_label(continuation, COUNTERPOINT_NAME),
                ),
            ),
        )


# === p2_b3_21_choices ===
@dataclass(frozen=True, slots=True)
class WoodwurmAttackChoiceHandler:
    requires_round_responder: bool = False
    operation: str = WOODWURM_ATTACK_OP
    handler_id: str = WOODWURM_ATTACK_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.1", "701.13", "202.3", "401.4")
    capability_dependencies: tuple[str, ...] = WOODWURM_ATTACK_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_21_version",
        "controller",
        "stack_ref",
        "source_ref",
        "max_mana_value",
        "looked_refs",
        "eligible_refs",
    )
    private_data: tuple[str, ...] = ("looked_refs", "eligible_refs")
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("WoodwurmAttackCommitIntent",)
    replay_fixture: str = "emergent-woodwurm-attack"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_81",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or context.stack_controller)
        if context.actor != controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the attacking creature's controller chooses from the looked cards")

        stack_ref = str(effect.get("stack_ref") or "")
        source_ref = str(effect.get("source_ref") or "") or None
        max_mv = int(effect.get("max_mana_value", 0))
        looked_refs = tuple(str(r) for r in (effect.get("looked_refs") or ()))
        eligible_refs = tuple(dict.fromkeys(str(r) for r in (effect.get("eligible_refs") or ())))

        cont = FrozenMap({
            "op": self.operation,
            "p2_b3_21_version": 1,
            "controller": controller,
            "stack_ref": stack_ref,
            "source_ref": source_ref or "",
            "max_mana_value": max_mv,
            "looked_refs": looked_refs,
            "eligible_refs": eligible_refs,
        })

        if max_mv <= 0 or not looked_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(reason=f"{EMERGENT_WOODWURM_NAME}: no cards to look at."),
            )

        if not eligible_refs:
            intent = WoodwurmAttackCommitIntent(
                actor=controller,
                stack_ref=stack_ref,
                looked_refs=looked_refs,
                chosen_ref=None,
                max_mana_value=max_mv,
                source_ref=source_ref,
                reason=EMERGENT_WOODWURM_NAME,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(
                    reason=f"{EMERGENT_WOODWURM_NAME}: no eligible permanent card with mana value {max_mv} or less; bottoming in random order.",
                ),
                preparation_intents=(intent,),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{EMERGENT_WOODWURM_NAME}: You may put a permanent card with mana value "
                    f"{max_mv} or less from among the top {len(looked_refs)} card(s) of your "
                    f"library onto the battlefield. The rest go on the bottom in a random order."
                ),
                choice=ObjectChoice(
                    field_name="chosen_refs",
                    legal_refs=eligible_refs,
                    zones=("library",),
                    minimum=0,
                    maximum=1,
                    optional=True,
                    visibility="actor_private",
                    owner_relation="you",
                ),
            ),
            continuation_effect=cont,
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], context: Any) -> SemanticChoiceCompletion:
        eff = dict(continuation.effect)
        controller = str(eff["controller"])
        stack_ref = str(eff["stack_ref"])
        source_ref = str(eff.get("source_ref") or "") or None
        max_mv = int(eff.get("max_mana_value", 0))
        looked_refs = tuple(str(r) for r in (eff.get("looked_refs") or ()))
        eligible_refs = set(str(r) for r in (eff.get("eligible_refs") or ()))

        raw = response.get("chosen_refs")
        if raw is None and "chosen_ref" in response:
            single = response.get("chosen_ref")
            raw = () if single in (None, "") else (single,)
        if raw is None and "value" in response:
            val = response.get("value")
            if isinstance(val, (list, tuple)):
                raw = val
            else:
                raw = () if val in (None, "") else (val,)
        if raw is None:
            raw = ()
        if not isinstance(raw, (list, tuple)):
            raise SemanticChoiceError(f"Expected sequence for chosen_refs, got {raw!r}")
        if len(raw) > 1:
            raise SemanticChoiceError(f"May choose at most one card, got {len(raw)}")
        chosen_ref = str(raw[0]) if raw else None
        if chosen_ref is not None and chosen_ref not in eligible_refs:
            raise SemanticChoiceError(f"Chosen card {chosen_ref!r} is not an eligible permanent card")

        intent = WoodwurmAttackCommitIntent(
            actor=controller,
            stack_ref=stack_ref,
            looked_refs=looked_refs,
            chosen_ref=chosen_ref,
            max_mana_value=max_mv,
            source_ref=source_ref,
            reason=EMERGENT_WOODWURM_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B3_21_CHOICE_HANDLERS: tuple[Any, ...] = (
    WoodwurmAttackChoiceHandler(),
)


# === p2_b5_20_choices ===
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
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "card_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _will_trigger_fourth_plan(
    context: Any,
    source_oid: str | None,
    source_ref: str,
) -> bool:
    source = None
    if source_oid:
        source = _card_by_object_id_or_ref(context, source_oid)
    if source is None and source_ref:
        source = _card_by_ref(context, source_ref)
    if source is None:
        return False
    counters = getattr(source, "counters", None)
    before = int(counters.get(PLAN_COUNTER_KEY, 0) or 0) if isinstance(counters, Mapping) else 0
    return before < FOURTH_PLAN_THRESHOLD <= (before + 1)


def _fourth_plan_prepend(
    actor: str,
    source_ref: str,
    source_oid: str | None,
    fourth_plan_target_ref: str | None,
) -> tuple[FrozenMap, ...]:
    payload: dict[str, Any] = {
        "op": CLAIM_THE_KINGDOM_FOURTH_PLAN_OP,
        "p2_b5_20_version": 1,
        "_actor": actor,
        "_source_ref": source_ref,
        "_source_object_id": source_oid,
    }
    if fourth_plan_target_ref is not None:
        payload["target_ref"] = fourth_plan_target_ref
    return (FrozenMap(payload),)


# ---------------------------------------------------------------------------
# 1. Claim the Kingdom — Landfall trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ClaimTheKingdomLandfallChoiceHandler:
    operation: str = CLAIM_THE_KINGDOM_LANDFALL_OP
    handler_id: str = CLAIM_THE_KINGDOM_LANDFALL_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.landfall.counters"
    rule_references: tuple[str, ...] = (
        "115.1",
        "122.1a",
        "603.3d",
        "608.2b",
    )
    capability_dependencies: tuple[str, ...] = (CLAIM_THE_KINGDOM_LANDFALL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_20_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "target_ref",
        "fourth_plan_target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "state.cards.counters",
        "state.events",
    )
    replay_fixture: str = "claim_the_kingdom_landfall"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_20_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_20_version for {CLAIM_THE_KINGDOM_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        fourth_plan_target_ref = (
            str(effect["fourth_plan_target_ref"])
            if effect.get("fourth_plan_target_ref")
            else None
        )
        turn_seq = _current_turn_sequence(context)
        legal = legal_controlled_creatures(context, actor)

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature target for {CLAIM_THE_KINGDOM_NAME}: {target_ref}"
                )
            prepend = (
                _fourth_plan_prepend(actor, source_ref, source_oid, fourth_plan_target_ref)
                if (
                    target_ref is not None
                    and _will_trigger_fourth_plan(context, source_oid, source_ref)
                )
                else ()
            )
            intent = ClaimTheKingdomLandfallIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=target_ref,
                fourth_plan_target_ref=fourth_plan_target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CLAIM_THE_KINGDOM_LANDFALL_OP,
                        "p2_b5_20_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_source_object_id": source_oid,
                        "target_ref": target_ref,
                        "fourth_plan_target_ref": fourth_plan_target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=prepend,
                ),
            )

        if not legal:
            intent = ClaimTheKingdomLandfallIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=None,
                fourth_plan_target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CLAIM_THE_KINGDOM_LANDFALL_OP,
                        "p2_b5_20_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_source_object_id": source_oid,
                        "target_ref": None,
                        "fourth_plan_target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"Choose target creature you control for {CLAIM_THE_KINGDOM_NAME}.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CLAIM_THE_KINGDOM_NAME,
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
                    "op": CLAIM_THE_KINGDOM_LANDFALL_OP,
                    "p2_b5_20_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                    "fourth_plan_target_ref": fourth_plan_target_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_20_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_20_version for {CLAIM_THE_KINGDOM_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        fourth_plan_target_ref = (
            str(effect["fourth_plan_target_ref"])
            if effect.get("fourth_plan_target_ref")
            else None
        )
        legal = legal_controlled_creatures(context, actor)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature target for {CLAIM_THE_KINGDOM_NAME}: {target_ref}"
            )
        prepend = (
            _fourth_plan_prepend(actor, source_ref, source_oid, fourth_plan_target_ref)
            if _will_trigger_fourth_plan(context, source_oid, source_ref)
            else ()
        )
        turn_seq = _current_turn_sequence(context)
        intent = ClaimTheKingdomLandfallIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            target_ref=target_ref,
            fourth_plan_target_ref=fourth_plan_target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=prepend,
        )


# ---------------------------------------------------------------------------
# 2. Claim the Kingdom — Fourth plan counter sacrifice & indestructible
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ClaimTheKingdomFourthPlanChoiceHandler:
    operation: str = CLAIM_THE_KINGDOM_FOURTH_PLAN_OP
    handler_id: str = CLAIM_THE_KINGDOM_FOURTH_PLAN_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.counter.sacrifice_indestructible"
    rule_references: tuple[str, ...] = (
        "115.1",
        "122.1b",
        "400.7",
        "603.12",
        "701.17a",
    )
    capability_dependencies: tuple[str, ...] = (
        CLAIM_THE_KINGDOM_FOURTH_PLAN_CAPABILITY,
    )
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_20_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.graveyard",
        "state.cards.counters",
        "players.stats",
    )
    replay_fixture: str = "claim_the_kingdom_fourth_plan"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_20_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_20_version for {CLAIM_THE_KINGDOM_NAME} (fourth plan)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        turn_seq = _current_turn_sequence(context)
        legal = legal_controlled_creatures(context, actor)

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal creature target for {CLAIM_THE_KINGDOM_NAME} (fourth plan): {target_ref}"
                )
            intent = ClaimTheKingdomFourthPlanIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CLAIM_THE_KINGDOM_FOURTH_PLAN_OP,
                        "p2_b5_20_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_source_object_id": source_oid,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = ClaimTheKingdomFourthPlanIntent(
                actor=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                target_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CLAIM_THE_KINGDOM_FOURTH_PLAN_OP,
                        "p2_b5_20_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_source_object_id": source_oid,
                        "target_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose target creature you control to receive an indestructible "
                f"counter ({CLAIM_THE_KINGDOM_NAME})."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CLAIM_THE_KINGDOM_NAME,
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
                    "op": CLAIM_THE_KINGDOM_FOURTH_PLAN_OP,
                    "p2_b5_20_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_20_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_20_version for {CLAIM_THE_KINGDOM_NAME} (fourth plan)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        legal = legal_controlled_creatures(context, actor)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is None or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal creature target for {CLAIM_THE_KINGDOM_NAME} (fourth plan): {target_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = ClaimTheKingdomFourthPlanIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            target_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Crossover Collaboration — Teamwork 2, impulse exile 2, optional Treasure
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CrossoverCollaborationChoiceHandler:
    operation: str = CROSSOVER_COLLABORATION_OP
    handler_id: str = CROSSOVER_COLLABORATION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.teamwork_impulse_two_treasure"
    rule_references: tuple[str, ...] = (
        "111.10a",
        "118.8",
        "400.7",
        "406.1",
        "601.2f",
    )
    capability_dependencies: tuple[str, ...] = (CROSSOVER_COLLABORATION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_20_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "used_teamwork",
        "teamwork_threshold",
        "tapped_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "used_teamwork",
        "teamwork_threshold",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.exile",
        "players.zones.battlefield",
        "players.stats",
        "state.annotations",
    )
    replay_fixture: str = "crossover_collaboration_teamwork"

    def _resolve_teamwork(
        self,
        effect: Mapping[str, Any],
        context: Any,
        actor: str,
        source_oid: str | None,
        source_ref: str,
    ) -> tuple[bool, tuple[str, ...]]:
        if "teamwork_declaration" in effect and effect["teamwork_declaration"] is not None:
            try:
                decl = build_teamwork_declaration(
                    effect["teamwork_declaration"],
                    threshold=CROSSOVER_TEAMWORK_THRESHOLD,
                )
            except ValueError as exc:
                raise SemanticChoiceError(str(exc)) from exc
            if effect.get("validate_teamwork_payment") and decl.declared:
                source = (
                    _card_by_object_id_or_ref(context, source_oid)
                    if source_oid
                    else _card_by_ref(context, source_ref)
                )
                if source is None:
                    raise SemanticChoiceError(
                        f"Missing source card for {CROSSOVER_COLLABORATION_NAME} teamwork payment"
                    )
                try:
                    tapped = validate_and_pay_teamwork(context, actor, source, decl)
                except ValueError as exc:
                    raise SemanticChoiceError(str(exc)) from exc
                return True, tuple(str(getattr(c, "ref", "")) for c in tapped)
            return decl.declared, tuple(row.object_ref for row in decl.identities)

        used_teamwork = bool(effect.get("used_teamwork", False))
        raw_tapped = effect.get("tapped_refs") or ()
        tapped_refs = tuple(str(x) for x in raw_tapped if x)
        return used_teamwork, tapped_refs

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_20_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_20_version for {CROSSOVER_COLLABORATION_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        used_teamwork, tapped_refs = self._resolve_teamwork(
            effect, context, actor, source_oid, source_ref
        )
        turn_seq = _current_turn_sequence(context)
        intent = CrossoverCollaborationIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            used_teamwork=used_teamwork,
            teamwork_threshold=CROSSOVER_TEAMWORK_THRESHOLD,
            tapped_refs=tapped_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": CROSSOVER_COLLABORATION_OP,
                    "p2_b5_20_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_object_id": source_oid,
                    "used_teamwork": used_teamwork,
                    "teamwork_threshold": CROSSOVER_TEAMWORK_THRESHOLD,
                    "tapped_refs": list(tapped_refs),
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="impulse_exile_two_teamwork_treasure",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_20_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_20_version for {CROSSOVER_COLLABORATION_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "") or None
        used_teamwork, tapped_refs = self._resolve_teamwork(
            effect, context, actor, source_oid, source_ref
        )
        turn_seq = _current_turn_sequence(context)
        intent = CrossoverCollaborationIntent(
            actor=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            used_teamwork=used_teamwork,
            teamwork_threshold=CROSSOVER_TEAMWORK_THRESHOLD,
            tapped_refs=tapped_refs,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B5_20_CHOICE_HANDLERS = (
    ClaimTheKingdomLandfallChoiceHandler(),
    ClaimTheKingdomFourthPlanChoiceHandler(),
    CrossoverCollaborationChoiceHandler(),
)


__all__ = [
    "CounterpointChoiceHandler",
    "Vault112Chapter3ChoiceHandler",
    "Vault11SecretVoteChoiceHandler",
]
