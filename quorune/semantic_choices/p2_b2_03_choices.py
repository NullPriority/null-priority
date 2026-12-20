"""Stage B semantic choice handlers for P2 Bundle ``p2-b2-03`` (``p2-sb-18``).

1. ``Vault112Chapter3ChoiceHandler`` — two-stage chapter III:
   - stage ``pay``: choose 0..energy to pay; 0 does nothing; >=1 pays, shuffles,
     exiles that many top cards, and emits stage ``play`` followup.
   - stage ``play``: choose one exiled card (land or spell) to play without paying
     its mana cost, or decline.
2. ``Vault11SecretVoteChoiceHandler`` — simultaneous hidden-ballot secret voting
   for Vault 11: Voter's Dilemma chapters II and III.
3. ``CounterpointChoiceHandler`` — two-stage resolution:
   - stage ``counter``: counters target spell via ``CounterStackIntent`` (fizzles if
     illegal; continues if uncounterable) and emits stage ``cast`` with sealed MV.
   - stage ``cast``: optionally cast a creature, instant, sorcery, or planeswalker
     spell from controller's graveyard with MV <= target MV without paying its mana cost.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..discover_model import discover_options_fingerprint
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import CounterStackIntent
from ..semantic_runtime.p2_b2_03_runtime import (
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


__all__ = [
    "CounterpointChoiceHandler",
    "Vault112Chapter3ChoiceHandler",
    "Vault11SecretVoteChoiceHandler",
]
