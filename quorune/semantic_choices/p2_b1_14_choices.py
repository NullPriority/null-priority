"""Stage B semantic choice handlers for Foreboding Steamboat (``p2-b1-14``).

1. ``SteamboatEtbExileChoiceHandler`` — APNAP sequential choice of up to two
   nontoken, non-Vehicle creatures each player controls, then simultaneous exile
   linked to Foreboding Steamboat via ``ConditionalExileBinding``.
   Per Scryfall ruling (2024-02-02): players choose in turn order starting with
   the active player, prior choices are public, and if Steamboat has already left
   the battlefield when the ability resolves, nothing is exiled.
2. ``SteamboatAttackExileChoiceHandler`` — Attacking controller chooses one card
   still exiled with Foreboding Steamboat to put into its owner's graveyard; if it
   moves there, investigate.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b1_14_runtime import (
    STEAMBOAT_ATTACK_HANDLER_ID,
    STEAMBOAT_ATTACK_OP,
    STEAMBOAT_ATTACK_RUNTIME_DEPS,
    STEAMBOAT_ETB_HANDLER_ID,
    STEAMBOAT_ETB_OP,
    STEAMBOAT_ETB_RUNTIME_DEPS,
    SteamboatAttackExileIntent,
    SteamboatEtbExileIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _is_eligible_steamboat_creature(row: Any, seat: str) -> bool:
    if row.phased_out or row.controller != seat or getattr(row, "token", False):
        return False
    types = {str(t).casefold() for t in row.types}
    subtypes = {str(s).casefold() for s in row.subtypes}
    return "creature" in types and "vehicle" not in subtypes


def _eligible_creatures_for_seat(query: Any, seat: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",)):
        if _is_eligible_steamboat_creature(row, seat):
            result[row.ref] = row.logical_object_id
    return result


def _steamboat_etb_next_step(
    *,
    effect: Mapping[str, Any],
    remaining_seats: list[str],
    chosen_so_far: list[list[str]],
    query: Any,
    stack_ref: str,
    controller: str,
    source_oid: str,
    source_logical: str,
    max_per_player: int,
    reason: str,
) -> SemanticChoicePreparation:
    while remaining_seats:
        seat = remaining_seats[0]
        if seat not in query.active_seats:
            remaining_seats = remaining_seats[1:]
            continue
        eligible = _eligible_creatures_for_seat(query, seat)
        if not eligible:
            remaining_seats = remaining_seats[1:]
            continue
        if len(eligible) <= max_per_player:
            for ref in sorted(eligible):
                chosen_so_far.append([ref, eligible[ref]])
            remaining_seats = remaining_seats[1:]
            continue
        if seat != effect.get("player"):
            legal_refs = tuple(sorted(eligible))
            cont = FrozenMap({
                **dict(effect),
                "player": seat,
                "_controller": controller,
                "_current_seat": seat,
                "_remaining_seats": remaining_seats[1:],
                "_chosen_so_far": chosen_so_far,
                "_current_candidates": FrozenMap(eligible),
            })
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"Choose {max_per_player} nontoken, non-Vehicle creatures you control "
                        f"to exile until Foreboding Steamboat leaves the battlefield."
                    ),
                    choice=ObjectChoice(
                        "cards",
                        legal_refs,
                        ("battlefield",),
                        minimum=max_per_player,
                        maximum=max_per_player,
                        optional=False,
                        visibility="public",
                        controller_relation="actor",
                    ),
                    public_context=FrozenMap({
                        "chosen_by_prior_players": [entry[0] for entry in chosen_so_far],
                        "max_per_player": max_per_player,
                    }),
                ),
                continuation_effect=cont,
            )
        legal_refs = tuple(sorted(eligible))
        cont = FrozenMap({
            **dict(effect),
            "player": seat,
            "_controller": controller,
            "_current_seat": seat,
            "_remaining_seats": remaining_seats[1:],
            "_chosen_so_far": chosen_so_far,
            "_current_candidates": FrozenMap(eligible),
        })
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"Choose {max_per_player} nontoken, non-Vehicle creatures you control "
                    f"to exile until Foreboding Steamboat leaves the battlefield."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=max_per_player,
                    maximum=max_per_player,
                    optional=False,
                    visibility="public",
                    controller_relation="actor",
                ),
                public_context=FrozenMap({
                    "chosen_by_prior_players": [entry[0] for entry in chosen_so_far],
                    "max_per_player": max_per_player,
                }),
            ),
            continuation_effect=cont,
        )

    entries = tuple((entry[0], entry[1]) for entry in chosen_so_far)
    intent = SteamboatEtbExileIntent(
        actor=controller,
        stack_ref=stack_ref,
        source_object_id=source_oid,
        source_logical_object_id=source_logical,
        chosen_entries=entries,
        reason=reason,
    )
    return SemanticChoicePreparation(
        request=None,
        continuation_effect=FrozenMap(dict(effect)),
        preparation_intents=(intent,),
        auto_continue=AutoContinue(
            reason="Exile all chosen nontoken, non-Vehicle creatures simultaneously.",
        ),
    )


@dataclass(frozen=True, slots=True)
class SteamboatEtbExileChoiceHandler:
    operation: str = STEAMBOAT_ETB_OP
    handler_id: str = STEAMBOAT_ETB_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("101.4", "603.2", "610.3")
    capability_dependencies: tuple[str, ...] = STEAMBOAT_ETB_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_14_version",
        "player",
        "_controller",
        "source_object_id",
        "source_logical_object_id",
        "source_ref",
        "stack_ref",
        "max_per_player",
        "seat_order",
        "_current_seat",
        "_remaining_seats",
        "_chosen_so_far",
        "_current_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "chosen_by_prior_players",
        "max_per_player",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("move_cards_simultaneously", "remember_conditional_exile")
    replay_fixture: str = "foreboding-steamboat-etb"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_08",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = effect.get("player")
        controller = effect.get("_controller") or context.stack_controller or actor
        source_oid = effect.get("source_object_id")
        source_logical = effect.get("source_logical_object_id")
        stack_ref = effect.get("stack_ref") or (context.source.stack_ref if context.source else None)
        max_per_player = effect.get("max_per_player", 2)
        if (
            type(actor) is not str
            or actor != context.actor
            or actor not in context.query.active_seats
            or type(controller) is not str
            or not controller
            or type(source_oid) is not str
            or not source_oid
            or type(source_logical) is not str
            or not source_logical
            or type(stack_ref) is not str
            or not stack_ref
            or type(max_per_player) is not int
            or max_per_player < 1
        ):
            raise SemanticChoiceError("Foreboding Steamboat ETB exile effect is malformed")

        remaining = list(effect.get("_remaining_seats") or effect.get("seat_order") or context.query.active_seats)
        chosen_so_far = [list(entry) for entry in (effect.get("_chosen_so_far") or ())]
        return _steamboat_etb_next_step(
            effect=effect,
            remaining_seats=remaining,
            chosen_so_far=chosen_so_far,
            query=context.query,
            stack_ref=stack_ref,
            controller=controller,
            source_oid=source_oid,
            source_logical=source_logical,
            max_per_player=max_per_player,
            reason=context.stack_label,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        eff = dict(continuation.effect)
        seat = eff.get("_current_seat")
        controller = eff.get("_controller") or continuation.semantic_frame.controller
        candidates = dict(eff.get("_current_candidates") or {})
        max_per_player = eff.get("max_per_player", 2)
        if type(seat) is not str or seat not in query.active_seats or not candidates:
            raise SemanticChoiceError("Foreboding Steamboat ETB continuation is malformed")

        raw_selected = response.get("cards")
        if raw_selected is None and isinstance(response.get("responses"), Mapping):
            seat_resp = response["responses"].get(seat)
            if isinstance(seat_resp, Mapping):
                raw_selected = seat_resp.get("cards")
        if not isinstance(raw_selected, (list, tuple)):
            raise SemanticChoiceError("Foreboding Steamboat choice requires a list of card refs")
        selected = [str(ref) for ref in raw_selected]
        if len(selected) != max_per_player or len(set(selected)) != len(selected):
            raise SemanticChoiceError(f"Must choose exactly {max_per_player} distinct creatures")
        for ref in selected:
            if ref not in candidates:
                raise SemanticChoiceError(f"Creature {ref!r} is not eligible for Foreboding Steamboat exile")

        chosen_so_far = [list(entry) for entry in (eff.get("_chosen_so_far") or ())]
        for ref in selected:
            chosen_so_far.append([ref, candidates[ref]])
        remaining = list(eff.get("_remaining_seats") or ())

        if remaining:
            next_effect = FrozenMap({
                "op": STEAMBOAT_ETB_OP,
                "p2_b1_14_version": 1,
                "player": remaining[0],
                "_controller": controller,
                "source_object_id": eff["source_object_id"],
                "source_logical_object_id": eff["source_logical_object_id"],
                "source_ref": eff["source_ref"],
                "stack_ref": eff["stack_ref"],
                "max_per_player": max_per_player,
                "seat_order": list(eff.get("seat_order") or ()),
                "_remaining_seats": remaining,
                "_chosen_so_far": chosen_so_far,
            })
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        intent = SteamboatEtbExileIntent(
            actor=controller,
            stack_ref=eff["stack_ref"],
            source_object_id=eff["source_object_id"],
            source_logical_object_id=eff["source_logical_object_id"],
            chosen_entries=tuple((entry[0], entry[1]) for entry in chosen_so_far),
            reason=continuation.note or "Foreboding Steamboat",
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class SteamboatAttackExileChoiceHandler:
    operation: str = STEAMBOAT_ATTACK_OP
    handler_id: str = STEAMBOAT_ATTACK_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.1", "603.2", "701.16a")
    capability_dependencies: tuple[str, ...] = STEAMBOAT_ATTACK_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_14_version",
        "player",
        "source_object_id",
        "source_logical_object_id",
        "source_ref",
        "stack_ref",
        "candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("move_object_intent", "create_tokens")
    replay_fixture: str = "foreboding-steamboat-attack"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_08",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = effect.get("player")
        stack_ref = effect.get("stack_ref") or (context.source.stack_ref if context.source else None)
        if (
            type(actor) is not str
            or actor != context.actor
            or actor not in context.query.active_seats
            or type(stack_ref) is not str
            or not stack_ref
        ):
            raise SemanticChoiceError("Foreboding Steamboat attack effect is malformed")
        raw_candidates = effect.get("candidates") or ()
        candidates: list[tuple[str, str, str]] = []
        for entry in raw_candidates:
            if isinstance(entry, (list, tuple)) and len(entry) == 3:
                ref, logical_id, owner = str(entry[0]), str(entry[1]), str(entry[2])
                row = context.query.object(ref, zones=("exile",))
                if row is not None and row.logical_object_id == logical_id:
                    candidates.append((ref, logical_id, owner))

        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No cards remain exiled with Foreboding Steamboat.",
                ),
            )
        if len(candidates) == 1:
            ref, logical_id, owner = candidates[0]
            intent = SteamboatAttackExileIntent(
                actor=actor,
                stack_ref=stack_ref,
                card_ref=ref,
                expected_logical_object_id=logical_id,
                expected_owner=owner,
                reason=context.stack_label,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="Put the only card exiled with Foreboding Steamboat into its owner's graveyard and investigate.",
                ),
            )

        legal_refs = tuple(entry[0] for entry in candidates)
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose a card exiled with Foreboding Steamboat to put into its owner's graveyard.",
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("exile",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({"source_ref": effect.get("source_ref")}),
            ),
            continuation_effect=FrozenMap({**dict(effect), "candidates": [list(c) for c in candidates]}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        eff = dict(continuation.effect)
        by_ref = {
            str(entry[0]): (str(entry[1]), str(entry[2]))
            for entry in (eff.get("candidates") or ())
            if isinstance(entry, (list, tuple)) and len(entry) == 3
        }
        raw_selected = response.get("cards")
        if not isinstance(raw_selected, (list, tuple)) or len(raw_selected) != 1:
            raise SemanticChoiceError("Choose exactly one card exiled with Foreboding Steamboat")
        ref = str(raw_selected[0])
        if ref not in by_ref:
            raise SemanticChoiceError(f"Card {ref!r} is not exiled with Foreboding Steamboat")
        logical_id, owner = by_ref[ref]
        intent = SteamboatAttackExileIntent(
            actor=eff["player"],
            stack_ref=eff["stack_ref"],
            card_ref=ref,
            expected_logical_object_id=logical_id,
            expected_owner=owner,
            reason=continuation.note or "Foreboding Steamboat",
        )
        return SemanticChoiceCompletion(intents=(intent,))


__all__ = [
    "SteamboatAttackExileChoiceHandler",
    "SteamboatEtbExileChoiceHandler",
]
