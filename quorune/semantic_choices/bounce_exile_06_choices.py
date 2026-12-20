"""Consolidated P2 Stage B choices module: bounce_exile_06_choices.

Bundles: p2_b1_14_choices, p2_b2_33_choices, p2_b3_41_choices, p2_b4_32_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.bounce_exile_03_runtime import (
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
from ..semantic_runtime.bounce_exile_02_runtime import (
    IDRIS_IMPRINT_HANDLER_ID,
    IDRIS_IMPRINT_OP,
    IDRIS_IMPRINT_RUNTIME_DEPS,
    IDRIS_NAME,
    IdrisImprintExileIntent,
)
from ..semantic_runtime.bounce_exile_journey_psionic_runtime import (
    JOURNEY_CAPABILITY,
    JOURNEY_HANDLER_ID,
    JOURNEY_NAME,
    JOURNEY_UPKEEP_OP,
    JourneyToTheLostCityIntent,
    PSIONIC_RITUAL_EXILE_SELF_CAPABILITY,
    PSIONIC_RITUAL_EXILE_SELF_HANDLER_ID,
    PSIONIC_RITUAL_EXILE_SELF_OP,
    PSIONIC_RITUAL_NAME,
    PSIONIC_RITUAL_REPLICATE_CAPABILITY,
    PSIONIC_RITUAL_REPLICATE_HANDLER_ID,
    PSIONIC_RITUAL_REPLICATE_OP,
    PSIONIC_RITUAL_RESOLVE_CAPABILITY,
    PSIONIC_RITUAL_RESOLVE_HANDLER_ID,
    PSIONIC_RITUAL_RESOLVE_OP,
    PsionicRitualExileSelfIntent,
    PsionicRitualReplicateCopiesIntent,
    PsionicRitualResolveIntent,
    is_instant_or_sorcery_row,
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
from .semantic_choice_helpers_01 import shared_extract_selected_refs_dffa2074 as _extract_selected_refs
from ..semantic_runtime.bounce_exile_02_runtime import (
    BOUNTY_OF_THE_LUXA_CAPABILITY,
    BOUNTY_OF_THE_LUXA_HANDLER_ID,
    BOUNTY_OF_THE_LUXA_NAME,
    BOUNTY_OF_THE_LUXA_OP,
    FLOORBOARDS_MADNESS_CAPABILITY,
    FLOORBOARDS_MADNESS_HANDLER_ID,
    FLOORBOARDS_MADNESS_OP,
    FLOORBOARDS_NAME,
    FLOORBOARDS_RESOLVE_CAPABILITY,
    FLOORBOARDS_RESOLVE_HANDLER_ID,
    FLOORBOARDS_RESOLVE_OP,
    BountyOfTheLuxaTriggerIntent,
    FromUnderTheFloorboardsMadnessIntent,
    FromUnderTheFloorboardsResolveIntent,
    _current_turn_sequence,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# === p2_b1_14_choices ===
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


# === p2_b2_33_choices ===
def _eligible_idris_artifacts(query: Any, player: str, source_object_id: str) -> FrozenMap:
    """Return mapping of ``ref -> logical_object_id`` for other artifacts controlled by ``player``."""
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",), controller=player):
        if row.object_id == source_object_id:
            continue
        if getattr(row, "phased_out", False):
            continue
        types = {str(t).casefold() for t in row.types}
        if "artifact" in types:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class IdrisImprintChoiceHandler:
    operation: str = IDRIS_IMPRINT_OP
    handler_id: str = IDRIS_IMPRINT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("406.1", "603.2", "607.2a", "610.3")
    capability_dependencies: tuple[str, ...] = IDRIS_IMPRINT_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_33_version",
        "player",
        "source_object_id",
        "source_logical_object_id",
        "source_ref",
        "stack_ref",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "IdrisImprintExileIntent (ConditionalExileBinding + Layer 6/7c UNTIL_SOURCE_LEAVES)",
    )
    replay_fixture: str = "idris-soul-of-the-tardis"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_48",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        source_oid = effect.get("source_object_id")
        source_logical = effect.get("source_logical_object_id")
        source_ref = effect.get("source_ref")
        stack_ref = effect.get("stack_ref")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(source_oid) is not str
            or not source_oid
            or type(source_logical) is not str
            or not source_logical
            or type(source_ref) is not str
            or not source_ref
            or type(stack_ref) is not str
            or not stack_ref
        ):
            raise SemanticChoiceError("Idris Imprint effect is malformed")

        # CR 610.3: if Idris left the battlefield before the ETB trigger resolves,
        # nothing is exiled at all.
        src_row = context.query.object(source_ref, zones=("battlefield",))
        if (
            src_row is None
            or src_row.object_id != source_oid
            or src_row.logical_object_id != source_logical
            or getattr(src_row, "phased_out", False)
        ):
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=f"{IDRIS_NAME} left the battlefield before Imprint resolved.",
                ),
            )

        candidates = _eligible_idris_artifacts(context.query, player, source_oid)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No other artifact you control to exile.",
                ),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{IDRIS_NAME}: Exile another artifact you control until "
                    f"{IDRIS_NAME} leaves the battlefield."
                ),
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({
                    "source_ref": source_ref,
                    "controller": player,
                }),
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
        source_oid = effect.get("source_object_id")
        source_logical = effect.get("source_logical_object_id")
        source_ref = effect.get("source_ref")
        stack_ref = effect.get("stack_ref")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or type(source_oid) is not str
            or not source_oid
            or type(source_logical) is not str
            or not source_logical
            or type(source_ref) is not str
            or not source_ref
            or type(stack_ref) is not str
            or not stack_ref
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Idris Imprint continuation is invalid")

        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one other artifact you control to exile")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Idris Imprint choice")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("battlefield",))
        if (
            row is None
            or row.object_id == source_oid
            or row.controller != player
            or row.logical_object_id != expected_logical
            or getattr(row, "phased_out", False)
            or "artifact" not in {str(t).casefold() for t in row.types}
        ):
            return SemanticChoiceCompletion()

        intent = IdrisImprintExileIntent(
            actor=player,
            stack_ref=stack_ref,
            source_object_id=source_oid,
            source_logical_object_id=source_logical,
            source_ref=source_ref,
            target_card_ref=ref,
            expected_logical_object_id=expected_logical,
            reason=f"{IDRIS_NAME} — Imprint",
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_33_CHOICE_HANDLERS = (IdrisImprintChoiceHandler(),)


# === p2_b3_41_choices ===
def _extract_scalar(response: Mapping[str, Any], key: str) -> str:
    if key in response:
        return str(response[key])
    if "value" in response:
        return str(response["value"])
    raise SemanticChoiceError(f"Missing scalar choice response for {key!r}")


# ---------------------------------------------------------------------------
# 1. Journey to the Lost City
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class JourneyToTheLostCityChoiceHandler:
    operation: str = JOURNEY_UPKEEP_OP
    handler_id: str = JOURNEY_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep.d20_exile"
    rule_references: tuple[str, ...] = ("603.2", "607.1", "706.2")
    capability_dependencies: tuple[str, ...] = (JOURNEY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_41_version",
        "_actor",
        "_stack_ref",
        "_source_object_id",
        "_d20_roll",
        "_preview_land_refs",
    )
    private_data: tuple[str, ...] = ("_preview_land_refs",)
    projected_fields: tuple[str, ...] = ("card_name", "d20_roll", "outcome_band")
    mutation_path: tuple[str, ...] = ("move_card", "create_tokens", "counters", "sacrifice")
    replay_fixture: str = "journey-to-the-lost-city"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_101",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_41_version") != 1:
            raise SemanticChoiceError("Journey to the Lost City effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        stack_ref = effect.get("_stack_ref") or (
            getattr(context.source, "stack_ref", None) if getattr(context, "source", None) is not None else None
        )
        source_oid = effect.get("_source_object_id")
        roll = effect.get("_d20_roll")
        if any(type(v) is not str or not v for v in (actor, stack_ref, source_oid)):
            raise SemanticChoiceError("Journey to the Lost City requires valid actor, stack_ref, and source_object_id")
        if type(roll) is not int or not (1 <= roll <= 20):
            raise SemanticChoiceError("Journey to the Lost City requires a valid d20 roll (1-20)")

        land_refs = tuple(str(r) for r in (effect.get("_preview_land_refs") or ()))
        if 1 <= roll <= 9 and land_refs:
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_stack_ref": stack_ref,
                    "_source_object_id": source_oid,
                    "_d20_roll": roll,
                    "_preview_land_refs": land_refs,
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{JOURNEY_NAME} (rolled {roll}): You may put a land card "
                        "from among the exiled cards onto the battlefield."
                    ),
                    choice=ObjectChoice(
                        "land",
                        land_refs,
                        ("library",),
                        minimum=0,
                        maximum=1,
                        optional=True,
                        visibility="actor_private",
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": JOURNEY_NAME,
                            "d20_roll": roll,
                            "outcome_band": "1-9",
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        outcome_band = "1-9" if roll <= 9 else ("10-19" if roll <= 19 else "20")
        intent = JourneyToTheLostCityIntent(
            actor=actor,
            stack_ref=stack_ref,
            source_object_id=source_oid,
            d20_roll=roll,
            chosen_land_ref=None,
            reason=JOURNEY_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{JOURNEY_NAME}: rolled {roll} ({outcome_band}).",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        actor = str(continuation["_actor"])
        stack_ref = str(continuation["_stack_ref"])
        source_oid = str(continuation["_source_object_id"])
        roll = int(continuation["_d20_roll"])
        allowed = set(str(r) for r in (continuation.get("_preview_land_refs") or ()))

        selected = _extract_selected_refs(response, "land")
        if len(selected) > 1:
            raise SemanticChoiceError("Journey to the Lost City allows choosing at most one land card")
        chosen_land_ref: str | None = None
        if selected:
            if selected[0] not in allowed:
                raise SemanticChoiceError(f"Land choice {selected[0]!r} is not among the exiled land candidates")
            chosen_land_ref = selected[0]

        intent = JourneyToTheLostCityIntent(
            actor=actor,
            stack_ref=stack_ref,
            source_object_id=source_oid,
            d20_roll=roll,
            chosen_land_ref=chosen_land_ref,
            reason=JOURNEY_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Psionic Ritual — Replicate trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PsionicRitualReplicateTriggerHandler:
    operation: str = PSIONIC_RITUAL_REPLICATE_OP
    handler_id: str = PSIONIC_RITUAL_REPLICATE_HANDLER_ID
    schema_version: int = 1
    family: str = "stack.copy"
    rule_references: tuple[str, ...] = ("115.7d", "702.56a", "702.56b", "707.10")
    capability_dependencies: tuple[str, ...] = (PSIONIC_RITUAL_REPLICATE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_41_version",
        "_actor",
        "_stack_ref",
        "copy_count",
        "original_targets",
        "subtype",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "copy_count")
    mutation_path: tuple[str, ...] = ("stack_copy",)
    replay_fixture: str = "psionic-ritual-replicate"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_101",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_41_version") != 1:
            raise SemanticChoiceError("Psionic Ritual replicate effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        stack_ref = effect.get("_stack_ref") or (
            getattr(context.source, "stack_ref", None) if getattr(context, "source", None) is not None else None
        )
        copy_count = effect.get("copy_count")
        original_targets = tuple(str(t) for t in (effect.get("original_targets") or ()))
        if any(type(v) is not str or not v for v in (actor, stack_ref)):
            raise SemanticChoiceError("Psionic Ritual replicate requires valid actor and stack_ref")
        if type(copy_count) is not int or copy_count < 1:
            raise SemanticChoiceError("Psionic Ritual replicate requires positive copy_count")

        chosen_raw = effect.get("chosen_targets")
        if isinstance(chosen_raw, (list, tuple)) and len(chosen_raw) == copy_count:
            chosen_targets = tuple(str(t) for t in chosen_raw)
        elif original_targets:
            chosen_targets = tuple(original_targets[0] for _ in range(copy_count))
        else:
            candidates = sorted(
                str(row.ref)
                for row in context.query.objects(zones=("graveyard",))
                if is_instant_or_sorcery_row(row)
            )
            if not candidates:
                raise SemanticChoiceError("Psionic Ritual replicate has no legal graveyard targets")
            chosen_targets = tuple(candidates[0] for _ in range(copy_count))

        intent = PsionicRitualReplicateCopiesIntent(
            actor=actor,
            stack_ref=stack_ref,
            copy_count=copy_count,
            chosen_targets=chosen_targets,
            reason=PSIONIC_RITUAL_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{PSIONIC_RITUAL_NAME}: create {copy_count} replicate copy(ies).",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        return SemanticChoiceCompletion(intents=())


# ---------------------------------------------------------------------------
# 3. Psionic Ritual — Resolve (exile target instant/sorcery & optionally cast copy)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PsionicRitualResolveChoiceHandler:
    operation: str = PSIONIC_RITUAL_RESOLVE_OP
    handler_id: str = PSIONIC_RITUAL_RESOLVE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_gy_copy_cast_free"
    rule_references: tuple[str, ...] = ("406.3", "608.2b", "707.12")
    capability_dependencies: tuple[str, ...] = (PSIONIC_RITUAL_RESOLVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_41_version",
        "_actor",
        "_stack_ref",
        "_target_ref",
        "_expected_target_logical_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "target_ref")
    mutation_path: tuple[str, ...] = ("move_card", "stack_copy")
    replay_fixture: str = "psionic-ritual-resolve"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_101",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_41_version") != 1:
            raise SemanticChoiceError("Psionic Ritual resolve effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        stack_ref = effect.get("_stack_ref") or (
            getattr(context.source, "stack_ref", None) if getattr(context, "source", None) is not None else None
        )
        target_ref = effect.get("_target_ref")
        expected_logical_id = effect.get("_expected_target_logical_id")
        if any(type(v) is not str or not v for v in (actor, stack_ref)):
            raise SemanticChoiceError("Psionic Ritual resolve requires valid actor and stack_ref")

        target_row = None
        if target_ref:
            for row in context.query.objects(zones=("graveyard",)):
                if str(row.ref) == str(target_ref) and is_instant_or_sorcery_row(row):
                    target_row = row
                    break

        if target_row is None:
            intent = PsionicRitualResolveIntent(
                actor=actor,
                stack_ref=stack_ref,
                target_ref=str(target_ref) if target_ref else None,
                expected_target_logical_id=str(expected_logical_id) if expected_logical_id else None,
                cast_copy=False,
                reason=PSIONIC_RITUAL_NAME,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{PSIONIC_RITUAL_NAME}: target is no longer legal; spell fizzles.",
                ),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_stack_ref": stack_ref,
                "_target_ref": str(target_ref),
                "_expected_target_logical_id": str(expected_logical_id) if expected_logical_id else None,
            }
        )
        target_name = getattr(target_row, "printed_name", None) or getattr(target_row, "name", None) or str(target_ref)
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{PSIONIC_RITUAL_NAME}: You may cast the copy of {target_name} "
                    "without paying its mana cost."
                ),
                choice=ScalarChoice("cast_copy", ("cast", "decline")),
                public_context=FrozenMap(
                    {
                        "card_name": PSIONIC_RITUAL_NAME,
                        "target_ref": str(target_ref),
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
        choice = _extract_scalar(response, "cast_copy")
        if choice not in ("cast", "decline"):
            raise SemanticChoiceError(f"Invalid cast_copy choice {choice!r} for {PSIONIC_RITUAL_NAME}")
        intent = PsionicRitualResolveIntent(
            actor=str(continuation["_actor"]),
            stack_ref=str(continuation["_stack_ref"]),
            target_ref=str(continuation["_target_ref"]) if continuation.get("_target_ref") else None,
            expected_target_logical_id=(
                str(continuation["_expected_target_logical_id"])
                if continuation.get("_expected_target_logical_id")
                else None
            ),
            cast_copy=(choice == "cast"),
            reason=PSIONIC_RITUAL_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 4. Psionic Ritual — Exile self
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class PsionicRitualExileSelfChoiceHandler:
    operation: str = PSIONIC_RITUAL_EXILE_SELF_OP
    handler_id: str = PSIONIC_RITUAL_EXILE_SELF_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_self"
    rule_references: tuple[str, ...] = ("406.3", "608.2n")
    capability_dependencies: tuple[str, ...] = (PSIONIC_RITUAL_EXILE_SELF_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_41_version",
        "_actor",
        "_stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name",)
    mutation_path: tuple[str, ...] = ("move_card",)
    replay_fixture: str = "psionic-ritual-exile-self"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_101",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_41_version") != 1:
            raise SemanticChoiceError("Psionic Ritual exile-self effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        stack_ref = effect.get("_stack_ref") or (
            getattr(context.source, "stack_ref", None) if getattr(context, "source", None) is not None else None
        )
        if any(type(v) is not str or not v for v in (actor, stack_ref)):
            raise SemanticChoiceError("Psionic Ritual exile-self requires valid actor and stack_ref")
        intent = PsionicRitualExileSelfIntent(
            actor=actor,
            stack_ref=stack_ref,
            reason=PSIONIC_RITUAL_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"Exile {PSIONIC_RITUAL_NAME}.",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        return SemanticChoiceCompletion(intents=())


P2_B3_41_CHOICE_HANDLERS: tuple[Any, ...] = (
    JourneyToTheLostCityChoiceHandler(),
    PsionicRitualReplicateTriggerHandler(),
    PsionicRitualResolveChoiceHandler(),
    PsionicRitualExileSelfChoiceHandler(),
)


# === p2_b4_32_choices ===
def _extract_decision(response: Any) -> tuple[str, int]:
    decision = "decline"
    x_value = 0
    if isinstance(response, Mapping):
        raw_decision = response.get("decision")
        if raw_decision is None:
            raw_decision = response.get("choice")
        if isinstance(raw_decision, str) and raw_decision in {"cast_madness", "decline"}:
            decision = raw_decision
        raw_x = response.get("x_value", 0)
        if raw_x is not None:
            try:
                x_value = max(0, int(raw_x))
            except (TypeError, ValueError) as exc:
                raise SemanticChoiceError(f"Invalid x_value for madness: {raw_x!r}") from exc
    elif isinstance(response, str):
        if response not in {"cast_madness", "decline"}:
            raise SemanticChoiceError(f"Invalid madness decision: {response!r}")
        decision = response
    elif response is None:
        decision = "decline"
    else:
        raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")
    return decision, x_value


# ---------------------------------------------------------------------------
# 1. Bounty of the Luxa — first main phase trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BountyOfTheLuxaTriggerChoiceHandler:
    operation: str = BOUNTY_OF_THE_LUXA_OP
    handler_id: str = BOUNTY_OF_THE_LUXA_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.first_main_phase_flood_toggle"
    rule_references: tuple[str, ...] = ("106.1a", "121.1", "122.1", "603.2", "603.4")
    capability_dependencies: tuple[str, ...] = (BOUNTY_OF_THE_LUXA_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_32_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = (
        "cards.counters",
        "players.zones.hand",
        "players.zones.library",
        "players.mana_pool",
        "players.stats",
    )
    replay_fixture: str = "bounty_of_the_luxa_first_main_phase"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_152",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_32_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_32_version for Bounty of the Luxa"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": BOUNTY_OF_THE_LUXA_OP,
                    "p2_b4_32_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            preparation_intents=(
                BountyOfTheLuxaTriggerIntent(
                    actor=actor,
                    source_ref=source_ref,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{BOUNTY_OF_THE_LUXA_NAME}: resolve first main phase flood toggle",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_32_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_32_version for Bounty of the Luxa"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        return SemanticChoiceCompletion(
            intents=(
                BountyOfTheLuxaTriggerIntent(
                    actor=actor,
                    source_ref=source_ref,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. From Under the Floorboards — Madness {X}{B}{B}
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FromUnderTheFloorboardsMadnessChoiceHandler:
    operation: str = FLOORBOARDS_MADNESS_OP
    handler_id: str = FLOORBOARDS_MADNESS_HANDLER_ID
    schema_version: int = 1
    family: str = "keyword.madness_xbb"
    rule_references: tuple[str, ...] = ("107.3a", "702.35a", "702.35b")
    capability_dependencies: tuple[str, ...] = (FLOORBOARDS_MADNESS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_32_version",
        "_actor",
        "_source_ref",
        "decision",
        "x_value",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.exile",
        "players.zones.graveyard",
        "players.stats",
    )
    replay_fixture: str = "from_under_the_floorboards_madness"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_152",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_32_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_32_version for From Under the Floorboards (madness)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        preset_decision = effect.get("decision")
        if preset_decision in {"cast_madness", "decline"}:
            x_val = max(0, int(effect.get("x_value", 0) or 0))
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": FLOORBOARDS_MADNESS_OP,
                        "p2_b4_32_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "decision": str(preset_decision),
                        "x_value": x_val,
                    }
                ),
                preparation_intents=(
                    FromUnderTheFloorboardsMadnessIntent(
                        actor=actor,
                        source_ref=source_ref,
                        decision=str(preset_decision),
                        x_value=x_val,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{FLOORBOARDS_NAME}: preset madness decision {preset_decision}",
                    prepend_effects=(),
                ),
            )

        choice = ScalarChoice(
            field_name="decision",
            legal_values=("cast_madness", "decline"),
        )
        request = SemanticChoiceRequest(
            prompt=f"Cast {FLOORBOARDS_NAME} for its madness cost {{X}}{{B}}{{B}} or put it into your graveyard?",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": FLOORBOARDS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": FLOORBOARDS_MADNESS_OP,
                    "p2_b4_32_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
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
        if effect.get("p2_b4_32_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_32_version for From Under the Floorboards (madness)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        decision, x_value = _extract_decision(response)
        turn_seq = _current_turn_sequence(context)
        return SemanticChoiceCompletion(
            intents=(
                FromUnderTheFloorboardsMadnessIntent(
                    actor=actor,
                    source_ref=source_ref,
                    decision=decision,
                    x_value=x_value,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. From Under the Floorboards — Spell resolution
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FromUnderTheFloorboardsResolveChoiceHandler:
    operation: str = FLOORBOARDS_RESOLVE_OP
    handler_id: str = FLOORBOARDS_RESOLVE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.zombies_and_life_madness_x"
    rule_references: tuple[str, ...] = ("107.3a", "111.1", "119.1", "702.35a")
    capability_dependencies: tuple[str, ...] = (FLOORBOARDS_RESOLVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_32_version",
        "_actor",
        "_source_ref",
        "madness_paid",
        "x_value",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "madness_paid",
        "x_value",
    )
    mutation_path: tuple[str, ...] = (
        "cards",
        "players.zones.battlefield",
        "players.life",
        "players.stats",
    )
    replay_fixture: str = "from_under_the_floorboards_resolve"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_152",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_32_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_32_version for From Under the Floorboards (resolve)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        madness_paid = bool(effect.get("madness_paid", False))
        x_value = max(0, int(effect.get("x_value", 0) or 0))
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": FLOORBOARDS_RESOLVE_OP,
                    "p2_b4_32_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "madness_paid": madness_paid,
                    "x_value": x_value,
                }
            ),
            preparation_intents=(
                FromUnderTheFloorboardsResolveIntent(
                    actor=actor,
                    source_ref=source_ref,
                    madness_paid=madness_paid,
                    x_value=x_value,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{FLOORBOARDS_NAME}: create tapped 2/2 Zombie tokens and gain life",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_32_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_32_version for From Under the Floorboards (resolve)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        madness_paid = bool(effect.get("madness_paid", False))
        x_value = max(0, int(effect.get("x_value", 0) or 0))
        return SemanticChoiceCompletion(
            intents=(
                FromUnderTheFloorboardsResolveIntent(
                    actor=actor,
                    source_ref=source_ref,
                    madness_paid=madness_paid,
                    x_value=x_value,
                ),
            ),
            prepend_effects=(),
        )


P2_B4_32_CHOICE_HANDLERS = (
    BountyOfTheLuxaTriggerChoiceHandler(),
    FromUnderTheFloorboardsMadnessChoiceHandler(),
    FromUnderTheFloorboardsResolveChoiceHandler(),
)


__all__ = [
    "SteamboatAttackExileChoiceHandler",
    "SteamboatEtbExileChoiceHandler",
    "IdrisImprintChoiceHandler",
    "P2_B2_33_CHOICE_HANDLERS",
    "JourneyToTheLostCityChoiceHandler",
    "P2_B3_41_CHOICE_HANDLERS",
    "PsionicRitualExileSelfChoiceHandler",
    "PsionicRitualReplicateTriggerHandler",
    "PsionicRitualResolveChoiceHandler",
]
