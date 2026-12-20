"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-69``
(``p2-b3-09``).

1. ``GuffRewritesHistoryChoiceHandler`` — For each active player in APNAP order
   who controls at least one nonenchantment, nonland permanent, prompts the
   caster to choose one. Shuffles those permanents into their owners' libraries,
   exiles cards from each affected controller's library until a nonland card is
   exiled (putting the rest on the bottom in a random order), then offers each
   affected player in APNAP order the option to cast their exiled nonland card
   without paying its mana cost.
2. ``HarshMercyChoiceHandler`` — Prompts each active player in APNAP order to
   choose a canonical CR 205.3m creature type (public choice), then destroys
   all creatures that aren't of any chosen type with ``regeneration_prohibited=True``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..creature_subtypes import CREATURE_SUBTYPES
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_09_runtime import (
    CANONICAL_CREATURE_TYPES,
    GUFF_REWRITES_HISTORY_EXILED_CONTEXT,
    GUFF_REWRITES_HISTORY_HANDLER_ID,
    GUFF_REWRITES_HISTORY_NAME,
    GUFF_REWRITES_HISTORY_OP,
    GuffRewritesHistoryFreeCastIntent,
    GuffRewritesHistoryShuffleExileIntent,
    HARSH_MERCY_HANDLER_ID,
    HARSH_MERCY_NAME,
    HARSH_MERCY_OP,
    HarshMercyDestroyIntent,
    free_cast_pairs_for_exile,
    is_eligible_guff_permanent,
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


# ---------------------------------------------------------------------------
# 1. Guff Rewrites History
# ---------------------------------------------------------------------------

def _guff_eligible_for_player(query: Any, seat: str) -> dict[str, str]:
    """Return ``{ref: logical_object_id}`` for eligible permanents controlled by ``seat``."""
    results: dict[str, str] = {}
    for card in query.state.cards.values():
        if card.zone != "battlefield" or card.controller != seat:
            continue
        if not is_eligible_guff_permanent(query, card):
            continue
        results[card.ref] = card.logical_object_id
    return results


def _guff_exiled_queue_from_stack(query: Any, stack_ref: str) -> tuple[dict[str, str], ...]:
    item = next(
        (entry for entry in reversed(query.state.stack) if entry.ref == stack_ref),
        None,
    )
    if item is None:
        return ()
    raw = item.context.get(GUFF_REWRITES_HISTORY_EXILED_CONTEXT, ())
    if not isinstance(raw, (list, tuple)):
        return ()
    queue: list[dict[str, str]] = []
    for entry in raw:
        if not isinstance(entry, Mapping):
            continue
        player = entry.get("player")
        ref = entry.get("ref")
        logical = entry.get("logical_object_id")
        name = entry.get("name", "")
        if all(type(v) is str and v for v in (player, ref, logical)):
            queue.append(
                {
                    "player": player,
                    "ref": ref,
                    "logical_object_id": logical,
                    "name": str(name),
                }
            )
    return tuple(queue)


def _guff_find_next_castable(
    query: Any,
    queue: tuple[dict[str, str], ...],
    start_index: int,
) -> tuple[int, dict[str, str] | None]:
    active = set(query.active_seats)
    for idx in range(start_index, len(queue)):
        entry = queue[idx]
        seat = entry["player"]
        if seat not in active:
            continue
        card = query._resolve_object(seat, entry["ref"], zones={"exile"})
        if (
            card is None
            or card.zone != "exile"
            or card.logical_object_id != entry["logical_object_id"]
        ):
            continue
        if free_cast_pairs_for_exile(query, seat, card):
            return idx, entry
    return len(queue), None


@dataclass(frozen=True, slots=True)
class GuffRewritesHistoryChoiceHandler:
    operation: str = GUFF_REWRITES_HISTORY_OP
    handler_id: str = GUFF_REWRITES_HISTORY_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("101.4", "118.9", "608.2c", "701.20")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b3_09_version",
        "player",
        "_caster",
        "_stack_ref",
        "_phase",
        "_order",
        "_chosen",
        "_target_player",
        "_eligible",
        "_cast_index",
        "_entry",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "phase",
        "target_player",
        "exiled_card_ref",
        "exiled_card_name",
    )
    mutation_path: tuple[str, ...] = (
        "GuffRewritesHistoryShuffleExileIntent",
        "GuffRewritesHistoryFreeCastIntent",
    )
    replay_fixture: str = "guff-rewrites-history"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_69",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_09_version") != 1:
            raise SemanticChoiceError("Guff Rewrites History effect version is invalid")
        query = context.query
        caster = str(effect.get("_caster") or effect.get("player") or context.controller)
        stack_ref = str(effect.get("_stack_ref") or context.stack_ref)
        phase = str(effect.get("_phase") or "choose_targets")
        order = tuple(str(s) for s in effect.get("_order", ()) if type(s) is str)
        active = set(query.active_seats)

        if phase == "choose_targets":
            chosen: list[tuple[str, str, str]] = []
            chosen_controllers: set[str] = set()
            for row in effect.get("_chosen", ()):
                if isinstance(row, (list, tuple)) and len(row) == 3:
                    ref, logical, ctrl = row
                    if all(type(x) is str and x for x in (ref, logical, ctrl)):
                        chosen.append((ref, logical, ctrl))
                        chosen_controllers.add(ctrl)

            for seat in order:
                if seat not in active or seat in chosen_controllers:
                    continue
                eligible = _guff_eligible_for_player(query, seat)
                if not eligible:
                    continue
                legal_refs = tuple(sorted(eligible))
                continuation = FrozenMap(
                    {
                        "op": GUFF_REWRITES_HISTORY_OP,
                        "p2_b3_09_version": 1,
                        "player": caster,
                        "_caster": caster,
                        "_stack_ref": stack_ref,
                        "_phase": "choose_targets",
                        "_order": order,
                        "_chosen": tuple(chosen),
                        "_target_player": seat,
                        "_eligible": FrozenMap(eligible),
                    }
                )
                return SemanticChoicePreparation(
                    request=SemanticChoiceRequest(
                        prompt=(
                            f"{GUFF_REWRITES_HISTORY_NAME} — Choose a nonenchantment, "
                            f"nonland permanent controlled by {seat}."
                        ),
                        choice=ObjectChoice(
                            "cards",
                            legal_refs,
                            ("battlefield",),
                            minimum=1,
                            maximum=1,
                            optional=False,
                        ),
                        public_context=FrozenMap(
                            {
                                "card_name": GUFF_REWRITES_HISTORY_NAME,
                                "phase": "choose_targets",
                                "target_player": seat,
                            }
                        ),
                    ),
                    continuation_effect=continuation,
                )

            # All eligible players have been targeted: shuffle & exile now, then offer free casts.
            shuffle_exile = GuffRewritesHistoryShuffleExileIntent(
                actor=caster,
                stack_ref=stack_ref,
                targets=tuple(chosen),
                reason=f"{GUFF_REWRITES_HISTORY_NAME}:{stack_ref}",
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(shuffle_exile,),
                auto_continue=AutoContinue(
                    reason="Shuffled chosen permanents and exiled until nonland for each affected player.",
                    prepend_effects=(
                        {
                            "op": GUFF_REWRITES_HISTORY_OP,
                            "p2_b3_09_version": 1,
                            "player": caster,
                            "_caster": caster,
                            "_stack_ref": stack_ref,
                            "_phase": "cast_exiled",
                            "_order": order,
                            "_cast_index": 0,
                        },
                    ),
                ),
            )

        if phase == "cast_exiled":
            cast_index = int(effect.get("_cast_index", 0))
            queue = _guff_exiled_queue_from_stack(query, stack_ref)
            next_idx, entry = _guff_find_next_castable(query, queue, cast_index)
            if entry is None:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(
                        reason="All exiled nonland cards from Guff Rewrites History have been offered.",
                    ),
                )
            seat = entry["player"]
            continuation = FrozenMap(
                {
                    "op": GUFF_REWRITES_HISTORY_OP,
                    "p2_b3_09_version": 1,
                    "player": seat,
                    "_caster": caster,
                    "_stack_ref": stack_ref,
                    "_phase": "cast_exiled",
                    "_order": order,
                    "_cast_index": next_idx,
                    "_entry": FrozenMap(entry),
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{GUFF_REWRITES_HISTORY_NAME} — {seat}: You may cast "
                        f"{entry['name']} without paying its mana cost."
                    ),
                    choice=ScalarChoice(
                        field_name="choice",
                        legal_values=("cast", "decline"),
                        value_type="string",
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": GUFF_REWRITES_HISTORY_NAME,
                            "phase": "cast_exiled",
                            "exiled_card_ref": entry["ref"],
                            "exiled_card_name": entry["name"],
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        raise SemanticChoiceError(f"Unknown Guff Rewrites History phase: {phase!r}")

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        caster = str(effect.get("_caster") or effect.get("player"))
        stack_ref = str(effect.get("_stack_ref") or continuation.stack_ref)
        order = tuple(str(s) for s in effect.get("_order", ()) if type(s) is str)
        phase = str(effect.get("_phase") or "")

        if phase == "choose_targets":
            target_player = str(effect.get("_target_player") or "")
            eligible = effect.get("_eligible")
            if not target_player or not isinstance(eligible, Mapping):
                raise SemanticChoiceError("Guff Rewrites History target continuation is invalid")
            raw_cards = response.get("cards", ())
            if not isinstance(raw_cards, (list, tuple)) or len(raw_cards) != 1:
                raise SemanticChoiceError("Choose exactly one permanent for Guff Rewrites History")
            chosen_ref = raw_cards[0]
            if type(chosen_ref) is not str or chosen_ref not in eligible:
                raise SemanticChoiceError(
                    f"Permanent {chosen_ref!r} is not an eligible nonenchantment, nonland permanent"
                )
            prev_chosen = list(effect.get("_chosen", ()))
            prev_chosen.append((chosen_ref, str(eligible[chosen_ref]), target_player))
            return SemanticChoiceCompletion(
                prepend_effects=(
                    {
                        "op": GUFF_REWRITES_HISTORY_OP,
                        "p2_b3_09_version": 1,
                        "player": caster,
                        "_caster": caster,
                        "_stack_ref": stack_ref,
                        "_phase": "choose_targets",
                        "_order": order,
                        "_chosen": tuple(prev_chosen),
                    },
                ),
            )

        if phase == "cast_exiled":
            pick = response.get("choice")
            if type(pick) is not str or pick not in {"cast", "decline"}:
                raise SemanticChoiceError(
                    f"Expected 'cast' or 'decline' for Guff Rewrites History (got {pick!r})"
                )
            cast_index = int(effect.get("_cast_index", 0))
            entry = effect.get("_entry")
            if not isinstance(entry, Mapping):
                raise SemanticChoiceError("Guff Rewrites History free-cast continuation is missing entry")
            intents: tuple[Any, ...] = ()
            if pick == "cast":
                intents = (
                    GuffRewritesHistoryFreeCastIntent(
                        actor=str(entry["player"]),
                        stack_ref=stack_ref,
                        card_ref=str(entry["ref"]),
                        expected_logical_object_id=str(entry["logical_object_id"]),
                        reason=f"{GUFF_REWRITES_HISTORY_NAME}:{stack_ref}:free-cast",
                    ),
                )
            return SemanticChoiceCompletion(
                intents=intents,
                prepend_effects=(
                    {
                        "op": GUFF_REWRITES_HISTORY_OP,
                        "p2_b3_09_version": 1,
                        "player": caster,
                        "_caster": caster,
                        "_stack_ref": stack_ref,
                        "_phase": "cast_exiled",
                        "_order": order,
                        "_cast_index": cast_index + 1,
                    },
                ),
            )

        raise SemanticChoiceError(f"Unknown Guff Rewrites History completion phase: {phase!r}")


# ---------------------------------------------------------------------------
# 2. Harsh Mercy
# ---------------------------------------------------------------------------

def _harsh_mercy_state(
    effect: Mapping[str, Any],
    query: Any,
) -> tuple[str, str, tuple[str, ...], tuple[tuple[str, str], ...], str | None]:
    if effect.get("p2_b3_09_version") != 1:
        raise SemanticChoiceError("Harsh Mercy effect version is invalid")
    caster = effect.get("_caster")
    stack_ref = effect.get("_stack_ref")
    raw_order = effect.get("_order", ())
    if type(caster) is not str or type(stack_ref) is not str:
        raise SemanticChoiceError("Harsh Mercy effect is malformed")
    order = tuple(str(s) for s in raw_order if type(s) is str)
    raw_chosen = effect.get("_chosen_types", ())
    chosen: list[tuple[str, str]] = []
    seen: set[str] = set()
    for row in raw_chosen:
        if (
            not isinstance(row, (list, tuple))
            or len(row) != 2
            or type(row[0]) is not str
            or type(row[1]) is not str
            or row[1].casefold() not in CREATURE_SUBTYPES
        ):
            raise SemanticChoiceError("Harsh Mercy chosen creature types are malformed")
        seen.add(row[0])
        chosen.append((row[0], row[1].casefold()))

    active = set(query.active_seats)
    next_player = next((seat for seat in order if seat in active and seat not in seen), None)
    return caster, stack_ref, order, tuple(chosen), next_player


@dataclass(frozen=True, slots=True)
class HarshMercyChoiceHandler:
    operation: str = HARSH_MERCY_OP
    handler_id: str = HARSH_MERCY_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("101.4", "205.3m", "608.2c", "701.7", "701.15")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b3_09_version",
        "player",
        "_caster",
        "_stack_ref",
        "_order",
        "_chosen_types",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "choosing_player",
        "chosen_types",
    )
    mutation_path: tuple[str, ...] = ("HarshMercyDestroyIntent",)
    replay_fixture: str = "harsh-mercy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_69",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        caster, stack_ref, order, chosen, next_player = _harsh_mercy_state(effect, context.query)
        if next_player is None:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    HarshMercyDestroyIntent(
                        actor=caster,
                        stack_ref=stack_ref,
                        chosen_types=chosen,
                        reason=f"{HARSH_MERCY_NAME}:{stack_ref}",
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="All players chose a creature type for Harsh Mercy.",
                ),
            )

        continuation = FrozenMap(
            {
                "op": HARSH_MERCY_OP,
                "p2_b3_09_version": 1,
                "player": next_player,
                "_caster": caster,
                "_stack_ref": stack_ref,
                "_order": order,
                "_chosen_types": chosen,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{HARSH_MERCY_NAME} — {next_player}: Choose a creature type.",
                choice=ScalarChoice(
                    field_name="choice",
                    legal_values=CANONICAL_CREATURE_TYPES,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": HARSH_MERCY_NAME,
                        "choosing_player": next_player,
                        "chosen_types": FrozenMap({seat: ctype for seat, ctype in chosen}),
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
        caster, stack_ref, order, chosen, next_player = _harsh_mercy_state(
            continuation.effect, query
        )
        if next_player is None:
            raise SemanticChoiceError("All Harsh Mercy choices have already been made")
        pick = response.get("choice")
        if type(pick) is not str:
            raise SemanticChoiceError("Harsh Mercy creature type choice must be a string")
        normalized = pick.strip().casefold()
        if normalized not in CREATURE_SUBTYPES:
            raise SemanticChoiceError(f"Invalid creature type for Harsh Mercy: {pick!r}")
        updated_chosen = (*chosen, (next_player, normalized))
        return SemanticChoiceCompletion(
            prepend_effects=(
                {
                    "op": HARSH_MERCY_OP,
                    "p2_b3_09_version": 1,
                    "player": caster,
                    "_caster": caster,
                    "_stack_ref": stack_ref,
                    "_order": order,
                    "_chosen_types": updated_chosen,
                },
            ),
        )


P2_B3_09_CHOICE_HANDLERS: tuple[Any, ...] = (
    GuffRewritesHistoryChoiceHandler(),
    HarshMercyChoiceHandler(),
)

__all__ = [
    "GuffRewritesHistoryChoiceHandler",
    "HarshMercyChoiceHandler",
    "P2_B3_09_CHOICE_HANDLERS",
]
